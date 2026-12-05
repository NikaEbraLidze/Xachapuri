# Repository guidance for coding agents

This is the GAIA Agent Wallet hackathon project. The five teammates are building it together under a short hackathon deadline, often working in the same repository at the same time. Read the root `README.md` before making changes. It describes the product, shared contracts, demo profiles, and current work split.

## Team ownership

- **Mariam** leads `apps/wallet/` and coordinates integration and the demo.
- **Nika** leads `services/agent/` and `services/merchant/`.
- **Beka** leads `services/gatekeeper/` and coordinates shared decision schemas in `contracts/`.
- **Rohan** leads `services/payments/`, including Flitt and Stripe adapters.
- **Ibrahim** leads `solana/`.

These assignments identify the lead and first point of contact for each area. They are not access restrictions. A teammate or coding agent may edit files outside the lead's folders whenever the task needs it. For example, end-to-end work may require a coordinated change to an API contract, its producer, its consumer, and its fixtures.

Because work happens concurrently, inspect the current Git status and diffs before editing or committing. Preserve changes made by other teammates. Do not discard, reset, or overwrite someone else's uncommitted work. Keep commits focused, and tell affected teammates when a change touches shared contracts, root configuration, or another person's active component. Agree on contract changes with the components that produce and consume them.

The goal is parallel progress with compatible pieces, not strict ownership boundaries. If ownership is unclear, coordinate with the listed lead while continuing independent work.

## Shared contracts and safety boundaries

- Treat `contracts/` schemas and fixtures as cross-service interfaces. Update the relevant examples whenever a contract changes.
- Represent GEL amounts as integer tetri. Do not use floating-point payment amounts.
- Keep provider credentials, signing keys, and wallet secrets in ignored local environment files. Never commit them.
- Keep test and sandbox integrations separate from production credentials and funds.
- The gatekeeper starter evaluates policy examples only. Its `allow` result is not payment authorization and must not be wired to a real payment call as-is.
- Mark merchant text as untrusted and screen it before it reaches a shopping model.
- Preserve the selected payment route on each order so callbacks, status checks, and refunds use the original provider.

## Development workflow

- Keep `main` as the integrated project branch. Work on a short-lived branch for each person's task, using names such as `mariam/wallet`, `nika/agent-merchant`, `beka/veriguard`, `rohan/payments`, and `ibrahim/solana`.
- Start a task by fetching and updating from `main`. Open a pull request back to `main` when the change is ready, and bring shared-contract or root-configuration changes to affected teammates early.
- Keep branches focused and merge them regularly during the hackathon so the demo uses compatible components. Do not force-push shared branches or overwrite another teammate's changes.
- Use the root `pyproject.toml` and `uv.lock` for the Python gatekeeper environment.
- Keep API request and response changes aligned across Pydantic models, JSON Schema, fixtures, and the README.
- Do not claim an integration works until its provider or chain outcome has been checked.
- Update the README with setup, run, and verification instructions as components become runnable.
