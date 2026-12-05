# Shared contracts

Keep cross-service request and response formats here. Each schema change should update its example fixture in the same commit. All amounts use integer minor units, such as 13,500 tetri for 135 GEL.

- `purchase-intent.schema.json` describes the quote sent from the shopping agent to VeriGuard.
- `merchant-offer.schema.json` describes a structured catalog offer (with `untrusted_content`) returned by the MCP merchant before input screening.
- `merchant-quote.schema.json` describes a time-bound, SHA-256 digested quote returned by the MCP merchant.
- `fixtures/ssd-clean-order.json` is the shared clean-order example.
- `fixtures/ssd-changed-quote.json` demonstrates a changed total.
- `fixtures/ssd-flagged-listing.json` demonstrates an untrusted merchant listing containing prompt-injection text.

The gatekeeper also has strict Pydantic request and response models. Keep both representations aligned as the contract evolves.
