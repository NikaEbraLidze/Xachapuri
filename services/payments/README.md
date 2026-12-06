# Rohan · Flitt and Stripe payment service

This component turns a short-lived VeriGuard authorization into a hosted test checkout, records the provider outcome, and supports reconciliation and full refunds. Flitt is the Georgian bank checkout route for the demo; TBC e-commerce is reached through the team's Flitt integration. Stripe is a separate test-mode profile. The Solana token purchase remains in Ibrahim's adapter and is intentionally not routed through this service.

## Run

From the repository root, copy `.env.example` to `.env`, set `GAIA_AUTHORIZATION_SECRET` and `GAIA_REFUND_SECRET` to independent random values of at least 32 characters, and choose one profile:

```dotenv
MANDATE_BACKEND=bank_managed
PAYMENT_PROVIDER=flitt
```

For the shared demo, set `CHECKOUT_SUCCESS_URL` and `CHECKOUT_CANCEL_URL` to the public wallet routes. Flitt redirects the customer's browser, so `localhost` only works when the browser and wallet are on the same machine. Set `PAYMENT_PUBLIC_BASE_URL` to an HTTPS tunnel or deployed payment API URL if Flitt server callbacks are needed; it is separate from the browser return URLs. Configure the Stripe webhook endpoint separately in Stripe test mode. Flitt uses the public sandbox merchant defaults in `.env.example`; replace them only with sandbox credentials shared by the team.

Install and start:

```powershell
uv sync
uv run uvicorn services.payments.main:app --reload --port 8010
```

`GET /health` is a liveness check. `GET /v1/profile` reports the configured route. The checkout API rejects requests without a valid VeriGuard signature, so do not bypass authorization for a demo. Payment credentials stay in local `.env` and are never sent to the wallet or shopping agent.

## Supplier invoice evidence

After a provider confirms an order as paid, the wallet success page can accept the supplier's invoice PDF and compare the entered invoice details with the frozen paid quote. It checks seller tax ID, currency, SKUs, quantities, unit prices, delivery, and total in integer tetri. GAIA computes and stores a SHA-256 fingerprint, but discards the PDF bytes and does not parse or authenticate the document. The fields are manually transcribed, so the result is evidence that those entered values match the order, not proof that the uploaded invoice is authentic. A changed submission is retained as a new revision; exact retries are idempotent.

The Revenue Service lookup is optional. Configure `RS_GE_USERNAME` and `RS_GE_PASSWORD` with approved web-service credentials; `RS_GE_SERVICE_URL` defaults to the official taxpayer service endpoint. Without credentials or if the service is unavailable, the report remains `needs_review`. The lookup checks the seller's taxpayer ID and VAT registration status; it does not retrieve or validate the invoice itself. The upload capability is a signed, order-scoped, expiring token passed through the provider return URL. The wallet stores it only in the current browser tab's session storage and removes it from the visible URL after loading; it also sets `Referrer-Policy: no-referrer`. Use HTTPS and treat return URLs as sensitive.

Endpoints:

- `POST /v1/orders/{order_id}/invoice-evidence` — submit manually entered details and a PDF for fingerprinting, available only after payment is confirmed.
- `GET /v1/orders/{order_id}/invoice-evidence` — retrieve the latest report.

Both require `X-GAIA-Invoice-Token`, supplied to the wallet in the provider return URL. Configure the same `GAIA_AUTHORIZATION_SECRET` at checkout creation and when serving the invoice endpoints.

## Shared VeriGuard handoff

`POST /v1/checkouts` accepts `CheckoutRequest` from `services/payments/models.py`: a complete frozen `AuthorizedOrder` plus `authorization_token`. Beka's gatekeeper must issue the token only after policy approval, human review where required, and a successful atomic budget reservation. Both services use `GAIA_AUTHORIZATION_SECRET`.

`contracts/payment_authorization.py` defines the shared HMAC-SHA256 implementation (re-exported from `services/payments/authorization.py`). It binds `authorization_id`, order and quote IDs, merchant, provider route, total GEL tetri, currency, SHA-256 digest of the canonical order (excluding the authorization ID), issue time, and expiry. The token expires after 90 seconds. VeriGuard should call `create_authorization_token(order, secret=...)` from the shared module. It must never sign a price or quote that differs from the order submitted to payments. Coordinate changes to this contract with Beka and Rohan before editing it.

All services use the one project database configured by `GAIA_DATABASE_PATH` (default `.data/gaia.sqlite3`). The payment service creates and owns its `payment_orders` and `payment_events` tables; other services should add their own tables in this same file and access another service's data through its API rather than writing its tables directly. An order ID is reserved once and cannot be reused for different contents. The payment service persists its selected provider, checkout reference, status, and deduplicated events. Flitt callbacks and Stripe webhooks must carry the exact authorization ID; signatures, provider, reference, amount, and currency are checked against the stored order. Stripe retries use an order-based idempotency key. If checkout creation times out before a Stripe session ID is returned, retrying the same order uses that idempotency key; status lookup waits for the returned reference or a signed webhook.

Flitt hosted checkouts use delayed processing. A bank-declined attempt may report `order_status=processing` alongside a non-empty `response_code`; the adapter treats that combination as declined. A processing response without a refusal code remains pending while Flitt continues processing.

The APIs are:

- `POST /v1/checkouts` — create or safely resume hosted checkout.
- `GET /v1/orders/{order_id}` — load and reconcile provider status.
- `POST /v1/webhooks/flitt` and `POST /v1/webhooks/stripe` — verify and deduplicate provider events.
- `POST /v1/orders/{order_id}/refund` — request a full refund using `X-GAIA-Refund-Token` and a stable `refund_id`. Retry uncertain requests with the same ID.

The shared SQLite file is the development ledger and avoids requiring a database server during the hackathon. A production deployment needs the bank's durable database, secret manager, authentication/authorization between internal services, rate limiting, operational alerts, and reconciliation monitoring. Do not expose refund routes directly to end users. Current refund support is full-order only.

## Independent checks

Run the payment unit suite and lint checks from the root after dependencies are installed:

```powershell
uv run python -m unittest discover -s services/payments/tests -v
uv run ruff check services/payments
```

Use a Flitt test card and Stripe test card only. The team must verify actual sandbox receipts, callbacks, declines, and refunds before claiming provider end-to-end completion. Never use a real card or production key in the hackathon demo.

## Sandbox verification record

- Flitt test mode: a 1.00 GEL order was paid with the documented test card, reconciled to `paid`, and fully refunded to `refunded`.
- Gatekeeper handoff: a 1.00 GEL test-mode checkout passed through VeriGuard, the payment service, and Flitt. The 3-D Secure test flow completed, Flitt reported `paid`, and VeriGuard reconciliation captured the reservation. This run did not test delivery of a live provider callback.
- Flitt decline: the hosted checkout displayed `Declined`. With delayed checkout enabled, Flitt's status API returned `processing` plus refusal code `1097`; GAIA now treats a processing response with a non-empty refusal code as declined. The callback parser follows the same rule.
- Callback route: a locally signed callback and duplicate delivery were accepted once and deduplicated. A live provider-to-service callback still needs an HTTPS callback URL; this run confirmed the order with Flitt's signed status API instead.
- Checkout return: the test browser returned to `localhost:5173/checkout/success`, where no wallet frontend was running. Configure the real wallet success and cancel URLs when that frontend is available.
