"""Signed handoff and retry tests with explicitly mocked chain execution/RPC."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from contracts.payment_authorization import create_authorization_token, order_digest
from services.payments.tests.test_payments import SECRET, make_order
from solana.adapter.checkout import DEVNET_GENESIS, install_checkout_routes
from solana.adapter.config import SolanaSettings
from solana.adapter.main import _run_cli
from solana.adapter.rpc import compute_audit_commitment


def stack(tmp_path):
    cfg = SolanaSettings(
        _env_file=None,
        gaia_database_path=str(tmp_path / "test.sqlite3"),
        gaia_authorization_secret=SECRET,
        solana_mandate_id="test-chain-mandate",
        solana_merchant_id="tech-shop-001",
        solana_merchant_pubkey="test-merchant",
        solana_test_mint="test-mint",
    )
    cfg.solana_owner_keypair_path = str(tmp_path / "owner-test.json")
    (tmp_path / "owner-test.json").write_text(json.dumps(list(range(64))))
    order = make_order(route="solana_devnet")
    info = {
        "signature": "mock-finalized-signature",
        "merchant": cfg.solana_merchant_pubkey,
        "mint": cfg.solana_test_mint,
        "amount_minor": order.total_minor,
        "found": True,
        "audit_commitment": compute_audit_commitment(order.order_id, order_digest(order), 1),
    }
    runner = AsyncMock(return_value=info)
    app = FastAPI()
    app.state.test_cfg = cfg
    install_checkout_routes(app, cfg, runner)
    token = create_authorization_token(order, secret=SECRET)
    return (
        TestClient(app),
        order,
        {"order": order.model_dump(), "authorization_token": token},
        runner,
    )


def test_signed_checkout_once_and_persisted_verified_receipt(tmp_path):
    client, order, body, runner = stack(tmp_path)
    with (
        patch("solana.adapter.checkout.readiness", return_value=[]),
        patch("solana.adapter.checkout.rpc_call", new=AsyncMock(return_value=DEVNET_GENESIS)),
        patch(
            "solana.adapter.checkout.verify_finalized_spl_credit",
            new=AsyncMock(
                return_value={"verified": True, "finalized": True, "credited_amount_minor": 13500}
            ),
        ),
    ):
        assert client.post("/v1/checkouts", json=body).status_code == 200
        assert client.post("/v1/checkouts", json=body).status_code == 200
        receipt = client.get(f"/v1/orders/{order.order_id}").json()
    assert receipt["status"] == "paid" and receipt["order"]["route"] == "solana_devnet"
    assert receipt["settlement"]["asset"] == "Devnet test SPL"
    assert runner.await_count == 1
    assert runner.call_args.args[0][0] == "execute-payment"
    client.app.state.test_cfg.solana_test_mint = "different-mint-after-config-change"
    assert client.get(f"/v1/orders/{order.order_id}").json()["settlement"]["mint"] == "test-mint"


def test_unsigned_or_wrong_network_never_executes(tmp_path):
    client, _, body, runner = stack(tmp_path)
    with patch("solana.adapter.checkout.readiness", return_value=[]):
        invalid = {**body, "authorization_token": "invalid-authority-value"}
        assert client.post("/v1/checkouts", json=invalid).status_code == 403
        with patch("solana.adapter.checkout.rpc_call", new=AsyncMock(return_value="mainnet")):
            assert client.post("/v1/checkouts", json=body).status_code == 403
    runner.assert_not_awaited()


def test_failed_credit_stays_unpaid_and_recovery_does_not_resend(tmp_path):
    client, order, body, runner = stack(tmp_path)
    with (
        patch("solana.adapter.checkout.readiness", return_value=[]),
        patch("solana.adapter.checkout.rpc_call", new=AsyncMock(return_value=DEVNET_GENESIS)),
        patch(
            "solana.adapter.checkout.verify_finalized_spl_credit",
            new=AsyncMock(
                return_value={"verified": False, "finalized": True, "credited_amount_minor": 1}
            ),
        ) as verify,
    ):
        assert client.post("/v1/checkouts", json=body).status_code == 502
        # The saved signature makes a retry resumable without another chain execution.
        assert client.post("/v1/checkouts", json=body).status_code == 200
        verify.return_value = {"verified": True, "finalized": True, "credited_amount_minor": 13500}
        assert client.get(f"/v1/orders/{order.order_id}").json()["status"] == "paid"
    assert [call.args[0][0] for call in runner.await_args_list] == [
        "execute-payment",
        "read-payment",
    ]


def test_devnet_guard_uses_complete_rpc_genesis_hash():
    # A CAIP chain identifier is only a prefix; getGenesisHash returns the full hash.
    assert DEVNET_GENESIS == "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"


def test_missing_runner_returns_503_not_unhandled_500():
    with patch("solana.adapter.main.shutil.which", return_value=None):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(_run_cli(["execute-payment"]))
    assert exc.value.status_code == 503
