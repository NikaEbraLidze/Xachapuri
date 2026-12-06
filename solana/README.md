# Ibrahim · Solana Devnet

Program-enforced spending mandates, SPL token vault, replay-protected order receipts, and Devnet verification for GAIA Agent Wallet.

## What is in `solana/`

- [programs/gaia_mandate/src/lib.rs](programs/gaia_mandate/src/lib.rs) — Anchor `0.30.1` program enforcing:
  - `create_mandate`: creates a `Mandate` PDA and program-owned `vault` SPL token account with per-order cap, daily cap, merchant, mint, executor, and expiry.
  - `fund_vault`: deposits test SPL tokens from owner to vault.
  - `execute_payment`: atomically checks `!revoked`, expiry, executor signature, merchant, mint, `amount_minor <= max_order_minor`, rolling UTC daily limit, and initializes an `OrderReceipt` PDA (`order_id_hash`) to block replays while storing only an opaque `audit_commitment`.
  - `revoke_mandate`: owner permanently revokes the mandate.
  - `withdraw_vault`: owner withdraws remaining tokens.
- [adapter/](adapter/main.py) — FastAPI service (`port 8005`) exposing `/health`, `/v1/solana/mandates/{mandate_pda}`, `/v1/solana/receipts/{signature}/verify`, `/v1/solana/payments/execute`, and `/v1/solana/mandates/{mandate_id}/revoke`.
- [scripts/devnet-setup.ts](scripts/devnet-setup.ts) & [scripts/devnet-demo.ts](scripts/devnet-demo.ts) — Creates Devnet test mint (`decimals = 2` so minor units match integer tetri), funds mandate vault, runs an allowed purchase, tests over-limit rejection, revokes the mandate, tests post-revocation rejection, and records `solana/evidence/devnet-trace.json`.
- [tests/gaia_mandate.ts](tests/gaia_mandate.ts) — Anchor TypeScript test suite.

## Run Python Adapter Tests Locally

```bash
uv sync
uv run python -m unittest discover -s solana/adapter/tests -v
```

## Build, Deploy, and Verify on Solana Devnet (on Linux x86_64 / VPS)

1. Configure Solana CLI for Devnet and fund the deployer keypair:
   ```bash
   solana config set --url devnet
   solana-keygen new --no-bip39-passphrase -o ~/.config/solana/id.json
   solana airdrop 2
   ```
2. Build, sync the generated program ID, rebuild, and deploy:
   ```bash
   cd solana
   yarn install
   anchor build
   anchor keys sync
   anchor build
   anchor deploy --provider.cluster devnet
   ```
3. Copy the deployed program ID into root `.env` (`SOLANA_PROGRAM_ID=...`), then initialize the test mint and mandate:
   ```bash
   yarn devnet:setup
   ```
4. Add the printed `SOLANA_TEST_MINT`, `SOLANA_MERCHANT_PUBKEY`, and `SOLANA_MANDATE_ID` to `.env`, then run the full Devnet verification trace:
   ```bash
   yarn devnet:demo
   ```
5. Start the Python Solana adapter:
   ```bash
   cd ..
   uv run uvicorn solana.adapter.main:app --host 0.0.0.0 --port 8005
   ```

## Verified Devnet Evidence

- **Program ID:** `EAUBdKgrigFkMsim4gWCFh1JWCjQtEqh28bQ5adbKfCZ` ([Explorer](https://explorer.solana.com/address/EAUBdKgrigFkMsim4gWCFh1JWCjQtEqh28bQ5adbKfCZ?cluster=devnet))
- **Program Deploy Signature:** `5qNv4hUP5eTug11hVtKYFD5ebPctfdBSUGaHq54rXCJKE9QgivLBM6YKTRNKbCQiPP1wytJtvQb8P9f48srteUap`
- **Test SPL Mint (`decimals = 2`):** `6KZETWYn18VC3cN61SRNGp5NtEjcxrzESJZrDQXZeGd8` ([Explorer](https://explorer.solana.com/address/6KZETWYn18VC3cN61SRNGp5NtEjcxrzESJZrDQXZeGd8?cluster=devnet))
- **Merchant Pubkey:** `53J3cKygSxMqxVapD1xMqwA9fAgDyqW1kF8yhd2MdDpz`
- **Demo Mandate PDA (`mandate-demo-1796482248272`):** `3nNBSEH7zSd3zMuhMtzhtfqn6CzretxUF8Y8yimJfJww` ([Explorer](https://explorer.solana.com/address/3nNBSEH7zSd3zMuhMtzhtfqn6CzretxUF8Y8yimJfJww?cluster=devnet))
- **Valid Purchase (`13500` minor units / `135.00`):** finalized tx `3xzmRWKso8XPU6U4P61JQ5FkcrDwFfXUadfNZXbquT7UT2TJwvSRu6NWvqg93ckvW3973JuNcqvLbmfobC5Kz2jX` ([Explorer](https://explorer.solana.com/tx/3xzmRWKso8XPU6U4P61JQ5FkcrDwFfXUadfNZXbquT7UT2TJwvSRu6NWvqg93ckvW3973JuNcqvLbmfobC5Kz2jX?cluster=devnet)) — merchant balance increased from `0` to `13500`
- **Over-Limit Attempt (`16000` > `15000`):** rejected on-chain with `OrderOverLimit` (`6009`), merchant balance remained `13500`
- **Mandate Revocation:** finalized tx `2EmgCisx9G2GcNPcUbAKrVuZk8puGgSoEBH5hndJuBcHzpNtK1kFmr3xQeJrKHB9ngKNyCNipNwdpd3yBRHWUWXf` ([Explorer](https://explorer.solana.com/tx/2EmgCisx9G2GcNPcUbAKrVuZk8puGgSoEBH5hndJuBcHzpNtK1kFmr3xQeJrKHB9ngKNyCNipNwdpd3yBRHWUWXf?cluster=devnet))
- **Post-Revocation Attempt (`5000`):** rejected on-chain with `MandateRevoked` (`6003`), merchant balance remained `13500`
