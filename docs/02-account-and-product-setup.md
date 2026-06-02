# 02 - Account and Product Setup

All steps in this section are done in the **Stripe Dashboard**. Everything below works in test
mode before you have submitted business details - you do not need a live account to develop and
test locally.

---

## 2.1 Create a Stripe account

Sign up at [dashboard.stripe.com](https://dashboard.stripe.com).

Toggle **Test mode** on (top-left of the Dashboard) before proceeding. All keys and resources
created in test mode are isolated from live mode.

---

## 2.2 Create the Pro product

The Pro product is what users buy. The price ID attached to it is what you store in
`STRIPE_PRO_PRICE_ID`.

1. Dashboard → **Product catalogue → Add a product**
2. Fill in:
   - **Name**: `Pro` (your webhook handler looks up the plan by this name in the database - the
     name must match exactly)
   - **Pricing**: Recurring
   - **Amount**: your monthly price
   - **Billing period**: Monthly
3. Click **Add product**
4. On the product page, under Pricing, click the three dots menu on the price you created and click **Copy price ID**.It starts with `price_`. You will need this for `STRIPE_PRO_PRICE_ID`.

> If you later change the price (e.g. to add an annual option), create a new Price on the same
> Product rather than editing the existing one. Update `STRIPE_PRO_PRICE_ID` and re-run
> `configure_stripe_product` (see [08 - Going live](08-going-live.md)).

---

## 2.3 Enable the Customer Portal

Users manage their subscription (cancel, update payment method) through Stripe's hosted
Customer Portal. Without this step, `create_billing_portal_session` will return a Stripe error.

1. Dashboard → **Settings (top right) → Billing → Customer portal**
2. Enable the portal
3. Configure the options you want to expose to customers:
   - Cancellation (recommended)
   - Payment method updates (recommended)
   - Invoice history (optional)
4. Click **Save changes**

---

## 2.4 Enable Automatic Tax (Managed Payments)

The checkout integration uses Stripe's **Managed Payments** API, which handles tax collection
and remittance automatically. You do not need to calculate VAT/GST yourself. This requires:

1. A tax code on the Pro product
2. Automatic Tax enabled on the Stripe account

### Enable Automatic Tax

1. Dashboard → **Settings → Managed Payments → Get started**
2. Follow the prompts to enable Stripe Tax for your account. Make sure you select "New Integration".

### Stamp the tax code on the product

After enabling Automatic Tax, run the `configure_stripe_product` management command once:

```bash
# Development
python manage.py configure_stripe_product

# Production (adjust path to your docker-compose file)
docker compose exec api python manage.py configure_stripe_product
```

Use `--dry-run` to preview what the command would change without writing to Stripe:

```bash
python manage.py configure_stripe_product --dry-run
```

This stamps the Pro product with the SaaS tax code `txcd_10103100`. The command is idempotent -
safe to run multiple times.

> See [`sample/configure_stripe_product.py`](../sample/configure_stripe_product.py) for the
> full implementation.

---

## 2.5 Verify Dashboard state before continuing

Before moving on, confirm the following in the Dashboard (still in test mode):

- [ ] Pro product exists with a `price_...` ID
- [ ] Customer Portal is enabled
- [ ] Automatic Tax is enabled (Settings → Tax)
- [ ] Pro product has `tax_code = txcd_10103100` (visible on the product page after running the
  management command)
