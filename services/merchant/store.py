from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .models import Quote, QuoteStatus, ScenarioState


class MerchantStore:
    """Thread-safe local SQLite store for quotes, demo scenarios, and Public API cache."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS quotes (
                    quote_id TEXT PRIMARY KEY,
                    merchant_id TEXT NOT NULL,
                    quote_digest TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scenario_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Quotes ---

    def save_quote(self, quote: Quote) -> None:
        payload = quote.model_dump_json()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO quotes (
                    quote_id,
                    merchant_id,
                    quote_digest,
                    status,
                    payload_json,
                    created_at,
                    expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quote.quote_id,
                    quote.merchant_id,
                    quote.quote_digest,
                    quote.status,
                    payload,
                    quote.created_at.isoformat(),
                    quote.quote_expires_at.isoformat(),
                ),
            )
            self._conn.commit()

    def get_quote(self, quote_id: str) -> Quote | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM quotes WHERE quote_id = ?",
                (quote_id,),
            ).fetchone()
        if row is None:
            return None
        return Quote.model_validate_json(row["payload_json"])

    def update_quote_status(self, quote_id: str, status: QuoteStatus) -> Quote | None:
        with self._lock:
            existing = self.get_quote(quote_id)
            if existing is None:
                return None
            updated = existing.model_copy(update={"status": status})
            self.save_quote(updated)
            return updated

    def list_quotes(self, limit: int = 50) -> list[Quote]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM quotes ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [Quote.model_validate_json(row["payload_json"]) for row in rows]

    def reserved_quantity(
        self, merchant_id: str, sku: str, now: datetime, exclude_quote_id: str | None = None
    ) -> int:
        """Units held by other live (valid, unexpired) quotes for this SKU."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT quote_id, payload_json, expires_at FROM quotes "
                "WHERE merchant_id = ? AND status = 'valid'",
                (merchant_id,),
            ).fetchall()
        held = 0
        for row in rows:
            if row["quote_id"] == exclude_quote_id:
                continue
            if datetime.fromisoformat(row["expires_at"]) <= now:
                continue
            quote = Quote.model_validate_json(row["payload_json"])
            held += sum(i.quantity for i in quote.items if i.sku == sku)
        return held

    # --- Scenario State ---

    def get_scenario_state(self) -> ScenarioState:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM scenario_state WHERE id = 1"
            ).fetchone()
        if row is None:
            return ScenarioState()
        return ScenarioState.model_validate_json(row["payload_json"])

    def save_scenario_state(self, state: ScenarioState) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO scenario_state (id, payload_json, updated_at)
                VALUES (1, ?, ?)
                """,
                (state.model_dump_json(), now),
            )
            self._conn.commit()

    # --- Public API Cache ---

    def get_cached_json(
        self, cache_key: str, now: datetime | None = None
    ) -> tuple[Any | None, bool]:
        """Return (payload, is_fresh). Stale payloads remain available for offline fallback."""
        current = now or datetime.now(UTC)
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json, expires_at FROM api_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if row is None:
            return None, False
        payload = json.loads(row["payload_json"])
        expires_at = datetime.fromisoformat(row["expires_at"])
        return payload, expires_at > current

    def set_cached_json(
        self,
        cache_key: str,
        payload: Any,
        ttl_seconds: int,
        now: datetime | None = None,
    ) -> None:
        current = now or datetime.now(UTC)
        expires_at = current + timedelta(seconds=ttl_seconds)
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO api_cache (cache_key, payload_json, fetched_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (cache_key, json.dumps(payload), current.isoformat(), expires_at.isoformat()),
            )
            self._conn.commit()
