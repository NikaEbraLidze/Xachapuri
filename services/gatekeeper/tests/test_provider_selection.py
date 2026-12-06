"""A UI preference cannot change payment authority or reroute existing orders."""

import pytest
from unittest.mock import AsyncMock, patch

from services.gatekeeper.service import VeriGuard
from services.gatekeeper.settings import Settings
from services.gatekeeper.store import Store
from services.gatekeeper.tests.test_gatekeeper import CountingPaymentStub, Clock, SECRET, intent, mandate
from services.payments.config import PaymentSettings
from services.payments.models import CheckoutLink, CheckoutRequest
from services.payments.repository import PaymentRepository
from services.payments.tests.test_payments import make_order
from contracts.payment_authorization import create_authorization_token


@pytest.mark.parametrize("route", ["flitt", "stripe", "solana_devnet"])
def test_selected_provider_is_authorized_and_original_route_reconciles(tmp_path, route):
    clients = {name: CountingPaymentStub() for name in ("flitt", "stripe", "solana_devnet")}
    guard = VeriGuard(Store(str(tmp_path / "orders.sqlite3")), payment_provider="flitt",
        enabled_payment_routes=tuple(clients), payment_client=clients["flitt"],
        payment_clients=clients, authorization_secret=SECRET, clock=Clock())
    guard.put_mandate(mandate(allowed_routes=list(clients)))
    order = intent(route=route)
    assert guard.decide(order).status == "authorized"
    assert guard.checkout(order.order_id).provider == route
    assert len(clients[route].checkouts) == 1
    assert sum(len(client.checkouts) for client in clients.values()) == 1
    # Changing the default/enabled routes after checkout cannot relabel the old order.
    guard.payment_provider = "stripe" if route != "stripe" else "flitt"
    guard.enabled_payment_routes = (guard.payment_provider,)
    clients[route].status[order.order_id] = "paid"
    assert guard.reconcile(order.order_id).status == "paid"


def test_ui_selection_cannot_expand_mandate_permissions(tmp_path):
    client = CountingPaymentStub()
    guard = VeriGuard(Store(str(tmp_path / "orders.sqlite3")), payment_provider="flitt",
        enabled_payment_routes=("flitt", "stripe", "solana_devnet"), payment_client=client,
        authorization_secret=SECRET, clock=Clock())
    guard.put_mandate(mandate(allowed_routes=["flitt"]))
    for route in ("stripe", "solana_devnet"):
        decision = guard.decide(intent(route=route, order_id=f"blocked-{route}"))
        assert decision.outcome == "block" and "route_not_allowed" in decision.reasons
    assert not client.checkouts


def test_routes_are_explicit_and_live_keys_are_refused():
    assert Settings(_env_file=None).enabled_payment_routes == ("flitt",)
    assert Settings(_env_file=None, payment_enabled_providers="flitt,stripe,solana_devnet").enabled_payment_routes == ("flitt", "stripe", "solana_devnet")
    with pytest.raises(ValueError):
        PaymentSettings(_env_file=None, payment_enabled_providers="flitt,stripe", stripe_secret_key="sk_live_forbidden")
    cfg = PaymentSettings(_env_file=None, payment_enabled_providers="flitt,stripe,solana_devnet", stripe_secret_key="sk_test_example")
    assert cfg.enabled_payment_routes == ("flitt", "stripe")


@pytest.mark.asyncio
async def test_card_service_accepts_selected_stripe_with_flitt_default(tmp_path):
    from services.payments import main
    cfg = PaymentSettings(_env_file=None, payment_enabled_providers="flitt,stripe",
        stripe_secret_key="sk_test_example", gaia_authorization_secret=SECRET)
    order = make_order(route="stripe")
    provider = AsyncMock()
    provider.create_checkout.return_value = CheckoutLink(order_id=order.order_id,
        provider="stripe", provider_reference="cs_test_selected",
        checkout_url="https://checkout.stripe.com/test-selected")
    with patch.object(main, "settings", cfg), patch.object(main, "repository", PaymentRepository(str(tmp_path / "payments.sqlite3"))), patch.object(main, "_provider", return_value=provider) as factory:
        result = await main.create_checkout(CheckoutRequest(order=order,
            authorization_token=create_authorization_token(order, secret=SECRET)))
    assert result.provider == "stripe"
    factory.assert_called_once_with("stripe")
    provider.create_checkout.assert_awaited_once()
