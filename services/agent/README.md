# Nika · Georgian Shopping Agent (`services/agent/`)

Georgian tool-calling shopping agent built with **Google Gen AI (`google-genai`, default `gemini-4-neon`)**, a real **MCP Streamable HTTP client** (`:8004/mcp`), a pluggable **InputScreen** prompt-injection guard, automatic replanning, **VeriGuard** policy checks (`:8000`), Wallet UI compatible audit responses, and token/cost telemetry.

## Quick start

Run VeriGuard (`:8000`), MCP Merchant (`:8004`), and Shopping Agent (`:8003`):

```powershell
# Terminal 1: VeriGuard Gatekeeper (:8000)
uv run uvicorn services.gatekeeper.main:app --host 0.0.0.0 --port 8000

# Terminal 2: MCP Merchant (:8004)
uv run uvicorn services.merchant.main:app --host 0.0.0.0 --port 8004

# Terminal 3: Georgian Shopping Agent (:8003)
uv run uvicorn services.agent.main:app --host 0.0.0.0 --port 8003 --reload
```

Set `GEMINI_API_KEY` in your local `.env` to run live tool-calling with `gemini-4-neon` (or set `AGENT_GEMINI_MODEL=gemini-4-carbon` / `gemini-4-hydrogen`). Without an API key (or with `AGENT_MODE=deterministic`), the agent runs the same MCP + InputScreen + VeriGuard pipeline deterministically for zero-cost CI and offline demos.

## HTTP API (`:8003`)

- `GET /health` — Service health, active mode (`gemini` or `deterministic`), configured model, and downstream URLs.
- `POST /v1/agent/shop` — Accepts a Georgian shopping request (`text_ka`) + `mandate`, screens all untrusted merchant offers, compares candidates, mints a verified MCP quote, evaluates the resulting `PurchaseIntent` against VeriGuard, and returns a Georgian explanation, audit trail, and token/cost metrics.
- `POST /v1/agent/recheck` — Refreshes the quote right before payment; every `price_changed` result that would otherwise be allowed requires customer confirmation (`review / price_changed_requires_confirmation`) and preserves the previous intent. It also handles `out_of_stock` (automatic replanning to a clean alternative, which then needs customer confirmation: `review / replanned_requires_confirmation`; `block / item_out_of_stock` when none exists), and `expired` (`block / quote_expired`).
- `GET /v1/agent/runs` and `GET /v1/agent/runs/{order_id}` — Inspect stored agent runs and Wallet UI audit timelines.
- `GET /v1/agent/metrics` — Aggregated LLM calls, tool calls, tokens, screening latency, quarantined offers, and estimated cost per 1,000 orders.

## Security Boundaries

- **No client clock:** HTTP callers cannot pass `now` (400) unless `AGENT_ALLOW_CLIENT_CLOCK=true` is set for a time-travel demo. A client-chosen clock would let expired mandates and quotes pass VeriGuard.
- **Request must name a product:** a request with no recognizable product type is not searched or quoted. Budget (`… 100 ლარად`), quantity (`3 ცალი`, max 10) and negated clauses (`1 TB არ მინდა`) are parsed from `text_ka`. A quote above the stated budget becomes `review` with `exceeds_customer_budget`, even when VeriGuard allows it.
- **Bounded and quiet:** `delivery_city` must be a supported Georgian city, at most 500 runs are kept in memory (oldest evicted), upstream failures return a generic `502` (details go to the log), and Gemini's prose is kept in the audit (`llm_explanation`) while `explanation_ka` is always composed from the verified quote.
- **Model choices are checked:** Gemini may quote only offers that passed screening, cannot choose quantity, and its pick is replaced if it fails the request spec or a better-qualified offer exists. `GET /health` reports `gemini_last_error` when the agent fell back to deterministic mode.
- **Order IDs are single-use:** reusing `order_id` returns 409. `PurchaseIntent.quote_digest` carries the merchant's SHA-256 quote digest.

1. **Untrusted text never reaches the shopping LLM:** Every `search_catalog` and `get_product_details` response passes through `InputScreen` (`LocalHeuristicInputScreen` or Beka's remote `VERIGUARD_SCREEN_URL`) first. Flagged listings (e.g., `ssd-1tb-malicious`) are quarantined with `0` payment calls, and raw `untrusted_content` is stripped before clean offers are returned to Gemini.
2. **Money decisions stay outside the LLM:** The agent holds zero payment provider keys and never submits payments. It emits a strict `PurchaseIntent` (integer GEL tetri) for VeriGuard (`POST /v1/evaluations`).

## Real vs. Simulated / Mock Components

| Component | Status | Notes |
|---|---|---|
| Gemini tool-calling engine (`google-genai`, `gemini-4-neon`) | **Real** | Bounded multi-step Function Calling with live token/cost telemetry when `GEMINI_API_KEY` is configured. |
| MCP Streamable HTTP client (`McpHttpMerchantClient`) | **Real** | Calls `services/merchant` at `POST /mcp` over JSON-RPC 2.0. |
| VeriGuard policy evaluation (`HttpVeriGuardClient`) | **Real** | Calls `services/gatekeeper` at `POST /v1/evaluations`. |
| Local `InputScreen` (`LocalHeuristicInputScreen`) | **Local Heuristic Guard** | Blocks Georgian & English prompt-injection patterns on CPU (<1 ms). Set `VERIGUARD_SCREEN_URL` to VeriGuard `POST /v1/screenings` to enable remote screening; the client uses the offers request and per-offer verdict response, while a missing or malformed remote response falls back to the local heuristic. |
| Deterministic fallback mode (`AGENT_MODE=deterministic`) | **Simulated / Fallback** | Runs identical MCP + InputScreen + VeriGuard pipeline without LLM API calls for reproducible tests. |

## Verification

```powershell
uv run pytest services/agent/tests services/merchant/tests -v
uv run ruff check services/agent services/merchant
```
