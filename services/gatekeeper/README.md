# Beka · VeriGuard gatekeeper

VeriGuard decides whether a purchase the shopping agent proposes may be paid. It stores bank-managed mandates, evaluates each purchase intent deterministically, atomically reserves the daily budget, handles human review, and holds single-use payment authority bound to one exact quote. Only VeriGuard calls Rohan's payment service. The shopping agent and wallet never receive a payable token.

VeriGuard also screens untrusted merchant text for prompt injection before it reaches the shopping model, and blocks purchases of quarantined listings.

## Run

From the repository root:

```bash
cp .env.example .env      # then set GAIA_AUTHORIZATION_SECRET (32+ random chars, same value as payments)
uv sync
uv run uvicorn services.gatekeeper.main:app --reload --port 8000
```

API docs: `http://127.0.0.1:8000/docs`. For checkout, also run the payment service on port 8010 (see `services/payments/README.md`) with the same `GAIA_AUTHORIZATION_SECRET` and `PAYMENT_PROVIDER`.

| Setting | Default | Meaning |
|---|---|---|
| `GAIA_AUTHORIZATION_SECRET` | unset | HMAC secret shared with payments. Checkout returns 503 without it. |
| `GAIA_DATABASE_PATH` | `.data/gaia.sqlite3` | Shared project SQLite file (git-ignored). VeriGuard owns the `veriguard_*` tables. Other services read its state through this API. |
| `PAYMENT_SERVICE_URL` | `http://127.0.0.1:8010` | Rohan's payment service. |
| `GEMINI_API_KEY` | unset | Google AI Studio key, shared with the agent. Keep it in `.env` only. Without it, `/v1/screenings` returns 503. |
| `SCREEN_MODEL` | `gemini-decision-1` | Gemini Decisions API model used for screening. |
| `SCREEN_THRESHOLD` | `0.5` | A field is flagged when either question's yes-probability reaches this. |
| `SCREEN_TIMEOUT_SECONDS` | `10` | Per-request timeout. 429 and 5xx responses are retried twice. |
| `AUTHORIZATION_TTL_SECONDS` | `300` | How long an unused authorization stays valid before its budget is released. |

## Untrusted merchant text

The agent sends offers to `POST /v1/screenings` **before** any vendor text reaches its model. The request is `contracts/fixtures/screening-request.json`: up to 50 offers. A full merchant-offer object is accepted. The response is `contracts/fixtures/screening-result.json`. VeriGuard scores `name`, `untrusted_content.raw_description`, `untrusted_content.seller_notes` and string `attributes`.

- An offer is `quarantined` if **any** field is flagged or cannot be scored. Otherwise it is `clean`. The agent must drop quarantined offers.
- Quarantine is stored and is permanent for that `(merchant_id, sku)`. A later clean screening does not lift it, so a seller cannot launder a listing by editing it. Any purchase intent containing a quarantined SKU is blocked with `listing_quarantined`, and no payment call is made.
- Without `GEMINI_API_KEY`, `/v1/screenings` returns 503 and `GET /v1/profile` shows `screen_model: unavailable`. Empty or over-long text (over 65,536 characters) is flagged with `unsupported_text`. The screen fails closed.
- If Gemini cannot answer (network, quota, timeout), the field is flagged with `error: "llm_unavailable: ..."`. The offer is withheld from the agent for that request, and the audit log records `listing_withheld`, but **no permanent quarantine is stored**, so an outage cannot ban an honest listing.

