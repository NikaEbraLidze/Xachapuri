import hashlib
import hmac
from collections.abc import Mapping


def flitt_signature(parameters: Mapping[str, object], secret: str) -> str:
    """Build the Flitt SHA-1 signature from sorted, nonempty request fields."""
    parts = [secret]
    parts.extend(
        str(value)
        for key, value in sorted(parameters.items())
        if key not in {"signature", "response_signature_string"} and value not in (None, "")
    )
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def verify_flitt_signature(parameters: Mapping[str, object], secret: str) -> bool:
    supplied = parameters.get("signature")
    return isinstance(supplied, str) and hmac.compare_digest(
        supplied, flitt_signature(parameters, secret)
    )
