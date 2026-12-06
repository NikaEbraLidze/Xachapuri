# Beka · VeriGuard gatekeeper

VeriGuard decides whether a purchase the shopping agent proposes may be paid. It stores bank-managed mandates, evaluates each purchase intent deterministically, atomically reserves the daily budget, handles human review, and holds single-use payment authority bound to one exact quote. Only VeriGuard calls Rohan's payment service. The shopping agent and wallet never receive a payable token.

The vendor-text classifier is not built yet. See "Not implemented" below.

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
| `AUTHORIZATION_TTL_SECONDS` | `300` | How long an unused authorization stays valid before its budget is released. |

## Flow

1. **Wallet grants a mandate:** `POST /v1/mandates` with `contracts/fixtures/mandate-demo.json`. A mandate names the customer or CFO, the one authorized agent, the merchants, SKUs and payment routes it allows, the per-order cap, daily order and spend limits, and an expiry. Changes need a higher `version`. Older authorizations then fail their checkout recheck.
2. **Agent proposes a purchase:** `POST /v1/decisions` with a purchase intent (`contracts/purchase-intent.schema.json`). The response is a `Decision` (`contracts/decision.schema.json`):
   - `allow`: VeriGuard has reserved the budget and issued a single-use authorization for this quote digest (`status: authorized`).
   - `review`: the total is over the cap. Nothing is reserved. The wallet shows the quote to the customer.
   - `block`: one or more hard failures, listed in `reasons`. Nothing is reserved.
   Re-sending the same quote returns the same decision. Sending a **different quote for the same `order_id`** revokes the old authorization, releases its budget (`superseded`), and decides the new quote.
3. **Customer reviews:** `POST /v1/orders/{id}/review` with `{"action": "approve"|"reject", "quote_digest": ..., "reviewer_id": ...}`. The digest must match the quote shown to the customer. Rejection makes zero payment calls. Approval overrides only `order_over_limit`. Every other check, including the daily limits, runs again.
4. **Checkout:** `POST /v1/orders/{id}/checkout`. In one transaction, VeriGuard rechecks the mandate (active, same version, not expired) and the quote expiry, then consumes the authorization. It then mints the 90-second HMAC token with `contracts/payment_authorization.py` and calls the payment service. A second checkout returns 409. A recheck failure returns 403 with the reasons and releases the reservation.
5. **Reconcile:** `POST /v1/orders/{id}/reconcile` asks the payment service for the provider status. `paid` captures the reservation. `declined`, `expired` and `refunded` release it. Repeated calls change state only once. If the checkout response was lost after the payment service created the hosted session, reconciliation restores its checkout URL and provider reference so the customer can continue.
6. **Revoke:** `POST /v1/mandates/{id}/revoke`. It is final for that mandate ID. Unused authorizations are revoked, held budget is released, and later decisions are blocked with `mandate_revoked`.

Audit: `GET /v1/audit-events?order_id=...` or `?mandate_id=...`. SQLite triggers make the table append-only.

`POST /v1/evaluations` still exists as a stateless dry run against a supplied mandate. It issues no authority.

### Reason codes

`review` is caused only by `order_over_limit`. Every other code blocks: `mandate_not_found`, `mandate_revoked`, `mandate_expired`, `mandate_id_mismatch`, `mandate_version_mismatch`, `agent_not_authorized`, `merchant_not_allowed`, `item_not_allowed`, `route_not_allowed` (not in the mandate), `route_not_enabled` (not this deployment's `PAYMENT_PROVIDER`), `currency_mismatch`, `quote_expired`, `total_mismatch`, `payment_order_invalid`, `daily_order_limit_reached`, `daily_spend_limit_reached`. Approved exceptions add `reviewer_approved`.

## Order statuses

`authorized` → `submitted` → `paid` → `refunded`. Other states: `review`, `rejected`, `blocked`, `superseded`, `revoked`, `authorization_expired`, `payment_pending`, `payment_rejected`, `declined`, `expired`.

## Tests

```bash
uv run python -m unittest discover -s services/gatekeeper/tests -t . -v
uvx ruff check services/gatekeeper
```

The suite uses a counting payment stub. It checks single-use authority, the changed-quote and review flows (rejection makes zero payment calls), blocked reasons, revocation, mandate-version rollover, authorization expiry, 8 concurrent orders competing for the last daily slot (exactly one wins), the daily spend cap, declined, uncertain, paid and refunded reconciliation, and the append-only audit log. In the stub, every token is verified with the shared payment-service verifier.

## Local sandbox verification

A 1.00 GEL Flitt test-mode checkout was created through VeriGuard and the payment service. The 3-D Secure test flow completed, Flitt reported `paid`, and VeriGuard reconciliation marked the order paid and captured its reservation. The browser then reached the configured wallet success URL, which showed not found because the wallet frontend was not running. This verified the gatekeeper-to-provider path, not the full agent/wallet flow or a live provider callback.

## Not implemented

- **Vendor-text classifier** (TF-IDF + linear SVM input screen): not started.
- **Mandate signatures:** mandates are stored as bank-managed records. Customer and CFO signatures (AP2-style) are not verified yet.
- **Service authentication:** endpoints are unauthenticated. This is fine for the local demo only. In production, mandate, review and revoke calls would come from the authenticated bank wallet.
- **Solana route:** `solana_devnet` intents are evaluated, but checkout refuses them. Ibrahim's Devnet program enforces that mandate on-chain.
