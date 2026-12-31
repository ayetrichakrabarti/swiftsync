"""Operational controls and customer-facing facts on temporary databases."""
import json
import sqlite3
from datetime import datetime, timezone

import pytest
from streamlit.testing.v1 import AppTest

from src.database import get_connection, init_db
from src.diagnosis import generate_diagnosis_bundle
from src.ingestion import ingest_all
from src.service import ensure_demo_database, get_exceptions, get_quarantine_records, get_table_counts
from src.workflow import (apply_workflow_action, get_audit_log, get_quarantine_audit_log,
                          replay_quarantined_record)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "ops.db"
    ensure_demo_database(path)
    return path


@pytest.fixture
def bad(db):
    return next(q for q in get_quarantine_records(db) if q["source_record_id"] == "INV-BAD-CURR")


def test_transitions_and_evidence(db):
    row = get_exceptions(db, exception_type="BILLING_OVERCHARGE")[0]
    eid = row["exception_id"]
    for action in ("Reopen", "Approve Dispute", "Mark Recovery Verified"):
        with pytest.raises(ValueError):
            apply_workflow_action(eid, action, db, verified_recovery_cents=1)
    assert get_audit_log(db) == []
    apply_workflow_action(eid, "Escalate", db)
    with pytest.raises(ValueError):
        apply_workflow_action(eid, "Escalate", db)
    apply_workflow_action(eid, "Approve Dispute", db, note="Carrier invoice checked")
    with pytest.raises(ValueError):
        apply_workflow_action(eid, "Approve Dispute", db, note="Carrier invoice checked")
    apply_workflow_action(eid, "Mark Resolved", db)
    apply_workflow_action(eid, "Reopen", db)
    assert [a["new_state"] for a in reversed(get_audit_log(db))] == [
        "ESCALATED", "DISPUTE_APPROVED", "RESOLVED", "OPEN"]


