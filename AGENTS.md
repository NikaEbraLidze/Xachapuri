# Repository guidance for coding agents

This is the GAIA Agent Wallet hackathon project. Read the root `README.md` before making changes. It describes the product, shared contracts, demo profiles, and five-person work split.

## Team ownership

- **Mariam** leads `apps/wallet/` and coordinates integration and the demo.
- **Nika** leads `services/agent/` and `services/merchant/`.
- **Beka** leads `services/gatekeeper/` and coordinates shared decision schemas in `contracts/`.
- **Rohan** leads `services/payments/`, including Flitt and Stripe adapters.
- **Ibrahim** leads `solana/`.

These assignments show who coordinates each area. Keep changes focused, and coordinate changes to shared contracts, root configuration, or another person's component with affected teammates.

## Shared contracts and safety boundaries

- Treat `contracts/` schemas and fixtures as cross-service interfaces. Update the relevant examples whenever a contract changes.
- Represent GEL amounts as integer tetri. Do not use floating-point payment amounts.
- Keep provider credentials, signing keys, and wallet secrets in ignored local environment files. Never commit them.
- Keep test and sandbox integrations separate from production credentials and funds.
- The gatekeeper starter evaluates policy examples only. Its `allow` result is not payment authorization and must not be wired to a real payment call as-is.
- Mark merchant text as untrusted and screen it before it reaches a shopping model.
- Preserve the selected payment route on each order so callbacks, status checks, and refunds use the original provider.

## Development workflow

- Use the root `pyproject.toml` and `uv.lock` for the Python gatekeeper environment.
- Keep API request and response changes aligned across Pydantic models, JSON Schema, fixtures, and the README.
- Do not claim an integration works until its provider or chain outcome has been checked.
- Update the README with setup, run, and verification instructions as components become runnable.
