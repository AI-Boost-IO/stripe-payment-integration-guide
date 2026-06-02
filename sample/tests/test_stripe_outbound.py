"""
Stripe outbound API integration tests.

These tests make real HTTP calls to the Stripe test-mode API and verify that
the helper functions in ``stripe_helpers.py`` create and return the correct
Stripe resources.

Prerequisites
─────────────
Set the following in your development environment before running:

    STRIPE_SECRET_KEY=sk_test_...        # Dashboard → Developers → API keys
    STRIPE_PRO_PRICE_ID=price_...        # Dashboard → Products → Pro plan price

The Stripe CLI listener does NOT need to be running for these tests - they make
outbound calls to the Stripe API rather than receiving inbound webhooks.

    pytest tests/test_stripe_outbound.py -v

When STRIPE_SECRET_KEY is absent the entire module skips automatically.
STRIPE_PRO_PRICE_ID is only required for the checkout session tests.

Design notes
────────────
- Helper functions are called directly - the HTTP layer is already covered by
  test_stripe_integration.py.
- Stripe customers created during tests are deleted in fixture teardown so the
  test-mode account stays clean.
- ``create_checkout_session`` uses the Managed Payments preview API version. If
  Managed Payments is not enabled on your Stripe account this test will fail with
  a Stripe ``InvalidRequestError`` - enable it in Dashboard → Settings → Tax.

Adaptation notes
────────────────
- Replace ``logic.billing.stripe_helpers`` with your own helpers module path.
- Replace ``apps.billing.models`` with your own billing app import path.
"""

from __future__ import annotations

import os

import pytest

# ---------------------------------------------------------------------------
# Skip markers
# ---------------------------------------------------------------------------

_STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
_STRIPE_PRO_PRICE_ID = os.environ.get("STRIPE_PRO_PRICE_ID", "")

_needs_secret_key = pytest.mark.skipif(
    not _STRIPE_SECRET_KEY,
    reason=(
        "STRIPE_SECRET_KEY not set - skipping outbound Stripe API tests. "
        "Add STRIPE_SECRET_KEY=sk_test_... to your development environment."
    ),
)

