# GAIA Agent Wallet

GAIA is a two-day hackathon project for delegated shopping at Georgian tech shops. A customer tells an agent what to buy and how much to spend. The agent compares offers. An independent service called **VeriGuard** checks the proposed purchase before a payment adapter can act. The customer can review an exception, revoke permission, and follow an order through payment or refund.

**Project status:** Integrated starter with a wallet UI, Georgian shopping agent, MCP tech-shop merchant, VeriGuard gatekeeper, and Flitt/Stripe payment service. The wallet defaults to bank-managed test mode: it sends a request through the agent and test catalog, displays screening and policy decisions, then uses a provider sandbox for checkout. The regular shopping endpoint makes no payment calls; Offer Ladder can request a sandbox purchase through VeriGuard. VeriGuard screens untrusted merchant text with Gemini Decision 1 yes/no questions (needs `GEMINI_API_KEY`) and blocks purchases of quarantined listings. Mandate signature verification and the Solana program remain in progress. Provider end-to-end status must be confirmed against the team's sandbox accounts before claiming completed purchases.

## Run the VeriGuard gatekeeper

Requirements: Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```powershell
Copy-Item .env.example .env
uv sync
uv run uvicorn services.gatekeeper.main:app --reload
```

Open `http://127.0.0.1:8000/docs` to inspect the API. `GET /health` checks that it is running. `GET /v1/profile` reports the selected demo profile. Register `contracts/fixtures/mandate-demo.json` with `POST /v1/mandates`, then send the clean fixture's `intent` to `POST /v1/decisions` to get `allow` with a reserved budget and single-use authorization. Send the changed-quote fixture's `intent` to get `review` with `order_over_limit`. `POST /v1/orders/{order_id}/checkout` hands an authorized order to the payment service. It needs `GAIA_AUTHORIZATION_SECRET` and the payment service running. See [services/gatekeeper/README.md](services/gatekeeper/README.md) for the full flow, reason codes and tests.

`POST /v1/evaluations` remains a stateless dry run. It issues no payment authority.

## Available HTTP endpoints

The tables below list the HTTP routes currently implemented in the services. Run each service separately using its component README; local base URLs are shown here. Each FastAPI service also provides interactive docs at `/docs`, the OpenAPI schema at `/openapi.json`, and ReDoc at `/redoc`.

### VeriGuard gatekeeper · `http://127.0.0.1:8000`

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check. |
| `GET` | `/v1/profile` | Show the configured mandate and payment profile. |
| `POST` | `/v1/evaluations` | Evaluate a sample purchase against the starter policy. This does not issue payment authorization or submit payment. |

### Payments · `http://127.0.0.1:8010`

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check. |
| `GET` | `/v1/profile` | Show the configured provider profile. |
| `POST` | `/v1/checkouts` | Validate the VeriGuard authorization and create or resume a hosted Flitt or Stripe checkout. |
| `GET` | `/v1/orders/{order_id}` | Read and reconcile a stored order with its original provider. |
| `POST` | `/v1/webhooks/flitt` | Receive and verify Flitt server callbacks; this is a provider-to-service route. |
| `POST` | `/v1/webhooks/stripe` | Receive and verify Stripe webhooks; this is a provider-to-service route. |
| `POST` | `/v1/orders/{order_id}/invoice-evidence` | Compare transcribed invoice details with a paid order and fingerprint the PDF; no document extraction or authenticity check is claimed. |
| `GET` | `/v1/orders/{order_id}/invoice-evidence` | Read the latest invoice evidence report using the scoped invoice token. |
| `POST` | `/v1/orders/{order_id}/refund` | Request a full refund with the internal refund token and a stable refund ID. Do not call this directly from a customer browser. |

### Solana Devnet adapter · `http://127.0.0.1:8005`

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Adapter liveness check and configured RPC URL. |
| `GET` | `/v1/solana/mandates/{mandate_pda}` | Read the on-chain mandate status. |
| `GET` | `/v1/solana/receipts/{signature}/verify?merchant={pubkey}&mint={mint}&amount_minor={amount}` | Verify a finalized token credit to the expected merchant. |
| `POST` | `/v1/solana/payments/execute` | Execute a mandate-checked Devnet payment and verify the resulting merchant credit. |
| `POST` | `/v1/solana/mandates/{mandate_id}/revoke` | Revoke a mandate on Devnet. |

