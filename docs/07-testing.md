# 07 - Testing

The test suite is split into two files with different requirements and different purposes. Both
files use `pytest.mark.skipif` guards so that missing secrets cause tests to skip cleanly rather
than fail.

---

## Two test files, two purposes

| File | What it tests | Outbound calls? | Requires |
|------|--------------|----------------|---------|
| `test_stripe_integration.py` | Full HTTP → view → handler → DB round-trip | No | `STRIPE_WEBHOOK_SECRET` |
| `test_stripe_outbound.py` | Real Stripe API calls (customer creation, checkout, portal) | Yes - to `api.stripe.com` | `STRIPE_SECRET_KEY` |

---

## `test_stripe_integration.py` - Webhook round-trip tests

Tests the complete webhook pipeline: signed HTTP request → webhook view → signature
verification → event dispatch → database update.

**18 tests** covering:

- Signature security (missing header → 400, wrong secret → 400, unknown event → 200)
- `checkout.session.completed` - activates Pro plan, is idempotent, ignores unknown customers
- `customer.subscription.updated` - syncs status, `cancel_at_period_end`, `current_period_end`
- `customer.subscription.deleted` - downgrades to Free, clears Stripe refs, is idempotent
- `invoice.payment_failed` - marks subscription `past_due`
- Celery task dispatch for each event that triggers an email

**Key design choices:**

- Uses Django's test `Client` - no running server required
- Payloads are constructed and signed locally using `build_stripe_header()` from `conftest.py`
- The Stripe CLI must be running to obtain the signing secret, but does **not** need to be
  running during test execution - only the secret value is needed
- Celery task `.delay()` calls are patched with `MagicMock` - no broker required, no emails sent

**Requirements:**

```bash
# STRIPE_WEBHOOK_SECRET must be set.
# Get it by starting the listener (only needed once to capture the secret):
stripe listen --forward-to localhost:<port>/webhooks/stripe/
# Copy the whsec_... value into your environment.
```

**Run the tests:**

```bash
pytest tests/test_stripe_integration.py -v
```

**Without `STRIPE_WEBHOOK_SECRET`:** all 18 tests skip automatically with a clear skip message.

---

## `test_stripe_outbound.py` - Real Stripe API tests

Tests that the helper functions create real resources in the Stripe test-mode API.

**10 tests** covering:

- `get_or_create_stripe_customer` - creates a customer, persists the ID, is idempotent, sets
  the correct email
- `create_checkout_session` - returns a checkout URL and session ID, creates a customer as a
  side effect
- `create_checkout_session` (missing config) - raises `RuntimeError` before making any API call
- `create_billing_portal_session` - returns a portal URL, creates a customer as a side effect

**Key design choices:**

- Calls helper functions directly (the HTTP layer is already covered by the integration tests)
- Stripe test-mode customers created during tests are deleted in fixture teardown so the account
  stays clean
- `create_checkout_session` uses the Managed Payments preview API version - if Managed Payments
  is not enabled on the Stripe account the test will fail with `InvalidRequestError` (see
  [02 - Account and product setup](02-account-and-product-setup.md))

**Requirements:**

```bash
# STRIPE_SECRET_KEY is required for most tests.
# STRIPE_PRO_PRICE_ID is additionally required for checkout session tests.
# Both must be test-mode values (sk_test_..., price_... from test mode).
```

**Run the tests:**

```bash
pytest tests/test_stripe_outbound.py -v
```

**Without `STRIPE_SECRET_KEY`:** 9 of 10 tests skip. The one test that always runs
(`test_raises_if_price_id_not_configured`) makes no outbound calls and verifies an error path.

---

## Run both test files together

```bash
pytest tests/ -v
```

---

## `conftest.py` - Shared fixtures

The `conftest.py` file provides:

| Fixture / helper | Used by |
|-----------------|---------|
| `build_stripe_header(payload, secret)` | Integration tests - generates a valid `Stripe-Signature` header |
| `make_webhook_payload(event_type, data_object)` | Integration tests - builds a minimal Stripe event dict |
| `free_plan` | Both test files - creates/retrieves the Free plan in the DB |
| `pro_plan` | Both test files - creates/retrieves the Pro plan in the DB |
| `stripe_user` | Integration tests - a Django user for attaching subscriptions |
| `stripe_subscription` | Integration tests - a Free-plan subscription with a known customer ID |
| `fresh_subscription` | Outbound tests - a subscription with no Stripe customer ID (exercises creation path) |

See [`sample/tests/conftest.py`](../sample/tests/conftest.py) for the full implementation.

---

## CI / CD considerations

- The integration tests (`test_stripe_integration.py`) can run in CI if `STRIPE_WEBHOOK_SECRET`
  is available as a CI secret. Because they make no outbound calls, they are fast and reliable.
- The outbound tests (`test_stripe_outbound.py`) make real API calls to Stripe and should be
  run locally or in a dedicated CI job that has `STRIPE_SECRET_KEY` set. They are slower and
  depend on external availability.
- A common pattern is to run only the integration tests in CI and run the outbound tests locally
  before a release.
