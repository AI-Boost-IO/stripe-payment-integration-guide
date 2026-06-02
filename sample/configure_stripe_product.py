"""
Django management command: configure_stripe_product

Stamps the existing Pro Stripe product with the SaaS tax code required for
Managed Payments eligibility (automatic tax collection and remittance handled
by Stripe).

Run this once after:
  1. Enabling Managed Payments (Dashboard → Settings → Tax)
  2. The first production deployment

Run again if STRIPE_PRO_PRICE_ID is ever changed to a different product.

Usage:
    python manage.py configure_stripe_product
    python manage.py configure_stripe_product --dry-run

The command is idempotent - running it multiple times on the same product
with the correct tax code already set will print a success message and exit
without making any Stripe API calls.

Adaptation notes
----------------
- Place this file at ``your_app/management/commands/configure_stripe_product.py``
  (create the ``management/`` and ``commands/`` directories and their
  ``__init__.py`` files if they do not exist).
- The command reads STRIPE_SECRET_KEY and STRIPE_PRO_PRICE_ID from Django
  settings, falling back to environment variables. No other configuration is
  required.
"""

import logging
import os

from django.core.management.base import BaseCommand, CommandError

logger = logging.getLogger(__name__)

# SaaS / Software as a Service digital products tax code.
# See https://stripe.com/docs/tax/tax-codes for other codes.
_TAX_CODE = "txcd_10103100"


class Command(BaseCommand):
    help = (
        "Update the Stripe Pro product with the SaaS tax code required for "
        "Managed Payments (automatic tax collection). Safe to run multiple times."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print what would be changed without making any Stripe API calls.",
        )

    def handle(self, *args: object, **options: object) -> None:
        import stripe
        from django.conf import settings

        dry_run: bool = options["dry_run"]

        stripe_key: str = getattr(settings, "STRIPE_SECRET_KEY", "") or os.environ.get(
            "STRIPE_SECRET_KEY", ""
        )
        if not stripe_key:
            raise CommandError("STRIPE_SECRET_KEY is not configured.")

        price_id: str = getattr(settings, "STRIPE_PRO_PRICE_ID", "") or os.environ.get(
            "STRIPE_PRO_PRICE_ID", ""
        )
        if not price_id:
            raise CommandError("STRIPE_PRO_PRICE_ID is not configured.")

        stripe.api_key = stripe_key

        # Step 1: Retrieve the price to find the underlying product ID.
        self.stdout.write(f"Retrieving price {price_id}…")
        try:
            price = stripe.Price.retrieve(price_id)
        except stripe.error.InvalidRequestError as exc:
            raise CommandError(
                f"Could not retrieve price {price_id}: {exc}"
            ) from exc

        product_id: str = price.product
        self.stdout.write(f"Found product: {product_id}")

        # Step 2: Retrieve the product to check the current tax code.
        try:
            product = stripe.Product.retrieve(product_id)
        except stripe.error.InvalidRequestError as exc:
            raise CommandError(
                f"Could not retrieve product {product_id}: {exc}"
            ) from exc

        current_tax_code = product.tax_code
        self.stdout.write(f"Current tax_code: {current_tax_code!r}")

        # Step 3: Skip the update if the tax code is already correct.
        if current_tax_code == _TAX_CODE:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Product {product_id} already has tax_code={_TAX_CODE!r}. "
                    "No update needed."
                )
            )
            return

        if dry_run:
            self.stdout.write(
                self.style.WARNING(
                    f"[dry-run] Would update product {product_id}: "
                    f"tax_code {current_tax_code!r} → {_TAX_CODE!r}"
                )
            )
            return

        # Step 4: Apply the tax code update.
        try:
            updated = stripe.Product.modify(product_id, tax_code=_TAX_CODE)
        except stripe.error.StripeError as exc:
            raise CommandError(
                f"Failed to update product {product_id}: {exc}"
            ) from exc

        logger.info(
            "configure_stripe_product: updated product %s tax_code → %s",
            product_id,
            _TAX_CODE,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Product {updated.id} ({updated.name!r}) updated: "
                f"tax_code={_TAX_CODE!r}"
            )
        )
