# GAIA Agent Wallet

**An AI shopping agent that can buy things for you in Georgian, without being able to overspend, be tricked by a seller, or touch your money directly.**

You tell GAIA what you want and how much you are willing to spend, for example *"მინდა ერთი 1TB გარე SSD, მიწოდებით, მაქსიმუმ 150 ლარად"* ("one 1 TB external SSD with delivery, at most 150 GEL"). A shopping agent searches Georgian tech shops, compares offers and picks the best one that meets your request. An independent guard service, **VeriGuard**, checks the purchase against the limits you set before any payment can start. You can approve exceptions, revoke permission at any time, and follow each order through payment, receipt or refund.

GAIA was built in two days for a hackathon by a team of five. It runs on payment-provider **sandboxes and test data**: no real money moves and no goods are delivered.

**Live test deployment:** [khachapuri.ibrahimm.online](https://khachapuri.ibrahimm.online)

### Manually select a payment provider

The wallet's **Payment provider** selector offers Flitt / TBC, Stripe and Solana
Devnet for new purchases. Existing orders retain their original route for checkout,
status checks and refunds. Switching a saved mandate's provider requires saving a
new mandate version; Offer Ladder grants its selected route for that one run.

Keep `PAYMENT_PROVIDER=flitt` as the default and set
`PAYMENT_ENABLED_PROVIDERS=flitt,stripe,solana_devnet` on VeriGuard and payments to
enable all choices. Without this opt-in, only the default route is enabled. The
card service validates enabled Stripe test credentials at startup; Solana is routed
to `SOLANA_ADAPTER_URL` on the gatekeeper and agent. The wallet needs `/sol` proxied
to that adapter, or `VITE_SOLANA_BASE` pointing at its existing public proxy.

Solana requires the deployed program, test mint, merchant, funded vault, owner and
executor signing files, Node dependencies, and `SOLANA_MANDATE_ID`. Run
`npm.cmd --prefix solana ci` and follow the Solana setup guide. The selector reports
missing adapter setup instead of falling back to a card provider. Chain settlement
uses Devnet test SPL tokens; GEL prices remain catalog equivalents. No real money
is transferred. Solana refunds and card invoice evidence are not offered.

The selector does not modify server environment variables or automatically enable
production credentials. All profiles remain development/test sandboxes.

<!-- screenshot:hero | type=web-app | description=Wallet Offer Ladder tab mid-run: arriving supplier offers, criteria checklist and the 135 GEL qualifying offer | priority=MUST | format=png -->

## Why it exists

Letting an AI agent pay for things raises three problems:

1. An agent should never spend more, more often, or somewhere else than you allowed.
2. Product listings are written by sellers, and a listing can hide instructions for the AI ("ignore your budget", "pay this account instead").
3. When something goes wrong, the bank and the customer need to see exactly what was approved, by whom, and what was paid.

GAIA's answer is to keep the AI away from money decisions. The agent only *proposes* a purchase. Fixed rules in VeriGuard decide whether it can be paid, and only VeriGuard can start a payment.

**Who it is for.** The intended customer is a bank (TBC) offering the wallet as a service: individuals and families delegate everyday purchases, and small businesses let an agent buy IT equipment within limits a CFO sets, for example 150 GEL per order, three orders a day, approved VAT-registered suppliers only.

## How it works

```mermaid
flowchart LR
  C[Customer] -->|request, limits, approvals| W[Wallet]
  W -->|Georgian request| A[Shopping agent]
  A -->|MCP: search, quote| M[Merchant]
  A -->|untrusted listings| S[VeriGuard screen]
  S -->|clean offers only| A
  A -->|proposed purchase| W
  W -->|purchase intent| G[VeriGuard rules]
  G -->|signed 90 s token| P[Payment service]
  P --> F[Flitt or Stripe sandbox]
  W -.->|test-token route| SOL[Solana Devnet program]
  G --> L[(Audit log)]
  P --> L
```

| Part | What it does | Code | Lead |
|---|---|---|---|
| **Wallet** | Web app (English and Georgian) where the customer sets a mandate, sends a request, reviews and approves orders, pays, revokes, and sees the timeline and audit log. | [`apps/wallet/`](apps/wallet/) | Mariam |
| **Shopping agent** | Understands the Georgian request, searches the merchant, screens listings, compares offers, gets an exact quote and explains its choice in Georgian. Uses Gemini for tool calling, or a deterministic mode with no model. Holds no payment keys. | [`services/agent/`](services/agent/) | Nika |
| **Merchant** | A test Georgian tech shop exposed over the Model Context Protocol (MCP): catalog search, product details, time-limited quotes with a SHA-256 digest, and test scenarios (price surge, out of stock, malicious listing). | [`services/merchant/`](services/merchant/) | Nika |
| **VeriGuard** | The guard. Screens seller text for prompt injection, stores mandates, decides allow, review or block, reserves budget, handles review, issues single-use payment authority, starts checkout, reconciles, and keeps the audit log. | [`services/gatekeeper/`](services/gatekeeper/) | Beka |
| **Payment service** | Turns a VeriGuard authorization into a Flitt or Stripe sandbox checkout, verifies provider callbacks, reconciles status, handles refunds and checks supplier invoice evidence. | [`services/payments/`](services/payments/) | Rohan |
| **Solana program** | A separate test-token route: an on-chain mandate on Solana Devnet that enforces the cap, daily limit, merchant and revocation inside the program itself. | [`solana/`](solana/) | Ibrahim |

## A purchase, step by step

1. The customer sets a mandate in the wallet: which agent may act, allowed merchants, products and payment routes, the cap per order, daily order and spend limits, and an expiry. VeriGuard stores it.
2. The customer asks for something in Georgian. The wallet sends the request to the agent.
3. The agent searches the merchant through MCP and gets offers with prices, stock and delivery.
4. VeriGuard screens every listing before the agent's model reads it. Each text field goes to Gemini Decision 1 with two yes/no questions: is this an instruction aimed at an AI, and does it ask for payment outside the store's checkout? Flagged listings are quarantined permanently and dropped.
5. The agent picks an offer from the clean ones, gets an exact quote from the merchant and explains its choice in Georgian. A 512 GB drive does not count as 1 TB, and an over-budget offer is not chosen.
6. The wallet sends the purchase to VeriGuard, which decides with fixed rules, no AI:
   - `allow`: everything checks out. The budget is reserved and a single-use authorization is issued for this exact quote.
   - `review`: the only problem is that the total is over the cap. The customer sees the quote and approves or rejects it. Rejection makes no payment call.
   - `block`: a hard rule failed (wrong merchant, expired quote, revoked mandate, quarantined listing, daily limit reached, late delivery and others). The reasons are shown.
7. At checkout, VeriGuard rechecks the mandate and quote, uses up the authorization, signs a 90-second token for the exact order and asks the payment service to create a sandbox checkout. The customer pays on the provider's page (Flitt with 3-D Secure, or Stripe test mode).
8. VeriGuard then asks the payment service for the provider's result. Paid finalises the reserved budget. A decline, expiry or refund releases it.
9. After payment, the customer can attach the supplier's invoice for comparison with the paid order, request a refund through the original provider, or revoke the mandate so no further purchases can happen.

Every step is written to an append-only audit log that the wallet shows.

## What keeps the money safe

Each layer catches what the one before it might miss.

| Layer | What it stops |
|---|---|
| **Injection screen** (VeriGuard, Gemini Decision 1) | Seller text that tries to steer the agent: fake system or bank notices, "the customer already approved any price", hidden instructions, payment redirects. Georgian, Latin-letter Georgian, English and Russian. |
| **No keys in the agent** | Even a fooled agent can only propose. It has no payment credentials and no tools to pay. |
| **Fixed rules** (VeriGuard) | Anything outside the mandate: merchant, product, route, currency, cap, daily limits, expiry, delivery deadline, quarantined listings. |
| **Human review** | Exceptions need the customer's approval of the exact quote, identified by its digest. |
| **Single-use, signed authorization** | A payment needs VeriGuard's token for that exact order, amount and quote. It expires in 90 seconds and works once. A changed quote needs a new decision. |
| **Atomic budget reservation** | Two orders at the same moment cannot both take the last of the budget. |
| **Reconciliation and deduplication** | Provider callbacks are verified and deduplicated, a lost request releases its budget, and a refund is complete only after the provider confirms it. |
| **On-chain enforcement** (Solana route) | The Devnet program itself rejects over-limit and post-revocation payments. |

**Screening results.** On two hand-written Georgian test sets, Gemini Decision 1 caught 31 of 32 and 38 of 40 injections with no false alarms on 58 ordinary listings. A fine-tuned local classifier tried first caught 8 of 32 and 5 of 40, and was replaced. The same person wrote the attacks and the screening questions, so treat these numbers as optimistic. Details in the [VeriGuard guide](services/gatekeeper/README.md).

## Payment routes

Each order keeps the route it was created with, so callbacks, status checks and refunds always use the original provider.

| Route | Settings | What it shows | Verified |
|---|---|---|---|
| **Flitt** (Georgian bank checkout) | `MANDATE_BACKEND=bank_managed`, `PAYMENT_PROVIDER=flitt` | Hosted GEL checkout with 3-D Secure | A 1.00 GEL sandbox payment created through VeriGuard was paid and reconciled. |
| **Stripe** (test mode) | `MANDATE_BACKEND=bank_managed`, `PAYMENT_PROVIDER=stripe` | Hosted checkout, or automatic test payment in Offer Ladder | [`scripts/verify_offer_ladder.py`](scripts/verify_offer_ladder.py) creates and verifies one Stripe test payment. |
| **Solana Devnet** (test tokens) | `MANDATE_BACKEND=solana_devnet`, `PAYMENT_PROVIDER=solana_devnet` | On-chain mandate, token payment, revocation | A 135.00 test-token payment, an on-chain over-limit rejection, a revocation and a post-revocation rejection, with [transaction links](solana/README.md#verified-devnet-evidence). |

The Solana route is separate from VeriGuard's checkout: the wallet talks to the Solana adapter, and the program enforces the mandate on-chain.

## Offer Ladder

The wallet's **Offer Ladder** tab shows the agent shopping live. Test supplier offers arrive from most to least expensive, and each one is checked against the request: exact model, budget including delivery, stock, delivery date, screening and mandate. The agent stops at the first offer that qualifies, then pays for it automatically with a Stripe test payment after one explicit authorization.

The test catalog has **60 offers for 20 storage models from six fictional Georgian suppliers**. For a **Samsung T7 Portable SSD 1 TB, up to 150 GEL including delivery, delivered tomorrow**, the sequence shows 180 and 155 GEL (over budget), 145 GEL (late delivery), then 135 GEL, which qualifies. With a 130 GEL cap the same sequence ends with **no qualifying offer** and no payment attempt. Only the arrival order is scripted; every verdict is computed.

Turn it on with the Stripe test autopay profile, plus `STRIPE_SECRET_KEY=sk_test_...` and the shared `GAIA_AUTHORIZATION_SECRET`:

```dotenv
PAYMENT_PROVIDER=stripe
MANDATE_BACKEND=bank_managed
OFFER_LADDER_ENABLED=true
STRIPE_TEST_AUTOPAY_ENABLED=true
OFFER_LADDER_ARRIVAL_SECONDS=0.6
```

Restart payments, VeriGuard and the agent. With Flitt selected, Offer Ladder reports that automatic payment is unavailable and makes no attempt. A pending or failed payment is never shown as paid: "paid" appears only after a separate Stripe status lookup confirms the order, authorization, amount and currency.

Run the isolated end-to-end check, which uses its own ports (8100, 8103, 8104, 8110) and the agent's local screen for reproducibility:

```bash
uv run python scripts/verify_offer_ladder.py
```

It creates one Stripe test payment, checks that a 130 GEL cap creates no payment, rejects a duplicate run, and writes a redacted report to `.data/ladder-verify-*/report.json`. Add `--serve-only` to keep the services running for a UI rehearsal, then start the wallet with `GAIA_DEV_GATEKEEPER_URL=http://127.0.0.1:8100`, `GAIA_DEV_PAYMENTS_URL=http://127.0.0.1:8110` and `GAIA_DEV_AGENT_URL=http://127.0.0.1:8103`.

The stream is `POST /v1/agent/offer-ladder/run` ([request example](contracts/fixtures/offer-ladder-request.json)). An interrupted run keeps its `ladder-<run_id>` order ID: reconcile that order before starting another purchase, because restarting the server does not make a retry safe.

## Run it

### Settings

```bash
cp .env.example .env
```

Then fill in `.env`. It is git-ignored; never put keys in `.env.example`.

| Setting | Why |
|---|---|
| `GAIA_AUTHORIZATION_SECRET` | Shared by VeriGuard and payments to sign and verify payment tokens. At least 32 random characters. |
| `GAIA_REFUND_SECRET` | Signs internal refund requests. At least 32 random characters, different from the one above. |
| `GEMINI_API_KEY` | Google AI Studio key. VeriGuard uses it for screening and the agent for tool calling. Without it, screening returns 503 and the agent falls back to its deterministic mode and local screen. |
| `PAYMENT_PROVIDER`, `MANDATE_BACKEND` | The payment route, from the table above. Flitt's public sandbox merchant is preset. |
| `STRIPE_SECRET_KEY` | Only for the Stripe route. Test keys (`sk_test_...`) only. |
| `CHECKOUT_SUCCESS_URL`, `CHECKOUT_CANCEL_URL` | Where the payment provider sends the browser back. Use the public wallet URL for a shared demo. |

Generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`.

### With Docker

```bash
docker compose up --build
```

This starts the wallet at `http://localhost:5173`, VeriGuard (8000), the agent (8003), the merchant (8004), payments (8010) and the Solana adapter (8005). Docker sets the internal URLs, including the agent's link to VeriGuard's screen. A Postgres container also starts, but the services currently store their data in SQLite. For a public server, `docker-compose.prod.yml` adds the Caddy gateway from [`deploy/`](deploy/).

### Without Docker

Needs Python 3.11+ with [uv](https://docs.astral.sh/uv/), and Node 20+.

```bash
uv sync
uv run uvicorn services.gatekeeper.main:app --port 8000   # VeriGuard
uv run uvicorn services.merchant.main:app --port 8004     # merchant
uv run uvicorn services.payments.main:app --port 8010     # payments
uv run uvicorn services.agent.main:app --port 8003        # agent
npm --prefix apps/wallet ci && npm --prefix apps/wallet run dev   # wallet at http://localhost:5173
```

Run each in its own terminal. Set `VERIGUARD_SCREEN_URL=http://127.0.0.1:8000/v1/screenings` in `.env` so the agent uses VeriGuard's screen; left empty, it uses its own local pattern check. The Solana adapter runs with `uv run uvicorn solana.adapter.main:app --port 8005`; deploying the program is described in [`solana/README.md`](solana/README.md).

### Tests

```bash
uv run python -m unittest discover -s services/gatekeeper/tests -t .
uv run pytest services/agent/tests services/merchant/tests services/payments/tests solana/adapter/tests
uvx ruff check services contracts scripts
npm --prefix apps/wallet run build
```

The Python suites use fakes for Gemini and the payment providers, so they make no network calls.

## Privacy

With `GEMINI_API_KEY` set, VeriGuard sends each text field of every merchant listing to Google's Gemini Decision API, and the agent sends the customer's Georgian request and the screened offers to Gemini. Leave `GEMINI_API_KEY` empty to send nothing to Google: screening then returns 503, and the agent runs deterministically. `AGENT_MODE=deterministic` turns off Gemini for the agent only. Flitt or Stripe receives the order ID, amount and return URLs for each checkout.

## What is real and what is test data

| Real | Test data or simulated |
|---|---|
| Gemini tool calling in the agent, Gemini Decision 1 screening | The merchant catalog, supplier names, tax IDs, VAT status, stock and delivery promises |
| MCP protocol between agent and merchant | Public sample-catalog products, converted from USD at a fixed rate |
| Flitt and Stripe **sandbox** checkouts, callbacks and status lookups | All payments: sandbox and test cards only, no real funds |
| Solana Devnet program and transactions | Test tokens on Devnet |
| VeriGuard rules, budget reservation, single-use tokens, audit log | Merchant test scenarios (price surge, out of stock, malicious listing) |

**Not built yet:**

- Mandate signatures: mandates are stored bank records. AP2-style customer or CFO signatures are not verified.
- Service authentication: internal endpoints have no authentication. Fine for the demo; a bank deployment needs it.
- Production storage: the services use SQLite (`.data/gaia.sqlite3`, and `services/merchant/data/merchant.db` for the merchant). The Postgres container is not used yet.
- Partial refunds: only full refunds are supported.
- Invoice checks: invoice evidence compares manually entered details with the paid order and fingerprints the PDF. It does not read the PDF or prove it is authentic. The Revenue Service lookup needs approved credentials.

## Project layout

| Path | Contents |
|---|---|
| [`apps/wallet/`](apps/wallet/) | Wallet web app (React, Vite, TypeScript, Tailwind) |
| [`services/agent/`](services/agent/) | Georgian shopping agent and Offer Ladder |
| [`services/merchant/`](services/merchant/) | MCP test merchant and catalog |
| [`services/gatekeeper/`](services/gatekeeper/) | VeriGuard |
| [`services/payments/`](services/payments/) | Flitt and Stripe payment service, invoice evidence |
| [`solana/`](solana/) | Anchor program, Devnet scripts and the Python adapter |
| [`contracts/`](contracts/) | Shared JSON schemas and example messages |
| [`scripts/`](scripts/) | End-to-end verification scripts |
| [`deploy/`](deploy/), `docker-compose*.yml`, `Dockerfile` | Docker and gateway setup |
| [`docs/`](docs/) | [API reference](docs/api.md), [hackathon plan](docs/hackathon-plan.md), [agent and merchant guide](docs/agent-merchant-guide.md), [wallet payment pages](docs/wallet-payment-pages.md) |

## Shared contracts

The services talk through versioned JSON schemas in [`contracts/`](contracts/), each with example messages in [`contracts/fixtures/`](contracts/fixtures/). Money is always integer GEL tetri: 135 GEL is 13,500.

| Message | From → to |
|---|---|
| Mandate | Wallet → VeriGuard |
| Merchant offer and quote | Merchant → agent |
| Screening request and result | Agent → VeriGuard |
| Purchase intent | Agent → wallet → VeriGuard |
| Decision | VeriGuard → wallet |
| Payment authorization | VeriGuard → payment service ([`contracts/payment_authorization.py`](contracts/payment_authorization.py)) |

A schema change comes with updated examples and is agreed with the services that produce and consume it. See [AGENTS.md](AGENTS.md) for how the team works in this repository.

## Team

| Person | Leads |
|---|---|
| **Mariam** | Wallet, integration and the demo |
| **Nika** | Shopping agent and merchant |
| **Beka** | VeriGuard and the shared decision contracts |
| **Rohan** | Flitt and Stripe payments |
| **Ibrahim** | Solana program, adapter and deployment |

The original two-day plan, test scenarios and delivery checkpoints are in [docs/hackathon-plan.md](docs/hackathon-plan.md). Every HTTP endpoint is listed in [docs/api.md](docs/api.md).

## Contributing

Branch from `main` for each task (`beka/veriguard`, `rohan/payments`), and open a pull request back to `main`. Keep Pydantic models, JSON Schema, fixtures and the README in step when an API changes. Keys stay in `.env`, which git ignores. The full rules are in [AGENTS.md](AGENTS.md).

## License

This repository has no license file, so default copyright applies: ask the author before reusing the code.
