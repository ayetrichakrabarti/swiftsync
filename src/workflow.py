"""Operational workflow actions, quarantine repair replay, and dirty-feed simulator.

Keeps every state change auditable and prevents approval from being mistaken for
actual recovered money. Dirty-feed simulations always execute inside an isolated
temporary SQLite database copy.
"""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import (
    CARRIER_ALIASES,
    DEFAULT_DB_PATH,
    ERP_RAW_FILE,
    FX_RATES_TO_USD,
    INVOICES_RAW_FILE,
    REPORTING_DATE_ISO,
    TRACKING_RAW_FILE,
    VALID_ERP_STATUSES,
    VALID_TRACKING_STATUSES,
)
from src.database import get_connection, init_db
from src.ingestion import (
    ingest_all,
    ingest_carrier_invoices,
    ingest_erp_orders,
    ingest_tracking_events,
)
from src.reconciliation import get_reconciliation_summary, run_reconciliation

WORKFLOW_ACTIONS: dict[str, str] = {
    "Approve Dispute": "DISPUTE_APPROVED",
    "Escalate": "ESCALATED",
    "Mark Resolved": "RESOLVED",
    "Mark Recovery Verified": "RECOVERY_VERIFIED",
    "Reopen": "OPEN",
}

_TRANSITIONS = {
    "OPEN": ("Approve Dispute", "Escalate", "Mark Resolved", "Mark Recovery Verified"),
    "ESCALATED": ("Approve Dispute", "Mark Resolved", "Mark Recovery Verified", "Reopen"),
    "DISPUTE_APPROVED": ("Escalate", "Mark Resolved", "Mark Recovery Verified", "Reopen"),
    "RESOLVED": ("Reopen",),
    "RECOVERY_VERIFIED": ("Mark Recovery Verified",),
}


def allowed_actions(exception):
    """Use the same transitions for the UI and the locked database row."""
    actions = list(_TRANSITIONS[exception["state"]])
    if not exception["eligible_cents"]:
        actions = [a for a in actions if a not in ("Approve Dispute", "Mark Recovery Verified")]
    return actions


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


# Known renamed-column mapping for dirty ERP feeds
RENAMED_ERP_COLUMN_MAP: dict[str, str] = {
    "order_ref": "order_id",
    "client_id": "customer_id",
    "client_name": "customer_name",
    "account_tier": "customer_tier",
    "ship_carrier": "carrier_code",
    "origin": "origin_city",
    "destination": "destination_city",
    "order_state": "status",
    "created_ts": "order_created_at",
    "dispatch_ts": "shipped_at",
    "eta_promised": "promised_delivery_at",
    "freight_amt": "contracted_rate",
    "curr_code": "currency",
}


