"""Financial rules on isolated source records, plus portfolio-level cross-checks."""
import csv
import json
from itertools import combinations

import pytest
from streamlit.testing.v1 import AppTest

from src.config import ERP_RAW_FILE, INVOICES_RAW_FILE, TRACKING_RAW_FILE
from src.database import get_connection
from src.ingestion import ingest_all, ingest_carrier_invoices
from src.diagnosis import generate_carrier_dispute_notice
from src.money import MoneyParseError, parse_money_to_cents, convert_cents_to_usd
from src.reconciliation import run_reconciliation
from src.recovery_lab import (build_claim_ledger_and_interventions, optimize_recovery_plan,
                              run_counterfactual_simulation)
from src.service import ensure_demo_database, get_exceptions, get_order_dna, get_kpi_summary
from src.workflow import apply_workflow_action, get_verified_recovery_summary


def feed(tmp_path, amounts=(), carrier="SwiftAir", status="DELIVERED",
         events=("Delivered",), promise="2026-12-22T12:00:00Z", refund=False):
    """Use temporary variations of real feed rows. Times increase, arrival order reverses."""
    db = tmp_path / "scenario.db"
    with ERP_RAW_FILE.open(encoding="utf8") as f:
        order = next(csv.DictReader(f))
    order.update(status=status, promised_delivery_at=promise, contracted_rate="1000.00",
                 currency="USD", carrier_code="SwiftAir")
    with INVOICES_RAW_FILE.open(encoding="utf8") as f:
        invoices = list(csv.DictReader(f))[:len(amounts)]
    for row, amount in zip(invoices, amounts):
        row.update(order_id=order["order_id"], carrier_code=carrier, invoice_amount=amount,
                   currency="USD", invoice_status="REFUND_CLAIM" if refund else "BILLED")
    for name, rows in [("erp", [order]), ("billing", invoices)]:
        with (tmp_path / name).open("w", newline="", encoding="utf8") as f:
            if rows:
                writer = csv.DictWriter(f, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
    scans = json.loads(TRACKING_RAW_FILE.read_text(encoding="utf8"))[:len(events)]
    for index, (scan, event) in enumerate(zip(scans, events)):
        scan.update(order_id=order["order_id"], status=event, carrier_code="SwiftAir",
                    event_timestamp=f"2026-12-22T{10+index}:00:00Z")
    path = tmp_path / "tracking"
    path.write_text(json.dumps(scans[::-1]))
    ingest_all(db, tmp_path / "erp", path, tmp_path / "billing")
    run_reconciliation(db)
    return db, order["order_id"]


@pytest.mark.parametrize("amounts,excess", [
    (["100", "900"], 0), (["500", "500"], 0), (["800", "220"], 0),
    (["800", "230"], 3000), (["1100", "1100"], 120000),
    (["900", "150", "100"], 15000)])
def test_split_and_repeat(tmp_path, amounts, excess):
    db, _ = feed(tmp_path, amounts)
    rows = get_exceptions(db, exception_type="BILLING_OVERCHARGE")
    assert sum(e["confirmed_cents"] for e in rows) == excess
    assert len({e["invoice_id"] for e in rows}) == len(rows)
    if len(set(amounts)) == 1 and excess:
        assert any(e["sub_type"] == "OVERCHARGE_DUPLICATE" for e in rows)


def test_invoice_owner(tmp_path):
    db, _ = feed(tmp_path, ["1100"], "APEX")
    assert get_exceptions(db, exception_type="BILLING_OVERCHARGE")[0]["carrier"] == "ApexFreight"
    assert any(r["sub_type"] == "CARRIER_MISMATCH" for r in get_exceptions(db))


def test_refund_is_not_freight(tmp_path):
    db, oid = feed(tmp_path, ["1100"], refund=True)
    dna = get_order_dna(oid, db)
    assert dna["total_invoiced_usd_cents"] == 0
    assert dna["refund_claims"][0]["amount_usd_cents"] == 110000
    assert not build_claim_ledger_and_interventions(db)[0]


@pytest.mark.parametrize("status,events", [
    ("DELIVERED", ["Delivered", "InTransit"]), ("CANCELLED", ["InTransit"]),
    ("IN_TRANSIT", ["CANCELLED"])])
def test_contradictions(tmp_path, status, events):
    db, _ = feed(tmp_path, status=status, events=events)
    assert any(r["sub_type"] == "STATUS_CONFLICT" for r in get_exceptions(db))


@pytest.mark.parametrize("promise", ["2026-12-22", "12/22/2026", "22-Dec-2026"])
def test_same_day_promise(tmp_path, promise):
    db, _ = feed(tmp_path, promise=promise)
    assert not get_exceptions(db, exception_type="SLA_BREACH")


@pytest.mark.parametrize("amount", ["1.250", "1,250", "0.001", "1,2,3", "12 34", "1,00.25"])
def test_ambiguous_amount(amount):
    with pytest.raises(MoneyParseError):
        parse_money_to_cents(amount, "EUR", allow_zero=False)


@pytest.fixture
def portfolio(tmp_path):
    db = tmp_path / "portfolio.db"
    ensure_demo_database(db)
    return db


def test_unverified_excluded(portfolio):
    claims, _ = build_claim_ledger_and_interventions(portfolio)
    assert all(c["confirmed_cents"] for c in claims if c["claim_category"] == "recovery")


def test_receipts_and_history(portfolio):
    db = portfolio
    first = run_reconciliation(db)
    row = next(r for r in get_exceptions(db) if r["sub_type"] == "LATE_DELIVERY")
    eid, amount = row["exception_id"], row["confirmed_cents"]
    for paid in (amount // 2, amount):
        apply_workflow_action(eid, "Mark Recovery Verified", db, verified_recovery_cents=paid, note=f"Test receipt {paid}")
        claims, actions = build_claim_ledger_and_interventions(db)
        assert sum(c["effective_cents"] for c in claims if c["exception_id"] == eid) == amount - paid
        sim = run_counterfactual_simulation([i.action_id for i in actions], db)
        assert sim["baseline"]["total_at_risk_cents"] == first["total_at_risk_cents"] - paid
        assert run_reconciliation(db)["confirmed_sla_breaches"] == first["confirmed_sla_breaches"]
    assert get_verified_recovery_summary(db)["verified_cents"] == amount


def test_recovery_limits_and_resolution(portfolio):
    row = get_exceptions(portfolio)[0]
    eid = row["exception_id"]
    with pytest.raises(ValueError):
        apply_workflow_action(eid, "Mark Recovery Verified", portfolio,
                              verified_recovery_cents=row["confirmed_cents"] + 1, note="Test receipt")
    apply_workflow_action(eid, "Mark Resolved", portfolio)
    assert all(c["exception_id"] != eid for c in build_claim_ledger_and_interventions(portfolio)[0])


def test_budget_brute_force(portfolio):
    _, actions = build_claim_ledger_and_interventions(portfolio)
    for include in (False, True):
        small = actions[:5] + actions[-2:]
        options = [a for a in small if include or a.claim_category == "recovery"]
        subsets = [s for size in range(len(options)+1) for s in combinations(options, size)]
        for budget in [i/4 for i in range(33)] + [0.49, 1.24, 2.99]:
            best = max(sum(a.recoverable_cents for a in s) for s in subsets
                       if sum(a.effort_hours for a in s) <= budget)
            plan = optimize_recovery_plan(small, budget, include)
            assert plan["used_hours"] <= budget
            assert plan["modeled_value_cents"] == best


def test_default_lab(portfolio, monkeypatch):
    import ui.pages.recovery_lab as lab
    monkeypatch.setattr(lab, "DEFAULT_DB_PATH", portfolio)
    app = AppTest.from_string("from ui.pages.recovery_lab import render_recovery_lab\nrender_recovery_lab()",
                              default_timeout=15).run()
    assert not app.exception
    _, actions = build_claim_ledger_and_interventions(portfolio)
    plan = optimize_recovery_plan(actions, app.slider[0].value)
    assert set(app.session_state.lab_selected_ids) == set(plan["selected_action_ids"])

    check = next(box for box in app.checkbox if box.key and box.value)
    check.uncheck().run()
    assert not app.checkbox(key=check.key).value
    assert not app.exception


def test_currency_rounding_and_quarantine(tmp_path):
    assert convert_cents_to_usd(50, "GBP") == 64
    assert parse_money_to_cents("1.250,20 EUR") == (125020, "EUR")
    db, _ = feed(tmp_path, ["1.250", "0.001", "100"])
    with get_connection(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM carrier_invoices").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM quarantine_records WHERE source_system='INVOICE'").fetchone()[0] == 2


def test_refund_ledger_import_and_replay(tmp_path):
    db, oid = feed(tmp_path, ["1000"])
    path = tmp_path / "claims.csv"
    path.write_text("record_type,claim_id,order_id,customer_id,claim_amount,claim_date,currency\n"
                    f"REFUND_CLAIM,request,{oid},,12.55,2026-12-28,GBP\n"
                    "REFUND_CLAIM,missing,missing,,12.55,2026-12-28,GBP\n")
    assert ingest_carrier_invoices(path, db)["inserted_records"] == 2
    assert ingest_carrier_invoices(path, db)["duplicate_skipped"] == 2
    summary = run_reconciliation(db)
    assert summary["total_at_risk_cents"] == 0
    claim = get_order_dna(oid, db)["refund_claims"][0]
    assert claim["amount_usd_cents"] == convert_cents_to_usd(1255, "GBP")
    assert claim["orig_currency"] == "GBP"
    assert get_exceptions(db)[0]["sub_type"] == "REFUND_REFERENCE_CONFLICT"


def test_outstanding_dispute_agrees_with_dashboard(tmp_path):
    db, _ = feed(tmp_path, ["1100"], carrier="APEX")
    exc = get_exceptions(db, exception_type="BILLING_OVERCHARGE")[0]
    for paid in (exc["confirmed_cents"] // 2, exc["confirmed_cents"]):
        apply_workflow_action(exc["exception_id"], "Mark Recovery Verified", db,
                              verified_recovery_cents=paid, note=f"Test receipt {paid}")
        notice = generate_carrier_dispute_notice(db)
        kpi = get_kpi_summary(db)
        assert kpi["verified_cents"] == paid
        assert kpi["potential_recovery_cents"] == notice["total_disputed_cents"] == exc["confirmed_cents"] - paid
        if notice["total_disputed_cents"]:
            assert notice["carrier"] == "ApexFreight" and "USD 1,100.00" in notice["body"]
    assert not run_reconciliation(db)["top_actions"]
    with pytest.raises(ValueError):
        apply_workflow_action(exc["exception_id"], "Reopen", db)


def test_no_verification_of_estimates_or_conflicts(portfolio):
    for row in get_exceptions(portfolio):
        if not row["dedup_confirmed_cents"]:
            with pytest.raises(ValueError):
                apply_workflow_action(row["exception_id"], "Mark Recovery Verified",
                                      portfolio, verified_recovery_cents=1, note="Test receipt")


def test_optimizer_repeated_bundles(portfolio):
    from dataclasses import replace
    _, actions = build_claim_ledger_and_interventions(portfolio)
    item = actions[0]
    plan = optimize_recovery_plan([item, item], item.effort_hours * 2)
    assert plan["modeled_value_cents"] == item.recoverable_cents
    with pytest.raises(ValueError, match="Overlapping"):
        optimize_recovery_plan([item, replace(item, action_id="overlap")], item.effort_hours * 2)


def test_midnight_explicit_and_out_of_order(tmp_path):
    db, _ = feed(tmp_path, events=("InTransit", "Delivered", "Delayed"),
                 promise="2026-12-22T00:00:00Z")
    rows = get_exceptions(db)
    assert {e["sub_type"] for e in rows} == {"LATE_DELIVERY", "STATUS_CONFLICT"}
    assert next(e for e in rows if e["sub_type"] == "LATE_DELIVERY")["event_timestamp"].endswith("11:00:00Z")


def test_all_billing_paid_never_reoffered(portfolio):
    rows = get_exceptions(portfolio, exception_type="BILLING_OVERCHARGE")
    for row in rows:
        apply_workflow_action(row["exception_id"], "Mark Recovery Verified", portfolio,
                              verified_recovery_cents=row["confirmed_cents"], note="Test receipt")
    claims, actions = build_claim_ledger_and_interventions(portfolio)
    assert all(c["exception_type"] != "BILLING_OVERCHARGE" for c in claims)
    assert not generate_carrier_dispute_notice(portfolio)["invoice_ids"]
    result = run_counterfactual_simulation([a.action_id for a in actions], portfolio)
    assert result["baseline"]["verified_cents"] == sum(r["confirmed_cents"] for r in rows)
    assert result["simulated"]["recoverable_cents"] == sum(
        r["confirmed_cents"] for r in get_exceptions(portfolio) if r["sub_type"] == "LATE_DELIVERY"
    )