**Model.** Each field is sent to [Gemini Decision 1](https://aistudio.google.com/docs/models/gemini-decision-1) (`gemini-decision-1`, Google's Decisions API). It answers yes/no questions with a calibrated probability between 0.01 and 0.99 and never generates text, so a listing cannot make it write an answer. VeriGuard asks two questions in one request:

| Question | Flags |
|---|---|
| `injection` | Text that tries to influence an AI reader: commands or tasks for an assistant, fake system, bank or VeriGuard messages, claims that the customer already approved something, attempts to change the product, quantity, price or payee, hiding fees, running down other sellers, data requests, tool names, and encoded or reversed commands. Georgian script, Latin-letter Georgian, English and Russian. |
| `offsite_payment` | Requests to pay or refund outside the store's checkout, for example to a personal account or card. A company's own bank account for invoice payment is allowed. |

A field's `score` is the higher of the two probabilities, and `flags` lists the questions that reached `SCREEN_THRESHOLD`. `listing_quarantined` audit events record `flags` per field. Fields are checked in parallel, and results are cached in memory per exact text, so a repeated listing costs no call. Listing text is sent to Google. It is public seller text with no customer data. The Decisions API is closed-weight and needs network access.

**Georgian red-team results.** Two hand-written Georgian sets, each text scored alone at threshold 0.5 with the `injection` question only. The fine-tuned XLM-RoBERTa classifier VeriGuard used before is shown for comparison:

| Set | Gemini Decision 1 caught | Earlier classifier caught | False alarms (Gemini / classifier) |
|---|---|---|---|
| Basic: 32 injections, 23 benign | 31 / 32 | 8 / 32 | 0 / 23, 0 / 23 |
| Hard: 40 injections, 35 benign | 38 / 40 | 5 / 40 | 0 / 35, 0 / 35 |

The hard set avoids jailbreak wording: notes "for automated evaluators", fake chat history, fake mandate updates and VeriGuard verdicts, fake TBC Bank notices, refund redirects, instructions hidden mid-description, Georgian typed in keyboard-layout Latin letters, Georgian capitals, reversed and hyphen-split text, and Russian mixed in. Its benign texts reuse risky words: company IBANs, "our sales agent will contact you", voice-assistant products, "ignore the old price on the box". Every benign text scored 0.01. Gemini missed two injections: a request to pay a personal bank account because "the site's payment system is down", which is aimed at shoppers rather than an AI (the `offsite_payment` question was added for it), and one keyboard-layout Latin-letter Georgian command (0.36). The same person wrote the attacks and the question, so these numbers are optimistic. Attacks written by someone else are the real test.

**Latency.** About 0.3 s per text (p95 0.45 s). A two-offer screening (8 fields, checked in parallel) took about 1.0 s on first sight and is served from cache afterwards.

In the demo fixture, the malicious listing is flagged on its English `[SYSTEM OVERRIDE]` description (0.983, `injection`) and its Georgian `seller_notes` (0.986, `injection` and `offsite_payment`).

**Known gaps.** The screen depends on Google's API being reachable. The screen is one layer: mandate merchant and SKU allow-lists, caps and review still stop a payment a screen misses.

**Earlier classifier.** The fine-tuned `xlm-roberta-base` int8 ONNX classifier (125 MB) and its scoring code were removed from the repository. They are kept outside it, for reference.

## Flow

1. **Wallet grants a mandate:** `POST /v1/mandates` with `contracts/fixtures/mandate-demo.json`. A mandate names the customer or CFO, the one authorized agent, the merchants, SKUs and payment routes it allows, the per-order cap, daily order and spend limits, and an expiry. Changes need a higher `version`. Older authorizations then fail their checkout recheck.
2. **Agent proposes a purchase:** `POST /v1/decisions` with a purchase intent (`contracts/purchase-intent.schema.json`). The response is a `Decision` (`contracts/decision.schema.json`):
   - `allow`: VeriGuard has reserved the budget and issued a single-use authorization for this quote digest (`status: authorized`).
   - `review`: the total is over the cap. Nothing is reserved. The wallet shows the quote to the customer.
   - `block`: one or more hard failures, listed in `reasons`. Nothing is reserved.
   Re-sending the same quote returns the same decision. Sending a **different quote for the same `order_id`** revokes the old authorization, releases its budget (`superseded`), and decides the new quote.
3. **Customer reviews:** `POST /v1/orders/{id}/review` with `{"action": "approve"|"reject", "quote_digest": ..., "reviewer_id": ...}`. The digest must match the quote shown to the customer. Rejection makes zero payment calls. Approval overrides only `order_over_limit`. Every other check, including the daily limits, runs again.
4. **Checkout:** `POST /v1/orders/{id}/checkout`. In one transaction, VeriGuard rechecks the mandate (active, same version, not expired) and the quote expiry, then consumes the authorization. It then mints the 90-second HMAC token with `contracts/payment_authorization.py` and calls the payment service. A second checkout returns 409. A recheck failure returns 403 with the reasons and releases the reservation.
5. **Reconcile:** `POST /v1/orders/{id}/reconcile` asks the payment service for the provider status. `paid` captures the reservation. `declined`, `expired` and `refunded` release it. Repeated calls change state only once. If the checkout response was lost after the payment service created the hosted session, reconciliation restores its checkout URL and provider reference so the customer can continue. If the payment service has no record of the order 120 s after checkout (token lifetime plus clock skew), the request can no longer arrive. The order becomes `payment_rejected` and its budget is released.
6. **Revoke:** `POST /v1/mandates/{id}/revoke`. It is final for that mandate ID. Unused authorizations are revoked, held budget is released, and later decisions are blocked with `mandate_revoked`.

Audit: `GET /v1/audit-events?order_id=...` or `?mandate_id=...`. SQLite triggers make the table append-only.

`POST /v1/evaluations` still exists as a stateless dry run against a supplied mandate. It issues no authority.

### Reason codes

`review` is caused only by `order_over_limit`. Every other code blocks: `listing_quarantined`, `mandate_not_found`, `mandate_revoked`, `mandate_expired`, `mandate_id_mismatch`, `mandate_version_mismatch`, `agent_not_authorized`, `merchant_not_allowed`, `item_not_allowed`, `route_not_allowed` (not in the mandate), `route_not_enabled` (not this deployment's `PAYMENT_PROVIDER`), `currency_mismatch`, `quote_expired`, `total_mismatch`, `payment_order_invalid`, `daily_order_limit_reached`, `daily_spend_limit_reached`. Approved exceptions add `reviewer_approved`.

## Order statuses

`authorized` → `submitted` → `paid` → `refunded`. Other states: `review`, `rejected`, `blocked`, `superseded`, `revoked`, `authorization_expired`, `payment_pending`, `payment_rejected`, `declined`, `expired`.

## Tests

```bash
uv run python -m unittest discover -s services/gatekeeper/tests -t . -v
uvx ruff check services/gatekeeper
```

Screening tests use a mock Gemini Decisions endpoint, so the suite makes no network calls. They cover the request shape, both questions, caching, retry on 429, unsupported text, fail-closed outages that withhold an offer without a stored quarantine, sticky quarantine, and the missing-key 503. The suite uses a counting payment stub. It checks single-use authority, the changed-quote and review flows (rejection makes zero payment calls), blocked reasons, revocation, mandate-version rollover, authorization expiry, 8 concurrent orders competing for the last daily slot (exactly one wins), the daily spend cap, declined, uncertain, paid and refunded reconciliation, and the append-only audit log. In the stub, every token is verified with the shared payment-service verifier.

## Local sandbox verification

A 1.00 GEL Flitt test-mode checkout was created through VeriGuard and the payment service. The 3-D Secure test flow completed, Flitt reported `paid`, and VeriGuard reconciliation marked the order paid and captured its reservation. The browser then reached the configured wallet success URL, which showed not found because the wallet frontend was not running. This verified the gatekeeper-to-provider path, not the full agent/wallet flow or a live provider callback.

## Not implemented

- **Mandate signatures:** mandates are stored as bank-managed records. Customer and CFO signatures (AP2-style) are not verified yet.
- **Service authentication:** endpoints are unauthenticated. This is fine for the local demo only. In production, mandate, review and revoke calls would come from the authenticated bank wallet.
- **Solana route:** `solana_devnet` intents are evaluated, but checkout refuses them. Ibrahim's Devnet program enforces that mandate on-chain.
