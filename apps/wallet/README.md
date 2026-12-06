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

Open http://localhost:5173. Replay mode starts with the sample SSD orders. It supports local request entry, mandate changes, review, revocation, simulated receipts, and a simulated refund request. The browser can also dry-run a VeriGuard decision when the service is available. A dry-run decision carries no payment authority.

## Run the bank-managed sandbox

1. Set up the Python environment from the root lockfile with `uv sync --locked`. Follow the [VeriGuard setup](../../services/gatekeeper/README.md) and [payments setup](../../services/payments/README.md). Use a separate sandbox database, a shared local authorization secret, and Flitt's published test credentials.
2. Start VeriGuard on port 8000 and payments on port 8010. Configure the payment return URLs as `http://127.0.0.1:5174/checkout/success` and `http://127.0.0.1:5174/checkout/cancel` if using the command below. Open the wallet using the exact same host and port so it can recover the order from browser session storage.
3. Start a separate Vite session for the bank-managed demo.

   ```powershell
   $env:VITE_WALLET_BANK_DEMO = '1'
   npm.cmd --prefix apps/wallet run dev -- --host 127.0.0.1 --port 5174
   ```

4. Open http://127.0.0.1:5174. The wallet uses the selected sandbox payment route reported by VeriGuard. Start with **Mandate** and save the grant before submitting a request.

> [!IMPORTANT]
> VeriGuard creates, holds, and consumes payment authority. The wallet only opens the checkout URL it receives and reads verified provider status. The browser never receives the authorization or refund token.

The request form stores the customer's own wording and uses the selected sample SSD quote. The integrated branch contains no runnable shopping agent. The run uses a demo customer identity and local, unauthenticated services. Run the bank-managed demo on loopback with test credentials.

## Demo and verification checklist

| Step | What to show | Expected evidence |
|---|---|---|
| 1. Grant a mandate | Save a 150 GEL cap, the sample merchant and SKU, daily limits, and a future expiry. Change a limit and save again. | VeriGuard stores the grant and increments the version. Older open orders can no longer advance under that version. |
| 2. Submit a Georgian request | Switch the header to **ქართული**, use the sample brief, and select the original quote. | The exact text is visible on the order and in the timeline. Review shows the merchant, item, 135 GEL delivered total, and VeriGuard decision. |
| 3. Review a changed quote | Submit a new request with the 160 GEL revised quote. Reject it, then repeat with another order and approve it. | The reviewer sees both prices and `order_over_limit`. Rejection has no checkout attempt. Approval applies to the reviewed quote digest. |
| 4. Verify a hard block | Save a mandate that excludes the fixture merchant, then submit again. | The decision shows `merchant_not_allowed`. Approval and checkout are unavailable. The audit contains no checkout attempt for the order. |
| 5. Follow a receipt | Restore the fixture merchant in a new mandate version. Open the authorized order's sandbox checkout from **Timeline** and use the provider's published test card. | The wallet reports paid only after a provider-backed status lookup. The timeline shows the request, quote, authorization, amount, and provider reference. The cancel return also shows paid if the provider confirms it. |
| 6. Follow a refund | Have the payments reviewer issue a sandbox refund through the protected service operation. Click **Refresh from payments** in the wallet. | The same order shows refund pending or refunded based on provider status. The original payment route and provider reference stay visible. |
| 7. Revoke and review the audit | Revoke an active mandate with an open order, then open the order from **Audit**. | VeriGuard records revocation and prevents a new checkout. The audit row shows the item, merchant, total, reason, outcome, and receipt reference when available. |

Use the [Flitt sandbox documentation](https://docs.flitt.com/api/testing/) for the provider checkout. When issuing a Flitt refund, use a refund ID of at most 50 characters and reuse it on retries. [Flitt reversal parameters](https://docs.flitt.com/api/reversal-parameters/)

> [!TIP]
> The wallet demo run verified a 135 GEL Flitt test payment and full refund under reference `1035978563`. The browser returned to the wallet manually and the wallet verified the status through the payments service.

The hosted provider redirect and server callback remain separate verification steps. Stripe test checkout and Devnet remain separate team verification tracks. The wallet can show Solana adapter and mandate-read status when the adapter is available.

<details>
<summary><b>Pre-submission checks</b></summary>

```powershell
npm.cmd --prefix apps/wallet run typecheck
npm.cmd --prefix apps/wallet run build
uv run python -m unittest discover -s services/gatekeeper/tests
uv run python -m unittest discover -s services/payments/tests
```

</details>
