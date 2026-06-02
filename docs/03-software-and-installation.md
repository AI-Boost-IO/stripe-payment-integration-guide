# 03 - Software and Installation

Two things to install: the Stripe Python SDK (goes into your project) and the Stripe CLI (goes
on your local machine for development).

---

## 3.1 Stripe Python SDK

Install into your project's virtual environment or add to `requirements.txt`:

```bash
pip install stripe
```

Use `uv` or `poetry` if required by your project.

### Verify the installation

```python
import stripe
print(stripe.__version__)
```

### Version note

The sample code in this guide uses the `StripeClient` pattern introduced in stripe-python v7+,
and the Managed Payments preview API version `2026-02-25.preview`. Check the
[stripe-python changelog](https://github.com/stripe/stripe-python/blob/master/CHANGELOG.md) if
you are on an older version.

```bash
# Check installed version
pip show stripe
```

Upgrade if needed:

```bash
pip install --upgrade stripe
```

---

## 3.2 Stripe CLI

The Stripe CLI is used during local development to:

- Forward webhook events from Stripe to your local server
- Obtain a local `STRIPE_WEBHOOK_SECRET` for signing verification
- Trigger test events manually without making a real purchase

### Install (macOS)

```bash
brew install stripe/stripe-cli/stripe
```

### Install (other platforms)

See the [official Stripe CLI installation docs](https://docs.stripe.com/stripe-cli).

### Log in

```bash
stripe login
```

This opens a browser tab and links the CLI to your Stripe account. You will need to repeat this
step if you switch Stripe accounts.

### Verify the login

```bash
stripe config --list
```

You should see your account ID in the output.

---

## 3.3 Summary of what gets installed where

| Software | Install location | Used by |
|----------|----------------|---------|
| `stripe` Python SDK | Project virtualenv / `requirements.txt` | Application code and tests |
| Stripe CLI (`stripe`) | Local machine (Homebrew) | Development only - not deployed |
