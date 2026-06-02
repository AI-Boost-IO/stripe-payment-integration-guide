# 09 - Manual Steps Reference

A single, ordered checklist of every manual step in the integration. Use this as your primary
working document. Each step links to the relevant detail doc for full context.

Check off steps as you go. Steps marked **ONCE** only need to be done once per environment.
Steps marked **DEV** are for local development only. Steps marked **PROD** are for production.

---

## Phase 1 - Stripe account setup (test mode)

- [ ] **1.1** Create a Stripe account at [dashboard.stripe.com](https://dashboard.stripe.com)
- [ ] **1.2** Toggle **Test mode on** (top-left of Dashboard)
- [ ] **1.3** Dashboard → **Product catalogue → Add product**
  - Name: `Pro`
  - Pricing model: Recurring, Monthly
  - Copy the **Price ID** (`price_...`) → this becomes `STRIPE_PRO_PRICE_ID`
- [ ] **1.4** Dashboard → **Settings → Billing → Customer portal** → Enable and configure → Save
- [ ] **1.5** Dashboard → **Settings → Tax → Get started** → Enable Automatic Tax

> Detail: [02 - Account and product setup](02-account-and-product-setup.md)

---

## Phase 2 - Software installation

- [ ] **2.1 [ONCE]** Add `stripe` to `requirements.txt` and install:
  ```bash
  pip install stripe
  ```
- [ ] **2.2 [ONCE, DEV]** Install the Stripe CLI:
  ```bash
  brew install stripe/stripe-cli/stripe
  ```
- [ ] **2.3 [ONCE]** Log in to the Stripe CLI:
  ```bash
  stripe login
  ```

> Detail: [03 - Software and installation](03-software-and-installation.md)

---

## Phase 3 - Development secrets

- [ ] **3.1 [DEV]** Copy `STRIPE_SECRET_KEY` from Dashboard → **Developers → API keys → Secret key** (`sk_test_...`)
- [ ] **3.2 [DEV]** Copy `STRIPE_PRO_PRICE_ID` from Dashboard → **Product catalogue → Pro → Price ID** (`price_...`)
- [ ] **3.3 [DEV]** Add both to your local `.env` file:
  ```bash
  STRIPE_SECRET_KEY=sk_test_...
  STRIPE_PRO_PRICE_ID=price_...
  ```

> Detail: [04 - Secrets](04-secrets.md)

---

## Phase 4 - Local webhook setup

- [ ] **4.1 [DEV]** Start the Stripe CLI listener in a separate terminal:
  ```bash
  stripe listen --forward-to localhost:<your-api-port>/webhooks/stripe/
  ```
- [ ] **4.2 [DEV]** Copy the `whsec_...` value printed by the listener
- [ ] **4.3 [DEV]** Add it to your `.env`:
  ```bash
  STRIPE_WEBHOOK_SECRET=whsec_...
  ```
- [ ] **4.4 [DEV]** Restart your API process / container to load the new value
- [ ] **4.5 [DEV]** Trigger a test event to verify end-to-end:
  ```bash
  stripe trigger checkout.session.completed
  ```
- [ ] **4.6 [DEV]** Confirm the event appears in your API logs with a 200 response

> Detail: [05 - Local development](05-local-development.md)

---

## Phase 5 - Run `configure_stripe_product` in development

- [ ] **5.1 [DEV, ONCE]** Run the management command to stamp the Pro product with the SaaS tax code:
  ```bash
  python manage.py configure_stripe_product
  ```
  Expected output: `Product prod_... (Pro) updated: tax_code='txcd_10103100'`

> Detail: [02 - Account and product setup](02-account-and-product-setup.md)

---

## Phase 6 - Testing

- [ ] **6.1 [DEV]** Run the webhook integration test suite:
  ```bash
  pytest tests/test_stripe_integration.py -v
  ```
  Expected: 18 tests pass (requires `STRIPE_WEBHOOK_SECRET` to be set)
- [ ] **6.2 [DEV]** Run the outbound Stripe API tests:
  ```bash
  pytest tests/test_stripe_outbound.py -v
  ```
  Expected: 10 tests pass (requires `STRIPE_SECRET_KEY` and `STRIPE_PRO_PRICE_ID`)

> Detail: [07 - Testing](07-testing.md)

---

## Phase 7 - DNS and TLS (production)

- [ ] **7.1 [PROD, ONCE]** Add DNS A record at your DNS provider:
  ```
  api.<your-domain>  →  <your-server-ip>
  ```
- [ ] **7.2 [PROD]** Verify DNS propagation:
  ```bash
  dig api.<your-domain>
  ```
- [ ] **7.3 [PROD]** Confirm TLS is working:
  ```bash
  curl -I https://api.<your-domain>/
  ```

> Detail: [06 - DNS and webhook endpoint](06-dns-and-webhook-endpoint.md)

---

## Phase 8 - Production Stripe setup (live mode)

- [ ] **8.1 [PROD]** Toggle **Test mode off** (live mode) in the Stripe Dashboard
- [ ] **8.2 [PROD, ONCE]** Create the Pro product in **live mode**:
  - Dashboard → **Product catalogue → Add product**
  - Copy the **Price ID** (`price_...`) - live-mode `STRIPE_PRO_PRICE_ID`
- [ ] **8.3 [PROD, ONCE]** Dashboard → **Settings → Billing → Customer portal** → Enable → Save (in live mode)
- [ ] **8.4 [PROD, ONCE]** Dashboard → **Settings → Tax** → Enable Automatic Tax (in live mode)
- [ ] **8.5 [PROD, ONCE]** Create the webhook endpoint:
  1. Dashboard → **Developers → Webhooks → Add endpoint**
  2. URL: `https://api.<your-domain>/webhooks/stripe/`
  3. Subscribe to: `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.payment_failed`
  4. Save → copy the **Signing secret** (`whsec_...`)

> Detail: [06 - DNS and webhook endpoint](06-dns-and-webhook-endpoint.md)

---

## Phase 9 - Production secrets

- [ ] **9.1 [PROD]** Collect the three live-mode secrets:
  - `STRIPE_SECRET_KEY` - Dashboard → Developers → API keys → **Secret key** (`sk_live_...`)
  - `STRIPE_WEBHOOK_SECRET` - Dashboard → Webhooks → your endpoint → **Signing secret** (`whsec_...`)
  - `STRIPE_PRO_PRICE_ID` - Dashboard → Product catalogue → Pro → **Price ID** (`price_...`)
- [ ] **9.2 [PROD]** Store all three in your production secret store (e.g. GitHub Actions environment secrets)

> Detail: [04 - Secrets](04-secrets.md)

---

## Phase 10 - Deploy and verify

- [ ] **10.1 [PROD]** Trigger a production deployment (push to `main` or equivalent)
- [ ] **10.2 [PROD, ONCE]** After deployment, run `configure_stripe_product` in production:
  ```bash
  # On the server or via your deploy pipeline
  python manage.py configure_stripe_product
  ```
- [ ] **10.3 [PROD]** Verify the live webhook endpoint:
  1. Dashboard → **Developers → Webhooks → your endpoint → Send test webhook**
  2. Select `checkout.session.completed` → Send
  3. Confirm **200 OK** response
- [ ] **10.4 [PROD]** Monitor the first real transaction:
  - Dashboard → **Events** - `checkout.session.completed` shows 200
  - Database - user's subscription has `plan=Pro`, `status=active`, `stripe_subscription_id` set
  - Confirmation email received

> Detail: [08 - Going live](08-going-live.md)
