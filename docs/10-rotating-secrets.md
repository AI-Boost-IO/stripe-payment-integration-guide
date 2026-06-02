# 10 - Rotating Secrets

Each of the three Stripe secrets can be rotated independently. The general pattern is:

1. Generate the new value in the Stripe Dashboard
2. Update it in your production secret store
3. Trigger a deployment to write the new value to the server

No SSH access to the server is required if your deploy pipeline writes secrets to the server
automatically.

---

## Rotating `STRIPE_SECRET_KEY`

Use this if the secret key has been compromised, or as part of a periodic rotation policy.

### Steps

1. Dashboard → **Developers → API keys**
2. Click **Roll key** next to the secret key
3. Confirm - Stripe will show the new `sk_live_...` value once. Copy it immediately.
4. Update the secret in your production secret store
5. Trigger a deployment
6. Confirm the new key is working by checking that outbound API calls (checkout session
   creation, portal session creation) succeed after the deploy

> During the brief window between Dashboard key rotation and your deploy completing, the old key
> is still valid. There is no downtime.

---

## Rotating `STRIPE_WEBHOOK_SECRET`

Use this if the signing secret has been compromised, or if you are replacing the webhook
endpoint (e.g. changing the endpoint URL).

### Method A - Roll the signing secret on the existing endpoint

1. Dashboard → **Developers → Webhooks → your endpoint**
2. Click **Roll signing secret**
3. Confirm - Stripe will show the new `whsec_...` value once. Copy it immediately.
4. Update `STRIPE_WEBHOOK_SECRET` in your production secret store
5. Trigger a deployment

> After rolling, there is a brief period where Stripe may send events signed with either the old
> or the new secret. Once the deployment completes and the new secret is live, only the new
> secret will be used.

### Method B - Replace the webhook endpoint

If you are changing the endpoint URL (e.g. new domain):

1. Create the new endpoint at the new URL - follow [06 - DNS and webhook endpoint](06-dns-and-webhook-endpoint.md)
2. Copy the new signing secret from the new endpoint
3. Update `STRIPE_WEBHOOK_SECRET` in your secret store and deploy
4. Confirm events are arriving at the new endpoint (Dashboard → Events, check delivery status)
5. Delete the old endpoint from the Dashboard

---

## Rotating `STRIPE_PRO_PRICE_ID`

Use this if you are changing the price (e.g. price increase, new billing cycle, restructured
product).

### Steps

1. Dashboard → **Product catalogue → Pro**
2. **Do not edit the existing price** - instead, click **Add another price** and configure the
   new price
3. Copy the new **Price ID** (`price_...`)
4. Update `STRIPE_PRO_PRICE_ID` in your production secret store
5. Trigger a deployment
6. After deployment, run `configure_stripe_product` to stamp the new product/price with the
   SaaS tax code:
   ```bash
   python manage.py configure_stripe_product
   ```

> Existing subscribers on the old price are not automatically migrated. Handle migrations
> separately via the Stripe Dashboard or API if needed.

---

## Rotating secrets in development

For development, secrets are stored in your local `.env` file. Update the relevant value and
restart the API process / container:

```bash
# After editing .env
docker compose restart api    # or restart your dev server
```

For `STRIPE_WEBHOOK_SECRET` specifically, the value changes every time you restart the Stripe
CLI listener:

```bash
stripe listen --forward-to localhost:<port>/webhooks/stripe/
# Copy the new whsec_... from the output, update .env, restart the API
```

---

## Quick reference

| Secret | Where to generate new value | Additional step after deploy |
|--------|---------------------------|------------------------------|
| `STRIPE_SECRET_KEY` | Dashboard → Developers → API keys → Roll key | None |
| `STRIPE_WEBHOOK_SECRET` | Dashboard → Developers → Webhooks → endpoint → Roll signing secret | Verify endpoint with "Send test webhook" |
| `STRIPE_PRO_PRICE_ID` | Dashboard → Product catalogue → Add another price | Run `configure_stripe_product` |
