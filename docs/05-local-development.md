# 05 - Local Development

This section covers the full local development workflow: starting the Stripe CLI listener,
configuring your `.env`, and triggering test events to verify webhook handling end-to-end.

---

## 5.1 Prerequisites

Before starting:

- Stripe CLI installed and logged in (`stripe login`) - see [03 - Software and installation](03-software-and-installation.md)
- Your local API server is running and has a webhook endpoint registered at `/webhooks/stripe/`
- `STRIPE_SECRET_KEY` and `STRIPE_PRO_PRICE_ID` are in your `.env` (see [04 - Secrets](04-secrets.md))

---

## 5.2 Start the Stripe CLI webhook listener

In a **separate terminal**, start the CLI listener. Replace `<port>` with the port your local
API listens on:

```bash
stripe listen --forward-to localhost:<port>/webhooks/stripe/
```

On startup, the CLI prints:

```
> Ready! Your webhook signing secret is whsec_abc123...
```

Copy the `whsec_...` value - this is your local `STRIPE_WEBHOOK_SECRET`. It changes each time
you restart the listener.

> The CLI listener proxies Stripe-signed webhook events to your local server. The signature is
> valid because the CLI signs events with the same secret it prints here.

---

## 5.3 Add the webhook secret to your `.env`

Add or update `STRIPE_WEBHOOK_SECRET` in your local environment file:

```bash
# .env (or equivalent)
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_abc123...   # from the listener output above
STRIPE_PRO_PRICE_ID=price_...
```

Restart the API process / container to pick up the new value:

```bash
# Plain process
# Restart your Django dev server

# Docker Compose
docker compose restart api
```

---

## 5.4 Trigger test events manually

With the listener running, fire any Stripe event type at your local webhook from a third
terminal:

```bash
# Simulate a user completing checkout (upgrades to Pro)
stripe trigger checkout.session.completed

# Simulate a subscription status change
stripe trigger customer.subscription.updated

# Simulate a subscription cancellation (downgrades to Free)
stripe trigger customer.subscription.deleted

# Simulate a failed payment
stripe trigger invoice.payment_failed
```

Each trigger sends a Stripe-signed payload through the CLI listener to your local API. Watch
your API logs to confirm the event was received and handled:

```bash
# Plain process - check console output

# Docker Compose
docker compose logs -f api
```

You should see log lines such as:

```
INFO  Processing Stripe event: checkout.session.completed
INFO  Subscription activated: user=... plan=Pro
```

---

## 5.5 Verify the full flow manually

To test the actual Stripe Checkout UI with a real (test-mode) card:

1. Trigger the checkout from your application (click "Upgrade to Pro")
2. On the Stripe Checkout page, use the test card number `4242 4242 4242 4242`, any future
   expiry, and any 3-digit CVC
3. Complete checkout
4. Confirm in your API logs that `checkout.session.completed` was received and the subscription
   was upgraded
5. Check the Stripe Dashboard → **Events** to see the event and its delivery status

**Other useful test card numbers:**

| Card number | Behaviour |
|-------------|-----------|
| `4242 4242 4242 4242` | Always succeeds |
| `4000 0000 0000 0002` | Always declines |
| `4000 0025 0000 3155` | Requires 3D Secure authentication |
| `4000 0000 0000 9995` | Insufficient funds |

---

## 5.6 Common issues

**Listener not receiving events**
- Confirm the `--forward-to` port matches the port your API is running on
- Check that your API has a route registered at `/webhooks/stripe/`

**`400 Bad Request` from the webhook view**
- `STRIPE_WEBHOOK_SECRET` in your `.env` does not match the secret printed by the current
  listener session. Restart the listener, copy the new secret, update `.env`, restart the API.

**`STRIPE_WEBHOOK_SECRET is not configured` error**
- The environment variable was not loaded. Check that your `.env` file is being read by your
  process and that there are no typos in the variable name.

**Celery tasks not running**
- Tasks dispatched by webhook handlers (`send_upgrade_confirmation`, etc.) require a Celery
  worker. Start one in a separate terminal, or configure `CELERY_TASK_ALWAYS_EAGER = True` in
  your test/dev settings to execute tasks synchronously.
