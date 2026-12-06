import asyncio
import hmac
import json
import shlex
import shutil
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Query

from .config import settings
from .models import (
    MandateStatusResponse,
    ReceiptVerificationResponse,
    RevokeMandateResponse,
    SolanaPaymentRequest,
    SolanaReceipt,
)
from .rpc import fetch_mandate_status, verify_finalized_spl_credit

app = FastAPI(
    title="GAIA Solana Devnet Adapter",
    description="Program-enforced Devnet mandate verification, token transfer, and revocation.",
    version="0.1.0",
)


async def _run_cli(args: list[str]) -> dict[str, Any]:
    cmd = [*shlex.split(settings.solana_runner_cmd), *args]
    if not cmd or shutil.which(cmd[0]) is None:
        raise HTTPException(
            503, "Solana runner is unavailable; install Node and Solana dependencies"
        )
    cmd[0] = shutil.which(cmd[0]) or cmd[0]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise HTTPException(503, "Solana runner could not start") from exc
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=75)
    except TimeoutError as exc:
        proc.kill()
        await proc.communicate()
        raise HTTPException(
            504, "Solana outcome is uncertain; reconcile the original order"
        ) from exc
    if proc.returncode != 0:
        raw = stderr.decode("utf-8", errors="replace")
        reason = next(
            (
                r
                for r in [
                    "MandateRevoked",
                    "MandateExpired",
                    "OrderOverLimit",
                    "DailyLimitExceeded",
                    "InsufficientVaultBalance",
                ]
                if r in raw
            ),
            None,
        )
        detail = reason or "Solana runner refused or could not confirm the operation"
        raise HTTPException(status_code=400, detail=detail)
    try:
        return json.loads(stdout.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=502, detail=f"Invalid JSON from Solana runner: {exc}"
        ) from exc


def _safe_rpc_origin(rpc_url: str) -> str:
    parsed = urlsplit(rpc_url)
    if parsed.scheme and parsed.hostname:
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://{parsed.hostname}{port}"
    return "configured"


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "solana-adapter",
        "rpc_url": _safe_rpc_origin(settings.solana_rpc_url),
    }


@app.get("/v1/solana/mandates/{mandate_pda}", response_model=MandateStatusResponse)
async def get_mandate_status(mandate_pda: str) -> MandateStatusResponse:
    try:
        data = await fetch_mandate_status(settings.solana_rpc_url, mandate_pda)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Mandate RPC lookup failed") from exc
    return MandateStatusResponse(**data)


@app.get(
    "/v1/solana/receipts/{signature}/verify",
    response_model=ReceiptVerificationResponse,
)
async def verify_receipt(
    signature: str,
    merchant: str = Query(..., min_length=32),
    mint: str = Query(..., min_length=32),
    amount_minor: int = Query(..., gt=0),
) -> ReceiptVerificationResponse:
    try:
        check = await verify_finalized_spl_credit(
            settings.solana_rpc_url, signature, merchant, mint, amount_minor
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Receipt RPC lookup failed") from exc

    return ReceiptVerificationResponse(
        signature=signature,
        finalized=check["finalized"],
        merchant=merchant,
        mint=mint,
        expected_amount_minor=amount_minor,
        credited_amount_minor=check["credited_amount_minor"],
        verified=check["verified"],
    )


@app.post("/v1/solana/payments/execute", response_model=SolanaReceipt)
async def execute_payment(
    request: SolanaPaymentRequest,
    admin_token: str | None = Header(default=None, alias="X-Solana-Admin-Token"),
) -> SolanaReceipt:
    _require_admin(admin_token)
    cli_args = [
        "execute-payment",
        "--mandate-id",
        request.mandate_id,
        "--order-id",
        request.order_id,
        "--amount-minor",
        str(request.amount_minor),
        "--quote-digest",
        request.quote_digest,
        "--mandate-version",
        str(request.mandate_version),
    ]
    if request.merchant_pubkey:
        cli_args.extend(["--merchant", request.merchant_pubkey])
    if request.mint:
        cli_args.extend(["--mint", request.mint])

    tx_info = await _run_cli(cli_args)
    check = await verify_finalized_spl_credit(
        settings.solana_rpc_url,
        tx_info["signature"],
        tx_info["merchant"],
        tx_info["mint"],
        request.amount_minor,
    )
    if not check["verified"]:
        raise HTTPException(
            status_code=502,
            detail="Finalized transaction did not credit expected merchant token amount",
        )

    return SolanaReceipt(
        order_id=request.order_id,
        provider_reference=tx_info["signature"],
        mandate_pda=tx_info["mandate_pda"],
        order_receipt_pda=tx_info["order_receipt_pda"],
        merchant=tx_info["merchant"],
        mint=tx_info["mint"],
        amount_minor=request.amount_minor,
        merchant_credit_minor=check["credited_amount_minor"],
        audit_commitment=tx_info["audit_commitment"],
        timestamp=datetime.now(UTC),
    )


@app.post(
    "/v1/solana/mandates/{mandate_id}/revoke",
    response_model=RevokeMandateResponse,
)
async def revoke_mandate(
    mandate_id: str,
    admin_token: str | None = Header(default=None, alias="X-Solana-Admin-Token"),
) -> RevokeMandateResponse:
    _require_admin(admin_token)
    tx_info = await _run_cli(["revoke-mandate", "--mandate-id", mandate_id])
    return RevokeMandateResponse(
        mandate_id=mandate_id,
        mandate_pda=tx_info["mandate_pda"],
        signature=tx_info["signature"],
    )


def _require_admin(token: str | None):
    expected = settings.solana_admin_token
    if expected is None or not token or not hmac.compare_digest(token, expected.get_secret_value()):
        raise HTTPException(403, "Direct Solana operations require the administrator token")


from .checkout import install_checkout_routes  # noqa: E402

install_checkout_routes(app, settings, _run_cli)
