from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.payments.config import PaymentSettings
from services.payments.providers import PaymentProviderError, StripeProvider
from services.payments.tests.test_payments import make_order


@pytest.mark.asyncio
async def test_autopay_confirms_exact_authorized_amount_with_stable_idempotency():
    cfg = PaymentSettings(
        payment_provider="stripe",
        stripe_secret_key="sk_test_example",
        stripe_test_autopay_enabled=True,
    )
    order = make_order(route="stripe")
    with patch("stripe.PaymentIntent.create_async", new_callable=AsyncMock) as create:
        create.return_value = SimpleNamespace(
            id="pi_test_001", get=lambda key: False if key == "livemode" else None
        )
        result = await StripeProvider(cfg).create_checkout(order)
    assert result.provider_reference == "pi_test_001"
    assert create.call_args.kwargs["amount"] == order.total_minor
    assert create.call_args.kwargs["currency"] == "gel"
    assert create.call_args.kwargs["confirm"] is True
    assert create.call_args.kwargs["payment_method"] == "pm_card_visa"
    assert create.call_args.kwargs["idempotency_key"] == f"gaia-autopay-{order.order_id}"


@pytest.mark.asyncio
async def test_autopay_status_refuses_wrong_order_or_live_object():
    cfg = PaymentSettings(payment_provider="stripe", stripe_secret_key="sk_test_example")
    order = make_order(route="stripe")
    with patch("stripe.PaymentIntent.retrieve_async", new_callable=AsyncMock) as retrieve:
        retrieve.return_value = {"livemode": False, "metadata": {"order_id": "another-order"}}
        with pytest.raises(PaymentProviderError):
            await StripeProvider(cfg).get_status(order, provider_reference="pi_other")


def test_autopay_cannot_enable_a_live_key_or_flitt_profile():
    with pytest.raises(ValueError):
        PaymentSettings(
            payment_provider="stripe",
            stripe_secret_key="sk_live_example",
            stripe_test_autopay_enabled=True,
        )
    with pytest.raises(ValueError):
        PaymentSettings(payment_provider="flitt", stripe_test_autopay_enabled=True)
