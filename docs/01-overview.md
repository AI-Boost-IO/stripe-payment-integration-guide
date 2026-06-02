# 01 - Overview

This guide walks through integrating Stripe recurring billing into a Django + Celery application.
It covers everything from a blank Stripe account through to a production deployment with tested,
running webhooks.

---

## Architecture

The integration has three moving parts in your codebase:

| Part | Purpose |
|------|---------|
| **Stripe helpers** | Outbound API calls - create customers, checkout sessions, portal sessions, verify webhooks |
| **Webhook handler** | Receives inbound Stripe events and updates the database accordingly |
| **Reconciliation task** | A daily Celery task that re-syncs subscription state against the live Stripe API as a safety net |

Three environment variables drive all of it:

| Variable | Purpose |
|----------|---------|
| `STRIPE_SECRET_KEY` | Authenticates all outbound Stripe API calls |
| `STRIPE_WEBHOOK_SECRET` | Verifies the signature on every inbound webhook |
| `STRIPE_PRO_PRICE_ID` | The recurring price ID used in the Checkout session |

---

## Checkout and webhook lifecycle

This example comes from a real production application. For the purposes of this guide, only a single product will be considered: a Pro subscription to a service. The alternative is a Free subscription. It's likely your setup will add some complexity to this. This guide will refer to the application as "Your App".

```mermaid
sequenceDiagram
    participant User
    participant YourApp as Your App
    participant Stripe

    User->>YourApp: Click "Upgrade to Pro"
    YourApp->>Stripe: create_checkout_session(user)
    Stripe-->>YourApp: checkout URL (checkout.stripe.com/...)
    YourApp-->>User: Redirect to Stripe Checkout

    User->>Stripe: Enter payment details & confirm
    Stripe-->>User: Show success page
    Stripe->>YourApp: POST /webhooks/stripe/ (checkout.session.completed)
    YourApp->>YourApp: Verify signature with STRIPE_WEBHOOK_SECRET
    YourApp->>YourApp: _on_checkout_completed → set plan=Pro, status=active
    YourApp->>YourApp: Dispatch upgrade confirmation email task

    Note over Stripe,YourApp: Ongoing subscription events

    Stripe->>YourApp: customer.subscription.updated
    YourApp->>YourApp: Sync status, cancel_at_period_end, current_period_end

    Stripe->>YourApp: customer.subscription.deleted
    YourApp->>YourApp: _on_subscription_deleted → set plan=Free, status=canceled

    Stripe->>YourApp: invoice.payment_failed
    YourApp->>YourApp: _on_payment_failed → set status=past_due
```

---

## Webhook events handled

| Stripe event | Handler | Database effect |
|---|---|---|
| `checkout.session.completed` | `_on_checkout_completed` | Plan → Pro, status → active, `stripe_subscription_id` stored |
| `customer.subscription.updated` | `_on_subscription_updated` | `status`, `cancel_at_period_end`, `current_period_end` synced |
| `customer.subscription.deleted` | `_on_subscription_deleted` | Plan → Free, status → canceled, Stripe refs cleared |
| `invoice.payment_failed` | `_on_payment_failed` | status → past_due |

**Important!**: Unknown event types are logged and silently ignored - they return `200` so Stripe does not retry.

---

## Subscription state machine

```mermaid
stateDiagram-v2
    [*] --> Free : User registers
    Free --> ProActive : checkout.session.completed
    ProActive --> ProActive : customer.subscription.updated (status=active)
    ProActive --> PastDue : invoice.payment_failed
    PastDue --> ProActive : invoice paid (subscription.updated status=active)
    ProActive --> PendingCancel : subscription.updated (cancel_at_period_end=true)
    PendingCancel --> Free : customer.subscription.deleted
    PastDue --> Free : customer.subscription.deleted
```

---

## Reading order

Read the docs in sequence for full context, or jump straight to the consolidated checklist:

1. [02 - Account and product setup](02-account-and-product-setup.md)
2. [03 - Software and installation](03-software-and-installation.md)
3. [04 - Secrets](04-secrets.md)
4. [05 - Local development](05-local-development.md)
5. [06 - DNS and webhook endpoint](06-dns-and-webhook-endpoint.md)
6. [07 - Testing](07-testing.md)
7. [08 - Going live](08-going-live.md)
8. [09 - Manual steps reference](09-manual-steps-reference.md) ← do this start-to-finish
9. [10 - Rotating secrets](10-rotating-secrets.md)
