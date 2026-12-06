# Shared contracts

Keep cross-service request and response formats here. Each schema change should update its example fixture in the same commit. All amounts use integer minor units, such as 13,500 tetri for 135 GEL.

- `purchase-intent.schema.json` describes the quote sent from the shopping agent to VeriGuard.
- `merchant-offer.schema.json` describes a structured catalog offer (with `untrusted_content`) returned by the MCP merchant before input screening.
- `merchant-quote.schema.json` describes a time-bound, SHA-256 digested quote returned by the MCP merchant.
- `payment-authorization.schema.json` and `payment_authorization.py` define the short-lived signed claims VeriGuard binds to an approved order before calling the payment service. Use the shared helper instead of implementing another token format.
- `mandate.schema.json` describes the bank-managed mandate the wallet grants (`POST /v1/mandates` on VeriGuard). Example: `fixtures/mandate-demo.json`.
- `decision.schema.json` describes VeriGuard's decision returned to the agent and wallet (`POST /v1/decisions`, `GET /v1/orders/{order_id}`). Examples: `fixtures/decision-allow.json` and `fixtures/decision-review.json`. A decision never contains the payment token: VeriGuard mints it at checkout and sends it straight to the payment service.
- `screening-request.schema.json` and `screening-result.schema.json` describe VeriGuard's untrusted-text screen (`POST /v1/screenings`). The request accepts full merchant-offer objects. Examples: `fixtures/screening-request.json` and `fixtures/screening-result.json`.
- `fixtures/ssd-clean-order.json` is the shared clean-order example.
- `fixtures/ssd-changed-quote.json` demonstrates a changed total.
- `fixtures/ssd-flagged-listing.json` demonstrates an untrusted merchant listing containing prompt-injection text.

The gatekeeper also has strict Pydantic request and response models. Keep both representations aligned as the contract evolves.
