"""
Stripe integration helpers.

All Stripe operations are isolated here so the rest of the application
has no direct Stripe SDK dependency.

Two client patterns are used:
  _get_stripe()        - module-level helper; used for customer creation,
                         portal sessions, and webhook verification where no
                         special API version is required.
  _get_stripe_client() - returns a StripeClient instance scoped to a specific
                         API version; used for Managed Payments checkout sessions
                         which require the preview API version header. Using a
                         per-request StripeClient is thread-safe (unlike setting
                         stripe.api_version globally on the module).

Adaptation notes
----------------
- Replace ``apps.billing.models`` import paths with your own billing app path.
- Replace ``Plan`` and ``Subscription`` with your model names if they differ.
- Replace ``UI_BASE_URL`` with the settings key your project uses for the
  frontend base URL.
- The ``_MANAGED_PAYMENTS_API_VERSION`` constant must match the version string
  required by the Stripe Managed Payments feature at the time of integration.
  Check the Stripe changelog if you see an API version error.
"""

import json
import logging
import os
from typing import NamedTuple

import stripe
from django.conf import settings
from django.contrib.auth.models import User

logger = logging.getLogger(__name__)

# Stripe preview API version required for Managed Payments (automatic tax
# collection and remittance handled by Stripe).
_MANAGED_PAYMENTS_API_VERSION = "2026-02-25.preview"

# Tax code for SaaS / Software as a Service digital products.
# Used when configuring the Pro plan product for Managed Payments eligibility.
STRIPE_TAX_CODE_SAAS = "txcd_10103100"


def _get_stripe() -> stripe:
    """Configure and return the stripe module with the API key from settings."""
    stripe.api_key = getattr(settings, "STRIPE_SECRET_KEY", "") or os.environ.get(
        "STRIPE_SECRET_KEY", ""
    )
    return stripe


def _get_stripe_client(api_version: str | None = None) -> stripe.StripeClient:
    """
    Return a StripeClient configured with the given API key and optional
    API version override.

    Using StripeClient instead of the module-level API is required for
    per-request API version headers, since the module's api_version is a
    global that would otherwise race across concurrent ASGI requests.

    Args:
        api_version: Optional Stripe-Version header value (e.g. the preview
                     version required for Managed Payments). When omitted the
                     library default is used.

    Returns:
        A configured StripeClient instance.
    """
    api_key: str = getattr(settings, "STRIPE_SECRET_KEY", "") or os.environ.get(
        "STRIPE_SECRET_KEY", ""
    )
    if api_version:
        return stripe.StripeClient(api_key=api_key, stripe_version=api_version)
    return stripe.StripeClient(api_key=api_key)


class CheckoutResult(NamedTuple):
    """Return type for create_checkout_session."""

    url: str
    session_id: str


def get_or_create_stripe_customer(user: User) -> str:
    """
    Return the Stripe customer ID for the user, creating one if needed.

    Persists the customer ID on the Subscription record so subsequent calls
    for the same user never create a duplicate Stripe customer.

    Args:
        user: Authenticated Django User.

    Returns:
        Stripe customer ID string (``cus_...``).
    """
    # Replace with your billing app import path.
    from apps.billing.models import Plan, Subscription

    sub, _ = Subscription.objects.get_or_create(
        user=user,
        defaults={"plan": Plan.objects.get(name="Free")},
    )

    if sub.stripe_customer_id:
        return sub.stripe_customer_id

    s = _get_stripe()
    customer = s.Customer.create(
        email=user.email,
        metadata={"user_id": str(user.pk)},
    )
    sub.stripe_customer_id = customer.id
    sub.save(update_fields=["stripe_customer_id"])
    logger.info("Created Stripe customer %s for user %s", customer.id, user.email)
    return customer.id


def create_checkout_session(user: User) -> CheckoutResult:
    """
    Create a Stripe Checkout session for the Pro plan upgrade.

    Uses the Managed Payments preview API version so that Stripe automatically
    calculates and collects tax based on the customer's billing address. This
    requires the Pro product to have a valid tax_code set (run
    ``configure_stripe_product`` - see sample/configure_stripe_product.py).

    Args:
        user: Authenticated Django User initiating the upgrade.

    Returns:
        CheckoutResult(url, session_id) - redirect the browser to ``url``.

    Raises:
        RuntimeError: If STRIPE_PRO_PRICE_ID or STRIPE_SECRET_KEY is not configured.
    """
    price_id = getattr(settings, "STRIPE_PRO_PRICE_ID", "") or os.environ.get(
        "STRIPE_PRO_PRICE_ID", ""
    )
    if not price_id:
        raise RuntimeError("STRIPE_PRO_PRICE_ID is not configured")

    # UI_BASE_URL is the base URL of the frontend, used for success/cancel redirects.
    # Replace with your own settings key if it differs.
    ui_base_url = getattr(settings, "UI_BASE_URL", "http://localhost:3000")
    customer_id = get_or_create_stripe_customer(user)

    # Use a StripeClient scoped to the Managed Payments preview API version.
    # This is thread-safe - it does not mutate the global stripe.api_version.
    client = _get_stripe_client(api_version=_MANAGED_PAYMENTS_API_VERSION)

    # payment_method_types must NOT be set when managed_payments is enabled -
    # Managed Payments controls payment method selection automatically.
    session = client.v1.checkout.sessions.create(
        params={
            "customer": customer_id,
            "line_items": [{"price": price_id, "quantity": 1}],
            "mode": "subscription",
            "success_url": f"{ui_base_url}/settings/billing?upgraded=1",
            "cancel_url": f"{ui_base_url}/settings/billing?canceled=1",
            "allow_promotion_codes": True,
            "managed_payments": {"enabled": True},
            "metadata": {"user_id": str(user.pk)},
        }
    )

    return CheckoutResult(url=session.url, session_id=session.id)


def create_billing_portal_session(user: User) -> str:
    """
    Create a Stripe Customer Portal session for subscription management.

    The Customer Portal must be configured in the Stripe Dashboard before this
    will succeed (Dashboard → Settings → Billing → Customer portal).

    Args:
        user: Authenticated Django User.

    Returns:
        Portal session URL to redirect the browser to.
    """
    ui_base_url = getattr(settings, "UI_BASE_URL", "http://localhost:3000")
    customer_id = get_or_create_stripe_customer(user)

    s = _get_stripe()
    session = s.billing_portal.Session.create(
        customer=customer_id,
        return_url=f"{ui_base_url}/settings/billing",
    )
    return session.url


def handle_webhook(payload: bytes, sig_header: str) -> dict:
    """
    Validate the Stripe webhook signature and return the parsed event.

    Must be called with the raw request body bytes - do not parse the body
    before calling this function, as that invalidates the signature.

    Args:
        payload:    Raw request body bytes.
        sig_header: Value of the ``Stripe-Signature`` HTTP header.

    Returns:
        Parsed Stripe event dict.

    Raises:
        stripe.error.SignatureVerificationError: On invalid signature.
        RuntimeError: If STRIPE_WEBHOOK_SECRET is not configured.
    """
    secret = getattr(settings, "STRIPE_WEBHOOK_SECRET", "") or os.environ.get(
        "STRIPE_WEBHOOK_SECRET", ""
    )
    if not secret:
        raise RuntimeError("STRIPE_WEBHOOK_SECRET is not configured")

    s = _get_stripe()
    # construct_event raises SignatureVerificationError if the signature is invalid.
    s.Webhook.construct_event(payload, sig_header, secret)
    return json.loads(payload)
