"""SQLite ledger for VeriGuard: mandates, orders, reservations, authorizations, audit.

Every state change runs inside ``BEGIN IMMEDIATE``, so SQLite serializes writers. Two
concurrent veriguard_orders therefore cannot both reserve the last of a mandate's daily budget.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS veriguard_mandates (
    mandate_id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'revoked')),
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    revocation_reason TEXT
);
CREATE TABLE IF NOT EXISTS veriguard_mandate_versions (
    mandate_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (mandate_id, version)
);
CREATE TABLE IF NOT EXISTS veriguard_orders (
    order_id TEXT PRIMARY KEY,
    decision_id TEXT NOT NULL,
    mandate_id TEXT NOT NULL,
    mandate_version INTEGER NOT NULL,
    quote_id TEXT NOT NULL,
    quote_digest TEXT NOT NULL,
    intent TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reasons TEXT NOT NULL,
    status TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    provider_reference TEXT,
    checkout_url TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS veriguard_orders_mandate_idx ON veriguard_orders(mandate_id);
CREATE TABLE IF NOT EXISTS veriguard_reservations (
    order_id TEXT PRIMARY KEY,
    mandate_id TEXT NOT NULL,
    day TEXT NOT NULL,
    amount_minor INTEGER NOT NULL CHECK (amount_minor >= 0),
    status TEXT NOT NULL CHECK (status IN ('held', 'captured', 'released')),
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS veriguard_reservations_usage_idx
    ON veriguard_reservations(mandate_id, day, status);
CREATE TABLE IF NOT EXISTS veriguard_authorizations (
    authorization_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    mandate_id TEXT NOT NULL,
    quote_digest TEXT NOT NULL,
    amount_minor INTEGER NOT NULL,
    route TEXT NOT NULL,
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('issued', 'consumed', 'revoked', 'expired'))
);
CREATE INDEX IF NOT EXISTS veriguard_authorizations_order_idx
    ON veriguard_authorizations(order_id);
CREATE INDEX IF NOT EXISTS veriguard_authorizations_status_idx
    ON veriguard_authorizations(status, expires_at);
CREATE TABLE IF NOT EXISTS veriguard_audit_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    type TEXT NOT NULL,
    order_id TEXT,
    mandate_id TEXT,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS veriguard_audit_order_idx ON veriguard_audit_events(order_id);
CREATE INDEX IF NOT EXISTS veriguard_audit_mandate_idx ON veriguard_audit_events(mandate_id);
CREATE TABLE IF NOT EXISTS veriguard_quarantine (
    merchant_id TEXT NOT NULL,
    sku TEXT NOT NULL,
    screening_id TEXT NOT NULL,
    score REAL,
    fields TEXT NOT NULL,
    quarantined_at TEXT NOT NULL,
    PRIMARY KEY (merchant_id, sku)
);
CREATE TRIGGER IF NOT EXISTS veriguard_audit_events_no_update
BEFORE UPDATE ON veriguard_audit_events
BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS veriguard_audit_events_no_delete
BEFORE DELETE ON veriguard_audit_events
BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END;
"""


def ts(value: datetime) -> str:
    """Fixed-width UTC timestamp, so stored values compare correctly as strings."""
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def parse_ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class Store:
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path
        if database_path != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database_path, timeout=30, isolation_level=None, check_same_thread=False
        )
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def transaction(self) -> Iterator["Tx"]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield Tx(connection)
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")
        finally:
            connection.close()


