import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from services.payments.authorization import (
    AuthorizationError,
    create_authorization_token,
    verify_authorization_token,
)
from services.payments.config import PaymentSettings
from services.payments.events import InvalidProviderEvent, parse_flitt_callback
from services.payments.models import AuthorizedOrder, PaymentEvent, PaymentLineItem
from services.payments.providers import FlittProvider, StripeProvider
from services.payments.repository import OrderConflict, PaymentRepository
from services.payments.signatures import flitt_signature

SECRET = "local-test-secret-value-with-32-characters"


def make_order(*, route: str = "flitt", order_id: str = "gaia-order-001") -> AuthorizedOrder:
    return AuthorizedOrder(
        order_id=order_id,
        quote_id="quote-001",
        merchant_id="tech-shop-001",
        currency="GEL",
        line_items=[
            PaymentLineItem(
                sku="ssd-1tb",
                name="1 TB external SSD",
                quantity=1,
                unit_amount_minor=13_000,
            )
        ],
        delivery_minor=500,
        total_minor=13_500,
        route=route,
        authorization_id="auth-001",
    )


def make_event(
    order: AuthorizedOrder,
    *,
    event_id: str = "provider-event-001",
    status: str = "paid",
    reference: str = "provider-ref-001",
) -> PaymentEvent:
    return PaymentEvent(
        event_id=event_id,
        order_id=order.order_id,
        authorization_id=order.authorization_id,
        provider=order.route,
        provider_reference=reference,
        status=status,
        amount_minor=order.total_minor,
        currency=order.currency,
    )


class AuthorizationTests(unittest.TestCase):
    def test_authorization_is_bound_to_order_and_expiry(self) -> None:
        order = make_order()
        token = create_authorization_token(order, secret=SECRET, issued_at=1_000, expires_at=1_090)
        verify_authorization_token(token, order, secret=SECRET, now=1_050)

        changed = order.model_copy(update={"total_minor": 14_000})
        with self.assertRaises(AuthorizationError):
            verify_authorization_token(token, changed, secret=SECRET, now=1_050)
        with self.assertRaises(AuthorizationError):
            verify_authorization_token(token, order, secret=SECRET, now=1_090)

    def test_tampered_token_is_rejected(self) -> None:
        order = make_order()
        token = create_authorization_token(order, secret=SECRET, issued_at=1_000, expires_at=1_090)
        with self.assertRaises(AuthorizationError):
            verify_authorization_token(token + "x", order, secret=SECRET, now=1_050)

    def test_authorization_lifetime_cannot_exceed_90_seconds(self) -> None:
        with self.assertRaises(ValueError):
            create_authorization_token(
                make_order(), secret=SECRET, issued_at=1_000, expires_at=1_091
            )


class EventTests(unittest.TestCase):
    def test_flitt_callback_requires_signature_and_authorization(self) -> None:
        payload: dict[str, object] = {
            "merchant_id": 1549901,
            "order_id": "gaia-order-001",
            "payment_id": "flitt-payment-01",
            "amount": 13500,
            "currency": "GEL",
            "order_status": "approved",
            "merchant_data": "auth-001",
        }
        payload["signature"] = flitt_signature(payload, "test")
        event = parse_flitt_callback(payload, secret="test", expected_merchant_id=1549901)
        self.assertEqual(event.authorization_id, "auth-001")
        self.assertEqual(event.status, "paid")

        payload["merchant_data"] = ""
        payload["signature"] = flitt_signature(payload, "test")
        with self.assertRaises(InvalidProviderEvent):
            parse_flitt_callback(payload, secret="test", expected_merchant_id=1549901)

    def test_flitt_delayed_decline_code_overrides_processing_status(self) -> None:
        payload: dict[str, object] = {
            "merchant_id": 1549901,
            "order_id": "gaia-order-001",
            "payment_id": "flitt-payment-02",
            "amount": 13500,
            "currency": "GEL",
            "order_status": "processing",
            "response_code": "1097",
            "merchant_data": "auth-001",
        }
        payload["signature"] = flitt_signature(payload, "test")
        event = parse_flitt_callback(payload, secret="test", expected_merchant_id=1549901)
        self.assertEqual(event.status, "declined")


class RepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        db = str(Path(self.temp_dir.name) / "gaia.sqlite3")
        self.repository = PaymentRepository(db)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_order_reservation_is_idempotent_and_rejects_reuse(self) -> None:
        order = make_order()
        created, stored = self.repository.reserve_checkout(order)
        self.assertTrue(created)
        self.assertEqual(stored.status, "creating")

        created_again, _ = self.repository.reserve_checkout(order)
        self.assertFalse(created_again)
        with self.assertRaises(OrderConflict):
            self.repository.reserve_checkout(order.model_copy(update={"total_minor": 14_000}))

    def test_provider_events_are_bound_deduplicated_and_refundable(self) -> None:
        order = make_order()
        self.repository.reserve_checkout(order)
        event = make_event(order)
        self.assertTrue(self.repository.apply_event(event))
        self.assertFalse(self.repository.apply_event(event))
        self.assertEqual(self.repository.get_order(order.order_id).status, "paid")

        with self.assertRaises(OrderConflict):
            self.repository.apply_event(
                make_event(order, event_id="wrong-auth", reference="ref-2").model_copy(
                    update={"authorization_id": "wrong-auth-id"}
                )
            )

        refund = self.repository.begin_refund(order.order_id, "refund-id-0001")
        self.assertEqual(refund.status, "refund_pending")
        with self.assertRaises(OrderConflict):
            self.repository.begin_refund(order.order_id, "refund-id-0002")

        self.repository.apply_event(
            make_event(order, event_id="refund-event-001", status="refunded")
        )
        self.assertEqual(self.repository.get_order(order.order_id).status, "refunded")

    def test_stripe_event_can_recover_reference_after_lost_checkout_response(self) -> None:
        order = make_order(route="stripe", order_id="stripe-order-001")
        self.repository.reserve_checkout(order)
        event = make_event(order, reference="cs_test_123")
        self.repository.apply_event(event)
        stored = self.repository.get_order(order.order_id)
        self.assertEqual(stored.provider_reference, "cs_test_123")
        self.assertEqual(stored.status, "paid")


class StripeProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.order = make_order(route="stripe", order_id="stripe-provider-order")
        settings = PaymentSettings(
            _env_file=None,
            payment_provider="stripe",
            stripe_secret_key="sk_test_gaia_local_fixture",
        )
        self.provider = StripeProvider(settings)

    async def test_checkout_uses_test_key_and_order_idempotency(self) -> None:
        session = SimpleNamespace(id="cs_test_123", url="https://checkout.stripe.com/c/pay/test")
        with patch(
            "services.payments.providers.stripe.checkout.Session.create_async",
            new_callable=AsyncMock,
            return_value=session,
        ) as create:
            checkout = await self.provider.create_checkout(self.order)

        self.assertEqual(checkout.provider_reference, "cs_test_123")
        self.assertEqual(
            create.await_args.kwargs["idempotency_key"], "gaia-checkout-stripe-provider-order"
        )
        self.assertEqual(create.await_args.kwargs["api_key"], "sk_test_gaia_local_fixture")

    async def test_status_and_refund_use_the_stored_checkout_reference(self) -> None:
        session = {
            "id": "cs_test_123",
            "client_reference_id": self.order.order_id,
            "payment_status": "paid",
            "status": "complete",
            "amount_total": self.order.total_minor,
            "currency": "gel",
            "payment_intent": "pi_test_123",
        }
        with (
            patch(
                "services.payments.providers.stripe.checkout.Session.retrieve_async",
                new_callable=AsyncMock,
                return_value=session,
            ) as retrieve,
            patch(
                "services.payments.providers.stripe.Refund.list_async",
                new_callable=AsyncMock,
                return_value=SimpleNamespace(data=[]),
            ),
        ):
            status = await self.provider.get_status(self.order, provider_reference="cs_test_123")
        self.assertEqual(status.status, "paid")
        self.assertEqual(retrieve.await_args.args[0], "cs_test_123")

        with (
            patch(
                "services.payments.providers.stripe.checkout.Session.retrieve_async",
                new_callable=AsyncMock,
                return_value=session,
            ),
            patch(
                "services.payments.providers.stripe.Refund.create_async",
                new_callable=AsyncMock,
                return_value={"status": "succeeded"},
            ) as refund,
        ):
            succeeded = await self.provider.refund(
                self.order,
                provider_reference="cs_test_123",
                refund_id="refund-test-0001",
                reason="Test refund",
            )
        self.assertTrue(succeeded)
        self.assertEqual(
            refund.await_args.kwargs["idempotency_key"], "gaia-refund-refund-test-0001"
        )
        self.assertEqual(refund.await_args.kwargs["payment_intent"], "pi_test_123")


class FlittProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_delayed_decline_response_code_is_terminal(self) -> None:
        provider = FlittProvider(PaymentSettings(_env_file=None))
        provider._flitt_request = AsyncMock(
            return_value={
                "order_status": "processing",
                "response_code": "1097",
                "actual_amount": "",
                "amount": "100",
                "reversal_amount": "0",
                "payment_id": "flitt-payment-03",
                "currency": "GEL",
            }
        )
        status = await provider.get_status(make_order(order_id="flitt-delayed-decline-test"))
        self.assertEqual(status.status, "declined")

    async def test_processing_without_response_code_stays_pending(self) -> None:
        provider = FlittProvider(PaymentSettings(_env_file=None))
        provider._flitt_request = AsyncMock(
            return_value={
                "order_status": "processing",
                "response_code": "",
                "actual_amount": "",
                "amount": "100",
                "reversal_amount": "0",
                "payment_id": "flitt-payment-04",
                "currency": "GEL",
            }
        )
        status = await provider.get_status(make_order(order_id="flitt-pending-test"))
        self.assertEqual(status.status, "pending")


if __name__ == "__main__":
    unittest.main()
