import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from contracts.payment_authorization import verify_authorization_token
from services.gatekeeper.main import create_app
from services.gatekeeper.models import (
    EvaluationRequest,
    MandateGrant,
    PurchaseIntent,
    ReviewRequest,
)
from services.gatekeeper.payment_client import PaymentRejected, PaymentUncertain
from services.gatekeeper.policy import evaluate_purchase
from services.gatekeeper.service import Conflict, PaymentFailed, Refused, VeriGuard
from services.gatekeeper.settings import Settings
from services.gatekeeper.store import Store

FIXTURES = Path(__file__).resolve().parents[3] / "contracts" / "fixtures"
SECRET = "local-test-secret-value-with-32-characters"
START = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def mandate(**changes) -> MandateGrant:
    return MandateGrant.model_validate({**fixture("mandate-demo.json"), **changes})


def intent(name: str = "ssd-clean-order.json", **changes) -> PurchaseIntent:
    return PurchaseIntent.model_validate({**fixture(name)["intent"], **changes})


class CountingPaymentStub:
    """Counts every call that reaches the payment adapter."""

    def __init__(self) -> None:
        self.checkouts: list[tuple[object, str]] = []
        self.status: dict[str, str | dict[str, str]] = {}
        self.fail_with: Exception | None = None
        self.lock = threading.Lock()

    def create_checkout(self, order, token):
        with self.lock:
            self.checkouts.append((order, token))
        if self.fail_with is not None:
            raise self.fail_with
        verify_authorization_token(token, order, secret=SECRET, now=int(START.timestamp()))
        return {
            "order_id": order.order_id,
            "provider": order.route,
            "provider_reference": f"ref-{order.order_id}",
            "checkout_url": f"https://sandbox.example/{order.order_id}",
            "status": "awaiting_customer",
        }

    def get_order(self, order_id):
        if order_id not in self.status:
            return None
        if isinstance(self.status[order_id], dict):
            return self.status[order_id]
        return {"status": self.status[order_id], "provider_reference": f"ref-{order_id}"}


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


class VeriGuardTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "gaia.sqlite3")
        self.payments = CountingPaymentStub()
        self.clock = Clock()
        self.guard = VeriGuard(
            Store(self.db_path),
            payment_provider="flitt",
            payment_client=self.payments,
            authorization_secret=SECRET,
            authorization_ttl=timedelta(minutes=5),
            clock=self.clock,
        )
        self.guard.put_mandate(mandate())

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def event_types(self, order_id: str) -> list[str]:
        return [event.type for event in self.guard.audit_events(order_id=order_id)]


