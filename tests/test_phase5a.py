"""Reliability checks against isolated feeds and databases."""

import json
from datetime import timedelta

import pytest
from streamlit.testing.v1 import AppTest

from src.config import REPORTING_DATE, ERP_RAW_FILE, INVOICES_RAW_FILE, TRACKING_RAW_FILE
from src.database import get_connection
from src.ingestion import ingest_carrier_invoices, ingest_erp_orders, ingest_tracking_events
from src.reconciliation import get_reconciliation_summary, run_reconciliation
from src.service import ensure_demo_database, get_kpi_summary, get_exceptions, get_table_counts

EVENT = json.loads(TRACKING_RAW_FILE.read_text(encoding="utf8"))[0]


def load_events(tmp_path, events):
    path = tmp_path / "events.json"
    path.write_text(json.dumps(events), encoding="utf8")
    return ingest_tracking_events(path, tmp_path / "test.db")


def test_tracking_variants(tmp_path):
    statuses = ["PickedUp", " In Transit ", "Delayed", "OutForDelivery", "Delivered",
                "pIcKeD_up", "InTransit", "OUT FOR delivery", "invalid"]
    events = [dict(EVENT, event_id=str(i), status=s) for i, s in enumerate(statuses)]
    stats = load_events(tmp_path, events)
    assert stats["quarantined_records"] == 1
    with get_connection(tmp_path / "test.db") as conn:
        rows = conn.execute("SELECT * FROM tracking_events ORDER BY event_id").fetchall()
        assert [r["event_status"] for r in rows] == [
            "PICKED_UP", "IN_TRANSIT", "DELAYED", "OUT_FOR_DELIVERY", "DELIVERED",
            "PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY"]
        assert [json.loads(r["raw_payload"]) for r in rows] == events[:-1]


def test_carrier_collision_and_changed_event(tmp_path):
    events = [EVENT, dict(EVENT, carrier_code="SwiftAir", order_id="other"),
              dict(EVENT, location="changed"), EVENT]
    stats = load_events(tmp_path, events)
    assert stats["inserted_records"] == 2
    assert stats["quarantined_records"] == 1
    with get_connection(tmp_path / "test.db") as conn:
        reason, payload = conn.execute("SELECT error_reason, raw_payload FROM quarantine_records").fetchone()
        assert "Changed record" in reason and json.loads(payload) == events[2]
    assert load_events(tmp_path, events)["duplicate_skipped"] == len(events)
    db = tmp_path / "test.db"
    assert run_reconciliation(db)["exception_count"] == 2
    assert {e["carrier"] for e in get_exceptions(db)} == {"SwiftAir", "ApexFreight"}


@pytest.mark.parametrize("source,load", [(ERP_RAW_FILE, ingest_erp_orders),
                                         (INVOICES_RAW_FILE, ingest_carrier_invoices)])
@pytest.mark.parametrize("fault", ["bom", "extra", "missing", "changed", "encoding", "quote"])
def test_csv_recovery(tmp_path, source, load, fault):
    header, first, second = source.read_bytes().splitlines()[:3]
    bad = {"extra": first + b",extra", "missing": first.rsplit(b",", 1)[0],
           "changed": first.replace(b"SwiftAir", b"MetroLine"),
           "encoding": b"\xff", "quote": b'"unterminated'}
    lines = [header, first, second]
    if fault != "bom":
        lines.insert(2, bad[fault])
    path = tmp_path / "feed.csv"
    path.write_bytes((b"\xef\xbb\xbf" if fault == "bom" else b"") + b"\n".join(lines))
    db = tmp_path / "test.db"
    stats = load(path, db)
    assert stats["inserted_records"] == 2
    assert stats["quarantined_records"] == int(fault != "bom")
    assert load(path, db)["duplicate_skipped"] == len(lines) - 1


@pytest.mark.parametrize("payload", [None, b"\xff", b"{}", b"[bad]", b""])
def test_bad_file(tmp_path, payload):
    path = tmp_path / "feed"
    if payload is not None:
        path.write_bytes(payload)
    db = tmp_path / "test.db"
    assert ingest_tracking_events(path, db)["quarantined_records"] == 1
    assert ingest_tracking_events(path, db)["duplicate_skipped"] == 1
    with get_connection(db) as conn:
        reason, raw = conn.execute("SELECT error_reason,raw_payload FROM quarantine_records").fetchone()
        assert reason and json.loads(raw) is not None


def test_partial_array(tmp_path):
    path = tmp_path / "feed"
    path.write_text(f'[{json.dumps(EVENT)},{{bad}},{json.dumps(dict(EVENT, event_id="other"))}]')
    stats = ingest_tracking_events(path, tmp_path / "test.db")
    assert (stats["inserted_records"], stats["quarantined_records"]) == (2, 1)


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    import ui.pages.investigate as investigate
    import ui.pages.overview as overview

    db = tmp_path / "nested" / "test.db"
    monkeypatch.chdir(tmp_path)
    ensure_demo_database(db)
    counts = get_table_counts(db)
    ensure_demo_database(db)
    assert counts == get_table_counts(db)
    for module in (overview, investigate):
        monkeypatch.setattr(module, "DEFAULT_DB_PATH", db)
    app = AppTest.from_string("""
from ui.components import init_session_state
from ui.pages.overview import render_overview
from ui.pages.investigate import render_investigate
import streamlit as st
init_session_state()
if st.session_state.active_page == 'Overview':
    render_overview()
else:
    render_investigate()
""", default_timeout=15).run()
    assert not app.exception
    return app, db