### Shopping Agent · `http://127.0.0.1:8003`

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Agent health, mode, model, and downstream URLs. |
| `POST` | `/v1/agent/shop` | Search MCP merchant offers, screen untrusted text, select and quote an item, then request a VeriGuard dry-run evaluation. Makes no payment calls. |
| `POST` | `/v1/agent/recheck` | Refresh a quote and return price, stock, or expiry changes for review. |
| `GET` | `/v1/agent/runs/{order_id}` | Recover a saved agent result after a lost response. |

### MCP Merchant · `http://127.0.0.1:8004`

The merchant exposes MCP tools at `POST /mcp` and health/inspection/scenario routes. See its [component guide](services/merchant/README.md).

The wallet is a browser UI. It defaults to the integrated test path through the agent and VeriGuard; set `VITE_WALLET_MODE=offline-replay` only to open the offline replay. Its `/checkout/success` and `/checkout/cancel` browser return paths are not API endpoints. See the [Mariam wallet guide](apps/wallet/README.md), [Nika agent guide](services/agent/README.md), [payment API details](services/payments/README.md), and [Solana adapter guide](solana/README.md) for setup and verification.

## Offer Ladder

The wallet's **Offer Ladder** tab streams test supplier offers from expensive to cheaper.
The seed catalog contains exactly **60 offers, 20 storage models and six fictional Georgian
suppliers**. All supplier identities, tax/VAT claims, prices, stock and calendar delivery
promises are test data. Public sample API enrichment is separate and is excluded from this
60-offer ladder. Existing MCP search, details, quote and refresh tools supply the offers.

For **Samsung T7 Portable SSD 1 TB, up to 150 GEL including delivery, delivered tomorrow**,
the seeded sequence presents 180 and 155 GEL (over budget), 145 GEL (delivery late), then
135 GEL (qualifies). Lower offers include out-of-stock and unsafe listings and cheaper
512 GB near-matches. Only arrival order is scripted: the rule evaluator computes every
verdict from the selected exact model, cap, stock, delivery date, screening and mandate.
The agent stops at the first qualifying offer. Changing the cap to 130 GEL runs the same
sequence to **No qualifying offer**, with no checkout attempt.

The user clicks **Authorize and run sandbox purchase** once to grant a one-order mandate.
The agent screens merchant content using the configured input screen, refreshes the exact
quote, obtains VeriGuard's single-use authorization, starts sandbox payment and reconciles
the provider outcome. Delivery promises are included in the quote digest; `delivery_date`
and `deliver_by` travel in the purchase intent, and VeriGuard blocks a missing/late promise.
The verified order is also recorded in the wallet timeline. No Pay click or hosted checkout
is needed with the explicit Stripe test autopay profile:

```dotenv
PAYMENT_PROVIDER=stripe
MANDATE_BACKEND=bank_managed
OFFER_LADDER_ENABLED=true
STRIPE_TEST_AUTOPAY_ENABLED=true
OFFER_LADDER_ARRIVAL_SECONDS=0.6
```

