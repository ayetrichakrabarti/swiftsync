"""Exercise the actual Streamlit router using isolated synthetic data."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src import config
from src.service import ensure_demo_database, get_exceptions
from ui.components import badge_html
from ui.pages import activity, communications, data_integrity, investigate, overview, recovery_lab


@pytest.fixture
def app(tmp_path, monkeypatch):
    db = tmp_path / "ui.db"
    for module in (config, activity, communications, data_integrity, investigate, overview, recovery_lab):
        monkeypatch.setattr(module, "DEFAULT_DB_PATH", db)
    ensure_demo_database(db)
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20).run()
    assert not at.exception
    return at


def click(app, name, target=None):
    button = next(b for b in app.button if name in (b.key, b.label))
    assert not button.disabled
    button.click().run()
    assert not app.exception
    if target:
        assert app.session_state.active_page == target


def test_priority_and_evidence(app):
    rows = get_exceptions(config.DEFAULT_DB_PATH)
    top = overview._priorities(rows)
    assert len(top) == 3
    assert [r["eligible_cents"] for r in top] == sorted((r["eligible_cents"] for r in top), reverse=True)
    row = top[0]
    for change in (dict(eligible_cents=0), dict(event_timestamp=None), dict(state="RESOLVED"),
                   dict(dedup_confirmed_cents=0), dict(invoice_id=None, event_id=None)):
        assert not overview._priorities([{**row, **change}])
    click(app, "priority_" + row["exception_id"], "Investigate")
    assert app.selectbox(key="dna_order").value == row["order_id"]
    assert app.session_state.selected_exception_id == row["exception_id"]
    app.toggle[0].set_value(True).run()
    assert app.code and not app.exception
    click(app, "inv_act_" + row["exception_id"], "Activity")
    assert app.selectbox[0].value == row["exception_id"]
    click(app, "Inspect Order", "Investigate")
    click(app, "inv_lab_" + row["exception_id"], "Recovery Lab")
    assert app.session_state.lab_selected_ids


def test_plan_controls(app):
    click(app, "act_sim_1", "Recovery Lab")
    app.slider[0].set_value(2.25).run()
    app.checkbox[0].check().run()
    click(app, "All")
    assert all(c.value for c in app.checkbox)
    click(app, "Clear")
    assert not app.session_state.lab_selected_ids
    click(app, "Optimize plan →")
    assert app.session_state.lab_last_opt["used_hours"] <= 2.25
    for prefix in ("lab_ins_", "lab_prev_ins_"):
        click(app, next(b.key for b in app.button if (b.key or "").startswith(prefix)), "Investigate")
        click(app, "nav_Recovery Lab", "Recovery Lab")


def test_repair_and_simulator_controls(app):
    click(app, "nav_Data Integrity", "Data Integrity")
    for source in ("ERP", "TRACKING", "INVOICE", "All"):
        app.selectbox[0].select(source).run()
        assert not app.exception
    app.text_area[0].set_value("{").run()
    app.checkbox[0].check().run()
    click(app, "Validate & Replay through Ingestion →")
    assert app.error
    for enabled in (True, False):
        for box in app.checkbox:
            if not box.key:
                box.set_value(enabled)
        click(app, "Run Isolated Dirty-Feed Simulation →")
        assert app.success


def test_navigation_and_search(app):
    click(app, "act_inv_1", "Investigate")
    click(app, "Clear scope")
    app.text_input[0].set_value("<script>").run()
    assert not app.exception and not app.selectbox
    app.text_input[0].set_value("").run()
    app.selectbox[0].select_index(1).run()
    assert app.session_state.selected_order_id == app.selectbox[0].value
    click(app, "nav_Overview", "Overview")
    app.selectbox[-1].select_index(1).run()
    order = app.selectbox[-1].value
    click(app, "Open Shipment DNA →", "Investigate")
    assert app.selectbox[0].value == order
    for button in ("comm_inv_1", "comm_act_1", "Inspect carrier disputes →", "Inspect shipment →"):
        click(app, "nav_Communications", "Communications")
        click(app, button, "Activity" if button == "comm_act_1" else "Investigate")
    assert "<script>" not in badge_html("<script>", "review")


def test_receipt_validation_and_retry(app, monkeypatch):
    from src import service

    def unavailable(*args):
        raise OSError("storage unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(service, "ensure_demo_database", unavailable)
        app.run()
        assert app.error and not app.exception
    click(app, "Retry loading")
    click(app, "nav_Activity", "Activity")
    row = overview._priorities(get_exceptions(config.DEFAULT_DB_PATH))[-1]
    app.selectbox[0].select(row["exception_id"]).run()
    app.selectbox[1].select("Approve Dispute").run()
    app.text_input[0].set_value("Test dispute evidence")
    app.text_input[1].set_value("Test operator")
    click(app, "Record Action")
    assert app.success
    app.selectbox[1].select("Mark Recovery Verified").run()
    app.text_input[2].set_value("-1")
    click(app, "Record Action")
    assert app.error and not app.success
