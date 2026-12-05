# Shared contracts

Keep cross-service request and response formats here. Each schema change should update its example fixture in the same commit. All amounts use integer minor units, such as 13,500 tetri for 135 GEL.

- `purchase-intent.schema.json` describes the quote sent from the shopping agent to VeriGuard.
- `fixtures/ssd-clean-order.json` is the shared clean-order example.
- `fixtures/ssd-changed-quote.json` demonstrates a changed total.

The gatekeeper also has strict Pydantic request and response models. Keep both representations aligned as the contract evolves.
