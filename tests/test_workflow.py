"""Tests for operational workflow audit log, quarantine replay, and dirty-feed simulator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.reconciliation import run_reconciliation
from src.service import get_exceptions, get_quarantine_records, get_table_counts
from src.workflow import (
    apply_workflow_action,
    get_audit_log,
    get_quarantine_audit_log,
    get_verified_recovery_summary,
    replay_quarantined_record,
    run_dirty_feed_simulation,
    suggest_quarantine_correction,
)


def _setup_db(tmp_path: Path) -> Path:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "wf.db"
    paths = generate_datasets(raw_dir)
    ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    run_reconciliation(db_path=db_path)
    return db_path


def test_workflow_approval_is_not_recovered_money(tmp_path: Path) -> None:
    db_path = _setup_db(tmp_path)
    exc = get_exceptions(db_path, exception_type="BILLING_OVERCHARGE")[0]

    r1 = apply_workflow_action(
        exc["exception_id"],
        "Approve Dispute",
        db_path=db_path,
        actor="Tester",
        note="Sent to carrier AR",
        verified_recovery_cents=99999,  # MUST be ignored for non-verified states
    )
    assert r1["new_state"] == "DISPUTE_APPROVED"
    assert r1["verified_recovery_cents"] == 0
    assert get_verified_recovery_summary(db_path)["verified_cents"] == 0
    assert get_verified_recovery_summary(db_path)["approved_count"] == 1

    r2 = apply_workflow_action(
        exc["exception_id"],
        "Mark Recovery Verified",
        db_path=db_path,
        actor="Finance Lead",
        note="Credit memo received",
        verified_recovery_cents=exc["confirmed_cents"],
    )
    assert r2["previous_state"] == "DISPUTE_APPROVED"
    assert r2["new_state"] == "RECOVERY_VERIFIED"
    assert get_verified_recovery_summary(db_path)["verified_cents"] == exc["confirmed_cents"]

    log = get_audit_log(db_path)
    assert len(log) == 2
    assert log[0]["new_state"] == "RECOVERY_VERIFIED"
    assert log[1]["new_state"] == "DISPUTE_APPROVED"


def test_quarantine_edit_and_replay_preserves_audit_and_blocks_duplicates(tmp_path: Path) -> None:
    db_path = _setup_db(tmp_path)
    before_counts = get_table_counts(db_path)
    q_inv = [
        q for q in get_quarantine_records(db_path, source_system="INVOICE")
        if q["source_record_id"] == "INV-BAD-CURR"
    ][0]

    hint = suggest_quarantine_correction(q_inv)
    assert hint["requires_human_approval"] is True

    # Invalid replay (unchanged OR typo) stays quarantined without adding extra junk rows
    bad_edit = json.loads(q_inv["raw_payload"])
    bad_replay = replay_quarantined_record(q_inv["quarantine_id"], bad_edit, db_path=db_path)
    assert bad_replay["success"] is False
    assert bad_replay["outcome"] == "REPLAY_FAILED_VALIDATION"
    assert get_table_counts(db_path)["quarantine_records"] == before_counts["quarantine_records"]

    typo_edit = dict(bad_edit)
    typo_edit["currency"] = "QQQ"
    typo_replay = replay_quarantined_record(q_inv["quarantine_id"], typo_edit, db_path=db_path)
    assert typo_replay["success"] is False
    assert typo_replay["outcome"] == "REPLAY_FAILED_VALIDATION"
    assert "QQQ" in typo_replay["detail"]
    assert get_table_counts(db_path)["quarantine_records"] == before_counts["quarantine_records"]

    # Valid human-corrected replay inserts cleanly and removes active quarantine row
    good_edit = dict(bad_edit)
    good_edit["currency"] = "USD"
    good_replay = replay_quarantined_record(q_inv["quarantine_id"], good_edit, db_path=db_path)
    assert good_replay["success"] is True
    assert good_replay["outcome"] == "REPLAY_INSERTED"

    after_counts = get_table_counts(db_path)
    assert after_counts["carrier_invoices"] == before_counts["carrier_invoices"] + 1
    assert after_counts["quarantine_records"] == before_counts["quarantine_records"] - 1

    audit = get_quarantine_audit_log(db_path)
    assert len(audit) == 3
    assert audit[0]["outcome"] == "REPLAY_INSERTED"
    assert audit[1]["outcome"] == "REPLAY_FAILED_VALIDATION"
    assert audit[2]["outcome"] == "REPLAY_FAILED_VALIDATION"


def test_dirty_feed_simulator_isolated_and_handles_renamed_columns(tmp_path: Path) -> None:
    db_path = _setup_db(tmp_path)
    before_hash = hashlib.sha256(db_path.read_bytes()).hexdigest()

    with_adapter = run_dirty_feed_simulation(
        db_path=db_path,
        include_renamed_erp_columns=True,
        apply_schema_adapter=True,
        include_duplicates=True,
        include_malformed_dates=True,
        include_missing_carrier=True,
        include_out_of_order_events=True,
    )
    assert with_adapter["isolated_copy_used"] is True
    assert with_adapter["applied_column_map"]["order_ref"] == "order_id"
    assert with_adapter["erp_stats"]["inserted_records"] == 1
    assert with_adapter["erp_stats"]["duplicate_skipped"] == 1
    assert with_adapter["erp_stats"]["quarantined_records"] == 1
    assert with_adapter["tracking_stats"]["inserted_records"] == 2
    assert with_adapter["tracking_stats"]["duplicate_skipped"] == 1
    assert with_adapter["tracking_stats"]["quarantined_records"] == 1
    assert with_adapter["sim_order_saved"]["carrier"] == "UNKNOWN_CARRIER"
    assert "MISSING_CARRIER_CODE" in with_adapter["sim_order_saved"]["data_quality_flags"]

    without_adapter = run_dirty_feed_simulation(
        db_path=db_path,
        include_renamed_erp_columns=True,
        apply_schema_adapter=False,
    )
    # Without schema mapping, renamed ERP rows are quarantined rather than silently dropped
    assert without_adapter["erp_stats"]["inserted_records"] == 0
    assert without_adapter["erp_stats"]["quarantined_records"] >= 1

    # Main DB MUST remain byte-identical
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before_hash
