from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    agent_host: str = Field(default="0.0.0.0", alias="AGENT_HOST")
    agent_id: str = Field(default="gaia-shopper-demo", min_length=1, alias="AGENT_ID")
    agent_port: int = Field(default=8003, alias="AGENT_PORT")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    agent_gemini_model: str = Field(default="gemini-4-neon", alias="AGENT_GEMINI_MODEL")
    agent_mode: Literal["auto", "gemini", "deterministic"] = Field(
        default="auto",
        alias="AGENT_MODE",
    )
    agent_max_tool_calls: int = Field(default=6, ge=1, le=20, alias="AGENT_MAX_TOOL_CALLS")
    merchant_mcp_url: str = Field(
        default="http://127.0.0.1:8004/mcp",
        alias="MERCHANT_MCP_URL",
    )
    veriguard_base_url: str = Field(
        default="http://127.0.0.1:8000",
        alias="VERIGUARD_BASE_URL",
    )
    veriguard_screen_url: str | None = Field(
        default=None,
        alias="VERIGUARD_SCREEN_URL",
    )
    # Lets HTTP callers pass `now` (demo/time-travel only). Off by default: a client-chosen
    # clock would let expired mandates and quotes pass VeriGuard.
    agent_allow_client_clock: bool = Field(default=False, alias="AGENT_ALLOW_CLIENT_CLOCK")
    agent_http_timeout_seconds: float = Field(
        default=15.0,
        alias="AGENT_HTTP_TIMEOUT_SECONDS",
    )
    payment_service_url: str = "http://127.0.0.1:8010"
    solana_adapter_url: str = "http://127.0.0.1:8005"
    offer_ladder_enabled: bool = False
    offer_ladder_arrival_seconds: float = Field(default=0.6, ge=0, le=5)
    # Approximate token pricing (USD per 1M tokens) for cost-per-1,000-orders reporting
    agent_input_cost_per_million_usd: float = Field(
        default=1.25,
        alias="AGENT_INPUT_COST_PER_MILLION_USD",
    )
    agent_output_cost_per_million_usd: float = Field(
        default=5.00,
        alias="AGENT_OUTPUT_COST_PER_MILLION_USD",
    )


settings = AgentSettings()
