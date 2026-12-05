# Wallet payment pages: coordination with Mariam

This note maps the wallet screens to the Flitt/Stripe payment service. The wallet currently uses an in-memory event feed; its payment receipt is simulated. The service exposes checkout creation and order-status lookup, but the frontend still needs provider-return handling.

## Existing wallet screens

| Wallet screen | Payment integration |
|---|---|
| **Request** | Keep the requested item, merchant, and spending cap visible as the order is prepared. |
| **Mandate** | Show the active limits and revocation state. A revoked mandate must stop new checkout attempts. |
| **Review** | Show the exact approved quote and VeriGuard decision. Only an allowed order with a valid authorization should proceed. A changed quote needs fresh review and authorization. |
| **Timeline** | Use this as the order detail view: show checkout state, provider receipt/reference, amount, currency, and payment/refund events. Replace the simulated Flitt receipt with the service order status. |
| **Audit** | Show the payment attempt and event history. Blocked or rejected orders should continue to show zero payment calls. |

## Provider return pages to add

The payment service defaults CHECKOUT_SUCCESS_URL to http://localhost:5173/checkout/success and CHECKOUT_CANCEL_URL to http://localhost:5173/checkout/cancel. Treat these as frontend routes to implement, not evidence that payment completed.

| Suggested route | What the page should do |
|---|---|
| /checkout/success | Recover the order, query GET /v1/orders/{order_id}, and show paid only when the service confirms paid. Show a processing state while the provider is still settling; show declined or expired if that is the confirmed status. Then link to the order Timeline. |
| /checkout/cancel | Explain that the customer left checkout and query the order status. Do not mark the order declined or cancelled based only on the browser redirect; the provider may still be processing it. Link back to the order Timeline. |

The configured return URLs are currently static and do not carry an order ID. Before wiring them, Mariam and Rohan should agree how the wallet will recover the correct order after redirect—for example, persist the pending order in the wallet before opening the provider URL, or add a supported per-order return URL. Test that choice with both Flitt and Stripe.

## Checkout and status flow

1. From Review, the wallet submits the approved, frozen order and VeriGuard authorization token to POST /v1/checkouts.
2. The payment service validates the authorization and returns a hosted checkout_url. The wallet redirects the customer there; provider credentials stay in the service.
3. On return, Success or Cancel loads the same order from GET /v1/orders/{order_id}. A redirect is not the payment result.
4. The Timeline shows the reconciled status and receipt details. Keep the order's original provider route so status checks and refunds use that provider.

## Refund display

Show refund_pending and refunded on the order Timeline and audit record. The current refund API is a full-order operation protected by an internal X-GAIA-Refund-Token; do not call it directly from a customer browser or expose that secret in the wallet. Route any customer refund request through an authorized backend or reviewer action.

## Coordination checklist

- **Mariam:** implement /checkout/success and /checkout/cancel; decide how an order ID survives the provider round trip; connect the existing Timeline and Audit screens to real statuses and receipts.
- **Rohan:** configure the return URLs; confirm the checkout response and order-status fields the wallet should consume; verify return and reconciliation behavior in Flitt and Stripe test mode.
- **Together:** confirm pending, paid, declined, expired, refund-pending, and refunded UI states before replacing the fixture event feed.