class DecisionTests(VeriGuardTestCase):
    def test_clean_order_is_allowed_reserved_and_paid_once(self) -> None:
        decision = self.guard.decide(intent())
        self.assertEqual(decision.outcome, "allow")
        self.assertEqual(decision.status, "authorized")
        self.assertEqual(decision.reservation.status, "held")
        self.assertEqual(decision.authorization.amount_minor, 13_500)
        self.assertEqual(decision.authorization.quote_digest, decision.quote_digest)

        result = self.guard.checkout("order-demo-001")
        self.assertEqual(result.provider, "flitt")
        self.assertEqual(len(self.payments.checkouts), 1)
        order, _ = self.payments.checkouts[0]
        self.assertEqual(order.total_minor, 13_500)
        self.assertEqual(order.authorization_id, decision.authorization.authorization_id)

        with self.assertRaises(Conflict):
            self.guard.checkout("order-demo-001")
        self.assertEqual(len(self.payments.checkouts), 1, "authorization must be single-use")

    def test_replaying_the_same_quote_is_idempotent(self) -> None:
        first = self.guard.decide(intent())
        second = self.guard.decide(intent())
        self.assertEqual(first.decision_id, second.decision_id)
        self.assertEqual(self.guard.get_mandate("mandate-demo-001").usage_today.orders, 1)

    def test_changed_quote_goes_to_review_and_rejection_makes_no_payment_call(self) -> None:
        decision = self.guard.decide(intent("ssd-changed-quote.json"))
        self.assertEqual(decision.outcome, "review")
        self.assertEqual(decision.reasons, ["order_over_limit"])
        self.assertIsNone(decision.authorization)
        self.assertIsNone(decision.reservation)

        rejected = self.guard.review(
            "order-demo-002",
            ReviewRequest(action="reject", quote_digest=decision.quote_digest, reviewer_id="c1"),
        )
        self.assertEqual(rejected.status, "rejected")
        with self.assertRaises(Conflict):
            self.guard.checkout("order-demo-002")
        self.assertEqual(self.payments.checkouts, [])

    def test_reviewer_approval_binds_to_the_exact_quote(self) -> None:
        decision = self.guard.decide(intent("ssd-changed-quote.json"))
        with self.assertRaises(Conflict):
            self.guard.review(
                "order-demo-002",
                ReviewRequest(action="approve", quote_digest="0" * 64, reviewer_id="c1"),
            )
        approved = self.guard.review(
            "order-demo-002",
            ReviewRequest(action="approve", quote_digest=decision.quote_digest, reviewer_id="c1"),
        )
        self.assertEqual(approved.outcome, "allow")
        self.assertIn("reviewer_approved", approved.reasons)
        self.assertEqual(approved.authorization.amount_minor, 16_000)
        self.guard.checkout("order-demo-002")
        self.assertEqual(self.payments.checkouts[0][0].total_minor, 16_000)

    def test_original_authorization_cannot_pay_a_revised_quote(self) -> None:
        original = self.guard.decide(intent())
        revised = self.guard.decide(
            intent(delivery_minor=3_000, total_minor=16_000, quote_id="quote-demo-001b")
        )
        self.assertEqual(revised.outcome, "review")
        self.assertIsNone(revised.authorization)
        self.assertEqual(revised.reservation.status, "released")
        with self.assertRaises(Conflict):
            self.guard.checkout("order-demo-001")
        self.assertEqual(self.payments.checkouts, [])
        self.assertIn("order_superseded", self.event_types("order-demo-001"))
        self.assertNotEqual(original.quote_digest, revised.quote_digest)

    def test_blocked_reasons(self) -> None:
        cases = {
            "merchant_not_allowed": intent(merchant_id="unknown-shop", order_id="o-m"),
            "agent_not_authorized": intent(agent_id="other-agent", order_id="o-a"),
            "mandate_version_mismatch": intent(mandate_version=2, order_id="o-v"),
            "mandate_not_found": intent(mandate_id="nope", order_id="o-n"),
            "total_mismatch": intent(total_minor=100, order_id="o-t"),
            "route_not_enabled": intent(route="stripe", order_id="o-r"),
            "quote_expired": intent(quote_expires_at="2026-12-01T00:00:00Z", order_id="o-q"),
        }
        for reason, purchase in cases.items():
            with self.subTest(reason=reason):
                decision = self.guard.decide(purchase)
                self.assertEqual(decision.outcome, "block")
                self.assertIn(reason, decision.reasons)
                self.assertIsNone(decision.reservation)
                with self.assertRaises(Conflict):
                    self.guard.checkout(purchase.order_id)
        self.assertEqual(self.payments.checkouts, [])


class MandateTests(VeriGuardTestCase):
    def test_revocation_kills_unused_authority_and_blocks_new_orders(self) -> None:
        self.guard.decide(intent())
        record = self.guard.revoke_mandate("mandate-demo-001", "customer_revoked")
        self.assertEqual(record.status, "revoked")
        self.assertEqual(record.usage_today.orders, 0, "held budget is released")

        self.assertEqual(self.guard.get_order("order-demo-001").status, "revoked")
        with self.assertRaises(Conflict):
            self.guard.checkout("order-demo-001")
        after = self.guard.decide(intent(order_id="order-after-revoke"))
        self.assertEqual(after.outcome, "block")
        self.assertIn("mandate_revoked", after.reasons)
        self.assertEqual(self.payments.checkouts, [])

        with self.assertRaises(Conflict):
            self.guard.put_mandate(mandate(version=2))

    def test_new_mandate_version_invalidates_authority_at_checkout(self) -> None:
        self.guard.decide(intent())
        self.guard.put_mandate(mandate(version=2, max_order_minor=10_000))
        with self.assertRaises(Refused) as refused:
            self.guard.checkout("order-demo-001")
        self.assertIn("mandate_version_mismatch", refused.exception.reasons)
        self.assertEqual(self.payments.checkouts, [])
        self.assertEqual(self.guard.get_order("order-demo-001").reservation.status, "released")

    def test_mandate_versions_only_increase(self) -> None:
        with self.assertRaises(Conflict):
            self.guard.put_mandate(mandate(max_order_minor=1))
        self.guard.put_mandate(mandate())  # identical replay is fine

    def test_expired_authorization_releases_the_reservation(self) -> None:
        self.guard.decide(intent())
        self.clock.now = START + timedelta(minutes=6)
        with self.assertRaises(Conflict):
            self.guard.checkout("order-demo-001")
        order = self.guard.get_order("order-demo-001")
        self.assertEqual(order.status, "authorization_expired")
        self.assertEqual(order.reservation.status, "released")
        self.assertEqual(self.payments.checkouts, [])


