# 04 - Secrets

The entire integration is driven by three environment variables. This document explains what each
one is, where to get it, and how to store it safely in development and production.

---

## The 3 secrets

| Variable | Purpose | Format |
|----------|---------|--------|
| `STRIPE_SECRET_KEY` | Authenticates all outbound Stripe API calls | `sk_test_...` or `sk_live_...` |
| `STRIPE_WEBHOOK_SECRET` | Verifies the HMAC-SHA256 signature on every inbound webhook | `whsec_...` |
| `STRIPE_PRO_PRICE_ID` | The recurring price ID used in the Checkout session | `price_...` |

---

## Where to get each one

### `STRIPE_SECRET_KEY`

Dashboard → **Developers → API keys → Secret key**

- In test mode the key starts with `sk_test_`
- In live mode the key starts with `sk_live_`
- Click **Reveal live key** - this is only shown once. Store it immediately.
- Never share or commit this key. Anyone with it can create charges on your account.

### `STRIPE_WEBHOOK_SECRET`

**Development**: obtained from the Stripe CLI listener (see
[05 - Local development](05-local-development.md)):

```bash
stripe listen --forward-to localhost:<your-api-port>/webhooks/stripe/
# > Ready! Your webhook signing secret is whsec_abc123...
```

**Production**: obtained from the Stripe Dashboard after creating the webhook endpoint (see
[06 - DNS and webhook endpoint](06-dns-and-webhook-endpoint.md)):

Open the developer Workbench by clicking on the bottom right of the screen.

Then on the Workbench, click **Webhooks → Add destination**.

Then add the required events:
- `checkout.session.completed`
- `customer.subscription.updated`
- `customer.subscription.deleted`
- `invoice.payment_failed`

Then click "Continue".

Then "Webhook endpoint", "Continue".

Under "Endpoint URL", enter the configured webhook endpoint in your application, e.g. https://site.com/webhook/stripe.

### `STRIPE_PRO_PRICE_ID`

Dashboard → **Product catalogue → Pro → Copy Price ID**

The price ID is visible on the product detail page beneath the price. It starts with `price_`.
Use the test-mode price ID for development and the live-mode price ID for production.

---

## Development storage

Add all three to your local environment file. This file must **not** be committed to source
control. Confirm it is in `.gitignore`.

```bash
# .env (or .docker/development/api/.env - wherever your dev container reads from)
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...   # from `stripe listen` output
STRIPE_PRO_PRICE_ID=price_...
```

Restart the API process / container after editing so the new values are picked up:

```bash
# If using Docker Compose
docker compose restart api
```

---

## Production storage

**Never put production secrets in source code or environment files that are committed to git.**

The recommended pattern is GitHub Actions environment secrets:

1. GitHub repo → **Settings → Environments → `production` → Add environment secret**
2. Add or update each secret:
   - `STRIPE_SECRET_KEY` - use the `sk_live_...` key from live mode
   - `STRIPE_WEBHOOK_SECRET` - use the `whsec_...` from the live webhook endpoint
   - `STRIPE_PRO_PRICE_ID` - use the `price_...` from live mode

The deploy workflow reads these secrets and writes them to the server's `.env` file before
restarting containers. No SSH access to the server is required for secret rotation.

> For alternative deployment platforms (Render, Railway, Fly.io, etc.) the same three secrets
> need to be set in that platform's secret / environment variable store.

---

## Secret lifecycle summary

| Phase | `STRIPE_SECRET_KEY` | `STRIPE_WEBHOOK_SECRET` | `STRIPE_PRO_PRICE_ID` |
|-------|--------------------|-----------------------|----------------------|
| Development | `sk_test_...` | From `stripe listen` | `price_...` (test mode) |
| Production | `sk_live_...` | From Dashboard → Webhooks → endpoint | `price_...` (live mode) |
| Rotation | Generate new key in Dashboard, update in secret store, redeploy | Generate new signing secret in Dashboard, update, redeploy | Create new Price in Dashboard, update, re-run `configure_stripe_product` |

See [10 - Rotating secrets](10-rotating-secrets.md) for step-by-step rotation instructions.
