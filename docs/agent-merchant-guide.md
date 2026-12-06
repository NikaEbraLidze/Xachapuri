# Agent and merchant: how they work and what the team needs to know

This guide explains how the shopping agent (`services/agent`, :8003) and the merchant (`services/merchant`, :8004) behave, what they return, and what each component needs to handle. All amounts are integer tetri (GEL × 100). Locally, both services listen on `127.0.0.1` only.

## The order flow in short

1. The wallet sends the agent a Georgian request and a mandate (`POST /v1/agent/shop`).
2. The agent reads constraints from the text: product type, capacity, quantity and budget.
3. The agent searches the merchant catalog over MCP. Every offer goes through the InputScreen first. Suspicious offers are quarantined and never reach the model.
4. The agent picks the best clean offer and asks the merchant for a quote. The quote has an expiry time and a SHA-256 `quote_digest`.
5. The agent builds a `PurchaseIntent`, including the `quote_digest`, and sends it to VeriGuard. VeriGuard returns `allow`, `review` or `block`.
6. Before payment, the wallet calls `POST /v1/agent/recheck`. The agent refreshes the quote and asks VeriGuard again.

The agent never starts a payment, so `payment_calls_made` is always `0`. Payment belongs to the wallet and the payments service.

## For the frontend (wallet)

### Request: `POST /v1/agent/shop`

```json
{
  "text_ka": "მიყიდე 1 TB გარე SSD მაქსიმუმ 150 ლარად",
  "mandate": { "...": "PurchaseMandate" },
  "route": "flitt",
  "delivery_city": "Tbilisi",
  "order_id": "order-123"
}
```

| Field | Rule |
|---|---|
| `text_ka` | 1–2000 characters |
| `order_id` | Optional. Must match `^[A-Za-z0-9_-]{1,64}$`. Reusing an id returns **409**, so give every order a new id |
| `delivery_city` | One of: Tbilisi, Batumi, Kutaisi, Rustavi, Zugdidi, Gori, Poti, Telavi, Mtskheta, in English or Georgian. Any other city returns **422** |
| `now` | **Do not send it.** By default it returns **400**. It is enabled for demos only, with `AGENT_ALLOW_CLIENT_CLOCK=true` |

### Response: `AgentRunResult`

The fields the UI needs most:

| Field | Meaning |
|---|---|
| `state` | `authorized`: payment may proceed. `awaiting_review`: the customer must confirm. `blocked`: the purchase will not happen |
| `decision.outcome` / `decision.reason_codes` | The final decision and its reasons. **The UI should rely on these** |
| `evaluation` | VeriGuard's raw answer. It can be `allow` while `decision` is `review` (see below) |
| `explanation_ka` | A Georgian explanation for the customer, always built from the actual quote |
| `quote` | The quote: `total_minor`, `items[].quantity`, `quote_expires_at`, `quote_digest` |
| `selected_offer`, `compared_offers` | The chosen offer and the offers it was compared with |
| `quarantined_offers` | Blocked (suspicious) offers with reasons. Useful for a "security" card |
| `previous_intent` | After a recheck where the price changed: the old intent, to compare with the new one |
| `replan_events` | Why the choice changed (`out_of_stock_replan`, `quote_price_changed`) |
| `audit` | A time-ordered event log |

### Reason codes the UI should show

Besides VeriGuard's codes (`order_over_limit`, `merchant_not_allowed`, `quote_expired` and others), the agent adds its own:

| Code | Outcome | When it appears | UI copy idea |
|---|---|---|---|
| `exceeds_customer_budget` | review | The price is above the budget stated in the text ("მაქსიმუმ 100 ლარად") | "The price is over your budget" |
| `replanned_requires_confirmation` | review | On recheck the product sold out and the agent switched to another product or merchant | "The offer changed. Please confirm the new one" |
| `item_out_of_stock` | block | The product sold out and no clean alternative was found | "This product is no longer in stock" |
| `quote_superseded` / `quote_expired` | block | The quote was replaced by a newer one, or it expired | "This offer expired. Please try again" |

In these cases `evaluation.outcome` can be `allow` while `decision.outcome` is `review` or `block`. **Enable the "Pay" button only when `state === "authorized"`.**

### When the request is not understood

If the text names no product (for example, it is empty or vague), or the quantity is above 10, the result is `state: "blocked"` with `quote` and `intent` set to `null`. `explanation_ka` asks the customer to be more specific, and the audit contains `request_unparsed`.

### Recheck: `POST /v1/agent/recheck`

```json
{ "order_id": "order-123" }
```

Call it just before the customer pays. Possible results:

- **Price unchanged:** same quote, usually `authorized`.
- **Price or delivery changed:** a new quote. `previous_intent` holds the old one, and the result is often `review / order_over_limit`. Show the old and new totals side by side.
- **Sold out:** an alternative with `review / replanned_requires_confirmation`, or `block / item_out_of_stock` if there is none.
- **Expired:** `block`.

`404` means the `order_id` does not exist. The agent keeps runs in memory (at most 500), so old orders disappear when the agent restarts.

