# Mariam · Wallet experience

Own the customer and reviewer experience. Replay sample order events in the UI while the services are being built. Show a customer request, mandate limits, a changed quote awaiting review, approval and rejection, revocation, order status, receipt, and audit timeline. Coordinate integration and demo preparation.

## Stack

Vite + React + TypeScript + Tailwind. White background, TBC blue primary (`tbc-600`), Solana purple accent (`solana-purple`) reserved for Solana-related states.

## Run

Requires Node 20+ (tested on 22).

```powershell
cd apps\wallet
npm install
npm run dev
```

Open `http://localhost:5173`.

Use the header dropdown to switch between **English** and **ქართული**. The
wallet remembers the language in the current browser.

Other scripts:
- `npm run typecheck` — TypeScript project build with no emit.
- `npm run build` — production bundle in `dist/`.
- `npm run preview` — serve the production build locally.

## What the UI does today

- Replays the two fixtures from `contracts/fixtures/` (`ssd-clean-order.json`, `ssd-changed-quote.json`) via a small in-memory store. No network calls.
- **Request** — the Georgian + English customer brief with the 150 GEL cap.
- **Mandate** — read-only fields with a revoke/restore action that stamps the audit log on non-final orders.
- **Review** — side-by-side original vs. revised quote with `order_over_limit` reason code, approve or reject buttons. Reject makes zero payment calls.
- **Timeline** — per-order audit, "Simulate Flitt receipt" to advance an authorized order to `paid`, and a refund action.
- **Audit** — bank-reviewer table across all orders with payment-call count and blocked/rejected count.

Amounts are rendered from integer tetri (`formatMinor` in `src/money.ts`).

## Verify

- `npm run typecheck` is clean.
- `npm run build` produces `dist/` without errors.
- Switch to **ქართული** and open each wallet tab. Reload to check that the
  selection persists, then switch back to **English**.
- In the dev server:
  1. The request card shows the Georgian text and the 150 GEL cap.
  2. Selecting `order-demo-002` (the changed-quote fixture) and opening **Review** shows the amber warning, 130 → 160 GEL diff, and `order_over_limit` reason code.
  3. Rejecting leaves "Payment calls recorded = 0" in the **Audit** tab.
  4. Selecting `order-demo-001` and simulating the Flitt receipt in **Timeline** adds a receipt card and increments the audit count to 1.
  5. Revoking the mandate (top right of **Mandate**) appends a `mandate_revoked` audit entry on the non-final order.

## Gatekeeper API integration

The wallet talks to Beka's gatekeeper via a Vite dev proxy — the browser calls `/api/*` and Vite forwards to `http://127.0.0.1:8000`. Start the gatekeeper in another terminal from the repo root:

```powershell
uv run uvicorn services.gatekeeper.main:app --reload
```

Wired today:
- **Header gatekeeper chip** — polls `GET /health` + `GET /v1/profile` every 5s. Shows `gatekeeper · bank_managed · flitt` when up, `offline` (with error in tooltip) when down.
- **Review panel → "Re-check with VeriGuard"** button — POSTs the current `{mandate, intent}` to `/v1/evaluations` and overwrites the local decision with the real outcome + reason codes, and appends a `live_decision_<outcome>` audit entry.

Both calls use the typed client in [src/api.ts](src/api.ts). The hook [src/useGatekeeper.ts](src/useGatekeeper.ts) handles the polling and offline state. The store action `applyLiveDecision` records the result.

For a built deploy, set `VITE_API_BASE` (e.g. `https://gatekeeper.example/`) and `/api` is bypassed.

## Integration seams

This UI consumes four shapes. It will swap the fixture loader for real sources as teammates ship:

| Shape | Source today | Source once wired |
|---|---|---|
| `Mandate` | `contracts/fixtures/ssd-*.json` | Bank-managed mandate backend (Beka) and Solana program (Ibrahim). |
| `PurchaseIntent` / quote changes | Same fixtures | Shopping agent output (Nika) via gatekeeper envelope. |
| `Decision` | Hand-authored in `src/fixtures.ts`, replaceable via "Re-check with VeriGuard" | Gatekeeper `POST /v1/evaluations` response (Beka). |
| `Receipt` | Synthesized in `src/store.ts` on "Simulate Flitt receipt" | Payment adapter callbacks (Rohan). |

The TypeScript mirror of the shared schema lives in `src/types.ts`. Keep it aligned with `contracts/purchase-intent.schema.json` on every schema change.

## Not yet done

- No real event feed — the store is in-memory and resets on reload.
- No Solana mandate flow (waiting on Ibrahim's shapes).
- No tests. Add them once the integration shape stabilises.
