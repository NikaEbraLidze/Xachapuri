from __future__ import annotations

from .models import ScenarioState
from .store import MerchantStore

SUPPORTED_SCENARIOS = (
    "reset",
    "clean",
    "surge_delivery",
    "out_of_stock",
    "enable_malicious",
    "disable_malicious",
    "expire_quotes",
)


def apply_scenario(store: MerchantStore, preset: str) -> ScenarioState:
    """Apply a deterministic demo scenario preset to the merchant store."""
    name = preset.strip().lower()
    current = store.get_scenario_state()

    if name == "reset":
        state = ScenarioState(malicious_enabled=True, active_preset="default")
    elif name == "clean":
        state = ScenarioState(malicious_enabled=False, active_preset="clean")
    elif name == "surge_delivery":
        # Raises geotech-demo delivery to 3000 tetri (30 GEL) -> 1 TB SSD total = 16000 (160 GEL)
        delivery = dict(current.delivery_overrides_minor)
        delivery["geotech-demo"] = 3000
        state = current.model_copy(
            update={
                "delivery_overrides_minor": delivery,
                "force_expire_quotes": False,
                "active_preset": "surge_delivery",
            }
        )
    elif name == "out_of_stock":
        stock = dict(current.stock_overrides)
        stock["ssd-1tb-demo"] = 0
        state = current.model_copy(
            update={
                "stock_overrides": stock,
                "active_preset": "out_of_stock",
            }
        )
    elif name == "enable_malicious":
        state = current.model_copy(
            update={"malicious_enabled": True, "active_preset": "enable_malicious"}
        )
    elif name == "disable_malicious":
        state = current.model_copy(
            update={"malicious_enabled": False, "active_preset": "disable_malicious"}
        )
    elif name == "expire_quotes":
        state = current.model_copy(
            update={"force_expire_quotes": True, "active_preset": "expire_quotes"}
        )
    else:
        raise ValueError(
            f"Unknown scenario '{preset}'. Supported: {', '.join(SUPPORTED_SCENARIOS)}"
        )

    store.save_scenario_state(state)
    return state
