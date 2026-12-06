import base64
import struct
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from solana.adapter.main import app
from solana.adapter.rpc import (
    b58decode,
    b58encode,
    compute_audit_commitment,
    evaluate_spl_credit_from_tx,
    parse_mandate_account_data,
)


def _pack_mandate(
    *,
    revoked: bool = False,
    revoked_at: int = 0,
    spent_today_minor: int = 13500,
) -> bytes:
    discriminator = b"\x01\x02\x03\x04\x05\x06\x07\x08"
    owner = bytes([1] * 32)
    executor = bytes([2] * 32)
    merchant = bytes([3] * 32)
    mint = bytes([4] * 32)
    vault = bytes([5] * 32)
    mandate_id_hash = bytes([6] * 32)
    tail = struct.pack(
        "<IQQQqq?qB",
        1,  # version
        15000,  # max_order_minor
        45000,  # daily_limit_minor
        spent_today_minor,
        20792,  # day_window
        1800000000,  # expires_at
        revoked,
        revoked_at,
        254,  # bump
    )
    return (
        discriminator
        + owner
        + executor
        + merchant
        + mint
        + vault
        + mandate_id_hash
        + tail
    )


class SolanaAdapterTests(unittest.TestCase):
    def test_base58_roundtrip(self) -> None:
        sample = b"\x00\x00" + bytes(range(30))
        encoded = b58encode(sample)
        self.assertTrue(encoded.startswith("11"))
        self.assertEqual(b58decode(encoded), sample)

    def test_parse_mandate_account_data(self) -> None:
        raw = _pack_mandate(revoked=True, revoked_at=1765000000, spent_today_minor=13500)
        decoded = parse_mandate_account_data(raw)
        self.assertEqual(decoded["owner"], b58encode(bytes([1] * 32)))
        self.assertEqual(decoded["merchant"], b58encode(bytes([3] * 32)))
        self.assertEqual(decoded["max_order_minor"], 15000)
        self.assertEqual(decoded["daily_limit_minor"], 45000)
        self.assertEqual(decoded["spent_today_minor"], 13500)
        self.assertTrue(decoded["revoked"])
        self.assertEqual(decoded["revoked_at"], 1765000000)
        self.assertEqual(decoded["bump"], 254)

    def test_audit_commitment_is_opaque_and_deterministic(self) -> None:
        c1 = compute_audit_commitment("order-1", "quote-digest-abc", 1)
        c2 = compute_audit_commitment("order-1", "quote-digest-abc", 1)
        self.assertEqual(c1, c2)
        self.assertEqual(len(c1), 64)
        self.assertNotIn("order-1", c1)

    def test_evaluate_spl_credit_from_tx(self) -> None:
        merchant = "Merchant11111111111111111111111111111111111"
        mint = "Mint1111111111111111111111111111111111111111"
        tx_ok = {
            "meta": {
                "err": None,
                "preTokenBalances": [
                    {
                        "accountIndex": 4,
                        "mint": mint,
                        "owner": merchant,
                        "uiTokenAmount": {"amount": "1000"},
                    }
                ],
                "postTokenBalances": [
                    {
                        "accountIndex": 4,
                        "mint": mint,
                        "owner": merchant,
                        "uiTokenAmount": {"amount": "14500"},
                    }
                ],
            }
        }
        res_ok = evaluate_spl_credit_from_tx(tx_ok, merchant, mint, 13500)
        self.assertTrue(res_ok["finalized"])
        self.assertTrue(res_ok["verified"])
        self.assertEqual(res_ok["credited_amount_minor"], 13500)

        res_wrong_amt = evaluate_spl_credit_from_tx(tx_ok, merchant, mint, 15000)
        self.assertFalse(res_wrong_amt["verified"])

        tx_failed = {"meta": {"err": {"InstructionError": [0, {"Custom": 6003}]}}}
        res_failed = evaluate_spl_credit_from_tx(tx_failed, merchant, mint, 13500)
        self.assertTrue(res_failed["finalized"])
        self.assertFalse(res_failed["verified"])

        res_pending = evaluate_spl_credit_from_tx(None, merchant, mint, 13500)
        self.assertFalse(res_pending["finalized"])
        self.assertFalse(res_pending["verified"])

    def test_fastapi_health_and_mocked_endpoints(self) -> None:
        client = TestClient(app)
        with patch(
            "solana.adapter.main.settings.solana_rpc_url",
            "https://devnet.helius-rpc.com/?api-key=secret-demo-key",
        ):
            health_resp = client.get("/health")
        self.assertEqual(health_resp.status_code, 200)
        self.assertEqual(health_resp.json()["service"], "solana-adapter")
        self.assertEqual(health_resp.json()["rpc_url"], "https://devnet.helius-rpc.com")
        self.assertNotIn("secret-demo-key", health_resp.text)

        raw_b64 = base64.b64encode(_pack_mandate()).decode("ascii")
        mock_account = {"value": {"data": [raw_b64, "base64"]}}
        with patch(
            "solana.adapter.rpc.rpc_call",
            new=AsyncMock(return_value=mock_account),
        ):
            resp = client.get(
                "/v1/solana/mandates/Mandate11111111111111111111111111111111111"
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["max_order_minor"], 15000)
            self.assertFalse(resp.json()["revoked"])

        merchant = "Merchant11111111111111111111111111111111111"
        mint = "Mint1111111111111111111111111111111111111111"
        tx_ok = {
            "meta": {
                "err": None,
                "preTokenBalances": [],
                "postTokenBalances": [
                    {
                        "accountIndex": 2,
                        "mint": mint,
                        "owner": merchant,
                        "uiTokenAmount": {"amount": "13500"},
                    }
                ],
            }
        }
        with patch(
            "solana.adapter.rpc.rpc_call",
            new=AsyncMock(return_value=tx_ok),
        ):
            verify_resp = client.get(
                "/v1/solana/receipts/Sig11111111111111111111111111111111111111/verify",
                params={"merchant": merchant, "mint": mint, "amount_minor": 13500},
            )
            self.assertEqual(verify_resp.status_code, 200)
            self.assertTrue(verify_resp.json()["verified"])


if __name__ == "__main__":
    unittest.main()