### HTTP errors

| Code | Cause |
|---|---|
| 400 | `now` was sent |
| 404 | Unknown `order_id` (recheck) |
| 409 | The `order_id` was already used |
| 422 | Validation failed: text length, `order_id` format, city, or an unknown field |
| 502 | The merchant or VeriGuard is unreachable. The message is generic, and the full error is in the agent log |

### TypeScript

In `apps/wallet/src/types.ts`, `PurchaseIntent` has a new optional `quote_digest?: string`.

## Merchant behavior (for everyone)

- **MCP tools** at `/mcp` (Streamable HTTP): `search_catalog`, `get_product_details`, `create_quote`, `refresh_quote` and `get_merchant_profile`. HTTP equivalents: `/v1/catalog`, `/v1/quotes/{id}` and `/v1/quotes/{id}/refresh`.
- **Stock is reserved.** A live quote (`valid` and not expired) holds its units until it expires (`MERCHANT_QUOTE_TTL_SECONDS`, 15 minutes by default). Many demo orders for one SKU in a short time can therefore use up its stock. Restart the merchant if that happens.
- **Repeated SKUs** in one quote are added together, and stock is checked against the total.
- **`quantity`** must be a JSON integer from 1 to 1000. A string such as `"2"` is rejected.
- **`refresh_quote` statuses:**
  - `valid`
  - `price_changed`: a new quote is returned. The old one is dead for good, and refreshing it again returns `expired / quote_superseded`.
  - `out_of_stock`: becomes `valid` again when stock returns.
  - `expired`
- **`quote_digest`** always matches the quote's terms, even after its expiry time changes.
- **The malicious listing** (`ssd-1tb-malicious`) stays in the merchant on purpose and can still be quoted. It plays an untrusted marketplace, and the agent's InputScreen is what defends against it.

### Demo scenarios

Endpoint: `POST /admin/scenarios/{preset}`. Presets: `reset`, `clean`, `surge_delivery`, `out_of_stock`, `enable_malicious`, `disable_malicious`, `expire_quotes`.

If `MERCHANT_ADMIN_TOKEN` is set in `.env`, every `/admin/*` request needs the header `X-Admin-Token: <token>` or it gets 401. An empty value leaves the endpoints open, which is only for local demos.

| Scenario | What to expect from the agent |
|---|---|
| `reset` | 135 GEL → `authorized`, and the malicious offer is quarantined |
| `surge_delivery`, then recheck | `review / order_over_limit`, with `previous_intent` kept |
| `out_of_stock`, then recheck | Switch to an alternative → `review / replanned_requires_confirmation` |
| `expire_quotes`, then recheck | `block` |

## Agent safeguards in short

- **InputScreen** checks every string in an offer: name, merchant, category, nested attributes and description.
  - It normalizes text first: homoglyphs, fullwidth characters, leetspeak and zero-width characters.
  - It decodes base64.
  - It catches English and Georgian prompt injection.
- **Gemini's choices are checked.**
  - It can quote only offers that passed screening.
  - It cannot choose the quantity, which comes from the text.
  - If its pick fails the request's spec, or a better-qualified offer exists, the agent replaces it and logs `llm_choice_rejected`.
- **Gemini's prose** is kept in the audit (`llm_explanation`) and is never shown to the customer directly.
- **Fallback:** if Gemini fails (for example a 429 quota error), the agent switches to deterministic mode. `GET /health` shows `gemini_last_error`, and a run's `metrics.mode` tells you which mode ran.
- **Narrow mandate and price rises:** if the item in the mandate goes over the limit, the agent still chooses it. The result is then `review` instead of `block`.

## For teammates

- **Beka (VeriGuard):**
  - The agent sends `agent_id` from `AGENT_ID` (default `gaia-shopper-demo`). It must match the mandate grant's `agent_id`.
  - `PurchaseIntent` has a new optional `quote_digest` (64 hex characters or `null`) in `contracts/purchase-intent.schema.json` and `services/gatekeeper/models.py`.
  - An old gatekeeper returns 422 for this field, so restart it.
  - The agent's own reason codes in the table above do not come from VeriGuard.
- **Mariam (wallet):**
  - Enable the pay button only when `state === "authorized"`.
  - Add copy for the new reason codes.
  - Don't send `now`.
  - Give every order a new `order_id`.
- **Rohan (payments):**
  - `allow` and `authorized` do not authorize a payment.
  - The intent now carries `quote_digest`, so you can check that the quote did not change before charging.
- **Everyone:**
  - In `docker-compose.yml`, the agent and merchant ports are bound to `127.0.0.1`.
  - `.env.example` gained `MERCHANT_ADMIN_TOKEN=` and `AGENT_ALLOW_CLIENT_CLOCK=false`.

## Running and testing

```bash
uv run uvicorn services.gatekeeper.main:app --port 8000
uv run uvicorn services.merchant.main:app --port 8004
uv run uvicorn services.agent.main:app --port 8003
uv run pytest services/agent services/merchant
```

For details, see `services/agent/README.md` and `services/merchant/README.md`.