def get_workflow_states(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, dict[str, Any]]:
    """Return current workflow state keyed by exception_id."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM exception_workflow").fetchall()
    return {r["exception_id"]: dict(r) for r in rows}


def get_audit_log(db_path: Path | str = DEFAULT_DB_PATH, limit: int = 200) -> list[dict[str, Any]]:
    """Return operational action audit history (newest first)."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM action_audit_log ORDER BY audit_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_verified_recovery_summary(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, int]:
    """Return actual verified recovered dollars strictly from RECOVERY_VERIFIED items.

    Approving a dispute or escalating an exception does NOT count as recovered money.
    """
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN workflow_state = 'RECOVERY_VERIFIED' THEN verified_recovery_cents ELSE 0 END) AS verified_cents,
                SUM(CASE WHEN workflow_state = 'RECOVERY_VERIFIED' THEN 1 ELSE 0 END) AS verified_count,
                SUM(CASE WHEN workflow_state = 'DISPUTE_APPROVED' THEN 1 ELSE 0 END) AS approved_count,
                SUM(CASE WHEN workflow_state = 'ESCALATED' THEN 1 ELSE 0 END) AS escalated_count,
                SUM(CASE WHEN workflow_state = 'RESOLVED' THEN 1 ELSE 0 END) AS resolved_count
            FROM exception_workflow
            """
        ).fetchone()
    return {
        "verified_cents": int(row["verified_cents"] or 0),
        "verified_count": int(row["verified_count"] or 0),
        "approved_count": int(row["approved_count"] or 0),
        "escalated_count": int(row["escalated_count"] or 0),
        "resolved_count": int(row["resolved_count"] or 0),
    }


def apply_workflow_action(
    exception_id: str,
    action: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    actor: str = "Operations Analyst",
    note: str = "",
    verified_recovery_cents: int = 0,
) -> dict[str, Any]:
    """Apply an operational action and append an immutable entry to action_audit_log."""
    if action not in WORKFLOW_ACTIONS:
        raise ValueError(f"Unsupported action: '{action}'")

    new_state = WORKFLOW_ACTIONS[action]
    # Strictly enforce that only Mark Recovery Verified can record recovered cash.
    if not actor.strip():
        raise ValueError("Enter the operator responsible for this action.")
    note = note.strip()
    recorded_cents = 0

    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        exc_exists = conn.execute(
            "SELECT * FROM financial_ledger WHERE exception_id = ?",
            (exception_id,),
        ).fetchone()
        if not exc_exists:
            raise ValueError(f"Exception '{exception_id}' does not exist.")

        previous_state = exc_exists["state"]
        if action not in allowed_actions(exc_exists):
            raise ValueError(f"Cannot use {action} from {previous_state}. Refresh the exception and check its balance.")
        if new_state in ("DISPUTE_APPROVED", "RECOVERY_VERIFIED") and not note:
            raise ValueError("Enter a dispute reference or receipt evidence before recording this action.")
        timestamp = _utc_now()
        delta = 0
        if new_state == "RECOVERY_VERIFIED":
            # Entries are cumulative, not incremental receipts. Serialize concurrent edits.
            previous = exc_exists["paid_cents"]
            if (type(verified_recovery_cents) is not int
                    or not previous < verified_recovery_cents <= previous + exc_exists["eligible_cents"]):
                raise ValueError("Cumulative verified cents must increase and cannot exceed eligible confirmed exposure.")
            refs = conn.execute(
                """SELECT note FROM action_audit_log
                   WHERE exception_id=? AND new_state='RECOVERY_VERIFIED'""", (exception_id,)
            )
            if any(" ".join(r["note"].casefold().split()) == " ".join(note.casefold().split()) for r in refs):
                raise ValueError("This receipt reference was already recorded for this exception.")
            recorded_cents = verified_recovery_cents
            delta = recorded_cents - previous

        conn.execute(
            """
            INSERT INTO exception_workflow (exception_id, workflow_state, verified_recovery_cents, note, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(exception_id) DO UPDATE SET
                workflow_state = excluded.workflow_state,
                verified_recovery_cents = excluded.verified_recovery_cents,
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (exception_id, new_state, recorded_cents, note.strip(), timestamp),
        )
        conn.execute(
            """
            INSERT INTO action_audit_log (
                exception_id, action, previous_state, new_state,
                verified_recovery_cents, actor, note, created_at, exception_snapshot, receipt_delta_cents
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (exception_id, action, previous_state, new_state, recorded_cents, actor.strip(),
             note, timestamp, json.dumps(dict(exc_exists), sort_keys=True), delta),
        )
        conn.commit()

    return {
        "exception_id": exception_id,
        "action": action,
        "previous_state": previous_state,
        "new_state": new_state,
        "verified_recovery_cents": recorded_cents,
        "timestamp": timestamp,
    }


def get_quarantine_audit_log(db_path: Path | str = DEFAULT_DB_PATH, limit: int = 100) -> list[dict[str, Any]]:
    """Return replay/repair history for quarantined records."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM quarantine_audit_log ORDER BY log_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def suggest_quarantine_correction(record: dict[str, Any]) -> dict[str, Any]:
    """Generate conservative, evidence-based repair suggestions.

    Ambiguous or missing business values ALWAYS require human approval and are
    never silently invented.
    """
    raw = json.loads(record["raw_payload"])
    suggestions: list[str] = []
    requires_human_approval = True
    suggested_payload: Any = dict(raw) if isinstance(raw, dict) else raw

    reason = str(record["error_reason"])
    if not isinstance(raw, dict):
        return {
            "suggested_payload": {
                "event_id": "",
                "order_id": "",
                "carrier_code": "",
                "status": "IN_TRANSIT",
                "event_timestamp": REPORTING_DATE_ISO,
                "location": "",
            },
            "suggestions": [
                "Payload is not a JSON object — cannot infer shipment identifiers automatically. Enter verified webhook fields manually or discard."
            ],
            "requires_human_approval": True,
        }

    # Carrier alias normalization suggestion (deterministic schema rule)
    raw_carrier = str(raw.get("carrier_code") or "").strip().lower()
    if raw_carrier in CARRIER_ALIASES:
        canonical = CARRIER_ALIASES[raw_carrier]
        if raw.get("carrier_code") != canonical:
            suggested_payload["carrier_code"] = canonical
            suggestions.append(f"Normalize carrier_code '{raw.get('carrier_code')}' → '{canonical}' (known alias).")

    if "Currency mismatch" in reason:
        suggestions.append(
            "Embedded currency symbol disagrees with the currency column. Confirm which currency appears on the original PDF invoice before approving."
        )
    elif "Unsupported currency" in reason:
        suggestions.append(
            f"Supported ISO currencies are {', '.join(FX_RATES_TO_USD.keys())}. Confirm the true invoice currency with Accounts Payable."
        )
    elif "Unparseable timestamp" in reason:
        suggestions.append(
            "Convert date to unambiguous UTC ISO-8601 (e.g., 2026-12-12T10:00:00Z). Never guess invalid calendar dates."
        )
    elif "Missing required field: order_id" in reason:
        suggestions.append("Provide the verified ERP order_id from the carrier manifest or BOL.")
    elif "Missing required field: event_id" in reason:
        suggestions.append("Provide a unique carrier event_id (e.g., EVT-MANUAL-001) to prevent duplicate replay.")
    elif "Missing required field: invoice_id" in reason:
        suggestions.append("Provide the unique invoice_id printed on the carrier billing statement.")
    elif "Invalid tracking status" in reason:
        suggestions.append(f"Map raw carrier status to one of: {', '.join(VALID_TRACKING_STATUSES)}.")
    elif "Invalid ERP status" in reason:
        suggestions.append(f"Map ERP status to one of: {', '.join(VALID_ERP_STATUSES)}.")
    elif "Negative monetary amount" in reason:
        suggestions.append("Verify whether this is a credit memo (should be logged separately) or a sign-entry typo.")
    elif "Unrecognized numeric format" in reason:
        suggestions.append("Replace non-numeric rate text with the verified contracted amount (e.g., 500.00).")

    return {
        "suggested_payload": suggested_payload,
        "suggestions": suggestions,
        "requires_human_approval": requires_human_approval,
    }


def _ingest_edit(source, payload, conn, timestamp):
    """Run a single edited object through the same readers as a batch."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "replay"
        if source == "TRACKING":
            path.write_text(json.dumps([payload]), encoding="utf8")
            return ingest_tracking_events(path, conn, timestamp)
        with path.open("w", newline="", encoding="utf8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(payload))
            writer.writeheader()
            writer.writerow(payload)
        loader = ingest_erp_orders if source == "ERP" else ingest_carrier_invoices
        return loader(path, conn, timestamp)


def replay_quarantined_record(
    quarantine_id: int,
    edited_payload: Any,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Serialize attempts. A savepoint discards failed ingestion but retains the attempt audit."""
    init_db(db_path)
    edited_json = json.dumps(edited_payload, sort_keys=True, ensure_ascii=False)
    edited_json = edited_json.encode("utf8", "backslashreplace").decode("utf8")
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        timestamp = _utc_now()
        row = conn.execute("SELECT * FROM quarantine_records WHERE quarantine_id=?",
                           (quarantine_id,)).fetchone()
        stats = {}
        if row is None:
            prior = conn.execute(
                """SELECT * FROM quarantine_audit_log
                   WHERE quarantine_id=? AND outcome='REPLAY_INSERTED' LIMIT 1""",
                (quarantine_id,),
            ).fetchone()
            if not prior:
                return {"success": False, "outcome": "NOT_FOUND", "status": "rejected",
                        "detail": f"Quarantine record {quarantine_id} does not exist."}
            source, original = prior["source_system"], prior["original_payload"]
            status = "duplicate" if prior["edited_payload"] == edited_json else "rejected"
            detail = "This record was already repaired. No further changes were applied."
        else:
            source, original = row["source_system"], row["raw_payload"]
            if edited_json == original:
                status, detail = "unchanged", f"No edits detected. {row['error_reason']}"
            elif source not in ("ERP", "INVOICE", "TRACKING"):
                status, detail = "rejected", f"Unsupported source {source}."
            elif not isinstance(edited_payload, dict) or not edited_payload:
                status, detail = "rejected", "Enter one nonempty JSON object."
            elif source != "TRACKING" and any(isinstance(v, (dict, list)) for v in edited_payload.values()):
                status, detail = "rejected", "CSV fields must contain individual values."
            else:
                conn.execute("SAVEPOINT repair")
                stats = _ingest_edit(source, edited_payload, conn, timestamp)
                if stats["inserted_records"] == stats["total_input_records"] == 1:
                    conn.execute("DELETE FROM quarantine_records WHERE quarantine_id=?", (quarantine_id,))
                    run_reconciliation(db_path=conn, calculated_at=timestamp)
                    # A new scan or earlier invoice can change a previously paid exception.
                    conflict = conn.execute("""
                        SELECT w.exception_id FROM exception_workflow w
                        LEFT JOIN exceptions e USING (exception_id)
                        WHERE w.verified_recovery_cents > COALESCE(e.dedup_confirmed_cents, 0)
                        LIMIT 1
                    """).fetchone()
                    if conflict:
                        conn.execute("ROLLBACK TO repair")
                        status = "rejected"
                        detail = f"Review verified receipts for {conflict[0]} before changing its exposure."
                    else:
                        status, detail = "repaired", f"Inserted one {source} record and updated reconciliation."
                else:
                    error = stats.get("validation_error")
                    if not error and stats["quarantined_records"]:
                        error = conn.execute(
                            "SELECT error_reason FROM quarantine_records ORDER BY quarantine_id DESC LIMIT 1"
                        ).fetchone()[0]
                    conn.execute("ROLLBACK TO repair")
                    if not error and stats["duplicate_skipped"] == stats["total_input_records"] == 1:
                        status, detail = "duplicate", "Identical record already exists. Original remains in the queue."
                    else:
                        status, detail = "rejected", error or "Expected exactly one valid record."
                conn.execute("RELEASE repair")

        outcome = {"repaired": "REPLAY_INSERTED", "duplicate": "REPLAY_DUPLICATE_SKIPPED",
                   "unchanged": "REPLAY_FAILED_VALIDATION", "rejected": "REPLAY_FAILED_VALIDATION"}[status]
        conn.execute(
            """INSERT INTO quarantine_audit_log
               (quarantine_id, source_system, original_payload, edited_payload, outcome, replay_status, detail, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (quarantine_id, source, original, edited_json, outcome, status, detail, timestamp),
        )
        conn.commit()
        return {"success": status == "repaired", "outcome": outcome, "status": status,
                "detail": detail, "stats": stats}


def normalize_renamed_erp_csv(
    input_csv: Path,
    output_csv: Path,
    column_map: dict[str, str] = RENAMED_ERP_COLUMN_MAP,
) -> dict[str, str]:
    """Adapt renamed ERP CSV headers back to canonical schema before ingestion."""
    applied_map: dict[str, str] = {}
    with input_csv.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        original_fields = reader.fieldnames or []
        canonical_fields = []
        for col in original_fields:
            target = column_map.get(col, col)
            if target != col:
                applied_map[col] = target
            canonical_fields.append(target)
        rows = list(reader)

    with output_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=canonical_fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({column_map.get(k, k): v for k, v in row.items()})
    return applied_map


def run_dirty_feed_simulation(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    include_renamed_erp_columns: bool = True,
    apply_schema_adapter: bool = True,
    include_duplicates: bool = True,
    include_malformed_dates: bool = True,
    include_missing_carrier: bool = True,
    include_out_of_order_events: bool = True,
) -> dict[str, Any]:
    """Simulate a messy batch feed inside an isolated temp SQLite copy.

    Demonstrates schema-drift mapping, deduplication, quarantine, flagging, and
    timestamp-ordered tracking reconciliation without touching main DB data.
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        sim_db = tmp_path / "dirty_sim.db"
        if Path(db_path).exists():
            shutil.copy2(db_path, sim_db)
        else:
            init_db(sim_db)
            ingest_all(db_path=sim_db, erp_path=ERP_RAW_FILE, tracking_path=TRACKING_RAW_FILE, invoices_path=INVOICES_RAW_FILE)
            run_reconciliation(db_path=sim_db)

        baseline = get_reconciliation_summary(sim_db)
        with get_connection(sim_db) as conn:
            before_counts = {
                "erp_orders": conn.execute("SELECT COUNT(*) FROM erp_orders").fetchone()[0],
                "tracking_events": conn.execute("SELECT COUNT(*) FROM tracking_events").fetchone()[0],
                "quarantine_records": conn.execute("SELECT COUNT(*) FROM quarantine_records").fetchone()[0],
            }

        erp_rows = [
            {
                "order_id": "ORD-SIM-901",
                "customer_id": "CUST-001",
                "customer_name": "Northstar Retail Corp",
                "customer_tier": "Enterprise",
                "carrier_code": "" if include_missing_carrier else "SwiftAir",
                "origin_city": "Chicago, IL",
                "destination_city": "Dallas, TX",
                "status": "DELIVERED",
                "order_created_at": "2026-12-20T09:00:00Z",
                "shipped_at": "2026-12-20T12:00:00Z",
                "promised_delivery_at": "2026-12-22T12:00:00Z",
                "contracted_rate": "$850.00",
                "currency": "USD",
            }
        ]
        if include_duplicates:
            erp_rows.append(dict(erp_rows[0]))
        if include_malformed_dates:
            erp_rows.append({
                "order_id": "ORD-SIM-BADDATE",
                "customer_id": "CUST-002",
                "customer_name": "Helios MedTech",
                "customer_tier": "Enterprise",
                "carrier_code": "ApexFreight",
                "origin_city": "Atlanta, GA",
                "destination_city": "Newark, NJ",
                "status": "IN_TRANSIT",
                "order_created_at": "99/99/2026",
                "shipped_at": "2026-12-21T10:00:00Z",
                "promised_delivery_at": "2026-12-23T10:00:00Z",
                "contracted_rate": "600.00",
                "currency": "USD",
            })

        raw_erp = tmp_path / "dirty_erp_raw.csv"
        reverse_map = {v: k for k, v in RENAMED_ERP_COLUMN_MAP.items()}
        headers = [
            reverse_map.get(k, k) if include_renamed_erp_columns else k
            for k in erp_rows[0].keys()
        ]
        with raw_erp.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=headers)
            w.writeheader()
            for row in erp_rows:
                w.writerow({
                    (reverse_map.get(k, k) if include_renamed_erp_columns else k): v
                    for k, v in row.items()
                })

        applied_column_map: dict[str, str] = {}
        erp_to_ingest = raw_erp
        if include_renamed_erp_columns and apply_schema_adapter:
            erp_to_ingest = tmp_path / "dirty_erp_mapped.csv"
            applied_column_map = normalize_renamed_erp_csv(raw_erp, erp_to_ingest)

        trk_events = [
            {
                "event_id": "EVT-SIM-002",
                "order_id": "ORD-SIM-901",
                "carrier_code": "" if include_missing_carrier else "SwiftAir",
                "status": "DELIVERED",
                "event_timestamp": "2026-12-22T20:00:00Z",  # 8h late
                "location": "Dallas, TX",
            },
            {
                "event_id": "EVT-SIM-001",
                "order_id": "ORD-SIM-901",
                "carrier_code": "SwiftAir",
                "status": "PICKED_UP",
                "event_timestamp": "2026-12-20T12:00:00Z",
                "location": "Chicago, IL",
            },
        ]
        if not include_out_of_order_events:
            trk_events.reverse()
        if include_duplicates:
            trk_events.append(dict(trk_events[0]))
        if include_malformed_dates:
            trk_events.append({
                "event_id": "EVT-SIM-BADDATE",
                "order_id": "ORD-SIM-901",
                "carrier_code": "SwiftAir",
                "status": "IN_TRANSIT",
                "event_timestamp": "invalid-ts-2026",
                "location": "Unknown",
            })
        raw_trk = tmp_path / "dirty_tracking.json"
        raw_trk.write_text(json.dumps(trk_events), encoding="utf-8")

        erp_stats = ingest_erp_orders(erp_to_ingest, db_path=sim_db)
        trk_stats = ingest_tracking_events(raw_trk, db_path=sim_db)
        after_summary = run_reconciliation(db_path=sim_db)

        with get_connection(sim_db) as conn:
            after_counts = {
                "erp_orders": conn.execute("SELECT COUNT(*) FROM erp_orders").fetchone()[0],
                "tracking_events": conn.execute("SELECT COUNT(*) FROM tracking_events").fetchone()[0],
                "quarantine_records": conn.execute("SELECT COUNT(*) FROM quarantine_records").fetchone()[0],
            }
            new_quarantined = [
                dict(r)
                for r in conn.execute(
                    "SELECT source_system, source_record_id, error_reason FROM quarantine_records ORDER BY quarantine_id DESC LIMIT 10"
                ).fetchall()
            ]
            sim_order = conn.execute(
                "SELECT order_id, carrier, data_quality_flags FROM erp_orders WHERE order_id='ORD-SIM-901'"
            ).fetchone()

    return {
        "isolated_copy_used": True,
        "renamed_columns_enabled": include_renamed_erp_columns,
        "schema_adapter_applied": apply_schema_adapter and include_renamed_erp_columns,
        "applied_column_map": applied_column_map,
        "erp_stats": erp_stats,
        "tracking_stats": trk_stats,
        "before_counts": before_counts,
        "after_counts": after_counts,
        "before_at_risk_cents": int(baseline["total_at_risk_cents"]),
        "after_at_risk_cents": int(after_summary["total_at_risk_cents"]),
        "sim_order_saved": dict(sim_order) if sim_order else None,
        "latest_quarantine_samples": new_quarantined,
    }
