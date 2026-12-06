# Mariam · Wallet experience

The customer-facing wallet in GAIA: grant a spending mandate, review an agent's order against it, and follow the payment and refund without the browser ever holding the authorization token.

[![React](https://img.shields.io/badge/react-18-61dafb?style=flat-square)](https://react.dev/)
[![Vite](https://img.shields.io/badge/vite-5-646cff?style=flat-square)](https://vitejs.dev/)
[![TypeScript](https://img.shields.io/badge/typescript-5-3178c6?style=flat-square)](https://www.typescriptlang.org/)
[![Tailwind](https://img.shields.io/badge/tailwind-3-38bdf8?style=flat-square)](https://tailwindcss.com/)
[![Stack](https://img.shields.io/badge/stack-GAIA%20%C2%B7%20Solana-14f195?style=flat-square)](../../README.md)
[![Status](https://img.shields.io/badge/status-hackathon%20demo-f59e0b?style=flat-square)](#demo-and-verification-checklist)

**Jump to:** [Run the wallet](#run-the-wallet) · [Sandbox](#run-the-bank-managed-sandbox) · [Demo checklist](#demo-and-verification-checklist) · [Flow](#how-the-wallet-flows)

```powershell
npm.cmd --prefix apps/wallet ci
npm.cmd --prefix apps/wallet run dev
```

> [!NOTE]
> Replay mode starts with the sample SSD orders. A dry-run VeriGuard decision carries no payment authority.

## How the wallet flows

```mermaid
flowchart LR
    M[Mandate] --> R[Request]
    R --> V[Review]
    V --> C[Checkout]
    C --> T[Timeline]
    T --> A[Audit]
```

The header switches between English and Georgian and remembers that preference in the browser.

## Run the wallet

Use Node 20+ and run from the repository root.

```powershell
npm.cmd --prefix apps/wallet ci
npm.cmd --prefix apps/wallet run dev
```

Open http://localhost:5173. The wallet starts in integrated test mode by default and expects VeriGuard, payments, the MCP merchant, and the shopping agent to be running. It uses test supplier profiles and the selected provider's sandbox. To explicitly open the offline replay, set `$env:VITE_WALLET_MODE = 'offline-replay'` before starting Vite; that mode uses example orders and local decision/receipt records and never calls a payment provider. Offline records are clearly labeled and do not count as checkout attempts or paid orders.

## Run the integrated test flow

An empty integrated wallet displays the two built-in SSD example orders (135 GEL and
the revised 160 GEL quote). A banner identifies them as read-only test examples;
they are not recovered backend payment history and cannot be reviewed, rechecked or
paid through the sandbox. Existing nonempty browser order lists are preserved. New
shopping requests continue through the agent, VeriGuard and the provider sandbox.

The **Offer Ladder** tab adds a streamed comparison of the 60-offer storage test catalog,
an explicit one-order mandate, automatic Stripe test payment, and a verified receipt in
the existing timeline. See [Offer Ladder setup](../../README.md#offer-ladder) for opt-in
server settings and the isolated verification command. Leaving the autopay setting off
preserves hosted checkout. At a 130 GEL cap the seeded sequence ends with no qualifying
offer and zero payment attempts. Supplier details and delivery promises are test data.

The live view separates buyer criteria from price movement. Each arriving quote updates
the criteria checklist and all-in price chart; tap an earlier supplier card to inspect
its checks. The last run's budget stays attached to its evidence when editing the next
request. Reduced-motion preferences disable animations. Open `/?tab=offerLadder` to go
straight to the display.

Wallet tabs, including automatic navigation after a request and links from Bank Audit,
share the same URL navigation and support browser Back/Forward. Once opened, Offer
Ladder stays mounted when visiting another wallet tab: the quote stream, run budget,
and one-purchase lock remain active. This retains the run within the current wallet
page; a full reload or leaving the wallet still ends that in-memory display.

An authorized request offers **Continue to checkout** in Review, which opens Timeline
without starting a payment. Checkout return pages offer **Refresh from payments** to
recheck a delayed provider confirmation or recover from a temporary status error. The
return URL itself never confirms payment; a pending result remains unconfirmed until
the payment service reports otherwise.

1. Set up the Python environment from the root lockfile with `uv sync --locked`. Follow the [VeriGuard setup](../../services/gatekeeper/README.md) and [payments setup](../../services/payments/README.md). Use a separate sandbox database, a shared local authorization secret, and Flitt’s published test credentials.
2. Start VeriGuard on port 8000, payments on port 8010, the [MCP merchant](../../services/merchant/README.md) on port 8004, and the [shopping agent](../../services/agent/README.md) on port 8003. For a reproducible zero-LLM-cost run, set `$env:AGENT_MODE = 'deterministic'` before starting the agent. Set `GEMINI_API_KEY` locally only if you intend to use live Gemini mode. The agent screens merchant text, selects a quote, and performs a non-authorizing VeriGuard evaluation; VeriGuard’s wallet decision remains the authority check. The agent never calls payments.
3. For local hosted checkout, set the payment return URLs to `http://localhost:5173/checkout/success` and `http://localhost:5173/checkout/cancel`. Open the wallet with that same host so it can recover the order from browser session storage.
4. Start Vite with its default integrated test mode.

   ```powershell
   npm.cmd --prefix apps/wallet run dev
   ```

5. Open http://localhost:5173. The wallet uses the sandbox route reported by VeriGuard. Start with **Mandate**, save the test grant, then submit a request.

The request form sends the customer’s wording through the shopping agent and MCP merchant. Test mode displays the selected and rejected offers, screening summary, quarantined listings, and VeriGuard outcome. It uses a test customer identity, test supplier data, and local services. VeriGuard creates, holds, and consumes payment authority. The wallet opens the hosted provider checkout only after authorization and reports payment only after a provider-backed status check. The browser never receives the authorization or refund token.

## Demo and verification checklist

| Step | What to show | Expected evidence |
|---|---|---|
| 1. Grant a mandate | Save a 150 GEL cap, test supplier and SKU, daily limits, and a future expiry. Change a limit and save again. | VeriGuard stores the grant and increments the version. Older open orders can no longer advance under that version. |
| 2. Submit a shopping request | Save an active mandate, use the example brief, and submit it in test mode. | The wallet calls the shopping agent, which searches the MCP catalog, screens offers before model input, quotes a qualifying 1 TB SSD, and returns its reason. Review shows the selected offer, quarantined listing(s), zero agent payment calls, and VeriGuard’s separate decision. |
| 3. Review a changed quote | Submit a new request with the 160 GEL revised quote. Reject it, then repeat with another order and approve it. | The reviewer sees both prices and `order_over_limit`. Rejection has no checkout attempt. Approval applies to the reviewed quote digest. |
| 4. Verify a hard block | Save a mandate that excludes the fixture merchant, then submit again. | The decision shows `merchant_not_allowed`. Approval and checkout are unavailable. The audit contains no checkout attempt for the order. |
| 5. Follow a receipt | Restore the fixture merchant in a new mandate version. Open the authorized order's sandbox checkout from **Timeline** and use the provider's published test card. | The wallet reports paid only after a provider-backed status lookup. The timeline shows the request, quote, authorization, amount, and provider reference. The cancel return also shows paid if the provider confirms it. |
| 6. Follow a refund | Have the payments reviewer issue a sandbox refund through the protected service operation. Click **Refresh from payments** in the wallet. | The same order shows refund pending or refunded based on provider status. The original payment route and provider reference stay visible. |
| 7. Revoke and review the audit | Revoke an active mandate with an open order, then open the order from **Audit**. | VeriGuard records revocation and prevents a new checkout. The audit row shows the item, merchant, total, reason, outcome, and receipt reference when available. |

Use the [Flitt sandbox documentation](https://docs.flitt.com/api/testing/) for the provider checkout. When issuing a Flitt refund, use a refund ID of at most 50 characters and reuse it on retries. [Flitt reversal parameters](https://docs.flitt.com/api/reversal-parameters/)

The verified wallet-to-agent flow uses deterministic agent mode, the MCP merchant service, local input screen, and VeriGuard API. It produced a 135 GEL test-catalog quote, quarantined one suspicious listing, and made zero payment calls from the agent. This verifies shopping and policy integration, not a new provider transaction. A prior sandbox run verified a 135 GEL Flitt test payment and full refund under reference `1035978563`; the hosted provider redirect and server callback are separate verification steps. Stripe test checkout and Devnet remain separate team verification tracks. The wallet can show Solana adapter and mandate-read status when the adapter is available.

```powershell
npm.cmd --prefix apps/wallet run typecheck
npm.cmd --prefix apps/wallet run build
uv run python -m unittest discover -s services/gatekeeper/tests
uv run python -m unittest discover -s services/payments/tests
```

</details>