def test_incremental_receipt_audit(db):
    row = get_exceptions(db, exception_type="BILLING_OVERCHARGE")[0]
    eid, limit = row["exception_id"], row["eligible_cents"]
    start = datetime.now(timezone.utc)
    def receive(cents, ref):
        apply_workflow_action(eid, "Mark Recovery Verified", db, note=ref,
                              verified_recovery_cents=cents)
    receive(limit // 2, "credit memo A")
    for invalid in (-1, 0, limit // 2, limit+1):
        with pytest.raises(ValueError):
            receive(invalid, "credit memo B")
    with pytest.raises(ValueError):
        receive(limit, "  CREDIT MEMO A  ")
    receive(limit, "credit memo B")
    log = get_audit_log(db)
    assert len(log) == 2
    assert sum(a["receipt_delta_cents"] for a in log) == limit
    for entry in log:
        assert start <= datetime.fromisoformat(entry["created_at"]) <= datetime.now(timezone.utc)
        assert json.loads(entry["exception_snapshot"])["invoice_id"] == row["invoice_id"]


def test_replay_status_preservation_and_reingestion(db, bad):
    qid = bad["quarantine_id"]
    raw = json.loads(bad["raw_payload"])
    before = datetime.now(timezone.utc)
    def replay(payload):
        return replay_quarantined_record(qid, payload, db)
    assert replay(raw)["status"] == "unchanged"
    assert replay([])["status"] == "rejected"
    with get_connection(db) as conn:
        existing = json.loads(conn.execute("SELECT raw_payload FROM carrier_invoices LIMIT 1").fetchone()[0])
    assert replay(existing)["status"] == "duplicate"
    conflict = replay(dict(raw, currency="USD", invoice_id=existing["invoice_id"]))
    assert conflict["status"] == "rejected" and "existing ID" in conflict["detail"]
    valid = dict(raw, currency="USD")
    assert replay(valid)["status"] == "repaired"
    counts = get_table_counts(db)
    assert replay(valid)["status"] == "duplicate"
    ingest_all(db)
    assert get_table_counts(db) == counts
    logs = get_quarantine_audit_log(db)
    assert all(r["original_payload"] == bad["raw_payload"] for r in logs)
    assert all(datetime.fromisoformat(r["created_at"]) >= before for r in logs)


def test_replay_rolls_back_if_reconciliation_fails(db, bad, monkeypatch):
    import src.workflow as workflow
    def fail(*args, **kwargs):
        raise RuntimeError("test failure")
    monkeypatch.setattr(workflow, "run_reconciliation", fail)
    counts = get_table_counts(db)
    with pytest.raises(RuntimeError):
        replay_quarantined_record(bad["quarantine_id"], dict(json.loads(bad["raw_payload"]), currency="USD"), db)
    assert get_table_counts(db) == counts
    assert not get_quarantine_audit_log(db)


def test_customer_and_carrier_drafts(db):
    bundle = generate_diagnosis_bundle(db)
    customer = bundle["customer_update"]["body"]
    assert "$" not in customer and "opened an escalation" not in customer and "within 4 hours" not in customer
    for d in bundle["top_diagnoses"]:
        assert d["carrier"] in d["diagnosis"] and d["timestamp"] in d["diagnosis"]
        assert d["possible_cause"] in d["diagnosis"] and d["next_action"] in d["diagnosis"]
    notice = bundle["carrier_dispute_notice"]
    for e in get_exceptions(db, carrier=notice["carrier"], exception_type="BILLING_OVERCHARGE"):
        evidence = json.loads(e["evidence_json"])
        for field in [e["order_id"], e["invoice_id"], e["event_timestamp"], evidence["invoice_orig_currency"]]:
            assert field in notice["body"]
    assert "OVERCHARGE_" not in notice["body"]


def test_empty_results(tmp_path):
    path = tmp_path / "empty.db"
    init_db(path)
    bundle = generate_diagnosis_bundle(path)
    assert not bundle["top_diagnoses"]
    assert not bundle["carrier_dispute_notice"]["invoice_ids"]
    assert not bundle["customer_update"]["order_id"]


def test_activity_confirmation(db, monkeypatch):
    import ui.pages.activity as activity
    monkeypatch.setattr(activity, "DEFAULT_DB_PATH", db)
    app = AppTest.from_string("from ui.pages.activity import render_activity\nrender_activity()",
                              default_timeout=15).run()
    app.selectbox[1].select("Escalate").run()
    next(b for b in app.button if b.label == "Record Action").click().run()
    assert not app.exception and app.success
    assert get_audit_log(db)[0]["exception_id"] in app.success[0].value


def test_repair_confirmation(db, bad, monkeypatch):
    import ui.pages.data_integrity as studio
    monkeypatch.setattr(studio, "DEFAULT_DB_PATH", db)
    app = AppTest.from_string("from ui.pages.data_integrity import render_data_integrity\nrender_data_integrity()",
                              default_timeout=15).run()
    qid = bad["quarantine_id"]
    app.selectbox[1].select(qid).run()
    fixed = dict(json.loads(bad["raw_payload"]), currency="USD")
    app.text_area[0].input(json.dumps(fixed)).run()
    assert not app.exception
    app.checkbox(key=f"repair_ok_{qid}").check().run()
    next(b for b in app.button if b.label.startswith("Validate")).click().run()
    assert not app.exception and app.success
    assert str(qid) in app.success[0].value
    assert all(r["quarantine_id"] != qid for r in get_quarantine_records(db))


def test_duplicate_invalid_edit_is_not_a_clean_duplicate(db, bad):
    invalid = next(json.loads(q["raw_payload"]) for q in get_quarantine_records(db)
                   if q["source_system"] == "INVOICE" and q["quarantine_id"] != bad["quarantine_id"])
    result = replay_quarantined_record(bad["quarantine_id"], invalid, db)
    assert result["status"] == "rejected"
    assert not result["success"]


def test_no_unverified_approval(db):
    row = next(e for e in get_exceptions(db) if e["sub_type"] == "ORPHAN_INVOICE")
    with pytest.raises(ValueError):
        apply_workflow_action(row["exception_id"], "Approve Dispute", db, note="Review evidence")
    assert not get_audit_log(db)


def test_stale_customer_notice_removed(db):
    first = generate_diagnosis_bundle(db)["customer_update"]
    apply_workflow_action(first["exception_id"], "Mark Resolved", db)
    assert generate_diagnosis_bundle(db)["customer_update"]["exception_id"] != first["exception_id"]

def test_append_only_audit(db, bad):
    eid = get_exceptions(db)[0]["exception_id"]
    apply_workflow_action(eid, "Escalate", db)
    replay_quarantined_record(bad["quarantine_id"], json.loads(bad["raw_payload"]), db)
    for table in ("action_audit_log", "quarantine_audit_log"):
        with get_connection(db) as conn:
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute(f"UPDATE {table} SET created_at='changed'")
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute(f"DELETE FROM {table}")


def test_repair_cannot_erase_paid_delivery(db):
    late = next(e for e in get_exceptions(db) if e["sub_type"] == "LATE_DELIVERY")
    apply_workflow_action(late["exception_id"], "Mark Recovery Verified", db,
                          note="Test credit memo", verified_recovery_cents=late["eligible_cents"])
    bad = next(q for q in get_quarantine_records(db) if q["source_record_id"] == "EVT-BAD-DATE")
    edit = dict(json.loads(bad["raw_payload"]), order_id=late["order_id"], status="Delivered",
                event_timestamp=late["promised_delivery_at"])
    counts = get_table_counts(db)
    result = replay_quarantined_record(bad["quarantine_id"], edit, db)
    assert result["status"] == "rejected" and late["exception_id"] in result["detail"]
    assert get_table_counts(db) == counts
