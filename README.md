# GAIA Agent Wallet

GAIA is a two-day hackathon project for delegated shopping at Georgian tech shops. A customer tells an agent what to buy and how much to spend. The agent compares offers. An independent service called **VeriGuard** checks the proposed purchase before a payment adapter can act. The customer can review an exception, revoke permission, and follow an order through payment or refund.

**Project status:** Initial scaffold. The shared order contract, example SSD orders, environment profile validation, and deterministic VeriGuard evaluation endpoint are in place. Payment adapters, persistent mandates, trained classifier, wallet UI, shopping agent, and Solana program are still to be built.

## Run the starter gatekeeper

Requirements: Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```powershell
Copy-Item .env.example .env
uv sync
uv run uvicorn services.gatekeeper.main:app --reload
```

Open `http://127.0.0.1:8000/docs` to inspect the API. `GET /health` checks that it is running. `GET /v1/profile` reports the selected demo profile. Send the clean fixture to `POST /v1/evaluations` to see an `allow` policy result. Send the changed-quote fixture to see `review` with `order_over_limit`.

This endpoint evaluates example data only. Its `allow` outcome does not issue payment authority, reserve a budget, or submit a checkout.

## Who uses it

TBC is the prospective bank customer. A participating merchant supplies a catalog and checkout. An individual or family delegates the purchase. The business hypothesis is that TBC could offer the wallet as a bank service and merchants could pay for verified agent checkout. A pilot would test adoption, completion rates, review workload, and cost per completed order.

The same wallet can support a small business buying IT equipment. For example, a CFO can permit up to 150 GEL per order, three orders per day, and purchases from approved VAT-registered vendors. Use labeled sample merchant and invoice records for the demo. Show missing evidence to the reviewer and preserve the receipt for the accountant.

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

Each person owns a component, its tests, and the evidence for their part of the final demo. The folder names below are proposed locations for the first implementation commits.

| Person | Owns | Start independently | Deliver to the team |
|---|---|---|---|
| **1 · Wallet UI, integration and demo** | Customer request, mandate editor, approval or rejection, revocation, order timeline, and bank audit view in `apps/wallet/`. Coordinate integration, README updates, and recording. | Replay sample order events in the UI while the services are being built. | A reviewer can identify the item, merchant, total, reason for review, and effect of each action. One timeline links the request to its receipt or refund. |
| **2 · Shopping agent and merchant** | Georgian tool-calling agent in `services/agent/` and a separate Model Context Protocol (MCP) merchant in `services/merchant/`. Own catalog tools, quote lookup, and selection. | Use two offers, a stub input guard, and a stub wallet. Change the stock or capacity and watch the agent replan. | A screened, structured cart with an exact quote, delivered price, expiry, and reason for selection. Connect the real input guard before sending merchant text to the model. |
| **3 · VeriGuard, mandates and security ML** | Independent FastAPI gatekeeper in `services/gatekeeper/`. Own the classifier, bank-managed signed mandates, approval, budget reservations, and audit events. Coordinate shared decision schemas. | Feed signed mandate and quote fixtures to the service. Use a counting payment stub for blocked, expired, changed, and concurrent orders. | An allow, review, or block decision with a reason. Only a valid, unexpired authorization for that exact quote reaches a payment adapter. Report classifier quality and latency. |
| **4 · Flitt and Stripe payments** | Both card adapters in `services/payments/`. Own checkout, test authentication, verified callbacks, status lookup, refunds, and reconciliation. | Use an approved order fixture and each provider's test environment. Exercise a decline, duplicate callback, and lost response. | One receipt format for both providers, evidence of a test purchase on each, and verified decline and refund handling. |
| **5 · Solana permissions and payments** | Devnet program and client in `solana/`. Own signed mandates, revocation, program-controlled token vault, test mint, transfers, and receipt verification. | Use a funded test wallet, a test merchant, and sample orders. Try an allowed transfer, an over-limit transfer, and an order after revocation. | One verified transfer and proof the rejected orders moved no tokens. Provide the mandate status and receipt through the shared interface. |

Current assignments: Mariam owns Person 1, Nika owns Person 2, Beka owns Person 3, Rohan owns Person 4, and Ibrahim owns Person 5.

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

| Demo profile | `MANDATE_BACKEND` | `PAYMENT_PROVIDER` | Completion evidence |
|---|---|---|---|
| TBC checkout through Flitt | `bank_managed` | `flitt` | Verified GEL sandbox receipt. Flitt is the single Georgian checkout integration. |
| Stripe test checkout | `bank_managed` | `stripe` | Matching payment in the team's Stripe test account. |
| Solana permissions and payment | `solana_devnet` | `solana_devnet` | Program-enforced mandate and finalized credit to the merchant in the specified test mint. |

Reject unsupported combinations at startup. A future card checkout governed by a Solana mandate needs an on-chain reservation followed by provider reconciliation. Keep that combination unavailable until it has its own end-to-end test.

**Provider setup.** Flitt publishes test merchant ID `1549901`, purchase signing key `test`, and cards for approvals, declines, and 3-D Secure. Begin with hosted checkout. Test a customer-consented saved test method for autonomous card execution. If authentication is required, show that step and verify the final status. Use Stripe test mode and Solana Devnet throughout. Keep account-specific keys and wallet signing material outside version control. [Flitt test data](https://docs.flitt.com/api/testing/) · [Flitt GEL checkout](https://docs.flitt.com/api/create-order/) · [Saved-card flow](https://docs.flitt.com/api/create-order-recurring/) · [Stripe testing](https://docs.stripe.com/testing)

## Security, recovery and cost

- **Keep money decisions outside the LLM.** Train a linear SVM using word and character TF-IDF features to screen vendor text on CPU. Enforce signed merchant, model or SKU, amount, expiry, and frequency constraints independently. The agent receives no provider signing secrets.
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
| **Day 2 · Final block** | Run the demo from a fresh checkout. Add verified setup and run commands, model and library versions, and a real-versus-simulated inventory. Record the two-minute video and rehearse the ten-minute final, including failure recovery. |

**Definition of done.** A teammate can reproduce all three claimed profiles from the README, verify the receipts, and show a blocked attempt with zero payment calls. The video opens with the tech-shop request, follows the guarded GEL purchase, and closes with Devnet payment and revocation. Keep the Stripe, approval, and refund flows available for the live final. Before submission, the team needs the public repository and video required by the hackathon. Document any unverified capability beside the working demo evidence.
