# GAIA HTTP API

Every route the services implement, with local base URLs. Each FastAPI service also serves interactive docs at `/docs`, the OpenAPI schema at `/openapi.json` and ReDoc at `/redoc`. Request and response shapes for the shared messages are in [`contracts/`](../contracts/). Amounts are integer GEL tetri (135 GEL = 13,500).

In Docker, the gateway in [`deploy/Caddyfile`](../deploy/Caddyfile) exposes the services under one host: `/api/gatekeeper/*`, `/agent/*`, `/api/payments/*` and `/pay/*`, `/api/merchant/*`, `/api/solana/*` and `/sol/*`, provider webhooks at `/v1/webhooks/*`, and the wallet at `/`.

## VeriGuard gatekeeper · `http://127.0.0.1:8000`

Details: [services/gatekeeper/README.md](../services/gatekeeper/README.md).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check. |
| `GET` | `/v1/profile` | Mandate backend, payment provider and screening model (`unavailable` without `GEMINI_API_KEY`). |
| `POST` | `/v1/screenings` | Screen untrusted merchant offers with Gemini Decision 1. Returns `clean` or `quarantined` per offer. Quarantine is stored. |
| `POST` | `/v1/mandates` | Grant or update a bank-managed mandate. An update needs a higher `version`. |
| `GET` | `/v1/mandates/{mandate_id}` | Read a mandate and today's usage. |
| `POST` | `/v1/mandates/{mandate_id}/revoke` | Revoke a mandate permanently. Unused authorizations are revoked and held budget is released. |
| `POST` | `/v1/decisions` | Decide a purchase intent: `allow` (budget reserved, single-use authorization), `review` (over the cap) or `block`, with reason codes. |
| `GET` | `/v1/orders/{order_id}` | Read an order's decision, status, authorization and reservation. |
| `POST` | `/v1/orders/{order_id}/review` | Customer approves or rejects the exact quote (by `quote_digest`). Rejection makes no payment call. |
| `POST` | `/v1/orders/{order_id}/checkout` | Recheck the mandate and quote, consume the authorization, sign a 90-second token and create the provider checkout. A second call returns 409. |
| `POST` | `/v1/orders/{order_id}/reconcile` | Ask the payment service for the provider outcome. `paid` captures the reservation; `declined`, `expired` and `refunded` release it. |
| `GET` | `/v1/audit-events` | Append-only audit log, filtered by `order_id` or `mandate_id`. |
| `POST` | `/v1/evaluations` | Stateless dry run against a supplied mandate. Issues no payment authority. |

## Shopping agent · `http://127.0.0.1:8003`

Details: [services/agent/README.md](../services/agent/README.md).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Mode (`gemini` or `deterministic`), model, downstream URLs and whether VeriGuard screening is configured. |
| `POST` | `/v1/agent/shop` | Take a Georgian request (`text_ka`) and mandate, search the merchant, screen offers, pick and quote an item, and dry-run it against VeriGuard. Makes no payment calls. |
| `POST` | `/v1/agent/recheck` | Refresh the quote before payment. Price, stock or expiry changes return `review` or `block`. |
| `GET` | `/v1/agent/runs` | List stored agent runs. |
| `GET` | `/v1/agent/runs/{order_id}` | Recover one run after a lost response. |
| `GET` | `/v1/agent/metrics` | Model calls, tool calls, tokens, screening latency, quarantined offers and estimated cost per 1,000 orders. |
| `GET` | `/v1/agent/offer-ladder/catalog` | The Offer Ladder test catalog. |
| `POST` | `/v1/agent/offer-ladder/run` | Stream an Offer Ladder run as newline-delimited JSON. See [Offer Ladder](../README.md#offer-ladder). |

## MCP merchant · `http://127.0.0.1:8004`

Details: [services/merchant/README.md](../services/merchant/README.md).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check, MCP endpoint and active test scenario. |
| `POST` | `/mcp` | MCP Streamable HTTP endpoint. Tools: `search_catalog`, `get_product_details`, `create_quote`, `refresh_quote`, `get_merchant_profile`. |
| `POST` | `/admin/scenarios/{preset}` | Test scenario controls (`reset`, `surge_delivery`, `out_of_stock`, `enable_malicious`, `disable_malicious`, `expire_quotes`). Need `MERCHANT_ADMIN_TOKEN` and the `X-Admin-Token` header. |

## Payments · `http://127.0.0.1:8010`

Details: [services/payments/README.md](../services/payments/README.md).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check. |
| `GET` | `/v1/profile` | The configured provider profile. |
| `POST` | `/v1/checkouts` | Verify the VeriGuard authorization token and create or resume a hosted Flitt or Stripe checkout. |
| `GET` | `/v1/orders/{order_id}` | Read and reconcile a stored order with its original provider. |
| `POST` | `/v1/webhooks/flitt` | Verify and deduplicate Flitt server callbacks. Provider-to-service only. |
| `POST` | `/v1/webhooks/stripe` | Verify and deduplicate Stripe webhooks. Provider-to-service only. |
| `POST` | `/v1/orders/{order_id}/invoice-evidence` | Compare transcribed invoice details with a paid order and fingerprint the PDF. Needs `X-GAIA-Invoice-Token`. No document extraction or authenticity check is claimed. |
| `GET` | `/v1/orders/{order_id}/invoice-evidence` | Read the latest invoice evidence report. Needs `X-GAIA-Invoice-Token`. |
| `POST` | `/v1/orders/{order_id}/refund` | Request a full refund with `X-GAIA-Refund-Token` and a stable refund ID. Internal only: never call it from a customer browser. |

## Solana Devnet adapter · `http://127.0.0.1:8005`

Details: [solana/README.md](../solana/README.md).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check and configured RPC URL. |
| `GET` | `/v1/solana/mandates/{mandate_pda}` | Read an on-chain mandate's status. |
| `GET` | `/v1/solana/receipts/{signature}/verify?merchant={pubkey}&mint={mint}&amount_minor={amount}` | Verify a finalized token credit to the expected merchant. |
| `POST` | `/v1/solana/payments/execute` | Execute a mandate-checked Devnet payment and verify the merchant credit. |
| `POST` | `/v1/solana/mandates/{mandate_id}/revoke` | Revoke a mandate on Devnet. |

## Wallet · `http://localhost:5173`

A browser UI, not an API. In development, Vite proxies `/agent`, `/api`, `/pay` and `/sol` to the services above. `/checkout/success` and `/checkout/cancel` are browser return pages for the payment provider. Details: [apps/wallet/README.md](../apps/wallet/README.md).
