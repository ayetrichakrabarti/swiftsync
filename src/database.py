"""SQLite schema and database connection helpers for SwiftSync."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.config import DEFAULT_DB_PATH

TRACKING_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tracking_events (
    event_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    carrier TEXT NOT NULL,
    event_status TEXT NOT NULL,
    event_timestamp TEXT NOT NULL,
    location TEXT,
    data_quality_flags TEXT NOT NULL DEFAULT '',
    raw_payload TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (carrier, event_id)
);
"""

SCHEMA_SQL = f"""
CREATE TABLE IF NOT EXISTS erp_orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    customer_tier TEXT NOT NULL,
    carrier TEXT NOT NULL,
    origin_city TEXT,
    destination_city TEXT,
    status TEXT NOT NULL,
    order_created_at TEXT NOT NULL,
    shipped_at TEXT,
    promised_delivery_at TEXT,
    contracted_rate_orig_cents INTEGER NOT NULL,
    orig_currency TEXT NOT NULL,
    contracted_rate_usd_cents INTEGER NOT NULL,
    data_quality_flags TEXT NOT NULL DEFAULT '',
    raw_payload TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

{TRACKING_TABLE_SQL}

CREATE INDEX IF NOT EXISTS idx_tracking_order_id ON tracking_events (order_id);
CREATE INDEX IF NOT EXISTS idx_tracking_event_ts ON tracking_events (event_timestamp);

CREATE TABLE IF NOT EXISTS carrier_invoices (
    invoice_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    carrier TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    amount_orig_cents INTEGER NOT NULL,
    orig_currency TEXT NOT NULL,
    amount_usd_cents INTEGER NOT NULL,
    invoice_status TEXT NOT NULL DEFAULT 'BILLED',
    data_quality_flags TEXT NOT NULL DEFAULT '',
    raw_payload TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_invoices_order_id ON carrier_invoices (order_id);

CREATE TABLE IF NOT EXISTS customer_refund_claims (
    claim_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    customer_id TEXT,
    claim_date TEXT NOT NULL,
    amount_orig_cents INTEGER NOT NULL,
    orig_currency TEXT NOT NULL,
    amount_usd_cents INTEGER NOT NULL,
    raw_payload TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quarantine_records (
    quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT NOT NULL UNIQUE,
    source_system TEXT NOT NULL,
    source_record_id TEXT,
    error_reason TEXT NOT NULL,
    raw_payload TEXT NOT NULL,
    quarantined_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_system TEXT NOT NULL,
    source_file TEXT NOT NULL,
    total_input_records INTEGER NOT NULL,
    inserted_records INTEGER NOT NULL,
    duplicate_skipped INTEGER NOT NULL,
    quarantined_records INTEGER NOT NULL,
    flagged_records INTEGER NOT NULL,
    run_timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exceptions (
    exception_id TEXT PRIMARY KEY,
    exception_type TEXT NOT NULL,
    sub_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    order_id TEXT,
    carrier TEXT NOT NULL,
    customer_tier TEXT,
    invoice_id TEXT,
    event_id TEXT,
    exposure_type TEXT NOT NULL,
    confirmed_cents INTEGER NOT NULL DEFAULT 0,
    estimated_cents INTEGER NOT NULL DEFAULT 0,
    dedup_confirmed_cents INTEGER NOT NULL DEFAULT 0,
    dedup_estimated_cents INTEGER NOT NULL DEFAULT 0,
    dedup_note TEXT NOT NULL DEFAULT '',
    contracted_usd_cents INTEGER,
    invoiced_usd_cents INTEGER,
    event_timestamp TEXT,
    promised_delivery_at TEXT,
    summary TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    calculated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_exceptions_type ON exceptions (exception_type);
CREATE INDEX IF NOT EXISTS idx_exceptions_carrier ON exceptions (carrier);
CREATE INDEX IF NOT EXISTS idx_exceptions_order_id ON exceptions (order_id);

CREATE TABLE IF NOT EXISTS exception_workflow (
    exception_id TEXT PRIMARY KEY,
    workflow_state TEXT NOT NULL DEFAULT 'OPEN',
    verified_recovery_cents INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

-- Single source for unpaid, eligible claims and verified balances.
CREATE VIEW IF NOT EXISTS financial_ledger AS
SELECT e.*, COALESCE(w.workflow_state, 'OPEN') AS state,
       COALESCE(w.verified_recovery_cents, 0) AS paid_cents,
       CASE WHEN w.workflow_state = 'RESOLVED' THEN 0
            WHEN e.sub_type IN ('OVERCHARGE_CANCELLED', 'OVERCHARGE_DUPLICATE',
                                'OVERCHARGE_RATE', 'LATE_DELIVERY')
            THEN MAX(0, e.dedup_confirmed_cents - COALESCE(w.verified_recovery_cents, 0))
            ELSE 0 END AS eligible_cents
FROM exceptions e LEFT JOIN exception_workflow w USING (exception_id);

CREATE TABLE IF NOT EXISTS action_audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    exception_id TEXT NOT NULL,
    action TEXT NOT NULL,
    previous_state TEXT NOT NULL,
    new_state TEXT NOT NULL,
    verified_recovery_cents INTEGER NOT NULL DEFAULT 0,
    actor TEXT NOT NULL DEFAULT 'Operations Analyst',
    note TEXT NOT NULL DEFAULT '',
    exception_snapshot TEXT,
    receipt_delta_cents INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quarantine_audit_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    quarantine_id INTEGER NOT NULL,
    source_system TEXT NOT NULL,
    original_payload TEXT NOT NULL,
    edited_payload TEXT NOT NULL,
    outcome TEXT NOT NULL,
    replay_status TEXT,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


@contextmanager
def get_connection(db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection, roll back on error, and always close on exit.

    Note: sqlite3's built-in context manager commits/rolls back but does not
    close the connection, which leaks handles and locks DB files on Windows.
    """
    # A replay owns the outer transaction, including validation and reconciliation.
    if isinstance(db_path, sqlite3.Connection):
        yield db_path
        return
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH) -> None:
    """Create all SwiftSync tables and indexes if they do not already exist."""
    if isinstance(db_path, sqlite3.Connection):
        return
    with get_connection(db_path) as conn:
        # Upgrade legacy event IDs atomically, preserving rows and audit references.
        conn.execute("BEGIN IMMEDIATE")
        columns = conn.execute("PRAGMA table_info(tracking_events)").fetchall()
        if [c["name"] for c in columns if c["pk"]] == ["event_id"]:
            conn.execute("ALTER TABLE tracking_events RENAME TO legacy_tracking")
            conn.execute(TRACKING_TABLE_SQL)
            conn.execute("INSERT INTO tracking_events SELECT * FROM legacy_tracking ORDER BY rowid")
            conn.execute("DROP TABLE legacy_tracking")
        conn.commit()
        conn.executescript(SCHEMA_SQL)
        conn.execute("BEGIN IMMEDIATE")
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(action_audit_log)")}
        if "exception_snapshot" not in columns:
            conn.execute("ALTER TABLE action_audit_log ADD COLUMN exception_snapshot TEXT")
        if "receipt_delta_cents" not in columns:
            conn.execute("ALTER TABLE action_audit_log ADD COLUMN receipt_delta_cents INTEGER")
        repair_columns = {r["name"] for r in conn.execute("PRAGMA table_info(quarantine_audit_log)")}
        if "replay_status" not in repair_columns:
            conn.execute("ALTER TABLE quarantine_audit_log ADD COLUMN replay_status TEXT")
        for table in ("action_audit_log", "quarantine_audit_log"):
            for operation in ("UPDATE", "DELETE"):
                conn.execute(f"""
                    CREATE TRIGGER IF NOT EXISTS prevent_{table}_{operation}
                    BEFORE {operation} ON {table}
                    BEGIN SELECT RAISE(ABORT, 'Audit history is append-only'); END
                """)
        conn.commit()