class ReservationTests(VeriGuardTestCase):
    def test_concurrent_orders_cannot_both_take_the_last_order_slot(self) -> None:
        self.guard.put_mandate(mandate(version=2, daily_order_limit=1))
        outcomes: list[str] = []
        errors: list[Exception] = []

        def place(n: int) -> None:
            try:
                decision = self.guard.decide(intent(order_id=f"race-{n}", mandate_version=2))
                outcomes.append(decision.outcome)
            except Exception as exc:  # pragma: no cover - surfaced below
                errors.append(exc)

        threads = [threading.Thread(target=place, args=(n,)) for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(outcomes.count("allow"), 1)
        self.assertEqual(outcomes.count("block"), 7)
        self.assertEqual(self.guard.get_mandate("mandate-demo-001").usage_today.orders, 1)

    def test_daily_spend_limit(self) -> None:
        self.guard.put_mandate(
            mandate(version=2, daily_order_limit=5, daily_spend_limit_minor=20_000)
        )
        first = self.guard.decide(intent(order_id="spend-1", mandate_version=2))
        second = self.guard.decide(intent(order_id="spend-2", mandate_version=2))
        self.assertEqual(first.outcome, "allow")
        self.assertEqual(second.outcome, "block")
        self.assertEqual(second.reasons, ["daily_spend_limit_reached"])

    def test_declined_payment_releases_budget_and_duplicate_reconcile_is_one_change(
        self,
    ) -> None:
        self.guard.decide(intent())
        self.guard.checkout("order-demo-001")
        self.payments.status["order-demo-001"] = "declined"
        self.assertEqual(self.guard.reconcile("order-demo-001").status, "declined")
        self.assertEqual(self.guard.reconcile("order-demo-001").status, "declined")
        self.assertEqual(self.event_types("order-demo-001").count("payment_outcome"), 1)
        self.assertEqual(self.guard.get_mandate("mandate-demo-001").usage_today.orders, 0)

    def test_paid_then_refunded(self) -> None:
        self.guard.decide(intent())
        self.guard.checkout("order-demo-001")
        self.payments.status["order-demo-001"] = "paid"
        paid = self.guard.reconcile("order-demo-001")
        self.assertEqual((paid.status, paid.reservation.status), ("paid", "captured"))
        self.payments.status["order-demo-001"] = "refunded"
        refunded = self.guard.reconcile("order-demo-001")
        self.assertEqual((refunded.status, refunded.reservation.status), ("refunded", "released"))

    def test_uncertain_checkout_keeps_reservation_until_reconciled(self) -> None:
        self.guard.decide(intent())
        self.payments.fail_with = PaymentUncertain("timeout")
        with self.assertRaises(PaymentFailed) as failed:
            self.guard.checkout("order-demo-001")
        self.assertTrue(failed.exception.uncertain)
        order = self.guard.get_order("order-demo-001")
        self.assertEqual((order.status, order.reservation.status), ("payment_pending", "held"))
        self.assertEqual(self.guard.reconcile("order-demo-001").status, "payment_pending")
        self.payments.status["order-demo-001"] = "paid"
        self.assertEqual(self.guard.reconcile("order-demo-001").status, "paid")

    def test_reconcile_recovers_checkout_link_after_lost_response(self) -> None:
        self.guard.decide(intent())
        self.payments.fail_with = PaymentUncertain("response lost after checkout creation")
        with self.assertRaises(PaymentFailed):
            self.guard.checkout("order-demo-001")

        self.payments.fail_with = None
        self.payments.status["order-demo-001"] = {
            "status": "pending",
            "provider_reference": "provider-order-001",
            "checkout_url": "https://sandbox.example/order-demo-001",
        }
        recovered = self.guard.reconcile("order-demo-001")

        self.assertEqual(recovered.status, "submitted")
        self.assertEqual(recovered.provider_reference, "provider-order-001")
        self.assertEqual(recovered.checkout_url, "https://sandbox.example/order-demo-001")
        self.assertIn("checkout_recovered", self.event_types("order-demo-001"))

    def test_rejected_checkout_releases_reservation(self) -> None:
        self.guard.decide(intent())
        self.payments.fail_with = PaymentRejected("bad signature")
        with self.assertRaises(PaymentFailed):
            self.guard.checkout("order-demo-001")
        order = self.guard.get_order("order-demo-001")
        self.assertEqual((order.status, order.reservation.status), ("payment_rejected", "released"))

    def test_quote_cannot_change_after_submission(self) -> None:
        self.guard.decide(intent())
        self.guard.checkout("order-demo-001")
        with self.assertRaises(Conflict):
            self.guard.decide(intent(delivery_minor=0, total_minor=13_000))


class AuditTests(VeriGuardTestCase):
    def test_audit_trail_is_append_only(self) -> None:
        self.guard.decide(intent())
        self.assertEqual(self.event_types("order-demo-001"), ["decision", "authorization_issued"])
        connection = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                connection.execute("DELETE FROM veriguard_audit_events")
            with self.assertRaises(sqlite3.DatabaseError):
                connection.execute("UPDATE veriguard_audit_events SET type = 'x'")
        finally:
            connection.close()


class SharedDatabaseTests(VeriGuardTestCase):
    def test_veriguard_and_payments_share_one_database_file(self) -> None:
        from services.payments.repository import PaymentRepository

        PaymentRepository(self.db_path)
        self.guard.decide(intent())
        connection = sqlite3.connect(self.db_path)
        try:
            tables = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
        finally:
            connection.close()
        self.assertIn("payment_orders", tables)
        self.assertIn("veriguard_orders", tables)
        self.assertFalse({"orders", "mandates", "audit_events"} & tables)


class ApiTests(VeriGuardTestCase):
    def setUp(self) -> None:
        super().setUp()
        config = Settings(_env_file=None, gaia_database_path=self.db_path)
        self.client = TestClient(create_app(self.guard, config))

    def test_full_flow_over_http(self) -> None:
        created = self.client.post("/v1/mandates", json=fixture("mandate-demo.json"))
        self.assertEqual(created.status_code, 201, created.text)

        decision = self.client.post("/v1/decisions", json=fixture("ssd-clean-order.json")["intent"])
        self.assertEqual(decision.status_code, 200, decision.text)
        self.assertEqual(decision.json()["outcome"], "allow")
        self.assertNotIn("token", decision.text)

        checkout = self.client.post("/v1/orders/order-demo-001/checkout")
        self.assertEqual(checkout.status_code, 200, checkout.text)
        self.assertEqual(self.client.post("/v1/orders/order-demo-001/checkout").status_code, 409)

        review = self.client.post(
            "/v1/decisions", json=fixture("ssd-changed-quote.json")["intent"]
        ).json()
        self.assertEqual(review["outcome"], "review")
        rejected = self.client.post(
            "/v1/orders/order-demo-002/review",
            json={"action": "reject", "quote_digest": review["quote_digest"], "reviewer_id": "c"},
        )
        self.assertEqual(rejected.json()["status"], "rejected")

        revoked = self.client.post("/v1/mandates/mandate-demo-001/revoke", json={})
        self.assertEqual(revoked.json()["status"], "revoked")
        events = self.client.get("/v1/audit-events", params={"mandate_id": "mandate-demo-001"})
        self.assertIn("mandate_revoked", [e["type"] for e in events.json()])
        self.assertEqual(len(self.payments.checkouts), 1)

    def test_decision_fixtures_match_the_contract(self) -> None:
        from services.gatekeeper.models import Decision

        for name in ("decision-allow.json", "decision-review.json"):
            with self.subTest(name=name):
                Decision.model_validate(fixture(name))

    def test_stateless_evaluation_still_works(self) -> None:
        clean = evaluate_purchase(EvaluationRequest.model_validate(fixture("ssd-clean-order.json")))
        changed = evaluate_purchase(
            EvaluationRequest.model_validate(fixture("ssd-changed-quote.json"))
        )
        self.assertEqual(clean.outcome, "allow")
        self.assertEqual((changed.outcome, changed.reasons), ("review", ["order_over_limit"]))


if __name__ == "__main__":
    unittest.main()
