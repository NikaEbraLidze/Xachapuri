"""VeriGuard's signed sandbox checkout contract, backed by real Devnet SPL transfers."""

import json
import shutil
import sqlite3
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException

from contracts.payment_authorization import (
    AuthorizationError,
    order_digest,
    verify_authorization_token,
)
from services.payments.models import CheckoutLink, CheckoutRequest, PaymentEvent
from services.payments.repository import OrderConflict, PaymentRepository, UnknownOrder

from .rpc import b58encode, compute_audit_commitment, rpc_call, verify_finalized_spl_credit

DEVNET_GENESIS = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"


def readiness(cfg):
    missing = []
    for key in (
        "solana_program_id",
        "solana_test_mint",
        "solana_merchant_pubkey",
        "solana_mandate_id",
    ):
        if not getattr(cfg, key):
            missing.append(key.upper())
    if (
        not cfg.gaia_authorization_secret
        or len(cfg.gaia_authorization_secret.get_secret_value()) < 32
    ):
        missing.append("GAIA_AUTHORIZATION_SECRET")
    for name, path in [
        ("owner signing file", cfg.solana_owner_keypair_path),
        ("executor signing file", cfg.solana_executor_keypair_path),
    ]:
        if not Path(path).is_file():
            missing.append(name)
    if shutil.which("node") is None or not Path("solana/node_modules/tsx/dist/cli.mjs").is_file():
        missing.append("Node/tsx runner")
    idl_path = next(
        (
            Path(p)
            for p in ("solana/target/idl/gaia_mandate.json", "solana/idl/gaia_mandate.json")
            if Path(p).is_file()
        ),
        None,
    )
    if idl_path is None:
        missing.append("program IDL")
    else:
        try:
            if json.loads(idl_path.read_text())["address"] != cfg.solana_program_id:
                missing.append("IDL/program address mismatch")
        except (ValueError, KeyError):
            missing.append("valid program IDL")
    return missing


