# 08 - Going Live

The production go-live sequence. Complete these steps in order after your server is deployed and
DNS is resolving.

---

## 8.1 Switch the Stripe Dashboard to live mode

Toggle **Test mode → off** in the top-left of the Dashboard. All steps from 8.2 onward use
live mode resources - live keys, live products, live webhook endpoints.

Do not mix test-mode and live-mode resources. `sk_test_...` keys do not work in live mode and
`sk_live_...` keys do not work against test-mode products.

---

## 8.2 Confirm the Pro product exists in live mode

Products are **not** automatically copied from test mode to live mode. You must create the Pro
product again in live mode:

1. Dashboard → **Product catalogue → Add product** (in live mode)
2. Same details as the test-mode product: name `Pro`, recurring monthly billing
3. Copy the **Price ID** (`price_...`) - this is your live-mode `STRIPE_PRO_PRICE_ID`

---

## 8.3 Create the live webhook endpoint

See [06 - DNS and webhook endpoint](06-dns-and-webhook-endpoint.md) for the detailed steps.
In summary:

1. Dashboard → **Developers → Webhooks → Add endpoint**
2. URL: `https://api.<your-domain>/webhooks/stripe/`
3. Subscribe to the four events:
   - `checkout.session.completed`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
   - `invoice.payment_failed`
4. Save and copy the **Signing secret** (`whsec_...`)

---

## 8.4 Set the three live secrets

Update your production secret store with live-mode values:

| Secret | Live-mode value |
|--------|----------------|
| `STRIPE_SECRET_KEY` | `sk_live_...` from Developers → API keys |
| `STRIPE_WEBHOOK_SECRET` | `whsec_...` from the live webhook endpoint |
| `STRIPE_PRO_PRICE_ID` | `price_...` from the live Pro product |

If using GitHub Actions environment secrets:

1. GitHub repo → **Settings → Environments → `production` → Secrets**
2. Add or update each of the three secrets above

---

## 8.5 Deploy

Trigger a production deployment to write the new secrets to the server and restart services.
The exact mechanism depends on your deploy pipeline - for GitHub Actions, push to `main` or
trigger the workflow manually.

---

## 8.6 Run `configure_stripe_product` once in production

After deploying with live secrets, stamp the live Pro product with the SaaS tax code required
for Managed Payments:

```bash
# SSH into the server, then run:
docker compose exec api python manage.py configure_stripe_product
```

Or, if your deploy pipeline supports running management commands remotely:

```bash
python manage.py configure_stripe_product
```

Expected output:

```
Retrieving price price_...
Found product: prod_...
Current tax_code: None
Product prod_... (Pro) updated: tax_code='txcd_10103100'
```

This command is idempotent. If the tax code is already set it will say so and make no changes.

> This only needs to be run once, or again if you ever change `STRIPE_PRO_PRICE_ID` to point
> at a different product.

---

## 8.7 Verify the live webhook endpoint

From the Stripe Dashboard (live mode):

1. Dashboard → **Developers → Webhooks → your endpoint**
2. Click **Send test webhook**
3. Select `checkout.session.completed`
4. Click **Send test webhook**
5. Confirm the response shows **200 OK**

If it returns an error, check:
- DNS is resolving (`dig api.<your-domain>`)
- TLS certificate is valid (`curl -I https://api.<your-domain>/webhooks/stripe/`)
- The API is running and the webhook route is registered
- `STRIPE_WEBHOOK_SECRET` in production matches the signing secret shown in the Dashboard

---

## 8.8 Watch the first real transaction

When the first real user completes checkout, verify end-to-end:

1. **Stripe Dashboard → Events** - `checkout.session.completed` shows `200`
2. **Your database** - the user's `Subscription` row has `plan = Pro`, `status = active`, and a
   populated `stripe_subscription_id`
3. **Confirmation email** arrives in the user's inbox

---

## 8.9 Enable the Customer Portal in live mode

The Customer Portal also needs to be configured in live mode separately from test mode:

1. Dashboard → **Settings → Billing → Customer portal** (in live mode)
2. Enable and configure the portal options
3. Save

Without this step, `create_billing_portal_session` will return a Stripe error in production.

---

## 8.10 Production go-live checklist

- [ ] Dashboard toggled to live mode
- [ ] Pro product created in live mode with `price_...` ID
- [ ] Live webhook endpoint created and signed secret copied
- [ ] Three live secrets set in production secret store
- [ ] Production deployment complete
- [ ] `configure_stripe_product` run successfully in production
- [ ] Webhook endpoint verified with "Send test webhook" → 200
- [ ] Customer Portal enabled in live mode
- [ ] First real transaction monitored end-to-end
