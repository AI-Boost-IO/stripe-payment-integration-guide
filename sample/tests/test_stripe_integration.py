"""
Stripe webhook integration tests.

Tests the full HTTP request → view → stripe_helpers.handle_webhook →
webhook_handler → database round-trip using locally signed payloads.

Prerequisites
─────────────
1. Start the Stripe CLI listener to obtain a signing secret:

       stripe listen --forward-to localhost:<your-api-port>/webhooks/stripe/

2. Copy the displayed ``whsec_...`` value into your environment:

       STRIPE_WEBHOOK_SECRET=whsec_...

3. Run the tests:

       pytest tests/test_stripe_integration.py -v

When STRIPE_WEBHOOK_SECRET is absent the entire module skips automatically.

Design notes
────────────
- Django's test ``Client`` is used for HTTP - no running server required.
- Payloads are constructed and signed locally with ``build_stripe_header()``.
  The Stripe CLI is only needed to obtain the signing secret, not to fire
  individual events during test execution.
- Celery task ``.delay()`` calls are patched with ``MagicMock`` so no broker
  is required and no emails are sent.
- Each test gets a fresh ``Subscription`` via ``stripe_subscription`` (function-
  scoped, rolls back after every test).

Adaptation notes
────────────────
- Replace ``/webhooks/stripe/`` with the URL your application registers for the
  Stripe webhook view.
- Update the ``patch()`` targets for the three Celery tasks to match your task
  module paths.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest
from django.test import Client

from .conftest import build_stripe_header, make_webhook_payload

# ---------------------------------------------------------------------------
# Skip marker - the entire module skips if STRIPE_WEBHOOK_SECRET is not set
# ---------------------------------------------------------------------------

_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

_integration = pytest.mark.skipif(
    not _WEBHOOK_SECRET,
    reason=(
        "STRIPE_WEBHOOK_SECRET not set - skipping Stripe integration tests. "
        "Run `stripe listen --forward-to localhost:<port>/webhooks/stripe/` "
        "and set STRIPE_WEBHOOK_SECRET to the displayed signing secret."
    ),
)

# ---------------------------------------------------------------------------
# Test constants - match the stripe_subscription fixture in conftest.py
# ---------------------------------------------------------------------------

_CUSTOMER_ID = "cus_test_integration"
_SUBSCRIPTION_ID = "sub_test_integration"
_PERIOD_END_TS = 1_800_000_000  # a fixed future Unix timestamp


# ---------------------------------------------------------------------------
# Payload builders
# ---------------------------------------------------------------------------


def _post_webhook(payload: str, secret: str):
    """
    POST a signed webhook payload to /webhooks/stripe/ via Django's test Client.

    Args:
        payload: JSON string of the Stripe event.
        secret:  STRIPE_WEBHOOK_SECRET used to sign the request.

    Returns:
        Django HttpResponse from the view.
    """
    header = build_stripe_header(payload, secret)
    client = Client()
    return client.post(
        "/webhooks/stripe/",
        data=payload.encode("utf-8"),
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE=header,
    )


def _checkout_completed_payload(
    customer_id: str = _CUSTOMER_ID,
    subscription_id: str = _SUBSCRIPTION_ID,
) -> str:
    return make_webhook_payload(
        "checkout.session.completed",
        {
            "mode": "subscription",
            "customer": customer_id,
            "subscription": subscription_id,
        },
    )


def _subscription_updated_payload(
    customer_id: str = _CUSTOMER_ID,
    status: str = "active",
    period_end_ts: int = _PERIOD_END_TS,
    cancel_at_period_end: bool = False,
) -> str:
    return make_webhook_payload(
        "customer.subscription.updated",
        {
            "customer": customer_id,
            "status": status,
            "current_period_end": period_end_ts,
            "cancel_at_period_end": cancel_at_period_end,
        },
    )


def _subscription_deleted_payload(customer_id: str = _CUSTOMER_ID) -> str:
    return make_webhook_payload(
        "customer.subscription.deleted",
        {"customer": customer_id},
    )


def _payment_failed_payload(customer_id: str = _CUSTOMER_ID) -> str:
    return make_webhook_payload(
        "invoice.payment_failed",
        {"customer": customer_id},
    )


# ---------------------------------------------------------------------------
# Autouse fixture: silence Celery tasks for every test in this module
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def mock_celery_tasks():
    """
    Replace Celery task .delay() with MagicMock for the duration of each test.

    The handlers import tasks lazily (inside the handler functions), so patching
    at the module level intercepts every call regardless of import order.

    Update the patch() paths below to match your task module locations.
    """
    with (
        patch(
            "logic.tasks.send_upgrade_confirmation.send_upgrade_confirmation_task"
        ) as mock_upgrade,
        patch(
            "logic.tasks.send_cancellation_confirmation.send_cancellation_confirmation_task"
        ) as mock_cancel,
        patch(
            "logic.tasks.send_payment_failed.send_payment_failed_task"
        ) as mock_payment_failed,
    ):
        mock_upgrade.delay = MagicMock()
        mock_cancel.delay = MagicMock()
        mock_payment_failed.delay = MagicMock()
        yield {
            "upgrade": mock_upgrade,
            "cancel": mock_cancel,
            "payment_failed": mock_payment_failed,
        }


# ---------------------------------------------------------------------------
# TestWebhookSignatureSecurity
# ---------------------------------------------------------------------------


@_integration
class TestWebhookSignatureSecurity:
    """
    Validates that the view enforces signature verification before any processing.
    These tests do not need DB fixtures because the request is rejected before
    the handler ever touches the database.
    """

    def test_missing_signature_header_returns_400(self) -> None:
        """POST without Stripe-Signature must be rejected with 400."""
        payload = _checkout_completed_payload()
        client = Client()
        response = client.post(
            "/webhooks/stripe/",
            data=payload.encode("utf-8"),
            content_type="application/json",
        )
        assert response.status_code == 400

    def test_invalid_signature_returns_400(self) -> None:
        """POST signed with the wrong secret must be rejected with 400."""
        payload = _checkout_completed_payload()
        wrong_secret = "whsec_thisisnottherightsecret"
        header = build_stripe_header(payload, wrong_secret)
        client = Client()
        response = client.post(
            "/webhooks/stripe/",
            data=payload.encode("utf-8"),
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=header,
        )
        assert response.status_code == 400

    @pytest.mark.django_db()
    def test_valid_unknown_event_type_returns_200(self) -> None:
        """
        A correctly signed but unrecognised event type must return 200.
        The handler logs and ignores unknown types so Stripe stops retrying.
        """
        payload = make_webhook_payload(
            "some.future.event",
            {"customer": _CUSTOMER_ID},
        )
        response = _post_webhook(payload, _WEBHOOK_SECRET)
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# TestCheckoutSessionCompleted
# ---------------------------------------------------------------------------


@_integration
@pytest.mark.django_db()
class TestCheckoutSessionCompleted:
    """checkout.session.completed - upgrades the user to the Pro plan."""

    def test_activates_pro_plan(self, stripe_subscription, pro_plan) -> None:
        """Subscription must be upgraded to Pro with the Stripe subscription ID stored."""
        from apps.billing.models import Subscription

        payload = _checkout_completed_payload()
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200

        stripe_subscription.refresh_from_db()
        assert stripe_subscription.plan == pro_plan
        assert stripe_subscription.stripe_subscription_id == _SUBSCRIPTION_ID
        assert stripe_subscription.status == Subscription.Status.ACTIVE

    def test_is_idempotent(self, stripe_subscription, pro_plan) -> None:
        """Delivering the same checkout event twice must leave the subscription on Pro."""
        payload = _checkout_completed_payload()

        _post_webhook(payload, _WEBHOOK_SECRET)
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()
        assert stripe_subscription.plan == pro_plan

    def test_unknown_customer_returns_200(self, stripe_subscription) -> None:
        """
        A checkout event for a customer not in the DB must return 200 without
        raising - Stripe must not retry if the customer is simply unrecognised.
        """
        payload = _checkout_completed_payload(customer_id="cus_unknown_9999")
        response = _post_webhook(payload, _WEBHOOK_SECRET)
        assert response.status_code == 200

    def test_non_subscription_mode_is_ignored(
        self, stripe_subscription, free_plan
    ) -> None:
        """Checkout sessions with mode != 'subscription' must not change the plan."""
        payload = make_webhook_payload(
            "checkout.session.completed",
            {
                "mode": "payment",
                "customer": _CUSTOMER_ID,
                "subscription": None,
            },
        )
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()
        assert stripe_subscription.plan == free_plan

    def test_upgrade_confirmation_task_dispatched(
        self, stripe_subscription, pro_plan, mock_celery_tasks
    ) -> None:
        """Upgrade confirmation email task must be dispatched after activation."""
        payload = _checkout_completed_payload()
        _post_webhook(payload, _WEBHOOK_SECRET)

        mock_celery_tasks["upgrade"].delay.assert_called_once_with(
            stripe_subscription.user.pk, pro_plan.name
        )


# ---------------------------------------------------------------------------
# TestSubscriptionUpdated
# ---------------------------------------------------------------------------


@_integration
@pytest.mark.django_db()
class TestSubscriptionUpdated:
    """customer.subscription.updated - syncs billing state from Stripe."""

    def test_syncs_status(self, stripe_subscription) -> None:
        """Status field must be updated from the event payload."""
        payload = _subscription_updated_payload(status="past_due")
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()
        assert stripe_subscription.status == "past_due"

    def test_sets_cancel_at_period_end(self, stripe_subscription) -> None:
        """cancel_at_period_end must be synced from the event payload."""
        payload = _subscription_updated_payload(cancel_at_period_end=True)
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()
        assert stripe_subscription.cancel_at_period_end is True

    def test_sets_current_period_end(self, stripe_subscription) -> None:
        """current_period_end must be stored as a timezone-aware datetime."""
        from datetime import datetime, timezone

        payload = _subscription_updated_payload(period_end_ts=_PERIOD_END_TS)
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()

        expected = datetime.fromtimestamp(_PERIOD_END_TS, tz=timezone.utc)
        assert stripe_subscription.current_period_end == expected

    def test_unknown_customer_returns_200(self, stripe_subscription) -> None:
        """An update for an unrecognised customer must return 200 without crashing."""
        payload = _subscription_updated_payload(customer_id="cus_unknown_9999")
        response = _post_webhook(payload, _WEBHOOK_SECRET)
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# TestSubscriptionDeleted
# ---------------------------------------------------------------------------


@_integration
@pytest.mark.django_db()
class TestSubscriptionDeleted:
    """customer.subscription.deleted - downgrades the user to the Free plan."""

    def test_downgrades_to_free_plan(
        self, stripe_subscription, free_plan, pro_plan
    ) -> None:
        """
        After deletion the subscription must be on the Free plan, have status
        'canceled', and all Stripe references must be cleared.
        """
        from apps.billing.models import Subscription

        stripe_subscription.plan = pro_plan
        stripe_subscription.stripe_subscription_id = _SUBSCRIPTION_ID
        stripe_subscription.status = Subscription.Status.ACTIVE
        stripe_subscription.save()

        payload = _subscription_deleted_payload()
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()
        assert stripe_subscription.plan == free_plan
        assert stripe_subscription.status == "canceled"
        assert stripe_subscription.stripe_subscription_id == ""
        assert stripe_subscription.current_period_end is None
        assert stripe_subscription.cancel_at_period_end is False

    def test_is_idempotent(self, stripe_subscription, free_plan) -> None:
        """Delivering the deletion event twice must leave the subscription on Free."""
        payload = _subscription_deleted_payload()
        _post_webhook(payload, _WEBHOOK_SECRET)
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()
        assert stripe_subscription.plan == free_plan

    def test_cancellation_task_dispatched(
        self, stripe_subscription, pro_plan, mock_celery_tasks
    ) -> None:
        """Cancellation confirmation email task must be dispatched on deletion."""
        payload = _subscription_deleted_payload()
        _post_webhook(payload, _WEBHOOK_SECRET)

        mock_celery_tasks["cancel"].delay.assert_called_once_with(
            stripe_subscription.user.pk
        )


# ---------------------------------------------------------------------------
# TestPaymentFailed
# ---------------------------------------------------------------------------


@_integration
@pytest.mark.django_db()
class TestPaymentFailed:
    """invoice.payment_failed - marks the subscription as past_due."""

    def test_marks_subscription_past_due(self, stripe_subscription) -> None:
        """Status must be set to past_due after a failed payment invoice."""
        payload = _payment_failed_payload()
        response = _post_webhook(payload, _WEBHOOK_SECRET)

        assert response.status_code == 200
        stripe_subscription.refresh_from_db()
        assert stripe_subscription.status == "past_due"

    def test_payment_failed_task_dispatched(
        self, stripe_subscription, mock_celery_tasks
    ) -> None:
        """Payment-failed notification task must be dispatched."""
        payload = _payment_failed_payload()
        _post_webhook(payload, _WEBHOOK_SECRET)

        mock_celery_tasks["payment_failed"].delay.assert_called_once_with(
            stripe_subscription.user.pk
        )

    def test_unknown_customer_returns_200(self, stripe_subscription) -> None:
        """A failed payment for an unrecognised customer must return 200."""
        payload = _payment_failed_payload(customer_id="cus_unknown_9999")
        response = _post_webhook(payload, _WEBHOOK_SECRET)
        assert response.status_code == 200
