"""
Stripe webhook event handlers.

Called from your webhook view after ``stripe_helpers.handle_webhook()`` has
verified the request signature and returned the parsed event dict.

Each handler is idempotent - re-delivering the same event produces the same
database state, so Stripe retries are safe.

Adaptation notes
----------------
- Replace ``apps.billing.models`` import paths with your own billing app path.
- Replace ``logic.tasks.*`` import paths with your own Celery task module paths.
- The ``Plan`` model is looked up by name (``"Pro"`` and ``"Free"``). These
  strings must match the plan names in your database exactly.
- Task dispatch uses Celery's ``.delay()`` - replace with your async task
  mechanism if you use something other than Celery.
"""

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def handle_event(event: dict) -> None:
    """
    Route a validated Stripe event to the appropriate handler.

    Unknown event types are logged and silently ignored so that new Stripe
    events do not cause 500 errors before handlers are written.

    Args:
        event: Validated Stripe event dict from ``handle_webhook()``.
    """
    event_type: str = event.get("type", "")
    data = event.get("data", {}).get("object", {})

    # Add or remove entries here as you subscribe to / unsubscribe from events.
    dispatch: dict = {
        "checkout.session.completed": _on_checkout_completed,
        "customer.subscription.updated": _on_subscription_updated,
        "customer.subscription.deleted": _on_subscription_deleted,
        "invoice.payment_failed": _on_payment_failed,
    }

    handler = dispatch.get(event_type)
    if handler:
        logger.info("Processing Stripe event: %s", event_type)
        handler(data)
    else:
        logger.debug("Ignoring unhandled Stripe event: %s", event_type)


def _find_subscription_by_customer(customer_id: str):
    """
    Return the Subscription for a Stripe customer ID, or None.

    Logs a warning if the customer ID is not found - this is not an error
    (Stripe may deliver events for customers created before your integration).

    Args:
        customer_id: Stripe customer ID (``cus_...``).

    Returns:
        Subscription instance or None.
    """
    # Replace with your billing app import path.
    from apps.billing.models import Subscription

    try:
        return Subscription.objects.select_related("plan", "user").get(
            stripe_customer_id=customer_id
        )
    except Subscription.DoesNotExist:
        logger.warning("No subscription found for Stripe customer %s", customer_id)
        return None


def _on_checkout_completed(session: dict) -> None:
    """
    Activate the Pro plan after a successful Checkout session.

    Triggered by: ``checkout.session.completed``

    Database effect:
        - ``plan`` → Pro
        - ``stripe_subscription_id`` → stored
        - ``status`` → active

    Args:
        session: The ``data.object`` dict from the Stripe event.
    """
    # Replace with your billing app and task import paths.
    from apps.billing.models import Plan, Subscription
    from logic.tasks.send_upgrade_confirmation import send_upgrade_confirmation_task

    # Only handle subscription-mode checkout sessions - ignore one-time payments.
    if session.get("mode") != "subscription":
        return

    customer_id = session.get("customer", "")
    stripe_sub_id = session.get("subscription", "")

    sub = _find_subscription_by_customer(customer_id)
    if not sub:
        return

    try:
        pro_plan = Plan.objects.get(name="Pro")
    except Plan.DoesNotExist:
        logger.error("Pro plan not found in database - cannot activate subscription")
        return

    sub.plan = pro_plan
    sub.stripe_subscription_id = stripe_sub_id
    sub.status = "active"
    sub.save(update_fields=["plan", "stripe_subscription_id", "status"])

    logger.info("Subscription activated: user=%s plan=Pro", sub.user.email)

    # Dispatch upgrade confirmation email. Replace with your task and signature.
    send_upgrade_confirmation_task.delay(sub.user.pk, pro_plan.name)


def _on_subscription_updated(subscription: dict) -> None:
    """
    Sync subscription status, billing period, and cancellation state.

    Triggered by: ``customer.subscription.updated``

    Database effect:
        - ``status`` synced from Stripe
        - ``cancel_at_period_end`` synced from Stripe
        - ``current_period_end`` synced from Stripe (when present)

    Args:
        subscription: The ``data.object`` dict from the Stripe event.
    """
    customer_id = subscription.get("customer", "")
    status = subscription.get("status", "")
    period_end_ts = subscription.get("current_period_end")
    cancel_at_period_end: bool = subscription.get("cancel_at_period_end", False)

    sub = _find_subscription_by_customer(customer_id)
    if not sub:
        return

    update_fields = ["status", "cancel_at_period_end"]
    sub.status = status
    sub.cancel_at_period_end = cancel_at_period_end

    if period_end_ts:
        sub.current_period_end = datetime.fromtimestamp(period_end_ts, tz=timezone.utc)
        update_fields.append("current_period_end")

    sub.save(update_fields=update_fields)
    logger.info(
        "Subscription updated: user=%s status=%s cancel_at_period_end=%s",
        sub.user.email,
        status,
        cancel_at_period_end,
    )


def _on_subscription_deleted(subscription: dict) -> None:
    """
    Downgrade to Free and notify the user when a subscription ends.

    Triggered by: ``customer.subscription.deleted``

    Database effect:
        - ``plan`` → Free
        - ``status`` → canceled
        - ``stripe_subscription_id`` cleared
        - ``current_period_end`` cleared
        - ``cancel_at_period_end`` → False

    Args:
        subscription: The ``data.object`` dict from the Stripe event.
    """
    # Replace with your billing app and task import paths.
    from apps.billing.models import Plan
    from logic.tasks.send_cancellation_confirmation import send_cancellation_confirmation_task

    customer_id = subscription.get("customer", "")
    sub = _find_subscription_by_customer(customer_id)
    if not sub:
        return

    try:
        free_plan = Plan.objects.get(name="Free")
    except Plan.DoesNotExist:
        logger.error("Free plan not found in database - cannot downgrade")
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
    logger.info("Subscription cancelled: user=%s → Free plan", sub.user.email)

    # Dispatch cancellation confirmation email. Replace with your task and signature.
    send_cancellation_confirmation_task.delay(sub.user.pk)


def _on_payment_failed(invoice: dict) -> None:
    """
    Mark subscription as past_due and notify the user when a payment fails.

    Triggered by: ``invoice.payment_failed``

    Database effect:
        - ``status`` → past_due

    Args:
        invoice: The ``data.object`` dict from the Stripe event.
    """
    # Replace with your task import path.
    from logic.tasks.send_payment_failed import send_payment_failed_task

    customer_id = invoice.get("customer", "")
    sub = _find_subscription_by_customer(customer_id)
    if not sub:
        return

    sub.status = "past_due"
    sub.save(update_fields=["status"])
    logger.warning(
        "Payment failed: user=%s subscription marked past_due", sub.user.email
    )

    # Dispatch payment failed notification email. Replace with your task and signature.
    send_payment_failed_task.delay(sub.user.pk)
