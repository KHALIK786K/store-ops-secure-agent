from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from store_ops_agent.config import settings


class MockERP:
    """Small SQLite-backed ERP facade. Every order insert is idempotent by request key."""

    def __init__(self, database_path: str | None = None) -> None:
        self.path = Path(database_path or settings.database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS inventory (
                    store_id INTEGER NOT NULL,
                    sku TEXT NOT NULL,
                    on_hand INTEGER NOT NULL CHECK(on_hand >= 0),
                    reorder_point INTEGER NOT NULL CHECK(reorder_point >= 0),
                    unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents >= 0),
                    supplier TEXT NOT NULL,
                    PRIMARY KEY(store_id, sku)
                );
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    user_ref TEXT NOT NULL,
                    store_id INTEGER NOT NULL,
                    sku TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    unit_price_cents INTEGER NOT NULL,
                    total_cents INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS workflow_journal (
                    idempotency_key TEXT PRIMARY KEY,
                    stage TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_registry (
                    agent_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    sponsor TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    registered_at TEXT NOT NULL
                );
                """
            )

    def seed_inventory(self, rows: list[dict[str, Any]], replace: bool = True) -> None:
        with self._connect() as db:
            if replace:
                db.execute("DELETE FROM inventory")
            db.executemany(
                "INSERT INTO inventory(store_id, sku, on_hand, reorder_point, unit_price_cents, supplier) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(store_id,sku) DO UPDATE SET on_hand=excluded.on_hand, reorder_point=excluded.reorder_point, unit_price_cents=excluded.unit_price_cents, supplier=excluded.supplier",
                [(r["store_id"], str(r["sku"]), r["on_hand"], r["reorder_point"], r["unit_price_cents"], r["supplier"]) for r in rows],
            )

    def stock(self, store_id: int, sku: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("SELECT store_id, sku, on_hand, reorder_point, unit_price_cents, supplier FROM inventory WHERE store_id=? AND sku=?", (store_id, sku)).fetchone()
        if row is None:
            raise KeyError("SKU was not found for this store.")
        return dict(row)

    def recommend(self, store_id: int, sku: str) -> dict[str, Any]:
        item = self.stock(store_id, sku)
        gap = max(0, int(item["reorder_point"]) - int(item["on_hand"]))
        suggested = max(gap, int(item["reorder_point"]) * 2 if gap else 0)
        return {"store_id": store_id, "sku": sku, "on_hand": item["on_hand"], "reorder_point": item["reorder_point"], "recommended_quantity": suggested, "should_reorder": gap > 0, "reason": "Stock is below the store reorder point." if gap else "Stock is at or above the store reorder point."}

    def price(self, store_id: int, sku: str) -> dict[str, Any]:
        item = self.stock(store_id, sku)
        return {"store_id": store_id, "sku": sku, "unit_price_cents": item["unit_price_cents"], "currency": "CAD"}

    def save_journal(self, key: str, stage: str, state: dict[str, Any]) -> None:
        import json
        with self._connect() as db:
            db.execute(
                "INSERT INTO workflow_journal(idempotency_key,stage,state_json,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(idempotency_key) DO UPDATE SET stage=excluded.stage,state_json=excluded.state_json,updated_at=excluded.updated_at",
                (key, stage, json.dumps(state, separators=(",", ":")), datetime.now(timezone.utc).isoformat()),
            )

    def get_journal(self, key: str) -> dict[str, Any] | None:
        import json
        with self._connect() as db:
            row = db.execute("SELECT stage,state_json FROM workflow_journal WHERE idempotency_key=?", (key,)).fetchone()
        if row is None:
            return None
        return {"stage": row["stage"], "state": json.loads(row["state_json"])}

    def get_order_by_key(self, key: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM orders WHERE idempotency_key=?", (key,)).fetchone()
        return dict(row) if row else None

    def order(self, *, key: str, user_ref: str, store_id: int, sku: str, quantity: int) -> dict[str, Any]:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM orders WHERE idempotency_key=?", (key,)).fetchone()
            if existing:
                db.execute("COMMIT")
                return {**dict(existing), "replayed": True}
            item = db.execute("SELECT unit_price_cents FROM inventory WHERE store_id=? AND sku=?", (store_id, sku)).fetchone()
            if item is None:
                db.execute("ROLLBACK")
                raise KeyError("SKU was not found for this store.")
            unit_price = int(item["unit_price_cents"])
            total = unit_price * quantity
            if total > 1_000_000:
                db.execute("ROLLBACK")
                raise ValueError("The order total exceeds the $10,000.00 CAD order limit.")
            order_id = "ORD-" + key[:12].upper()
            created = datetime.now(timezone.utc).isoformat()
            db.execute(
                "INSERT INTO orders(order_id,idempotency_key,user_ref,store_id,sku,quantity,unit_price_cents,total_cents,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (order_id, key, user_ref, store_id, sku, quantity, unit_price, total, "placed", created),
            )
            db.execute("COMMIT")
        return {"order_id": order_id, "store_id": store_id, "sku": sku, "quantity": quantity, "unit_price_cents": unit_price, "total_cents": total, "status": "placed", "created_at": created, "replayed": False}

    def list_orders(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT order_id, store_id, sku, quantity, total_cents, status, created_at FROM orders ORDER BY created_at DESC")]

    def registry_state(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT agent_id,display_name,owner,sponsor,enabled,registered_at FROM agent_registry ORDER BY agent_id")]

    def register_agent(self, agent_id: str, name: str, owner: str, sponsor: str, enabled: bool = True) -> None:
        with self._connect() as db:
            db.execute("INSERT INTO agent_registry VALUES(?,?,?,?,?,?) ON CONFLICT(agent_id) DO UPDATE SET display_name=excluded.display_name,owner=excluded.owner,sponsor=excluded.sponsor,enabled=excluded.enabled", (agent_id, name, owner, sponsor, int(enabled), datetime.now(timezone.utc).isoformat()))

    def set_agent_enabled(self, agent_id: str, enabled: bool) -> bool:
        with self._connect() as db:
            cursor = db.execute("UPDATE agent_registry SET enabled=? WHERE agent_id=?", (int(enabled), agent_id))
            return cursor.rowcount > 0

