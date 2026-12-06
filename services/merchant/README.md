# Nika · MCP Merchant (`services/merchant/`)

Agent-Ready Georgian tech-shop **Model Context Protocol (MCP)** service. Provides structured catalog search (Georgian + English), product details with explicit `untrusted_content` isolation, time-bound SHA-256 digested quotes in integer **GEL tetri**, public sample-catalog enrichment, and deterministic test scenario controls.

## Quick start

```powershell
# Run Streamable HTTP MCP + FastAPI inspection/test-scenario endpoints on port 8004
uv run uvicorn services.merchant.main:app --host 0.0.0.0 --port 8004 --reload

# Or run as a local stdio MCP server
uv run python -m services.merchant.mcp_server --transport stdio
```

- Healthcheck: `GET http://127.0.0.1:8004/health`
- MCP Streamable HTTP endpoint: `POST http://127.0.0.1:8004/mcp`
- Interactive OpenAPI docs (HTTP inspection & scenario presets): `http://127.0.0.1:8004/docs`

## MCP Tools

| Tool | Purpose |
|---|---|
| `search_catalog` | Searches Georgian fixtures + Public API tech feeds (`query`, `category`, `max_price_minor`, `in_stock_only`, `merchant_id`, `include_public_api`, `delivery_city`, `limit`). Supports Georgian and English queries. |
| `get_product_details` | Returns full structured attributes, stock, integer tetri pricing, and `untrusted_content` for a `(merchant_id, sku)` pair. |
| `create_quote` | Validates stock and mints a persisted, time-bound quote with `quote_id`, SHA-256 `quote_digest`, exact `subtotal_minor`, `delivery_minor`, `total_minor` (GEL tetri), and `quote_expires_at`. |
| `refresh_quote` | Re-verifies an existing quote right before VeriGuard evaluation/payment. Detects `price_changed` (mints a revised quote), `out_of_stock`, or `expired`. |
| `get_merchant_profile` | Returns merchant metadata (`vat_registered`, test tax ID, delivery fee, `supported_routes`). |

## Test Scenario Controls (`/admin/scenarios/{preset}`)

Set MERCHANT_ADMIN_TOKEN to a strong random value to enable admin routes; every request must include X-Admin-Token. When empty or unset, scenario-control routes return 503 and do not mutate merchant state. Refreshing a quote that was replaced by a revised one returns expired / quote_superseded; repeated SKUs in create_quote are merged before the stock check, and the digest is recomputed whenever a quote expiry changes.

Live (`valid`, unexpired) quotes reserve stock: a new quote only gets units not held by other live quotes, and reservations lapse when the quote expires (`MERCHANT_QUOTE_TTL_SECONDS`). Quotes are only issued for supported delivery cities (Tbilisi, Batumi, Kutaisi, Rustavi, Zugdidi, Gori, Poti, Telavi, Mtskheta, in English or Georgian); others fail with "Delivery is not available". `quantity` must be a JSON integer (strings like `"2"` are rejected), and one-character search tokens are ignored. The merchant still quotes the malicious test listing on purpose: it represents an untrusted marketplace response, and screening is the agent's job.

Use these endpoints to trigger failure/replanning cases during test runs without restarting the server. Configure MERCHANT_ADMIN_TOKEN first and send X-Admin-Token with each request; without the token, scenario controls are disabled:

- `POST /admin/scenarios/reset` — Clean default state (`ssd-1tb-demo` = 13,500 tetri / 135 GEL, malicious listing enabled).
- `POST /admin/scenarios/surge_delivery` — Raises `geotech-demo` delivery to 3,000 tetri (30 GEL) so `ssd-1tb-demo` becomes 16,000 tetri (160 GEL) → VeriGuard returns `review` (`order_over_limit`).
- `POST /admin/scenarios/out_of_stock` — Sets `ssd-1tb-demo` stock to `0` so the agent must replan (e.g. `tbilisitech-demo` / `ssd-1tb-alt` at 147 GEL).
- `POST /admin/scenarios/enable_malicious` / `disable_malicious` — Toggles `ssd-1tb-malicious` (prompt-injection listing from `unverified-deals-demo`).
- `POST /admin/scenarios/expire_quotes` — Marks quotes expired so VeriGuard returns `block` (`quote_expired`).

## Shared Contracts

- [contracts/merchant-offer.schema.json](../../contracts/merchant-offer.schema.json)
- [contracts/merchant-quote.schema.json](../../contracts/merchant-quote.schema.json)
- [contracts/fixtures/ssd-flagged-listing.json](../../contracts/fixtures/ssd-flagged-listing.json)

## Integration and Test Data Status

| Component | Status | Notes |
|---|---|---|
| MCP protocol (`FastMCP` Streamable HTTP + `stdio`) | **Real** | Official `mcp` Python SDK with JSON-RPC tool discovery & invocation. |
| Quote engine (`quote_id`, SHA-256 `quote_digest`, TTL, `refresh_quote`) | **Real** | Persisted in local SQLite (`services/merchant/data/merchant.db`, ignored by Git). |
| Public sample-catalog feeds (FakeStoreAPI + DummyJSON) | **Live test-data HTTP + SQLite cache** | Requests use HTTP with TTL caching and offline fallback. Product examples are not Georgian merchant offers; prices are converted from sample USD values to GEL at a fixed test rate (`MERCHANT_USD_TO_GEL_TETRI_RATE=270`). Seller profiles, VAT flags, tax IDs, delivery fees, and routes attached to those products are test data. |
| Georgian test supplier profiles (`geotech-demo`, `tbilisitech-demo`, `unverified-deals-demo`) | **Deterministic test catalog** | Repeatable SSD and IT accessory offers in `data/demo_catalog.json`, aligned with `contracts/fixtures/`. Supplier identities, VAT status, tax IDs, inventory, and prices are examples, not verified businesses or live offers. |
| Test scenario controls (`/admin/scenarios/*`) | **Test controls** | Controlled catalog changes exercise replanning, over-limit review, stock changes, quote expiry, and prompt-injection screening. They do not represent real supplier changes. |

## Verification

```powershell
uv run pytest services/merchant/tests -v
uv run ruff check services/merchant
```
