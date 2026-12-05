import base64
import hashlib
import struct
from typing import Any

import httpx

_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BASE58_INDEX = {ch: idx for idx, ch in enumerate(_BASE58_ALPHABET)}
_MANDATE_ACCOUNT_SIZE = 254


def b58encode(data: bytes) -> str:
    """Encode raw bytes into Bitcoin/Solana base58 string."""
    num = int.from_bytes(data, "big")
    chars: list[str] = []
    while num > 0:
        num, rem = divmod(num, 58)
        chars.append(_BASE58_ALPHABET[rem])
    leading_zeros = len(data) - len(data.lstrip(b"\x00"))
    return ("1" * leading_zeros) + "".join(reversed(chars))


def b58decode(text: str) -> bytes:
    """Decode a base58 string into raw bytes."""
    if not text:
        return b""
    num = 0
    for ch in text:
        if ch not in _BASE58_INDEX:
            raise ValueError(f"Invalid base58 character: {ch}")
        num = num * 58 + _BASE58_INDEX[ch]
    raw = num.to_bytes((num.bit_length() + 7) // 8, "big") if num > 0 else b""
    leading_ones = len(text) - len(text.lstrip("1"))
    return (b"\x00" * leading_ones) + raw


def compute_id_hash(value: str) -> bytes:
    """Compute the 32-byte SHA-256 hash used as a PDA seed."""
    return hashlib.sha256(value.encode("utf-8")).digest()


def compute_audit_commitment(
    order_id: str, quote_digest: str, mandate_version: int
) -> str:
    """Compute an opaque SHA-256 audit commitment keeping private data off-chain."""
    payload = f"{order_id}|{quote_digest}|{mandate_version}".encode()
    return hashlib.sha256(payload).hexdigest()


def parse_mandate_account_data(raw: bytes) -> dict[str, Any]:
    """Decode Anchor Mandate account bytes matching solana/programs/gaia_mandate."""
    if len(raw) < _MANDATE_ACCOUNT_SIZE:
        raise ValueError(
            f"Mandate account data too short: {len(raw)} bytes (expected {_MANDATE_ACCOUNT_SIZE})"
        )

    offset = 8  # Skip Anchor 8-byte account discriminator.
    pubkeys: list[str] = []
    for _ in range(5):
        pubkeys.append(b58encode(raw[offset : offset + 32]))
        offset += 32

    mandate_id_hash = raw[offset : offset + 32].hex()
    offset += 32

    (
        version,
        max_order_minor,
        daily_limit_minor,
        spent_today_minor,
        day_window,
        expires_at,
        revoked,
        revoked_at,
        bump,
    ) = struct.unpack("<IQQQqq?qB", raw[offset : offset + 62])

    return {
        "owner": pubkeys[0],
        "executor": pubkeys[1],
        "merchant": pubkeys[2],
        "mint": pubkeys[3],
        "vault": pubkeys[4],
        "mandate_id_hash": mandate_id_hash,
        "version": version,
        "max_order_minor": max_order_minor,
        "daily_limit_minor": daily_limit_minor,
        "spent_today_minor": spent_today_minor,
        "day_window": day_window,
        "expires_at": expires_at,
        "revoked": revoked,
        "revoked_at": revoked_at,
        "bump": bump,
    }


async def rpc_call(rpc_url: str, method: str, params: list[Any]) -> Any:
    """Execute a Solana JSON-RPC call and return the result field."""
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(rpc_url, json=payload)
    response.raise_for_status()
    body = response.json()
    if "error" in body and body["error"] is not None:
        raise RuntimeError(f"Solana RPC error: {body['error']}")
    return body.get("result")


async def fetch_mandate_status(rpc_url: str, mandate_pda: str) -> dict[str, Any]:
    """Fetch and decode an on-chain Mandate PDA account."""
    result = await rpc_call(
        rpc_url,
        "getAccountInfo",
        [mandate_pda, {"encoding": "base64", "commitment": "confirmed"}],
    )
    value = (result or {}).get("value")
    if value is None:
        raise LookupError(f"Mandate account not found: {mandate_pda}")
    encoded = value["data"][0]
    raw = base64.b64decode(encoded)
    decoded = parse_mandate_account_data(raw)
    decoded["mandate_pda"] = mandate_pda
    return decoded


def evaluate_spl_credit_from_tx(
    tx_result: dict[str, Any] | None,
    expected_merchant: str,
    expected_mint: str,
    expected_amount_minor: int,
) -> dict[str, Any]:
    """Verify exact SPL token credit to the merchant from a finalized getTransaction payload."""
    if tx_result is None:
        return {
            "finalized": False,
            "credited_amount_minor": 0,
            "verified": False,
        }

    meta = tx_result.get("meta") or {}
    if meta.get("err") is not None:
        return {
            "finalized": True,
            "credited_amount_minor": 0,
            "verified": False,
        }

    pre_by_idx: dict[int, int] = {}
    for entry in meta.get("preTokenBalances") or []:
        if entry.get("owner") == expected_merchant and entry.get("mint") == expected_mint:
            idx = int(entry["accountIndex"])
            pre_by_idx[idx] = int(entry["uiTokenAmount"]["amount"])

    credited = 0
    matched_post = False
    for entry in meta.get("postTokenBalances") or []:
        if entry.get("owner") == expected_merchant and entry.get("mint") == expected_mint:
            matched_post = True
            idx = int(entry["accountIndex"])
            post_amt = int(entry["uiTokenAmount"]["amount"])
            pre_amt = pre_by_idx.get(idx, 0)
            credited += post_amt - pre_amt

    return {
        "finalized": True,
        "credited_amount_minor": credited,
        "verified": matched_post and credited == expected_amount_minor,
    }


async def verify_finalized_spl_credit(
    rpc_url: str,
    signature: str,
    expected_merchant: str,
    expected_mint: str,
    expected_amount_minor: int,
) -> dict[str, Any]:
    """Fetch a finalized transaction on Devnet and verify the exact merchant token credit."""
    tx_result = await rpc_call(
        rpc_url,
        "getTransaction",
        [
            signature,
            {
                "encoding": "jsonParsed",
                "commitment": "finalized",
                "maxSupportedTransactionVersion": 0,
            },
        ],
    )
    return evaluate_spl_credit_from_tx(
        tx_result, expected_merchant, expected_mint, expected_amount_minor
    )