Configure `STRIPE_SECRET_KEY=sk_test_...` and the shared `GAIA_AUTHORIZATION_SECRET` locally,
then restart payments, VeriGuard and the agent using their existing run commands. The
autopay flag applies to this payment-service profile's Stripe checkouts; leave it false
for hosted Stripe checkout. Flitt retains its hosted checkout/3-D Secure flow; Offer Ladder
reports automatic payment unavailable when that profile is selected and makes no attempt.
The Stripe test adapter creates and confirms a PaymentIntent with `pm_card_visa`, a stable
idempotency key and the exact authorized amount. Paid is shown only after a separate Stripe
API status lookup verifies the order, authorization, amount and currency. A pending/error
result is never converted into a success. No real funds or physical fulfillment is involved.
[Stripe test PaymentMethods](https://docs.stripe.com/testing?testing-method=payment-methods)
and [PaymentIntent confirmation](https://docs.stripe.com/api/payment_intents/create).

Run the reproducible isolated end-to-end verification with the existing local test credentials:

```powershell
.\.venv\Scripts\python.exe scripts/verify_offer_ladder.py
```

This creates one Stripe sandbox payment, checks that 130 GEL creates no payment order,
rejects duplicate runs, writes a token-redacted `.data/ladder-verify-*/report.json`, and stops
its isolated services (ports 8100, 8103, 8104 and 8110). It uses the local heuristic input
screen to keep the test reproducible; the normal agent's configured screen is unchanged.
For a fresh UI rehearsal, use `--serve-only` and start Vite in another terminal with
`GAIA_DEV_GATEKEEPER_URL=http://127.0.0.1:8100`,
`GAIA_DEV_PAYMENTS_URL=http://127.0.0.1:8110`, and
`GAIA_DEV_AGENT_URL=http://127.0.0.1:8103`. These are development proxy targets only.

The API offers `GET /v1/agent/offer-ladder/catalog` and a newline-delimited JSON stream at
`POST /v1/agent/offer-ladder/run`; see the [request fixture](contracts/fixtures/offer-ladder-request.json).
An interrupted run exposes its stable `ladder-<run_id>` order ID. Reconcile that order via
VeriGuard/payments before starting another purchase; restarting the server is not permission
to retry a payment. Duplicate run IDs are refused for the life of the agent process, while
the payment repository and Stripe idempotency key protect the original order across restarts.

Integration touches Mariam's wallet, Nika's merchant/agent, Beka's delivery policy and shared
quote/intent contracts, and Rohan's opt-in Stripe test adapter. The normal shopping endpoint
continues to make no payment calls; Offer Ladder delegates payment through VeriGuard.

## Who uses it

TBC is the prospective bank customer. A participating merchant supplies a catalog and checkout. An individual or family delegates the purchase. The business hypothesis is that TBC could offer the wallet as a bank service and merchants could pay for verified agent checkout. A pilot would test adoption, completion rates, review workload, and cost per completed order.

The same wallet can support a small business buying IT equipment. For example, a CFO can permit up to 150 GEL per order, three orders per day, and purchases from approved VAT-registered vendors. The test catalog uses clearly labeled sample suppliers and invoice profiles. Show missing evidence to the reviewer and preserve the receipt for the accountant.

## The purchase all five teammates can test

The customer asks in Georgian for **one 1 TB external SSD, with delivery, for at most 150 GEL**. Start with two example offers. One is 135 GEL delivered and meets the specification. The cheaper one has only 512 GB. The agent must explain its choice and reconsider if the stock, specification, or delivered price changes. The prices are fixtures. The team can decide the catalog source later without changing the checkout contract.

| Scenario | Expected behavior | Evidence to keep |
|---|---|---|
| Valid purchase | Select the qualifying drive, authorize the exact quote, and complete Flitt sandbox checkout. | Match the receipt to the order ID, merchant, amount, and GEL currency. |
| Changed quote | A higher delivery charge takes the order over the cap. Pause and show the revised total. The customer can reject it or sign revised terms. | The original authorization cannot pay the revised quote. Rejection produces zero payment calls. |
| Suspicious listing | Screen the merchant response before the shopping model sees it. Quarantine flagged content and continue with a clean offer if available. | Show the decision reason, audit event, and zero payment calls for the blocked offer. |
| Decline or refund | Verify a decline, reconcile a delayed notification, and process a refund through the original provider. A damaged-item report can go to human review with evidence. | Repeated notifications cause one state change. Mark a refund complete only after provider confirmation. |
| Test-token purchase | Create a separate Devnet order priced in test tokens. Pay the merchant, revoke the mandate, then submit another order. | Show the finalized signature, exact merchant credit, and unchanged merchant balance for the rejected order. |

## Responsibilities for five people

Each person leads a component and its evidence for the final demo. Shared contracts and cross-component changes are coordinated with the teammates who consume them. See [AGENTS.md](AGENTS.md) for repository guidance for coding agents.

| Person | Owns | Start independently | Deliver to the team |
|---|---|---|---|
| **Mariam · Person 1** | `apps/wallet/` — Customer request, mandate editor, approval or rejection, revocation, order timeline, and bank audit view. Coordinate integration and demo recording. | Replay sample order events in the UI while the services are being built. | A reviewer can identify the item, merchant, total, reason for review, and effect of each action. One timeline links the request to its receipt or refund. |
| **Nika · Person 2** | `services/agent/` and `services/merchant/` — Georgian tool-calling agent, MCP merchant, catalog tools, quote lookup, and offer selection. | Use two offers, a stub input guard, and a stub wallet. Change stock or capacity and watch the agent replan. | A screened cart with an exact quote, delivered price, expiry, and reason for selection. Pass vendor text through the input screen before sending it to the model. |
| **Beka · Person 3** | `services/gatekeeper/` — VeriGuard policy service, classifier, bank-managed mandates, approvals, budget reservations, and audit events. Coordinate shared decision schemas in `contracts/`. | Feed mandate and quote fixtures to the service. Use a counting payment stub for blocked, expired, changed, and concurrent orders. | An allow, review, or block decision with a reason. Only a valid authorization for that exact quote can reach a payment adapter. Report classifier quality and latency. |
| **Rohan · Person 4** | `services/payments/` — Flitt and Stripe checkout adapters, verified callbacks, status lookup, refunds, and reconciliation. | Use approved sample orders and each provider's test environment. Exercise a decline, duplicate callback, and lost response. | One receipt format for both providers, evidence of a test purchase on each, and verified decline and refund handling. |
| **Ibrahim · Person 5** | `solana/` — Devnet program and client, mandates, revocation, test-token transfers, and receipt verification. | Use a funded test wallet and sample orders. Try an allowed transfer and a rejected transfer after revocation. | Mandate status, verified merchant receipt, and a shared order ID. |

`contracts/` contains shared schemas and fixtures. Keep the root `README.md`, `.env.example`, `pyproject.toml`, and `uv.lock` coordinated across the team.

## First-hour agreement

Create versioned schemas and example messages under `contracts/`. Start with a clean quote, changed quote, flagged listing, and duplicate payment notification. A schema change should include an updated example so the teammate consuming it can test the same commit.

| Message | Producer → consumer | What must agree |
|---|---|---|
| Mandate | Wallet → mandate backend | ID and version, customer or CFO, authorized agent, item constraints, permitted merchant, cap, currency or mint, daily limit, expiry, signature, and revocation state. |
| Screened offer | MCP merchant → input guard → agent | Merchant ID, SKU, attributes, stock, item and delivery prices, currency, quote ID, and expiry. |
| Purchase intent | Agent → VeriGuard | Order ID, mandate version, quote ID and digest, items and quantities, merchant, payment route, and delivered total. Use integer minor units. 135 GEL is 13,500 tetri. |
| Decision | VeriGuard → wallet and adapter | Allow, review, or block, with reason codes. Bind a short-lived, single-use authorization to the approved order, route, amount, and quote digest. |
| Receipt | Payment adapter → ledger → wallet | Order ID, route, provider reference or Devnet signature, amount, currency or mint, status, and timestamp. |

## Architecture and configuration

```mermaid
flowchart LR
  UI[Customer or CFO] -->|Signed mandate or review| G[VeriGuard]
  UI -->|Shopping request| A[Shopping agent]
  M[MCP tech merchant] -->|Untrusted offers| S[Input screen]
  S -->|Screened offers| A
  A -->|Purchase intent| G
  G -->|Check authority| B[Bank-managed or Solana mandate]
  G -->|Bound authorization| P[Selected payment adapter]
  P -->|Verified outcome| L[Order and audit ledger]
  G -->|Decision and reason| L
  L --> UI
```

**Planned environment settings.** Select one payment route per order. Persist the selection so callbacks and refunds use the original route after a configuration change.

| Test profile | `MANDATE_BACKEND` | `PAYMENT_PROVIDER` | Completion evidence |
|---|---|---|---|
| TBC checkout through Flitt | `bank_managed` | `flitt` | Verified GEL sandbox receipt. Flitt is the single Georgian checkout integration. |
| Stripe test checkout | `bank_managed` | `stripe` | Matching payment in the team's Stripe test account. |
| Solana permissions and payment | `solana_devnet` | `solana_devnet` | Program-enforced mandate and finalized credit to the merchant in the specified test mint. |

Reject unsupported combinations at startup. A future card checkout governed by a Solana mandate needs an on-chain reservation followed by provider reconciliation. Keep that combination unavailable until it has its own end-to-end test.

**Provider setup.** Flitt publishes test merchant ID `1549901`, purchase signing key `test`, and cards for approvals, declines, and 3-D Secure. Begin with hosted checkout. Test a customer-consented saved test method for autonomous card execution. If authentication is required, show that step and verify the final status. Use Stripe test mode and Solana Devnet throughout. Keep account-specific keys and wallet signing material outside version control. [Flitt test data](https://docs.flitt.com/api/testing/) · [Flitt GEL checkout](https://docs.flitt.com/api/create-order/) · [Saved-card flow](https://docs.flitt.com/api/create-order-recurring/) · [Stripe testing](https://docs.stripe.com/testing)

**Payment-service handoff.** Rohan's API, environment settings, run instructions, and the short-lived authorization contract are documented in [`services/payments/README.md`](services/payments/README.md). Beka should issue its authorization with the same `GAIA_AUTHORIZATION_SECRET` only after its policy and budget checks pass. Coordinate any shared contract changes before either side edits them.

**Shared development database.** Bank-managed mode uses one SQLite database file at `.data/gaia.sqlite3`, configured by `GAIA_DATABASE_PATH`. Each service owns its tables; services should read or change another component's state through that component's API. SQLite keeps the hackathon setup inexpensive and local. Solana Devnet remains authoritative for on-chain mandates and token transfers.

## Security, recovery and cost

- **Keep money decisions outside the LLM.** Screen vendor text with an injection check. VeriGuard asks Gemini Decision 1 yes/no questions per field (injection aimed at an AI reader, and payment outside the checkout); it returns probabilities and never generates text. Enforce signed merchant, model or SKU, amount, expiry, and frequency constraints independently. The agent receives no provider signing secrets.
- **Bind human consent to the order.** Simulate the relevant AP2 mandate flow and document which fields and signatures are implemented. Show the exact change before requesting revised authority. Recheck the mandate and quote immediately before payment. [AP2 documentation](https://ap2-protocol.org/)
- **Reserve once and reconcile.** Atomically reserve spend and the daily allowance before submission. Concurrent orders cannot both take the last available budget. If a provider times out, keep the order pending and query that provider. A confirmed decline releases the reservation. Verify callback signatures and deduplicate events and refund requests. [Flitt callbacks](https://docs.flitt.com/api/callbacks/) · [Order status](https://docs.flitt.com/api/order-status/) · [Reversal status](https://docs.flitt.com/api/get-reversal-status/)
- **Enforce Devnet rules at transfer time.** Check current mandate, executor, expiry, merchant, mint, amount, and unused order ID. Update the allowance and transfer tokens in one transaction. Confirm the recipient's exact credit. Keep private customer and invoice data off-chain, retain the full audit record in the application, and publish only opaque audit commitments. [Solana transactions](https://solana.com/developers/docs/core/transactions)
- **Measure cost alongside quality.** Use one transactional database in bank-managed mode, run input checks on CPU, bound model tool calls, and refresh the final quote. Evaluate the classifier on held-out Georgian and English examples grouped by source. Report precision, recall, false blocks, sample counts, and p95 latency. Record model calls and tokens per successful order, review effort, duplicate charges, and refund completion. Use measured usage to estimate cost per 1,000 successful orders, with gateway fees listed separately.

## Two-day delivery plan

| Checkpoint | Team deliverable |
|---|---|
| **Day 1 · First hour** | Claim owners, freeze schemas and fixtures, and agree on the first integration time. In parallel, confirm Flitt checkout, Stripe test access, and a funded Devnet wallet and deployment path. |
| **Day 1 · First half** | Each owner passes the independent test in their row. Connect the agent to the real input screen. Give the UI example decisions and receipts. |
| **Day 1 · Second half** | Follow one Georgian request through to a verified Flitt receipt. Independently demonstrate a program-controlled Devnet purchase. Save both traces. |
| **Day 2 · First half** | Connect Stripe, human review, and revocation. Run declined, duplicate, concurrent, pending, and refund cases. Collect the classifier and cost measurements. |
| **Day 2 · Final block** | Run the integrated test flow from a fresh checkout. Add verified setup and run commands, model and library versions, and a sandbox-versus-offline-replay inventory. Record the two-minute video and rehearse the ten-minute final, including failure recovery. |

**Definition of done.** A teammate can reproduce all three claimed profiles from the README, verify the receipts, and show a blocked attempt with zero payment calls. The video opens with the tech-shop request, follows the guarded GEL purchase, and closes with Devnet payment and revocation. Keep the Stripe, approval, and refund flows available for the live final. Before submission, the team needs the public repository and video required by the hackathon. Document any unverified capability beside the working demo evidence.
