from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .clients import HttpVeriGuardClient, McpHttpMerchantClient
from .models import AgentRunResult, RecheckRequest, ShopRequest
from .offer_ladder import LadderRequest, ladder_events, test_catalog
from .planner import DuplicateOrderError, ShoppingAgent
from .screening import HttpVeriGuardInputScreen, InputScreen, LocalHeuristicInputScreen
from .settings import AgentSettings
from .settings import settings as default_settings

logger = logging.getLogger(__name__)


def build_default_agent(cfg: AgentSettings | None = None) -> ShoppingAgent:
    active_cfg = cfg or default_settings
    merchant = McpHttpMerchantClient(
        mcp_url=active_cfg.merchant_mcp_url,
        timeout_seconds=active_cfg.agent_http_timeout_seconds,
    )
    veriguard = HttpVeriGuardClient(
        base_url=active_cfg.veriguard_base_url,
        timeout_seconds=active_cfg.agent_http_timeout_seconds,
    )
    screener: InputScreen
    if active_cfg.veriguard_screen_url:
        screener = HttpVeriGuardInputScreen(
            screen_url=active_cfg.veriguard_screen_url,
            timeout_seconds=active_cfg.agent_http_timeout_seconds,
        )
    else:
        screener = LocalHeuristicInputScreen()
    return ShoppingAgent(
        merchant=merchant,
        veriguard=veriguard,
        screener=screener,
        settings=active_cfg,
    )


def create_app(
    agent: ShoppingAgent | None = None,
    settings: AgentSettings | None = None,
) -> FastAPI:
    cfg = settings or default_settings
    active_agent = agent or build_default_agent(cfg)

    application = FastAPI(
        title="GAIA Georgian Shopping Agent",
        description=(
            "Georgian tool-calling shopping agent connected to the MCP Merchant (:8004/mcp), "
            "InputScreen prompt-injection guard, and VeriGuard policy gatekeeper (:8000)."
        ),
        version="0.1.0",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.state.agent = active_agent
    application.state.settings = cfg
    ladder_runs: set[str] = set()

    @application.get("/v1/agent/offer-ladder/catalog")
    async def ladder_catalog():
        offers = await test_catalog(active_agent)
        return {"test_data": True, "enabled": cfg.offer_ladder_enabled,
                "offers": [o.model_dump(exclude={"untrusted_content"}) for o in offers]}

    @application.post("/v1/agent/offer-ladder/run")
    async def run_ladder(request: LadderRequest):
        if not cfg.offer_ladder_enabled:
            raise HTTPException(503, "Set OFFER_LADDER_ENABLED=true to enable sandbox purchasing")
        if request.run_id in ladder_runs:
            raise HTTPException(409, "Run already started; reconcile this order before a new run")
        ladder_runs.add(request.run_id)

        async def stream():
            async with httpx.AsyncClient(timeout=30) as client:
                async for event in ladder_events(active_agent, cfg, request, client):
                    yield json.dumps(event, ensure_ascii=False, default=str) + "\n"

        return StreamingResponse(stream(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @application.get("/health")
    def health() -> dict[str, Any]:
        active_mode = (
            "gemini"
            if (
                cfg.agent_mode == "gemini"
                or (cfg.agent_mode == "auto" and bool(cfg.gemini_api_key))
            )
            else "deterministic"
        )
        return {
            "status": "ok",
            "service": "agent",
            "mode": active_mode,
            "gemini_model": cfg.agent_gemini_model,
            "merchant_mcp_url": cfg.merchant_mcp_url,
            "veriguard_base_url": cfg.veriguard_base_url,
            "veriguard_screen_configured": bool(cfg.veriguard_screen_url),
            "gemini_last_error": active_agent.last_llm_error,
            "client_clock_allowed": cfg.agent_allow_client_clock,
        }

    def _reject_client_clock(now: object) -> None:
        if now is not None and not cfg.agent_allow_client_clock:
            raise HTTPException(
                status_code=400,
                detail="'now' override is disabled (set AGENT_ALLOW_CLIENT_CLOCK=true for demos).",
            )

    @application.post("/v1/agent/shop", response_model=AgentRunResult)
    async def shop(request: ShopRequest) -> AgentRunResult:
        _reject_client_clock(request.now)
        try:
            return await active_agent.run_shopping_request(request)
        except DuplicateOrderError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent run failed")
            raise HTTPException(
                status_code=502, detail=f"Upstream error ({type(exc).__name__})."
            ) from exc

    @application.post("/v1/agent/recheck", response_model=AgentRunResult)
    async def recheck(request: RecheckRequest) -> AgentRunResult:
        _reject_client_clock(request.now)
        try:
            return await active_agent.recheck_order(request)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent run failed")
            raise HTTPException(
                status_code=502, detail=f"Upstream error ({type(exc).__name__})."
            ) from exc

    @application.get("/v1/agent/runs", response_model=list[AgentRunResult])
    def list_runs() -> list[AgentRunResult]:
        return active_agent.list_runs()

    @application.get("/v1/agent/runs/{order_id}", response_model=AgentRunResult)
    def get_run(order_id: str) -> AgentRunResult:
        run = active_agent.get_run(order_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"Order run not found: {order_id}")
        return run

    @application.get("/v1/agent/metrics")
    def get_metrics() -> dict[str, Any]:
        return active_agent.aggregate_metrics()

    return application


app = create_app()
