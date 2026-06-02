# Stripe Payment Integration Guide

A complete, production-tested guide for integrating Stripe recurring billing into a Django + Celery application. Based directly on a working integration, with sample code you can adapt.

---

## What this guide covers

| Topic | File |
|-------|------|
| Architecture and the 3 required env vars | [docs/01-overview.md](docs/01-overview.md) |
| Stripe account, product, portal, and tax setup | [docs/02-account-and-product-setup.md](docs/02-account-and-product-setup.md) |
| Software to install (Stripe SDK, Stripe CLI) | [docs/03-software-and-installation.md](docs/03-software-and-installation.md) |
| The 3 secrets and where to store them | [docs/04-secrets.md](docs/04-secrets.md) |
| Local development with the Stripe CLI | [docs/05-local-development.md](docs/05-local-development.md) |
| DNS and production webhook endpoint | [docs/06-dns-and-webhook-endpoint.md](docs/06-dns-and-webhook-endpoint.md) |
| Running the test suite | [docs/07-testing.md](docs/07-testing.md) |
| Going live: production checklist | [docs/08-going-live.md](docs/08-going-live.md) |
| Every manual step in one place | [docs/09-manual-steps-reference.md](docs/09-manual-steps-reference.md) |
| Rotating secrets | [docs/10-rotating-secrets.md](docs/10-rotating-secrets.md) |

---

## Sample code

Annotated, ready-to-adapt implementations in [`sample/`](sample/):

| File | What it does |
|------|-------------|
| [`sample/stripe_helpers.py`](sample/stripe_helpers.py) | Customer creation, checkout session, billing portal, webhook verification |
| [`sample/webhook_handler.py`](sample/webhook_handler.py) | Routes incoming Stripe events to DB update handlers |
| [`sample/sync_stripe_subscriptions.py`](sample/sync_stripe_subscriptions.py) | Celery task for daily reconciliation against the Stripe API |
| [`sample/configure_stripe_product.py`](sample/configure_stripe_product.py) | Django management command to stamp the product with the SaaS tax code |
| [`sample/tests/conftest.py`](sample/tests/conftest.py) | Shared fixtures and webhook signing helpers |
| [`sample/tests/test_stripe_integration.py`](sample/tests/test_stripe_integration.py) | 18 webhook round-trip tests |
| [`sample/tests/test_stripe_outbound.py`](sample/tests/test_stripe_outbound.py) | 10 real Stripe API tests |

---

## Quick start

If you want to get straight to it, follow the consolidated step-by-step checklist:

**[docs/09-manual-steps-reference.md](docs/09-manual-steps-reference.md)**

Otherwise, read the docs in order (01 → 10) for full context.

---

## The 3 secrets at a glance

| Variable | Purpose | Format |
|----------|---------|--------|
| `STRIPE_SECRET_KEY` | Outbound API calls | `sk_test_...` / `sk_live_...` |
| `STRIPE_WEBHOOK_SECRET` | Verifying inbound webhook signatures | `whsec_...` |
| `STRIPE_PRO_PRICE_ID` | The recurring price used in checkout | `price_...` |

See [docs/04-secrets.md](docs/04-secrets.md) for where to get each one.
