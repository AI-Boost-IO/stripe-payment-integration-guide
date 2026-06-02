# 06 - DNS and Webhook Endpoint

Two things must be in place before Stripe can deliver events to your production server:

1. A DNS A record pointing your API subdomain at your server's IP
2. A Stripe webhook endpoint configured in the Dashboard for live mode

---

## 6.1 DNS A record

At your DNS provider, add an A record for your API subdomain:

```
api.<your-domain>  →  <your-server-ip>
```

For example:

```
api.example.com  →  203.0.113.10
```

**Notes:**
- If you use an elastic/static IP (e.g. AWS Elastic IP), use that IP address
- DNS propagation can take up to 24 hours, but is usually under 5 minutes with a low TTL
- Verify propagation with `dig api.<your-domain>` or [dnschecker.org](https://dnschecker.org)

---

## 6.2 TLS certificate

Stripe requires HTTPS for production webhook endpoints. Your server must present a valid TLS
certificate for `api.<your-domain>`.

If you are using Traefik as a reverse proxy, it will automatically obtain a Let's Encrypt
certificate on the first HTTPS request - no manual action needed, provided:

- The DNS A record is correctly pointing at your server
- Port 443 is open and reachable (check your firewall / security group rules)

For other setups (Nginx + Certbot, Caddy, Cloudflare proxy, etc.) follow the TLS configuration
specific to your stack.

---

## 6.3 Create the production webhook endpoint

This step must be done in **live mode** (toggle in the top-left of the Stripe Dashboard).

1. Dashboard → **Developers → Webhooks → Add endpoint**
2. **Endpoint URL**:
   ```
   https://api.<your-domain>/webhooks/stripe/
   ```
3. **Description** (optional): `Production webhook`
4. **Listen to**: select **Events**
5. Subscribe to exactly these four events:

   | Event | Triggered when |
   |-------|---------------|
   | `checkout.session.completed` | User completes a Stripe Checkout session |
   | `customer.subscription.updated` | Subscription status or billing details change |
   | `customer.subscription.deleted` | Subscription is cancelled and ends |
   | `invoice.payment_failed` | A renewal payment fails |

6. Click **Add endpoint**

> Do not subscribe to every event - only subscribe to what you handle. Subscribing to all
> events generates noise and makes it harder to spot real issues in the Dashboard.

---

## 6.4 Retrieve the signing secret

After saving the endpoint:

1. Click on the endpoint you just created
2. Under **Signing secret**, click **Reveal**
3. Copy the `whsec_...` value

This is your production `STRIPE_WEBHOOK_SECRET`. Store it in your secret management system
(e.g. GitHub Actions environment secrets) - see [04 - Secrets](04-secrets.md).

---

## 6.5 Verify the endpoint is reachable

From the endpoint page in the Dashboard:

1. Click **Send test webhook**
2. Select `checkout.session.completed` from the event type dropdown
3. Click **Send test webhook**
4. Confirm the response shows **200** and the delivery is marked as succeeded

If it fails:
- Check that the DNS record is resolving correctly
- Check that port 443 is open on your server
- Check that your API is running and the `/webhooks/stripe/` route exists
- Check your API logs for any startup or configuration errors

---

## 6.6 Summary of required infrastructure

| Requirement | Detail |
|-------------|--------|
| DNS A record | `api.<your-domain>` → server IP |
| TLS | Valid certificate for `api.<your-domain>` |
| Firewall | Port 443 open inbound |
| Webhook URL | `https://api.<your-domain>/webhooks/stripe/` |
| Subscribed events | `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.payment_failed` |
| Signing secret | Set as `STRIPE_WEBHOOK_SECRET` in production environment |
