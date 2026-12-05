from pydantic_settings import BaseSettings, SettingsConfigDict


class SolanaSettings(BaseSettings):
    """Configuration for the Solana Devnet adapter."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    solana_rpc_url: str = "https://api.devnet.solana.com"
    solana_program_id: str = ""
    solana_test_mint: str = ""
    solana_merchant_pubkey: str = ""
    solana_owner_keypair_path: str = "solana/keys/owner-keypair.json"
    solana_executor_keypair_path: str = "solana/keys/executor-keypair.json"
    solana_runner_cmd: str = "npx --prefix solana tsx solana/scripts/cli.ts"
    solana_adapter_port: int = 8005


settings = SolanaSettings()
