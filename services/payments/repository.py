import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .models import AuthorizedOrder, InvoiceEvidenceReport, PaymentEvent, StoredOrder


class OrderConflict(ValueError):
    """An order ID was reused with different payment details."""


class UnknownOrder(LookupError):
    """No stored checkout exists for the requested order ID."""


class PaymentRepository:
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS payment_orders (
                    order_id TEXT PRIMARY KEY,
                    order_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    provider_reference TEXT,
                    checkout_url TEXT,
                    stripe_payment_intent TEXT,
                    refund_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS payment_events (
                    event_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL REFERENCES payment_orders(order_id),
                    provider TEXT NOT NULL,
                    status TEXT NOT NULL,
                    received_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS payment_events_order_id_idx
                    ON payment_events(order_id);
                CREATE TABLE IF NOT EXISTS invoice_evidence (
                    order_id TEXT NOT NULL REFERENCES payment_orders(order_id),
                    revision INTEGER NOT NULL,
                    submission_json TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(order_id, revision)
                );
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(payment_orders)").fetchall()
            }
            if "refund_id" not in columns:
                connection.execute("ALTER TABLE payment_orders ADD COLUMN refund_id TEXT")

    def reserve_checkout(self, order: AuthorizedOrder) -> tuple[bool, StoredOrder]:
        order_json = _dump_order(order)
        now = _now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM payment_orders WHERE order_id = ?", (order.order_id,)
            ).fetchone()
            if row is not None:
                if row["order_json"] != order_json:
                    raise OrderConflict("Order ID already exists with different order details")
                return False, _stored_order(row)
            connection.execute(
                """INSERT INTO payment_orders
                   (order_id, order_json, status, created_at, updated_at)
                   VALUES (?, ?, 'creating', ?, ?)""",
                (order.order_id, order_json, now, now),
            )
            row = connection.execute(
                "SELECT * FROM payment_orders WHERE order_id = ?", (order.order_id,)
            ).fetchone()
            return True, _stored_order(row)

    def get_order(self, order_id: str) -> StoredOrder:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM payment_orders WHERE order_id = ?", (order_id,)
            ).fetchone()
        if row is None:
            raise UnknownOrder(order_id)
        return _stored_order(row)

    def get_invoice_evidence(self, order_id: str) -> InvoiceEvidenceReport | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT report_json FROM invoice_evidence WHERE order_id = ? "
                "ORDER BY revision DESC LIMIT 1",
                (order_id,),
            ).fetchone()
        return (
            None
            if row is None
            else InvoiceEvidenceReport.model_validate_json(row["report_json"])
        )

    def save_invoice_evidence(
        self,
        order_id: str,
        submission_json: str,
        report: InvoiceEvidenceReport,
    ) -> tuple[bool, InvoiceEvidenceReport]:
        """Store one immutable invoice report per paid order; exact retries are idempotent."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            order_row = connection.execute(
                "SELECT status FROM payment_orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            if order_row is None:
                raise UnknownOrder(order_id)
            if order_row["status"] != "paid":
                raise OrderConflict("Invoice evidence can only be added to a paid order")
            existing = connection.execute(
                "SELECT revision, submission_json, report_json FROM invoice_evidence "
                "WHERE order_id = ? ORDER BY revision DESC",
                (order_id,),
            ).fetchone()
            if existing is not None and existing["submission_json"] == submission_json:
                return False, InvoiceEvidenceReport.model_validate_json(existing["report_json"])
            revision = 1 if existing is None else int(existing["revision"]) + 1
            saved_report = report.model_copy(update={"revision": revision})
            connection.execute(
                """INSERT INTO invoice_evidence
                   (order_id, revision, submission_json, report_json, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (order_id, revision, submission_json, saved_report.model_dump_json(), _now()),
            )
        return True, saved_report

    def mark_checkout_created(self, order_id: str, provider_reference: str, url: str) -> None:
        now = _now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status FROM payment_orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            if row is None:
                raise UnknownOrder(order_id)
            if row["status"] not in {"creating", "awaiting_customer", "pending"}:
                return
            connection.execute(
                """UPDATE payment_orders
                   SET status = 'awaiting_customer', provider_reference = ?,
                       checkout_url = ?, updated_at = ? WHERE order_id = ?""",
                (provider_reference, url, now, order_id),
            )

    def mark_pending(self, order_id: str) -> None:
        self._change_status(order_id, {"creating", "awaiting_customer", "pending"}, "pending")

    def begin_refund(self, order_id: str, refund_id: str) -> StoredOrder:
        now = _now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM payment_orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            if row is None:
                raise UnknownOrder(order_id)
            if row["status"] == "refund_pending":
                if row["refund_id"] != refund_id:
                    raise OrderConflict("A different refund request is already pending")
                return _stored_order(row)
            if row["status"] != "paid":
                raise OrderConflict("Only paid orders can be refunded")
            connection.execute(
                """UPDATE payment_orders
                   SET status='refund_pending', refund_id=?, updated_at=? WHERE order_id=?""",
                (refund_id, now, order_id),
            )
            updated = connection.execute(
                "SELECT * FROM payment_orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            return _stored_order(updated)

    def apply_event(self, event: PaymentEvent) -> bool:
        """Apply a verified provider event once after matching it to the stored order."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM payment_orders WHERE order_id = ?", (event.order_id,)
            ).fetchone()
            if row is None:
                raise UnknownOrder(event.order_id)
            order = AuthorizedOrder.model_validate(json.loads(row["order_json"]))
            if event.provider != order.route:
                raise OrderConflict("Payment event came from a different provider")
            if event.authorization_id != order.authorization_id:
                raise OrderConflict("Payment event authorization does not match the order")
            if not event.provider_reference:
                raise OrderConflict("Payment event is missing the provider reference")
            if event.amount_minor != order.total_minor or event.currency.upper() != order.currency:
                raise OrderConflict("Payment event amount or currency does not match the order")
            existing_reference = row["provider_reference"]
            if order.route == "stripe" and existing_reference not in {
                None,
                event.provider_reference,
            }:
                raise OrderConflict("Stripe event session does not match the stored checkout")
            if order.route == "flitt" and existing_reference not in {
                None,
                order.order_id,
                event.provider_reference,
            }:
                raise OrderConflict("Flitt payment ID does not match the stored checkout")
            duplicate = connection.execute(
                "SELECT 1 FROM payment_events WHERE event_id = ?", (event.event_id,)
            ).fetchone()
            if duplicate is not None:
                return False
            current = row["status"]
            allowed = {
                "pending": {"creating", "awaiting_customer", "pending"},
                "paid": {"creating", "awaiting_customer", "pending", "paid", "refund_pending"},
                "declined": {"creating", "awaiting_customer", "pending", "declined"},
                "expired": {"creating", "awaiting_customer", "pending", "expired"},
                "refunded": {"paid", "refund_pending", "refunded"},
            }
            if current not in allowed[event.status]:
                raise OrderConflict(f"Cannot change order status from {current} to {event.status}")
            now = _now()
            connection.execute(
                """INSERT INTO payment_events(event_id, order_id, provider, status, received_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (event.event_id, event.order_id, event.provider, event.status, now),
            )
            reference = (
                event.provider_reference
                if order.route == "flitt" or existing_reference is None
                else existing_reference
            )
            applied_status = (
                "refund_pending"
                if current == "refund_pending" and event.status == "paid"
                else event.status
            )
            connection.execute(
                """UPDATE payment_orders SET status=?, provider_reference=?, updated_at=?
                   WHERE order_id=?""",
                (applied_status, reference, now, event.order_id),
            )
            return True

    def set_stripe_payment_intent(self, order_id: str, payment_intent: str | None) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE payment_orders SET stripe_payment_intent=?, updated_at=? WHERE order_id=?",
                (payment_intent, _now(), order_id),
            )

    def get_stripe_payment_intent(self, order_id: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT stripe_payment_intent FROM payment_orders WHERE order_id=?", (order_id,)
            ).fetchone()
        return None if row is None else row["stripe_payment_intent"]

    def _change_status(self, order_id: str, allowed: set[str], status: str) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status FROM payment_orders WHERE order_id=?", (order_id,)
            ).fetchone()
            if row is None:
                raise UnknownOrder(order_id)
            if row["status"] not in allowed:
                raise OrderConflict(f"Cannot change order status from {row['status']} to {status}")
            connection.execute(
                "UPDATE payment_orders SET status=?, updated_at=? WHERE order_id=?",
                (status, _now(), order_id),
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def _dump_order(order: AuthorizedOrder) -> str:
    return json.dumps(order.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def _stored_order(row: sqlite3.Row) -> StoredOrder:
    return StoredOrder(
        order=AuthorizedOrder.model_validate(json.loads(row["order_json"])),
        status=row["status"],
        provider_reference=row["provider_reference"],
        checkout_url=row["checkout_url"],
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _now() -> str:
    return datetime.now(UTC).isoformat()
