"""
Shared pytest fixtures and helpers for Stripe billing tests.

This file provides:
  - ``build_stripe_header`` / ``make_webhook_payload`` - helpers for constructing
    locally signed webhook payloads (used by test_stripe_integration.py)
  - Database fixtures that set up the Plan and Subscription state needed by both
    test files

Fixture dependency graph:
    free_plan, pro_plan ─┐
    stripe_user          ├─► stripe_subscription   (integration tests)
    fresh_subscription   ─── (outbound tests)

Adaptation notes
----------------
- Replace ``apps.billing.models`` with your own billing app import path.
- Adjust the ``Plan`` field names and defaults to match your model definition.
- Adjust the ``Subscription`` field names and default ``status`` value.
- The ``stripe_user`` fixture creates a plain Django ``User`` - replace the
  factory call if your project uses a custom user model.
"""

from __future__ import annotations

import hmac
import json
import time
from hashlib import sha256
from typing import Any

import pytest


# ---------------------------------------------------------------------------
# Webhook signing helpers
# ---------------------------------------------------------------------------


def build_stripe_header(payload: str, secret: str) -> str:
    """
    Construct a valid Stripe-Signature header for the given JSON payload string.

    Mirrors the HMAC-SHA256 algorithm used internally by the Stripe SDK:
        signed_payload = "{timestamp}.{payload}"
        sig = HMAC-SHA256(key=secret, msg=signed_payload).hexdigest()
        header = "t={timestamp},v1={sig}"

    Args:
        payload: JSON string of the event body.
        secret:  STRIPE_WEBHOOK_SECRET value (``whsec_...``).

    Returns:
        A ``Stripe-Signature`` header value that will pass ``stripe.Webhook.construct_event``.
    """
    ts = int(time.time())
    signed_payload = f"{ts}.{payload}"
    sig = hmac.new(
        secret.encode("utf-8"),
        msg=signed_payload.encode("utf-8"),
        digestmod=sha256,
    ).hexdigest()
    return f"t={ts},v1={sig}"


def make_webhook_payload(event_type: str, data_object: dict[str, Any]) -> str:
    """
    Return a minimal but structurally valid Stripe v1 event JSON string.

    The ``object`` field is set to ``"event"`` so that ``stripe.Webhook.construct_event``
    does not raise (it guards against v2 ``core.event`` objects).

    Args:
        event_type:  Stripe event type string (e.g. ``"checkout.session.completed"``).
        data_object: Dict to place under ``data.object`` in the event payload.

    Returns:
        JSON string ready to be signed with ``build_stripe_header``.
    """
    return json.dumps(
        {
            "id": f"evt_test_{event_type.replace('.', '_')}",
            "object": "event",
            "type": event_type,
            "data": {"object": data_object},
        }
    )


# ---------------------------------------------------------------------------
# Database fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def free_plan(db):
    """
    Free tier Plan, mirroring the seed data migration in the billing app.

    Adjust the field values to match your Plan model definition.
    """
    from apps.billing.models import Plan

    plan, _ = Plan.objects.get_or_create(
        name="Free",
        defaults={
            "stripe_price_id": "",
            "story_limit": 3,
            "monitoring_enabled": False,
            "digest_emails": False,
            "alert_rules": False,
            "sort_order": 0,
        },
    )
    return plan


@pytest.fixture()
def pro_plan(db):
    """
    Pro tier Plan - must exist in the DB for checkout/cancellation handlers to work.

    Adjust the field values to match your Plan model definition.
    """
    from apps.billing.models import Plan

    plan, _ = Plan.objects.get_or_create(
        name="Pro",
        defaults={
            "stripe_price_id": "price_test_pro",
            "story_limit": None,
            "monitoring_enabled": True,
            "digest_emails": True,
            "alert_rules": True,
            "sort_order": 1,
        },
    )
    return plan


@pytest.fixture()
def stripe_user(db):
    """A Django user for attaching a Subscription to in integration tests."""
    from django.contrib.auth.models import User

    return User.objects.create_user(
        username="stripe_test@example.com",
        email="stripe_test@example.com",
        password="testpass123",
    )


@pytest.fixture()
def stripe_subscription(db, stripe_user, free_plan, pro_plan):
    """
    A Free-plan Subscription with a known ``stripe_customer_id``.

    ``pro_plan`` is included as a dependency so it is always present in the DB -
    the checkout and cancellation handlers call ``Plan.objects.get(name="Pro")``
    and ``Plan.objects.get(name="Free")`` respectively, so both must exist.

    The customer ID ``"cus_test_integration"`` matches the ``_CUSTOMER_ID`` constant
    used throughout ``test_stripe_integration.py``.
    """
    from apps.billing.models import Subscription

    return Subscription.objects.create(
        user=stripe_user,
        plan=free_plan,
        stripe_customer_id="cus_test_integration",
        stripe_subscription_id="",
        status=Subscription.Status.ACTIVE,
    )


@pytest.fixture()
def fresh_subscription(db, free_plan, pro_plan):
    """
    A Free-plan Subscription with no Stripe customer ID.

    Used by outbound API tests that need to exercise the customer-creation path
    in ``get_or_create_stripe_customer``. ``pro_plan`` is included so it is
    always present in the DB.
    """
    from django.contrib.auth.models import User

    from apps.billing.models import Subscription

    user = User.objects.create_user(
        username="fresh_stripe@example.com",
        email="fresh_stripe@example.com",
        password="testpass123",
    )
    return Subscription.objects.create(
        user=user,
        plan=free_plan,
        stripe_customer_id="",
        stripe_subscription_id="",
        status=Subscription.Status.ACTIVE,
    )
