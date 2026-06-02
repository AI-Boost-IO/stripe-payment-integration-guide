"""
Celery task: daily Stripe subscription reconciliation.

Acts as a safety net for missed or delayed webhooks. For every Subscription
row that has an active Stripe subscription ID, the live record is fetched from
Stripe and any drift in status, current_period_end, or cancel_at_period_end is
corrected.

This complements (but does not replace) webhook-driven updates. Stripe's own
guidance is to treat webhooks as real-time hints and use the API to confirm
critical billing state periodically.

Schedule this task to run once daily using Celery Beat:

    # In your Celery Beat schedule (e.g. celery.py or settings.py):
    CELERY_BEAT_SCHEDULE = {
        "sync-stripe-subscriptions": {
            "task": "your_app.tasks.sync_stripe_subscriptions",
            "schedule": crontab(hour=3, minute=0),  # 03:00 UTC daily
        },
    }

Adaptation notes
----------------
- Replace the ``apps.billing.models`` import path with your own billing app.
- Replace ``your_app.tasks`` in the task name with your actual module path.
- Adjust the schedule as appropriate for your application.
"""

import logging
from datetime import datetime, timezone

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=1, default_retry_delay=300)
def sync_stripe_subscriptions(self) -> None:
    """
    Reconcile all active Stripe subscriptions against the live Stripe API.

    Per-subscription failures are caught and logged individually so one bad
    record does not abort the entire run.
    """
    import stripe
    from django.conf import settings

    # Replace with your billing app import path.
    from apps.billing.models import Plan, Subscription

    stripe.api_key = getattr(settings, "STRIPE_SECRET_KEY", "")
    if not stripe.api_key:
        logger.error(
            "sync_stripe_subscriptions: STRIPE_SECRET_KEY not configured - aborting"
        )
        return

    # Only process subscriptions that have a Stripe subscription ID - these are
    # the ones that can drift (Free-plan users with no Stripe subscription are skipped).
    subscriptions = list(
        Subscription.objects.select_related("plan", "user").exclude(
            stripe_subscription_id=""
        )
    )
    logger.info(
        "sync_stripe_subscriptions: checking %d subscriptions", len(subscriptions)
    )

    updated_count = 0
    error_count = 0

    for sub in subscriptions:
        try:
            _sync_single(sub, stripe, Plan)
            updated_count += 1
        except Exception as exc:
            error_count += 1
            logger.error(
                "sync_stripe_subscriptions: failed for user=%s sub_id=%s - %s",
                sub.user.email,
                sub.stripe_subscription_id,
                exc,
            )

    logger.info(
        "sync_stripe_subscriptions: complete - processed=%d errors=%d",
        updated_count,
        error_count,
    )


def _sync_single(sub, stripe_module, Plan) -> None:
    """
    Fetch a single Stripe subscription and sync any fields that have drifted.

    Handles the case where the Stripe subscription no longer exists
    (``InvalidRequestError``) by clearing the subscription ID and downgrading
    to the Free plan - mirroring exactly what ``_on_subscription_deleted`` does.

    Args:
        sub:           Subscription model instance (with plan and user pre-fetched).
        stripe_module: The configured stripe module (passed in for testability).
        Plan:          The Plan model class (passed in for testability).
    """
    try:
        stripe_sub = stripe_module.Subscription.retrieve(sub.stripe_subscription_id)
    except stripe_module.error.InvalidRequestError:
        logger.warning(
            "sync_stripe_subscriptions: Stripe subscription %s no longer exists "
            "for user=%s - downgrading to Free",
            sub.stripe_subscription_id,
            sub.user.email,
        )
        _downgrade_to_free(sub, Plan)
        return

    remote_status: str = stripe_sub.get("status", "")
    remote_cancel_at_period_end: bool = stripe_sub.get("cancel_at_period_end", False)
    remote_period_end_ts = stripe_sub.get("current_period_end")
    remote_period_end = (
        datetime.fromtimestamp(remote_period_end_ts, tz=timezone.utc)
        if remote_period_end_ts
        else None
    )

    # If Stripe considers the subscription fully canceled, apply the full downgrade.
    if remote_status == "canceled":
        logger.info(
            "sync_stripe_subscriptions: subscription %s is canceled on Stripe - "
            "downgrading user=%s to Free",
            sub.stripe_subscription_id,
            sub.user.email,
        )
        _downgrade_to_free(sub, Plan)
        return

    # Determine which fields have drifted from the live Stripe state.
    changed_fields: list[str] = []

    if sub.status != remote_status:
        logger.info(
            "sync_stripe_subscriptions: status drift for user=%s: %r → %r",
            sub.user.email,
            sub.status,
            remote_status,
        )
        sub.status = remote_status
        changed_fields.append("status")

    if sub.cancel_at_period_end != remote_cancel_at_period_end:
        logger.info(
            "sync_stripe_subscriptions: cancel_at_period_end drift for user=%s: %r → %r",
            sub.user.email,
            sub.cancel_at_period_end,
            remote_cancel_at_period_end,
        )
        sub.cancel_at_period_end = remote_cancel_at_period_end
        changed_fields.append("cancel_at_period_end")

    if remote_period_end and sub.current_period_end != remote_period_end:
        logger.info(
            "sync_stripe_subscriptions: current_period_end drift for user=%s",
            sub.user.email,
        )
        sub.current_period_end = remote_period_end
        changed_fields.append("current_period_end")

    if changed_fields:
        sub.save(update_fields=changed_fields)
        logger.info(
            "sync_stripe_subscriptions: updated user=%s fields=%s",
            sub.user.email,
            changed_fields,
        )


def _downgrade_to_free(sub, Plan) -> None:
    """
    Revert a subscription to the Free plan, clearing all Stripe references.

    Mirrors the logic in ``webhook_handler._on_subscription_deleted`` so that
    reconciliation produces identical database state to a timely webhook delivery.

    Args:
        sub:  Subscription model instance.
        Plan: The Plan model class.
    """
    try:
        free_plan = Plan.objects.get(name="Free")
    except Plan.DoesNotExist:
        logger.error(
            "sync_stripe_subscriptions: Free plan not found - cannot downgrade user=%s",
            sub.user.email,
        )
        return

    sub.plan = free_plan
    sub.status = "canceled"
    sub.stripe_subscription_id = ""
    sub.current_period_end = None
    sub.cancel_at_period_end = False
    sub.save(
        update_fields=[
            "plan",
            "status",
            "stripe_subscription_id",
            "current_period_end",
            "cancel_at_period_end",
        ]
    )
    logger.info(
        "sync_stripe_subscriptions: user=%s downgraded to Free", sub.user.email
    )