class Tx:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.db = connection

    # Mandates
    def get_mandate(self, mandate_id: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM veriguard_mandates WHERE mandate_id = ?", (mandate_id,)
        ).fetchone()

    def put_mandate(self, mandate_id: str, version: int, body: str, now: datetime) -> None:
        self.db.execute(
            """
            INSERT INTO veriguard_mandates (mandate_id, version, body, status, created_at)
            VALUES (?, ?, ?, 'active', ?)
            ON CONFLICT(mandate_id) DO UPDATE SET
                version = excluded.version, body = excluded.body, created_at = excluded.created_at
            """,
            (mandate_id, version, body, ts(now)),
        )
        self.db.execute(
            "INSERT INTO veriguard_mandate_versions (mandate_id, version, body, created_at) "
            "VALUES (?, ?, ?, ?)",
            (mandate_id, version, body, ts(now)),
        )

    def revoke_mandate(self, mandate_id: str, reason: str, now: datetime) -> None:
        self.db.execute(
            "UPDATE veriguard_mandates SET status = 'revoked', revoked_at = ?, "
            "revocation_reason = ? "
            "WHERE mandate_id = ?",
            (ts(now), reason, mandate_id),
        )

    # Orders
    def get_order(self, order_id: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM veriguard_orders WHERE order_id = ?", (order_id,)
        ).fetchone()

    def orders_for_mandate(self, mandate_id: str, statuses: tuple[str, ...]) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(statuses))
        return self.db.execute(
            f"SELECT * FROM veriguard_orders WHERE mandate_id = ? AND status IN ({marks})",
            (mandate_id, *statuses),
        ).fetchall()

    def put_order(self, row: dict[str, Any]) -> None:
        columns = ",".join(row)
        marks = ",".join("?" * len(row))
        updates = ",".join(f"{key} = excluded.{key}" for key in row if key != "order_id")
        self.db.execute(
            f"INSERT INTO veriguard_orders ({columns}) VALUES ({marks}) "
            f"ON CONFLICT(order_id) DO UPDATE SET {updates}",
            tuple(row.values()),
        )

    def update_order(self, order_id: str, now: datetime, **fields: Any) -> None:
        assignments = ",".join(f"{key} = ?" for key in fields)
        self.db.execute(
            f"UPDATE veriguard_orders SET {assignments}, updated_at = ? WHERE order_id = ?",
            (*fields.values(), ts(now), order_id),
        )

    # Reservations
    def get_reservation(self, order_id: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM veriguard_reservations WHERE order_id = ?", (order_id,)
        ).fetchone()

    def usage(self, mandate_id: str, day: str) -> tuple[int, int]:
        row = self.db.execute(
            "SELECT COUNT(*) AS orders, COALESCE(SUM(amount_minor), 0) AS spend "
            "FROM veriguard_reservations WHERE mandate_id = ? AND day = ? AND status != 'released'",
            (mandate_id, day),
        ).fetchone()
        return int(row["orders"]), int(row["spend"])

    def hold(self, order_id: str, mandate_id: str, day: str, amount: int, now: datetime) -> None:
        self.db.execute(
            """
            INSERT INTO veriguard_reservations
                (order_id, mandate_id, day, amount_minor, status, updated_at)
            VALUES (?, ?, ?, ?, 'held', ?)
            ON CONFLICT(order_id) DO UPDATE SET
                mandate_id = excluded.mandate_id, day = excluded.day,
                amount_minor = excluded.amount_minor, status = 'held',
                updated_at = excluded.updated_at
            WHERE veriguard_reservations.status = 'released'
            """,
            (order_id, mandate_id, day, amount, ts(now)),
        )

    def set_reservation(self, order_id: str, status: str, now: datetime) -> bool:
        """Move a held reservation to captured or released. Returns whether it changed."""
        cursor = self.db.execute(
            "UPDATE veriguard_reservations SET status = ?, updated_at = ? "
            "WHERE order_id = ? AND status = 'held'",
            (status, ts(now), order_id),
        )
        return cursor.rowcount > 0

    def release_captured(self, order_id: str, now: datetime) -> None:
        self.db.execute(
            "UPDATE veriguard_reservations SET status = 'released', updated_at = ? "
            "WHERE order_id = ? AND status = 'captured'",
            (ts(now), order_id),
        )

    # Authorizations
    def put_authorization(self, row: dict[str, Any]) -> None:
        columns = ",".join(row)
        marks = ",".join("?" * len(row))
        self.db.execute(
            f"INSERT INTO veriguard_authorizations ({columns}) VALUES ({marks})",
            tuple(row.values()),
        )

    def latest_authorization(self, order_id: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM veriguard_authorizations WHERE order_id = ? "
            "ORDER BY issued_at DESC, rowid DESC LIMIT 1",
            (order_id,),
        ).fetchone()

    def set_authorization(self, authorization_id: str, status: str, *, expect: str) -> bool:
        cursor = self.db.execute(
            "UPDATE veriguard_authorizations SET status = ? "
            "WHERE authorization_id = ? AND status = ?",
            (status, authorization_id, expect),
        )
        return cursor.rowcount > 0

    def stale_authorizations(self, now: datetime) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM veriguard_authorizations WHERE status = 'issued' AND expires_at <= ?",
            (ts(now),),
        ).fetchall()

    # Quarantined listings (sticky: a later clean screening does not lift them)
    def quarantine(
        self,
        merchant_id: str,
        sku: str,
        screening_id: str,
        score: float | None,
        fields: list[str],
        now: datetime,
    ) -> bool:
        cursor = self.db.execute(
            "INSERT OR IGNORE INTO veriguard_quarantine "
            "(merchant_id, sku, screening_id, score, fields, quarantined_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (merchant_id, sku, screening_id, score, json.dumps(fields), ts(now)),
        )
        return cursor.rowcount > 0

    def quarantined(self, merchant_id: str, skus: list[str]) -> list[str]:
        marks = ",".join("?" * len(skus))
        rows = self.db.execute(
            f"SELECT sku FROM veriguard_quarantine WHERE merchant_id = ? AND sku IN ({marks})",
            (merchant_id, *skus),
        ).fetchall()
        return [row["sku"] for row in rows]

    # Audit
    def audit(
        self,
        now: datetime,
        event_type: str,
        *,
        order_id: str | None = None,
        mandate_id: str | None = None,
        **data: Any,
    ) -> None:
        self.db.execute(
            "INSERT INTO veriguard_audit_events (at, type, order_id, mandate_id, data) "
            "VALUES (?, ?, ?, ?, ?)",
            (ts(now), event_type, order_id, mandate_id, json.dumps(data, sort_keys=True)),
        )

    def audit_events(
        self, *, order_id: str | None, mandate_id: str | None, limit: int
    ) -> list[sqlite3.Row]:
        clauses, params = [], []
        if order_id:
            clauses.append("order_id = ?")
            params.append(order_id)
        if mandate_id:
            clauses.append("mandate_id = ?")
            params.append(mandate_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return self.db.execute(
            f"SELECT * FROM veriguard_audit_events {where} ORDER BY event_id LIMIT ?",
            (*params, limit),
        ).fetchall()
