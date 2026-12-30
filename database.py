from __future__ import annotations

import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


STATUSES = ("Applied", "Active", "Expired")


def connect(database: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def public_id() -> str:
    return f"TV-{uuid.uuid4().hex[:10].upper()}"


def status_for(
    valid_from: str,
    valid_until: str,
    approved_at: str | None,
    today: date | None = None,
) -> str:
    current_day = (today or date.today()).isoformat()
    if valid_until < current_day:
        return "Expired"
    if approved_at and valid_from <= current_day:
        return "Active"
    return "Applied"


def log_activity(
    db: sqlite3.Connection,
    pass_id: int | None,
    student_usn: str,
    action: str,
    details: str,
) -> None:
    db.execute(
        """
        INSERT INTO activity_events (pass_id, student_usn, action, details, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (pass_id, student_usn, action, details, utc_now()),
    )


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}


def _seed_demo_data(db: sqlite3.Connection) -> None:
    today = date.today()
    created_at = utc_now()
    samples = (
        ("1TV26CS014", "Cyan Express · R1", today - timedelta(days=21), today + timedelta(days=5), created_at),
        ("1TV26EC032", "Violet Loop · R2", today + timedelta(days=8), today + timedelta(days=90), None),
        ("1TV26ME008", "Orbit Connector · R3", today - timedelta(days=90), today - timedelta(days=5), created_at),
        ("1TV26IS019", "Cyan Express · R1", today - timedelta(days=10), today + timedelta(days=70), created_at),
    )
    for student_usn, route, valid_from, valid_until, approved_at in samples:
        cursor = db.execute(
            """
            INSERT INTO bus_passes
                (public_id, student_usn, route, valid_from, valid_until, approved_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                public_id(),
                student_usn,
                route,
                valid_from.isoformat(),
                valid_until.isoformat(),
                approved_at,
                created_at,
                created_at,
            ),
        )
        log_activity(db, cursor.lastrowid, student_usn, "Created", f"Demo pass added for {route}.")


def initialize_database(database: str | Path, seed_demo_data: bool = True) -> None:
    path = Path(database)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS bus_passes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_usn TEXT NOT NULL,
                route TEXT NOT NULL,
                valid_from TEXT NOT NULL,
                valid_until TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        existing_columns = _columns(db, "bus_passes")
        if "public_id" not in existing_columns:
            db.execute("ALTER TABLE bus_passes ADD COLUMN public_id TEXT")
        if "approved_at" not in existing_columns:
            db.execute("ALTER TABLE bus_passes ADD COLUMN approved_at TEXT")
            db.execute(
                "UPDATE bus_passes SET approved_at = created_at WHERE valid_from <= ?",
                (date.today().isoformat(),),
            )
        if "updated_at" not in existing_columns:
            db.execute("ALTER TABLE bus_passes ADD COLUMN updated_at TEXT")
            db.execute("UPDATE bus_passes SET updated_at = created_at WHERE updated_at IS NULL")
        for row in db.execute("SELECT id FROM bus_passes WHERE public_id IS NULL OR public_id = ''"):
            db.execute(
                "UPDATE bus_passes SET public_id = ? WHERE id = ?",
                (public_id(), row["id"]),
            )
        db.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_bus_passes_public_id
            ON bus_passes(public_id)
            """
        )
        db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_bus_passes_usn_dates
            ON bus_passes(student_usn, valid_from, valid_until)
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS activity_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pass_id INTEGER,
                student_usn TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        db.execute("CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_events(created_at DESC)")
        if seed_demo_data and db.execute("SELECT COUNT(*) FROM bus_passes").fetchone()[0] == 0:
            _seed_demo_data(db)
        db.commit()
    finally:
        db.close()


def pass_with_status(row: sqlite3.Row | dict[str, Any], today: date | None = None) -> dict[str, Any]:
    item = dict(row)
    item["status"] = status_for(
        item["valid_from"],
        item["valid_until"],
        item.get("approved_at"),
        today,
    )
    if item["status"] == "Active":
        item["days_remaining"] = (date.fromisoformat(item["valid_until"]) - (today or date.today())).days
    else:
        item["days_remaining"] = None
    item["expiring_soon"] = item["status"] == "Active" and item["days_remaining"] <= 7
    return item
