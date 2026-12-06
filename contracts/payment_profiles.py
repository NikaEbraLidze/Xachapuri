"""Explicit sandbox route allowlist; PAYMENT_PROVIDER remains the default."""


def enabled_routes(default: str, configured: str | None) -> tuple[str, ...]:
    routes = tuple(dict.fromkeys(part.strip() for part in (configured or default).split(",")))
    if not routes or any(route not in {"flitt", "stripe", "solana_devnet"} for route in routes):
        raise ValueError("PAYMENT_ENABLED_PROVIDERS must contain supported payment routes")
    if default not in routes:
        raise ValueError("PAYMENT_ENABLED_PROVIDERS must include PAYMENT_PROVIDER")
    return routes
