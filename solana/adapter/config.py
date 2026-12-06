from pydantic import SecretStr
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
    solana_runner_cmd: str = "node solana/node_modules/tsx/dist/cli.mjs solana/scripts/cli.ts"
    solana_adapter_port: int = 8005
    solana_mandate_id: str = ""
    solana_mandate_version: int = 1
    solana_merchant_id: str = "geotech-demo"
    gaia_authorization_secret: SecretStr | None = None
    gaia_database_path: str = ".data/gaia.sqlite3"
    checkout_success_url: str = "http://localhost:5173/checkout/success"
    solana_admin_token: SecretStr | None = None


settings = SolanaSettings()