_needs_price_id = pytest.mark.skipif(
    not _STRIPE_SECRET_KEY or not _STRIPE_PRO_PRICE_ID,
    reason=(
        "STRIPE_SECRET_KEY and STRIPE_PRO_PRICE_ID both required for checkout "
        "tests. Add both to your development environment."
    ),
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def stripe_customer_cleanup():
    """
    Collect Stripe customer IDs created during a test and delete them on teardown.

    Usage:
        def test_foo(stripe_customer_cleanup):
            cid = get_or_create_stripe_customer(user)
            stripe_customer_cleanup.append(cid)
            ...  # cid is deleted from Stripe after the test completes
    """
    import stripe as stripe_module
    from django.conf import settings

    created_ids: list[str] = []
    yield created_ids

    stripe_module.api_key = getattr(settings, "STRIPE_SECRET_KEY", "")
    for customer_id in created_ids:
        try:
            stripe_module.Customer.delete(customer_id)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# TestGetOrCreateStripeCustomer
# ---------------------------------------------------------------------------


@_needs_secret_key
@pytest.mark.django_db()
class TestGetOrCreateStripeCustomer:
    """get_or_create_stripe_customer - creates a real Stripe test-mode customer."""

    def test_creates_customer_in_stripe(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """A customer with no existing ID must be created in Stripe."""
        # Replace with your helpers module path.
        from logic.billing.stripe_helpers import get_or_create_stripe_customer

        customer_id = get_or_create_stripe_customer(fresh_subscription.user)
        stripe_customer_cleanup.append(customer_id)

        assert customer_id.startswith("cus_")

    def test_stores_customer_id_on_subscription(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """The returned customer ID must be persisted on the Subscription row."""
        from logic.billing.stripe_helpers import get_or_create_stripe_customer

        customer_id = get_or_create_stripe_customer(fresh_subscription.user)
        stripe_customer_cleanup.append(customer_id)

        fresh_subscription.refresh_from_db()
        assert fresh_subscription.stripe_customer_id == customer_id

    def test_returns_existing_customer_id_without_creating_new_one(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """A second call for the same user must return the same ID - no duplicate customer."""
        from logic.billing.stripe_helpers import get_or_create_stripe_customer

        first_id = get_or_create_stripe_customer(fresh_subscription.user)
        stripe_customer_cleanup.append(first_id)

        second_id = get_or_create_stripe_customer(fresh_subscription.user)

        assert first_id == second_id

    def test_customer_created_with_correct_email(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """The Stripe customer must carry the user's email address."""
        import stripe as stripe_module
        from django.conf import settings

        from logic.billing.stripe_helpers import get_or_create_stripe_customer

        stripe_module.api_key = getattr(settings, "STRIPE_SECRET_KEY", "")

        customer_id = get_or_create_stripe_customer(fresh_subscription.user)
        stripe_customer_cleanup.append(customer_id)

        customer = stripe_module.Customer.retrieve(customer_id)
        assert customer.email == fresh_subscription.user.email


# ---------------------------------------------------------------------------
# TestCreateCheckoutSession
# ---------------------------------------------------------------------------


@_needs_price_id
@pytest.mark.django_db()
class TestCreateCheckoutSession:
    """create_checkout_session - creates a real Stripe Checkout session."""

    def test_returns_checkout_url(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """A valid Checkout session URL must be returned."""
        from logic.billing.stripe_helpers import create_checkout_session

        result = create_checkout_session(fresh_subscription.user)
        fresh_subscription.refresh_from_db()
        stripe_customer_cleanup.append(fresh_subscription.stripe_customer_id)

        assert result.url.startswith("https://checkout.stripe.com")

    def test_returns_session_id(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """Session ID must follow the cs_test_ format for test-mode sessions."""
        from logic.billing.stripe_helpers import create_checkout_session

        result = create_checkout_session(fresh_subscription.user)
        fresh_subscription.refresh_from_db()
        stripe_customer_cleanup.append(fresh_subscription.stripe_customer_id)

        assert result.session_id.startswith("cs_test_")

    def test_creates_stripe_customer_as_side_effect(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """A customer must be created and stored on the subscription as a side effect."""
        from logic.billing.stripe_helpers import create_checkout_session

        assert fresh_subscription.stripe_customer_id == ""

        create_checkout_session(fresh_subscription.user)
        fresh_subscription.refresh_from_db()
        stripe_customer_cleanup.append(fresh_subscription.stripe_customer_id)

        assert fresh_subscription.stripe_customer_id.startswith("cus_")


@pytest.mark.django_db()
class TestCreateCheckoutSessionMissingConfig:
    """Error paths that do not require a real Stripe key (no outbound calls)."""

    def test_raises_if_price_id_not_configured(
        self, fresh_subscription, settings, monkeypatch
    ) -> None:
        """RuntimeError must be raised before any Stripe call when STRIPE_PRO_PRICE_ID is empty."""
        from logic.billing.stripe_helpers import create_checkout_session

        settings.STRIPE_PRO_PRICE_ID = ""
        monkeypatch.delenv("STRIPE_PRO_PRICE_ID", raising=False)

        with pytest.raises(RuntimeError, match="STRIPE_PRO_PRICE_ID is not configured"):
            create_checkout_session(fresh_subscription.user)


# ---------------------------------------------------------------------------
# TestCreateBillingPortalSession
# ---------------------------------------------------------------------------


@_needs_secret_key
@pytest.mark.django_db()
class TestCreateBillingPortalSession:
    """
    create_billing_portal_session - creates a real Stripe Customer Portal session.

    Requires the Customer Portal to be configured in the Stripe Dashboard:
    Dashboard → Settings → Billing → Customer portal.
    """

    def test_returns_portal_url(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """A valid Customer Portal URL must be returned."""
        from logic.billing.stripe_helpers import create_billing_portal_session

        url = create_billing_portal_session(fresh_subscription.user)
        fresh_subscription.refresh_from_db()
        stripe_customer_cleanup.append(fresh_subscription.stripe_customer_id)

        assert url.startswith("https://billing.stripe.com")

    def test_creates_stripe_customer_as_side_effect(
        self, fresh_subscription, stripe_customer_cleanup
    ) -> None:
        """A customer must be created and stored on the subscription as a side effect."""
        from logic.billing.stripe_helpers import create_billing_portal_session

        assert fresh_subscription.stripe_customer_id == ""

        create_billing_portal_session(fresh_subscription.user)
        fresh_subscription.refresh_from_db()
        stripe_customer_cleanup.append(fresh_subscription.stripe_customer_id)

        assert fresh_subscription.stripe_customer_id.startswith("cus_")
