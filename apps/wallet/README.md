# Mariam · Wallet experience

The GAIA wallet collects a shopping request, lets a customer grant or revoke a spending mandate, and shows the order in Review, Timeline, and Bank Audit. The header switches between English and Georgian and remembers that preference in the browser.

## Run the wallet

Use Node 20+ and run from the repository root.

```powershell
npm.cmd --prefix apps/wallet ci
npm.cmd --prefix apps/wallet run dev
```

Open http://localhost:5173. Replay mode starts with the sample SSD orders. It supports local request entry, mandate changes, review, revocation, simulated receipts, and a simulated refund request. The browser can also dry-run a VeriGuard decision when the service is available. A dry-run decision carries no payment authority.

## Run the bank-managed sandbox

1. Set up the Python environment from the root lockfile with `uv sync --locked`. Follow the [VeriGuard setup](../../services/gatekeeper/README.md) and [payments setup](../../services/payments/README.md). Use a separate sandbox database, a shared local authorization secret, and Flitt’s published test credentials.
2. Start VeriGuard on port 8000, payments on port 8010, the [MCP merchant](../../services/merchant/README.md) on port 8004, and the [shopping agent](../../services/agent/README.md) on port 8003. For a reproducible zero-LLM-cost run, set `$env:AGENT_MODE = 'deterministic'` before starting the agent. Set `GEMINI_API_KEY` locally only if you intend to use live Gemini mode. The agent screens merchant text, selects a quote, and performs a non-authorizing VeriGuard evaluation; VeriGuard’s wallet decision remains the authority check. The agent never calls payments.
3. If exercising hosted checkout as a separate payment step, configure the payment return URLs as `http://127.0.0.1:5174/checkout/success` and `http://127.0.0.1:5174/checkout/cancel`. Open the wallet using the exact same host and port so it can recover the order from browser session storage.
4. Start a separate Vite session for the bank-managed demo.

   ```powershell
   $env:VITE_WALLET_BANK_DEMO = '1'
   npm.cmd --prefix apps/wallet run dev -- --host 127.0.0.1 --port 5174
   ```

5. Open http://127.0.0.1:5174. The wallet uses the selected sandbox payment route reported by VeriGuard. Start with **Mandate** and save the grant before submitting a request.

The request form stores the customer’s wording and asks the agent to search the MCP merchant. In bank-demo mode it displays the selected and rejected offers, screening summary, quarantined listings, and the exact VeriGuard outcome. The run uses a demo customer identity and local services. Run the bank-managed demo on loopback with test credentials. VeriGuard creates, holds, and consumes payment authority. The wallet opens an authorized checkout URL only when a separate checkout action is taken and reads verified provider status. The browser never receives the authorization or refund token.

## Demo and verification checklist

| Step | What to show | Expected evidence |
|---|---|---|
| 1. Grant a mandate | Save a 150 GEL cap, the sample merchant and SKU, daily limits, and a future expiry. Change a limit and save again. | VeriGuard stores the grant and increments the version. Older open orders can no longer advance under that version. |
| 2. Submit a shopping request | In bank-demo mode, save an active mandate, use the sample brief, and submit it. | The wallet calls the shopping agent, which searches the MCP merchant, screens offers before model input, quotes a qualifying 1 TB SSD, and returns its reason. Review shows the selected offer, quarantined listing(s), zero agent payment calls, and VeriGuard’s separate decision. |
| 3. Review a changed quote | Submit a new request with the 160 GEL revised quote. Reject it, then repeat with another order and approve it. | The reviewer sees both prices and `order_over_limit`. Rejection has no checkout attempt. Approval applies to the reviewed quote digest. |
| 4. Verify a hard block | Save a mandate that excludes the fixture merchant, then submit again. | The decision shows `merchant_not_allowed`. Approval and checkout are unavailable. The audit contains no checkout attempt for the order. |
| 5. Follow a receipt | Restore the fixture merchant in a new mandate version. Open the authorized order’s sandbox checkout from **Timeline** and use the provider's published test card. | The wallet reports paid only after a provider-backed status lookup. The timeline shows the request, quote, authorization, amount, and provider reference. The cancel return also shows paid if the provider confirms it. |
| 6. Follow a refund | Have the payments reviewer issue a sandbox refund through the protected service operation. Click **Refresh from payments** in the wallet. | The same order shows refund pending or refunded based on provider status. The original payment route and provider reference stay visible. |
| 7. Revoke and review the audit | Revoke an active mandate with an open order, then open the order from **Audit**. | VeriGuard records revocation and prevents a new checkout. The audit row shows the item, merchant, total, reason, outcome, and receipt reference when available. |

Use the [Flitt sandbox documentation](https://docs.flitt.com/api/testing/) for the provider checkout. When issuing a Flitt refund, use a refund ID of at most 50 characters and reuse it on retries. [Flitt reversal parameters](https://docs.flitt.com/api/reversal-parameters/)

The verified wallet-to-agent flow uses the deterministic agent mode, real MCP merchant service, local input screen, and live VeriGuard API. It produced a 135 GEL selected SSD quote, quarantined one suspicious listing, and made zero payment calls from the agent. This verifies shopping and policy integration, not a new provider transaction. The wallet demo run previously verified a 135 GEL Flitt test payment and full refund under reference `1035978563`; the hosted provider redirect and server callback are separate verification steps. Stripe test checkout and Devnet remain separate team verification tracks. The wallet can show Solana adapter and mandate-read status when the adapter is available.

```powershell
npm.cmd --prefix apps/wallet run typecheck
npm.cmd --prefix apps/wallet run build
uv run python -m unittest discover -s services/gatekeeper/tests
uv run python -m unittest discover -s services/payments/tests
```
