"""
SQLite persistence layer for LoanFlow AI.

Stores loan applications as JSON blobs in a local SQLite database.
Uses aiosqlite for async access compatible with FastAPI.

Database file: backend/loanflow.db (auto-created on startup)
"""

from __future__ import annotations

import json
import os
import aiosqlite
from typing import Optional

from models.loan import ApprovalConfig, LoanApplication

DB_PATH = os.path.join(os.path.dirname(__file__), "loanflow.db")

# ── Schema ──────────────────────────────────────────────────────────────────

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS applications (
    id               TEXT PRIMARY KEY,
    application_number TEXT NOT NULL UNIQUE,
    loan_type        TEXT NOT NULL,
    status           TEXT NOT NULL,
    current_stage    TEXT NOT NULL,
    applicant_name   TEXT NOT NULL,
    requested_amount REAL NOT NULL,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    data             TEXT NOT NULL   -- full LoanApplication JSON
);
"""

_CREATE_COUNTER = """
CREATE TABLE IF NOT EXISTS app_counter (
    id      INTEGER PRIMARY KEY CHECK (id = 1),
    counter INTEGER NOT NULL DEFAULT 0
);
"""

_CREATE_APPROVAL_CONFIG = """
CREATE TABLE IF NOT EXISTS approval_config (
    id                          INTEGER PRIMARY KEY CHECK (id = 1),
    require_approval_high_risk  INTEGER NOT NULL DEFAULT 0,
    amount_threshold_enabled    INTEGER NOT NULL DEFAULT 0,
    amount_threshold            REAL NOT NULL DEFAULT 1000000
);
"""


# ── Lifecycle ───────────────────────────────────────────────────────────────

async def init_db() -> None:
    """Create tables if they don't exist. Safe to call on every startup."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(_CREATE_TABLE)
        await db.execute(_CREATE_COUNTER)
        await db.execute(_CREATE_APPROVAL_CONFIG)
        await db.execute(
            "INSERT OR IGNORE INTO app_counter (id, counter) VALUES (1, 0)"
        )
        await db.execute(
            "INSERT OR IGNORE INTO approval_config (id) VALUES (1)"
        )
        await db.commit()


async def reset_db() -> None:
    """Drop all data and recreate tables. Used by the reset endpoint."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DROP TABLE IF EXISTS applications")
        await db.execute("DROP TABLE IF EXISTS app_counter")
        await db.execute("DROP TABLE IF EXISTS approval_config")
        await db.execute(_CREATE_TABLE)
        await db.execute(_CREATE_COUNTER)
        await db.execute(_CREATE_APPROVAL_CONFIG)
        await db.execute(
            "INSERT OR IGNORE INTO app_counter (id, counter) VALUES (1, 0)"
        )
        await db.execute(
            "INSERT OR IGNORE INTO approval_config (id) VALUES (1)"
        )
        await db.commit()


# ── Counter ─────────────────────────────────────────────────────────────────

async def next_app_counter() -> int:
    """Atomically increment and return the application counter."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE app_counter SET counter = counter + 1 WHERE id = 1"
        )
        async with db.execute("SELECT counter FROM app_counter WHERE id = 1") as cur:
            row = await cur.fetchone()
        await db.commit()
        return row[0]


# ── CRUD ────────────────────────────────────────────────────────────────────

async def save_application(app: LoanApplication) -> None:
    """Insert or update (upsert) a loan application."""
    data_json = json.dumps(app.model_dump(), default=str)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO applications (id, application_number, loan_type, status,
                                      current_stage, applicant_name, requested_amount,
                                      created_at, updated_at, data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status        = excluded.status,
                current_stage = excluded.current_stage,
                updated_at    = excluded.updated_at,
                data          = excluded.data
            """,
            (
                app.id,
                app.application_number,
                app.loan_type.value,
                app.status.value,
                app.current_stage.value,
                app.applicant.full_name,
                app.requested_amount,
                app.created_at,
                app.updated_at,
                data_json,
            ),
        )
        await db.commit()


# Optional sub-model fields that must be None (not {}) when empty
_OPTIONAL_FIELDS = (
    "kyc", "credit_report", "income_verification",
    "collateral", "eligibility", "underwriting",
)


def _sanitize(raw_json: str) -> dict:
    """Parse JSON and convert empty dicts to None for optional sub-models.

    The concurrent orchestrator path may store ad-hoc objects that
    serialize as {} instead of null.  Pydantic requires either a
    fully-populated dict or None for Optional fields.
    """
    data = json.loads(raw_json)
    for field in _OPTIONAL_FIELDS:
        if isinstance(data.get(field), dict) and not data[field]:
            data[field] = None
    return data


async def get_application(app_id: str) -> Optional[LoanApplication]:
    """Fetch a single application by ID, or None."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT data FROM applications WHERE id = ?", (app_id,)
        ) as cur:
            row = await cur.fetchone()
    if row is None:
        return None
    return LoanApplication.model_validate(_sanitize(row[0]))


async def list_applications() -> list[LoanApplication]:
    """Return all applications ordered by created_at desc."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT data FROM applications ORDER BY created_at DESC"
        ) as cur:
            rows = await cur.fetchall()
    return [LoanApplication.model_validate(_sanitize(r[0])) for r in rows]


async def delete_application(app_id: str) -> bool:
    """Delete a single application. Returns True if found."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("DELETE FROM applications WHERE id = ?", (app_id,))
        await db.commit()
        return cur.rowcount > 0


# ── Approval Config ─────────────────────────────────────────────────────────

async def get_approval_config() -> ApprovalConfig:
    """Return the singleton approval config row."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT require_approval_high_risk, amount_threshold_enabled, amount_threshold "
            "FROM approval_config WHERE id = 1"
        ) as cur:
            row = await cur.fetchone()
    if row is None:
        return ApprovalConfig()
    return ApprovalConfig(
        require_approval_high_risk=bool(row[0]),
        amount_threshold_enabled=bool(row[1]),
        amount_threshold=row[2],
    )


async def save_approval_config(config: ApprovalConfig) -> None:
    """Update the singleton approval config row."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE approval_config SET "
            "require_approval_high_risk = ?, amount_threshold_enabled = ?, amount_threshold = ? "
            "WHERE id = 1",
            (
                int(config.require_approval_high_risk),
                int(config.amount_threshold_enabled),
                config.amount_threshold,
            ),
        )
        await db.commit()
