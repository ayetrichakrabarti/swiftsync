"""Tests for Recovery Lab Counterfactual Reconciliation Engine."""

from __future__ import annotations

import hashlib
from pathlib import Path

from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.reconciliation import run_reconciliation
from src.recovery_lab import (
    build_claim_ledger_and_interventions,
    export_recovery_plan_csv,
    export_recovery_plan_json,
    export_recovery_plan_markdown,
    optimize_recovery_plan,
    run_counterfactual_simulation,
)


def _setup_db(tmp_path: Path) -> Path:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "lab.db"
    paths = generate_datasets(raw_dir)
    ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    run_reconciliation(db_path=db_path)
    return db_path


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_simulation_isolates_source_db_and_preserves_historical_sla(tmp_path: Path) -> None:
    db_path = _setup_db(tmp_path)
    before_hash = _file_hash(db_path)

    _, interventions = build_claim_ledger_and_interventions(db_path)
    sla_ids = [i.action_id for i in interventions if i.action_kind == "SLA_CLAIM"]
    assert sla_ids, "Expected SLA_CLAIM interventions in synthetic dataset"

    res = run_counterfactual_simulation(sla_ids, db_path=db_path)
    after_hash = _file_hash(db_path)

    assert before_hash == after_hash  # Source DB strictly untouched
    assert res["is_simulation"] is True
    assert res["isolated_copy_used"] is True
    assert res["simulated"]["recoverable_cents"] > 0
    # Historical SLA breach rate MUST remain unchanged when simulating credit claims
    assert res["simulated"]["historical_confirmed_sla_breaches"] == res["baseline"]["confirmed_sla_breaches"]
    assert res["simulated"]["historical_confirmed_sla_breach_rate_pct"] == res["baseline"]["confirmed_sla_breach_rate_pct"]


def test_overlapping_duplicate_selections_and_claim_attribution(tmp_path: Path) -> None:
    db_path = _setup_db(tmp_path)
    _, interventions = build_claim_ledger_and_interventions(db_path)
    pick = [interventions[0].action_id, interventions[1].action_id]

    single = run_counterfactual_simulation(pick, db_path=db_path)
    # Intentionally supply duplicate action IDs
    duplicated = run_counterfactual_simulation(pick + pick, db_path=db_path)

    assert single["simulated"]["recoverable_cents"] == duplicated["simulated"]["recoverable_cents"]
    assert single["simulated"]["attributed_claim_ids"] == duplicated["simulated"]["attributed_claim_ids"]
    assert len(duplicated["simulated"]["attributed_claim_ids"]) == len(set(duplicated["simulated"]["attributed_claim_ids"]))

    # Prevention must stay separate from current recovery
    prev_ids = [i.action_id for i in interventions if i.claim_category == "prevention"]
    prev_res = run_counterfactual_simulation(prev_ids, db_path=db_path)
    assert prev_res["simulated"]["recoverable_cents"] == 0
    assert prev_res["simulated"]["future_prevention_cents"] > 0


def test_effort_budget_optimizer_and_exports(tmp_path: Path) -> None:
    db_path = _setup_db(tmp_path)
    _, interventions = build_claim_ledger_and_interventions(db_path)

    opt_1 = optimize_recovery_plan(interventions, effort_budget_hours=4.0, include_prevention=False)
    opt_2 = optimize_recovery_plan(interventions, effort_budget_hours=4.0, include_prevention=False)
    assert opt_1 == opt_2  # deterministic
    assert opt_1["used_hours"] <= 4.0
    assert opt_1["modeled_value_cents"] > 0

    sim_res = run_counterfactual_simulation(opt_1["selected_action_ids"], db_path=db_path)
    assert "baseline" in export_recovery_plan_json(sim_res)
    assert "action_id" in export_recovery_plan_csv(sim_res)
    assert "NOT ACTUAL RECOVERED CASH" in export_recovery_plan_markdown(sim_res)