def test_filters_and_reset(dashboard):
    app, db = dashboard
    for i, values in enumerate([["SwiftAir", "ApexFreight"], ["Standard", "Enterprise"],
                                ["SLA_BREACH", "BILLING_OVERCHARGE"]]):
        for value in values:
            app.selectbox[i].select(value).run()
            assert not app.exception
            assert app.selectbox[i].value == value
            assert app.query_params[["carrier", "tier", "type"][i]] == value
    next(b for b in app.button if b.label == "Reset filters").click().run()
    assert [s.value for s in app.selectbox[:3]] == ["All"] * 3
    assert len(app.dataframe[0].value) == len(get_exceptions(db))


@pytest.mark.parametrize("key,category", [("risk", "STALLED_SHIPMENT"), ("sla", "SLA_BREACH"),
                                          ("bill", "BILLING_OVERCHARGE")])
def test_redirects(dashboard, key, category):
    app, db = dashboard
    row = get_exceptions(db, exception_type=category)[0]
    scope = (row["carrier"], row["customer_tier"], category)
    for i, value in enumerate(scope):
        app.selectbox[i].select(value).run()
    matches = get_exceptions(db, *scope)
    assert len(app.dataframe[0].value) == len(matches)
    app.button(key="kpi_go_" + key).click().run()
    assert not app.exception
    assert app.session_state.filter_type == category
    assert app.selectbox[0].value == row["order_id"]
    assert len(app.selectbox[0].options) == len({r["order_id"] for r in matches})


@pytest.mark.parametrize("lag,stalled", [(timedelta(hours=48), False),
                                         (timedelta(hours=48, seconds=1), True)])
def test_delayed_is_active_scan(tmp_path, lag, stalled):
    db = tmp_path / "test.db"
    ingest_erp_orders(ERP_RAW_FILE, db)
    with get_connection(db) as conn:
        order = conn.execute("SELECT * FROM erp_orders WHERE status='IN_TRANSIT' LIMIT 1").fetchone()
    scan = dict(EVENT, order_id=order["order_id"], status="Delayed",
                event_timestamp=(REPORTING_DATE - lag).isoformat())
    assert load_events(tmp_path, [scan])["inserted_records"] == 1
    run_reconciliation(db)
    rows = [e for e in get_exceptions(db, exception_type="STALLED_SHIPMENT")
            if e["order_id"] == order["order_id"]]
    assert bool(rows) == stalled
    if stalled:
        assert rows[0]["sub_type"] == "NO_RECENT_SCAN"
        assert rows[0]["event_id"] == scan["event_id"]


def test_legacy_migration(tmp_path):
    from src.database import TRACKING_TABLE_SQL, init_db

    db = tmp_path / "test.db"
    legacy = TRACKING_TABLE_SQL.replace("event_id TEXT NOT NULL", "event_id TEXT PRIMARY KEY")
    with get_connection(db) as conn:
        conn.execute(legacy.replace(",\n    PRIMARY KEY (carrier, event_id)", ""))
        conn.execute("INSERT INTO tracking_events VALUES (?,?,?,?,?,?,?,?,?)",
                     (EVENT["event_id"], EVENT["order_id"], "ApexFreight", EVENT["status"],
                      EVENT["event_timestamp"], None, "", json.dumps(EVENT, sort_keys=True), "original"))
        conn.commit()
    init_db(db)
    stats = load_events(tmp_path, [EVENT, dict(EVENT, carrier_code="SwiftAir")])
    assert stats["duplicate_skipped"] == stats["inserted_records"] == 1
    with get_connection(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracking_events WHERE ingested_at='original'").fetchone()[0] == 1


def test_scoped_breakdowns(tmp_path):
    db = tmp_path / "test.db"
    ensure_demo_database(db)
    for e in get_exceptions(db):
        scope = (e["carrier"], e["customer_tier"], e["exception_type"])
        kpi = get_kpi_summary(db, *scope)
        summary = get_reconciliation_summary(db, *scope)
        for key in ("by_carrier", "by_exception_type"):
            assert len(summary[key]) == 1
            row = summary[key][0]
            assert row["dedup_total_cents"] == kpi["total_at_risk_cents"]
            assert row["exception_count"] == kpi["exception_count"]
        assert sum(a["total_cents"] for a in summary["top_actions"]) == kpi["total_at_risk_cents"]


def test_all_risk_and_quarantine_redirects(dashboard):
    app, db = dashboard
    app.button(key="kpi_go_risk").click().run()
    assert not app.exception
    assert len(app.selectbox[0].options) == len({r["order_id"] for r in get_exceptions(db)})
    app.session_state.active_page = "Overview"
    app.run()
    app.button(key="kpi_go_quar").click().run()
    assert app.session_state.active_page == "Data Integrity"

def test_truncated_feed_retains_complete_records(tmp_path):
    db = tmp_path / "test.db"
    path = tmp_path / "events.json"
    raw = "[" + json.dumps(EVENT) + ',{"event_id":'
    path.write_text(raw)
    stats = ingest_tracking_events(path, db)
    assert (stats["inserted_records"], stats["quarantined_records"]) == (1, 1)
    with get_connection(db) as conn:
        reason, payload = conn.execute("SELECT error_reason, raw_payload FROM quarantine_records").fetchone()
        assert "missing closing" in reason and json.loads(payload)["raw"] == raw


@pytest.mark.parametrize("load", [ingest_erp_orders, ingest_carrier_invoices])
def test_unreadable_csv(tmp_path, load):
    db = tmp_path / "test.db"
    assert load(tmp_path, db)["quarantined_records"] == 1
    assert load(tmp_path, db)["duplicate_skipped"] == 1