def install_checkout_routes(app, cfg, runner):
    def repo():
        return PaymentRepository(cfg.gaia_database_path)

    def context(order_id, create=False):
        # Freeze public chain routing per order; environment changes cannot relabel old receipts.
        with sqlite3.connect(cfg.gaia_database_path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS solana_order_context "
                "(order_id TEXT PRIMARY KEY, context_json TEXT NOT NULL)"
            )
            row = db.execute(
                "SELECT context_json FROM solana_order_context WHERE order_id=?", (order_id,)
            ).fetchone()
            if row:
                return json.loads(row[0])
            if not create:
                raise HTTPException(503, "Chain order context is unavailable; do not retry payment")
            try:
                key = json.loads(Path(cfg.solana_owner_keypair_path).read_text())
                owner = b58encode(bytes(key[32:64]))
                if len(key) != 64:
                    raise ValueError("invalid signing file")
            except (OSError, ValueError, TypeError) as exc:
                raise HTTPException(503, "Owner signing file is unavailable or invalid") from exc
            data = {
                "merchant": cfg.solana_merchant_pubkey,
                "mint": cfg.solana_test_mint,
                "program_id": cfg.solana_program_id,
                "mandate_id": cfg.solana_mandate_id,
                "mandate_version": cfg.solana_mandate_version,
                "owner": owner,
            }
            db.execute(
                "INSERT INTO solana_order_context VALUES (?, ?)",
                (order_id, json.dumps(data, sort_keys=True)),
            )
            return data

    def return_url(order):
        # The browser receives an order reference, never a signing key or authority token.
        return (
            cfg.checkout_success_url.split("?", 1)[0]
            + "?"
            + urlencode(
                {
                    "order_id": order.order_id,
                    "provider": "solana_devnet",
                    "amount_minor": order.total_minor,
                }
            )
        )

    def args(order, command):
        chain = context(order.order_id)
        return [
            command,
            "--mandate-id",
            chain["mandate_id"],
            "--order-id",
            order.order_id,
            "--amount-minor",
            str(order.total_minor),
            "--quote-digest",
            order_digest(order),
            "--mandate-version",
            str(chain["mandate_version"]),
            "--merchant",
            chain["merchant"],
            "--mint",
            chain["mint"],
            "--program-id",
            chain["program_id"],
            "--owner",
            chain["owner"],
        ]

    async def devnet_only():
        try:
            genesis = await rpc_call(cfg.solana_rpc_url, "getGenesisHash", [])
        except Exception as exc:
            raise HTTPException(503, "Devnet RPC could not be checked") from exc
        if genesis != DEVNET_GENESIS:
            raise HTTPException(403, "This adapter only executes on Solana Devnet")

    async def settle(order, info):
        chain = context(order.order_id)
        if (
            info.get("merchant") != chain["merchant"]
            or info.get("mint") != chain["mint"]
            or info.get("amount_minor") != order.total_minor
            or info.get("audit_commitment")
            != compute_audit_commitment(
                order.order_id, order_digest(order), chain["mandate_version"]
            )
        ):
            raise HTTPException(502, "Chain receipt does not match the authorized order")
        reference = info.get("signature")
        if not reference:
            raise HTTPException(502, "Chain receipt has no signature")
        repository = repo()
        stored = repository.get_order(order.order_id)
        if stored.provider_reference and stored.provider_reference != reference:
            raise HTTPException(409, "Chain signature differs from the stored order")
        repository.mark_checkout_created(order.order_id, reference, return_url(order))
        check = await verify_finalized_spl_credit(
            cfg.solana_rpc_url,
            reference,
            chain["merchant"],
            chain["mint"],
            order.total_minor,
        )
        if not check["verified"]:
            raise HTTPException(502, "Merchant credit is not yet finalized; reconcile this order")
        repository.apply_event(
            PaymentEvent(
                event_id=f"solana:{reference}",
                order_id=order.order_id,
                authorization_id=order.authorization_id,
                provider="solana_devnet",
                provider_reference=reference,
                status="paid",
                amount_minor=order.total_minor,
                currency="GEL",
            )
        )

    @app.get("/v1/profile")
    def profile():
        missing = readiness(cfg)
        return {
            "mode": "sandbox",
            "payment_provider": "solana_devnet",
            "enabled_payment_providers": ["solana_devnet"],
            "autopay_providers": ["solana_devnet"] if not missing else [],
            "autopay_enabled": not missing,
            "missing": missing,
            "settlement_asset": "Devnet test SPL",
            "decimals": 2,
            "test_minor_units_per_gel_tetri": 1,
        }

    @app.post("/v1/checkouts", response_model=CheckoutLink)
    async def checkout(request: CheckoutRequest):
        order = request.order
        if order.route != "solana_devnet" or order.merchant_id != cfg.solana_merchant_id:
            raise HTTPException(
                403, "Order route or supplier is not configured for this test vault"
            )
        missing = readiness(cfg)
        if missing:
            raise HTTPException(503, {"message": "Solana setup is incomplete", "missing": missing})
        try:
            verify_authorization_token(
                request.authorization_token,
                order,
                secret=cfg.gaia_authorization_secret.get_secret_value(),
            )
            order.validate_total()
        except (AuthorizationError, ValueError) as exc:
            raise HTTPException(403, "Invalid VeriGuard authorization or order") from exc
        await devnet_only()
        repository = repo()
        try:
            created, stored = repository.reserve_checkout(order)
        except OrderConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        if stored.provider_reference and stored.checkout_url:
            return CheckoutLink(
                order_id=order.order_id,
                provider="solana_devnet",
                provider_reference=stored.provider_reference,
                checkout_url=stored.checkout_url,
            )
        if not created:
            raise HTTPException(
                409, "A payment was already attempted; reconcile the original order"
            )
        context(order.order_id, create=True)
        # Persist before starting the runner; never retry blindly after a lost response.
        repository.mark_pending(order.order_id)
        info = await runner(args(order, "execute-payment"))
        await settle(order, info)
        return CheckoutLink(
            order_id=order.order_id,
            provider="solana_devnet",
            provider_reference=info["signature"],
            checkout_url=return_url(order),
        )

    @app.get("/v1/orders/{order_id}")
    async def get_order(order_id: str):
        repository = repo()
        try:
            stored = repository.get_order(order_id)
        except UnknownOrder as exc:
            raise HTTPException(404, "Order was not found") from exc
        if stored.order.route != "solana_devnet":
            raise HTTPException(409, "This order belongs to a different provider")
        if stored.status in ("creating", "pending", "awaiting_customer"):
            await devnet_only()
            info = await runner(args(stored.order, "read-payment"))
            if info.get("found"):
                await settle(stored.order, info)
            stored = repository.get_order(order_id)
        result = stored.model_dump(mode="json")
        chain = context(order_id)
        result["settlement"] = {
            "asset": "Devnet test SPL",
            "mint": chain["mint"],
            "decimals": 2,
            "test_minor_units_per_gel_tetri": 1,
        }
        return result
