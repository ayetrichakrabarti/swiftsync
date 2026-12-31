"""Counterfactual Reconciliation Engine — SwiftSync Recovery Lab.

Answers: "What would SwiftShip's financial exposure look like if specific
corrective actions were completed?"

Design principles:
- Runs strictly on an isolated temporary copy of the SQLite database (never
  mutates operational records).
- Uses an explicit financial claim simulation ledger derived directly from the
  real exceptions table with stable claim_id attribution to prevent double-
  counting across overlapping interventions.
- Keeps historical SLA breach metrics intact even when SLA compensation claims
  are simulated.
- Separates historical/current financial recovery from future prevention
  opportunities (e.g. stalled-shipment dispatch playbooks).
- Includes an exact deterministic 0/1 knapsack optimizer (quarter-hour units)
  to recommend the highest-recovery subset of actions within an effort budget.
"""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal, ROUND_HALF_UP
import tempfile
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from src.config import DEFAULT_DB_PATH, REPORTING_DATE_ISO
from src.database import get_connection
from src.money import format_usd
from src.reconciliation import get_reconciliation_summary

# Estimated analyst/ops hours per affected record (documented synthetic heuristic)
EFFORT_HOURS_PER_ITEM: dict[str, float] = {
    "OVERCHARGE_DUPLICATE": 0.50,
    "OVERCHARGE_CANCELLED": 0.75,
    "OVERCHARGE_RATE": 1.00,
    "LATE_DELIVERY": 0.75,
    "OVERDUE_UNDELIVERED": 1.00,
    "NO_RECENT_SCAN": 0.75,
    "NO_TRACKING_EVENTS": 1.00,
}

# Explicit attribution priority if two claims ever overlap on the same key
ATTRIBUTION_PRIORITY = {
    "OVERCHARGE_DUPLICATE": 1,
    "OVERCHARGE_CANCELLED": 2,
    "OVERCHARGE_RATE": 3,
    "LATE_DELIVERY": 4,
    "OVERDUE_UNDELIVERED": 5,
    "NO_RECENT_SCAN": 7,
    "NO_TRACKING_EVENTS": 8,
}

ACTION_META: dict[str, tuple[str, str, str]] = {
    "DUP_INV": ("Dispute Duplicate Invoices", "recovery", "Dispute repeated full charges from the same issuer in the same currency."),
    "CANC_INV": ("Dispute Cancelled-Order Billing", "recovery", "Hold payment and contest invoices issued against ERP-cancelled orders."),
    "RATE_OVER": ("Recover Rate Overcharges", "recovery", "Issue variance dispute for invoices exceeding contracted rate plus tolerance."),
    "SLA_CLAIM": ("Claim Eligible SLA Credits", "recovery", "File carrier service-credit claim for confirmed late deliveries (preserves historical SLA breach rate)."),
    "PREVENT_STALL": ("Prevent Stalled-Shipment Losses", "prevention", "Deploy automated >24h silent-scan dispatch alerts to avoid future expedite/churn losses."),
}


@dataclass(frozen=True)
class Intervention:
    """One selectable corrective action bundle grouped by action kind and carrier."""

    action_id: str
    action_kind: str
    title: str
    carrier: str
    claim_category: str  # "recovery" or "prevention"
    description: str
    exception_ids: tuple[str, ...]
    affected_order_ids: tuple[str, ...]
    affected_record_ids: tuple[str, ...]
    claim_ids: tuple[str, ...]
    recoverable_cents: int
    confirmed_cents: int
    estimated_cents: int
    effort_hours: float
    recovery_per_hour_cents: int
    selection_rationale: str


def _sub_type_to_action_kind(sub_type: str) -> str | None:
    mapping = {
        "OVERCHARGE_DUPLICATE": "DUP_INV",
        "OVERCHARGE_CANCELLED": "CANC_INV",
        "OVERCHARGE_RATE": "RATE_OVER",
        "LATE_DELIVERY": "SLA_CLAIM",
        "NO_RECENT_SCAN": "PREVENT_STALL",
        "NO_TRACKING_EVENTS": "PREVENT_STALL",
    }
    return mapping.get(sub_type)


def _copy_db_to_temp(source_db: Path | str, temp_dir: str) -> Path:
    src = Path(source_db)
    dst = Path(temp_dir) / "simulation_copy.db"
    with get_connection(src) as source, get_connection(dst) as target:
        source.backup(target)
    return dst


def _hourly(cents: int, hours: float) -> int:
    if not hours:
        return 0
    return int((Decimal(cents) / Decimal(str(hours))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def build_claim_ledger_and_interventions(
    db_path: Path | str = DEFAULT_DB_PATH,
) -> tuple[list[dict[str, Any]], list[Intervention]]:
    """Build explicit financial claim ledger & selectable interventions from SQLite."""
    with get_connection(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM financial_ledger
                WHERE state != 'RESOLVED' AND (eligible_cents > 0 OR
                    (exception_type = 'STALLED_SHIPMENT' AND dedup_estimated_cents > 0))
                ORDER BY exception_id ASC
                """
            ).fetchall()
        ]

    claims: list[dict[str, Any]] = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

    for row in rows:
        sub_type = row["sub_type"]
        action_kind = _sub_type_to_action_kind(sub_type)
        if action_kind is None:
            # OVERDUE_UNDELIVERED stays as unrecovered active risk until delivery resolves
            continue

        dedup_conf = int(row["eligible_cents"])
        dedup_est = int(row["dedup_estimated_cents"])
        effective_cents = dedup_conf + dedup_est
        if effective_cents <= 0:
            continue

        claim_category = ACTION_META[action_kind][1]
        stable_ref = row["invoice_id"] or row["order_id"] or row["exception_id"]
        claim_id = f"CLM-{action_kind}-{stable_ref}"
        effort = EFFORT_HOURS_PER_ITEM.get(sub_type, 1.0)

        claim = {
            "claim_id": claim_id,
            "verified_cents": row["paid_cents"],
            "gross_confirmed_cents": row["dedup_confirmed_cents"],
            "evidence": json.loads(row["evidence_json"]),
            "exception_id": row["exception_id"],
            "order_id": row["order_id"],
            "invoice_id": row["invoice_id"],
            "event_id": row["event_id"],
            "carrier": row["carrier"],
            "exception_type": row["exception_type"],
            "sub_type": sub_type,
            "action_kind": action_kind,
            "claim_category": claim_category,
            "exposure_type": row["exposure_type"],
            "confirmed_cents": dedup_conf,
            "estimated_cents": dedup_est,
            "effective_cents": effective_cents,
            "effort_hours": effort,
            "priority": ATTRIBUTION_PRIORITY.get(sub_type, 99),
        }
        claims.append(claim)
        grouped[(action_kind, row["carrier"])].append(claim)

    interventions: list[Intervention] = []
    for (action_kind, carrier), items in grouped.items():
        base_title, claim_category, desc = ACTION_META[action_kind]
        total_cents = sum(c["effective_cents"] for c in items)
        conf_cents = sum(c["confirmed_cents"] for c in items)
        est_cents = sum(c["estimated_cents"] for c in items)
        effort = round(sum(c["effort_hours"] for c in items), 2)
        roi = _hourly(total_cents, effort)
        exc_ids = tuple(sorted({c["exception_id"] for c in items}))
        ord_ids = tuple(sorted({c["order_id"] for c in items if c["order_id"]}))
        rec_ids = tuple(sorted({(c["invoice_id"] or c["order_id"] or c["exception_id"]) for c in items}))
        claim_ids = tuple(sorted({c["claim_id"] for c in items}))

        rationale = (
            f"{len(items)} eligible {'record' if len(items) == 1 else 'records'} on {carrier} "
            f"({format_usd(conf_cents)} confirmed, {format_usd(est_cents)} estimated) "
            f"modeled at {format_usd(roi)}/hr over {effort:.2f} est. hours."
        )
        interventions.append(
            Intervention(
                action_id=f"{action_kind}::{carrier}",
                action_kind=action_kind,
                title=f"{base_title} — {carrier}",
                carrier=carrier,
                claim_category=claim_category,
                description=desc,
                exception_ids=exc_ids,
                affected_order_ids=ord_ids,
                affected_record_ids=rec_ids,
                claim_ids=claim_ids,
                recoverable_cents=total_cents,
                confirmed_cents=conf_cents,
                estimated_cents=est_cents,
                effort_hours=effort,
                recovery_per_hour_cents=roi,
                selection_rationale=rationale,
            )
        )

    interventions.sort(
        key=lambda i: (
            0 if i.claim_category == "recovery" else 1,
            -i.recovery_per_hour_cents,
            -i.recoverable_cents,
            i.action_id,
        )
    )
    return claims, interventions


def optimize_recovery_plan(
    interventions: list[Intervention],
    effort_budget_hours: float,
    include_prevention: bool = False,
) -> dict[str, Any]:
    """Select the exact highest-value subset of actions within effort_budget_hours.

    Uses deterministic 0/1 knapsack dynamic programming scaled to 0.25-hour units
    so fractional efforts (0.5h, 0.75h, 1.25h) are handled exactly.
    """
    candidates = [
        i for i in interventions
        if include_prevention or i.claim_category == "recovery"
    ]
    # Only disjoint bundles can be valued additively in a knapsack.
    unique = {}
    seen = set()
    for item in candidates:
        if unique.get(item.action_id) == item:
            continue
        if item.action_id in unique or seen.intersection(item.claim_ids):
            raise ValueError("Overlapping claim bundles cannot be optimized as independent actions")
        seen.update(item.claim_ids)
        unique[item.action_id] = item
    candidates = list(unique.values())
    budget_units = max(0, int(Decimal(str(effort_budget_hours)) * 4))
    if not candidates or budget_units == 0:
        return {
            "budget_hours": round(max(0.0, effort_budget_hours), 2),
            "selected_action_ids": [],
            "used_hours": 0.0,
            "modeled_value_cents": 0,
            "algorithm": "Exact 0/1 knapsack (0.25-hour discrete units)",
        }

    # dp[u] = (best_value_cents, tuple_of_indices)
    dp: list[tuple[int, tuple[int, ...]]] = [(0, ()) for _ in range(budget_units + 1)]

    for idx, item in enumerate(candidates):
        cost = max(1, int(round(item.effort_hours * 4)))
        if cost > budget_units:
            continue
        for u in range(budget_units, cost - 1, -1):
            prev_val, prev_idxs = dp[u - cost]
            cand_val = prev_val + item.recoverable_cents
            cur_val, cur_idxs = dp[u]
            # Deterministic tie-break: higher value, then fewer items, then earlier sorted order
            if cand_val > cur_val or (cand_val == cur_val and len(prev_idxs) + 1 < len(cur_idxs)):
                dp[u] = (cand_val, prev_idxs + (idx,))

    best_val, best_idxs = max(dp, key=lambda pair: (pair[0], -len(pair[1])))
    selected = [candidates[i] for i in best_idxs]
    return {
        "budget_hours": round(max(0.0, effort_budget_hours), 2),
        "selected_action_ids": [s.action_id for s in selected],
        "used_hours": round(sum(s.effort_hours for s in selected), 2),
        "modeled_value_cents": best_val,
        "algorithm": "Exact 0/1 knapsack (0.25-hour discrete units)",
    }


def run_counterfactual_simulation(
    selected_action_ids: list[str],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Simulate selected interventions on an isolated temporary DB copy.

    Never mutates the source database. Attributes every claim_id at most once
    to prevent double-counting even if overlapping selections are supplied.
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        sim_db = _copy_db_to_temp(db_path, tmp_dir)
        baseline = get_reconciliation_summary(sim_db)
        claims, all_interventions = build_claim_ledger_and_interventions(sim_db)

    action_map = {a.action_id: a for a in all_interventions}
    selected_set = set(selected_action_ids)
    selected_actions = [action_map[aid] for aid in sorted(selected_set) if aid in action_map]

    # Map claim_id -> claim with explicit deterministic single attribution
    claim_by_id: dict[str, dict[str, Any]] = {}
    for claim in sorted(claims, key=lambda c: (c["priority"], c["claim_id"])):
        claim_by_id.setdefault(claim["claim_id"], claim)

    # Deduplicate overlapping selections via stable claim_id
    selected_claim_ids: set[str] = set()
    addressed_exception_ids: set[str] = set()
    selected_recovery_claims: list[dict[str, Any]] = []
    selected_prevention_claims: list[dict[str, Any]] = []

    for action in selected_actions:
        for cid in action.claim_ids:
            if cid in selected_claim_ids:
                continue  # Already attributed to another selected action
            selected_claim_ids.add(cid)
            claim = claim_by_id.get(cid)
            if not claim:
                continue
            addressed_exception_ids.add(claim["exception_id"])
            if claim["claim_category"] == "recovery":
                selected_recovery_claims.append(claim)
            else:
                selected_prevention_claims.append(claim)

    recoverable_confirmed = sum(c["confirmed_cents"] for c in selected_recovery_claims)
    recoverable_estimated = sum(c["estimated_cents"] for c in selected_recovery_claims)
    recoverable_total = recoverable_confirmed + recoverable_estimated
    prevention_opportunity = sum(c["effective_cents"] for c in selected_prevention_claims)

    verified = baseline["verified_cents"]
    baseline_total = baseline["total_at_risk_cents"] - verified
    # Future prevention reduces modeled ongoing exposure separately; current recovery
    # reflects historical/active recoverable claims only.
    remaining_after_recovery = max(0, baseline_total - recoverable_total)
    remaining_after_recovery_and_prevention = max(
        0, baseline_total - recoverable_total - prevention_opportunity
    )
    total_effort = round(sum(a.effort_hours for a in selected_actions), 2)
    recovery_per_hour = _hourly(recoverable_total, total_effort)
    total_value_per_hour = _hourly(recoverable_total + prevention_opportunity, total_effort)

    total_exceptions = int(baseline["exception_count"])
    exceptions_addressed = len(addressed_exception_ids)
    exceptions_remaining = max(0, total_exceptions - exceptions_addressed)

    return {
        "simulated_at": REPORTING_DATE_ISO,
        "is_simulation": True,
        "isolated_copy_used": True,
        "selected_claims": selected_recovery_claims + selected_prevention_claims,
        "selected_actions": [asdict(a) for a in selected_actions],
        "selected_action_ids": [a.action_id for a in selected_actions],
        "baseline": {
            "total_at_risk_cents": baseline_total,
            "original_exposure_cents": baseline["total_at_risk_cents"],
            "verified_cents": verified,
            "potential_recovery_cents": baseline["potential_recovery_cents"],
            "unverified_invoice_cents": baseline["unverified_invoice_cents"],
            "confirmed_cents": baseline["confirmed_cents"] - verified,
            "estimated_cents": int(baseline["estimated_cents"]),
            "exception_count": total_exceptions,
            "overlap_removed_cents": int(baseline["overlap_removed_cents"]),
            "confirmed_sla_breaches": int(baseline["confirmed_sla_breaches"]),
            "total_sla_breaches": int(baseline["total_sla_breaches"]),
            "sla_eligible_orders": int(baseline["sla_eligible_orders"]),
            "confirmed_sla_breach_rate_pct": float(baseline["confirmed_sla_breach_rate_pct"]),
            "total_sla_breach_rate_pct": float(baseline["total_sla_breach_rate_pct"]),
        },
        "simulated": {
            "recoverable_cents": recoverable_total,
            "recoverable_confirmed_cents": recoverable_confirmed,
            "recoverable_estimated_cents": recoverable_estimated,
            "future_prevention_cents": prevention_opportunity,
            "remaining_exposure_cents": remaining_after_recovery,
            "remaining_if_prevention_cents": remaining_after_recovery_and_prevention,
            "exceptions_addressed": exceptions_addressed,
            "exceptions_remaining": exceptions_remaining,
            "effort_hours": total_effort,
            "recovery_per_hour_cents": recovery_per_hour,
            "total_value_per_hour_cents": total_value_per_hour,
            "attributed_claim_count": len(selected_claim_ids),
            "attributed_claim_ids": sorted(selected_claim_ids),
            "addressed_exception_ids": sorted(addressed_exception_ids),
            # Historical SLA breaches are NEVER erased by simulating compensation claims!
            "historical_confirmed_sla_breaches": int(baseline["confirmed_sla_breaches"]),
            "historical_confirmed_sla_breach_rate_pct": float(baseline["confirmed_sla_breach_rate_pct"]),
            "historical_total_sla_breaches": int(baseline["total_sla_breaches"]),
            "historical_total_sla_breach_rate_pct": float(baseline["total_sla_breach_rate_pct"]),
        },
        "assumptions_and_limitations": [
            "Simulation runs on a temporary SQLite copy using an explicit claim-level ledger derived from real exceptions; source DB is never mutated.",
            "Assumes 100% success rate on selected disputes/claims — real-world recovery depends on carrier acceptance and contract evidence.",
            "Historical SLA breach counts and rates are preserved unchanged even when SLA compensation claims are simulated.",
            "Prevention assumes the entire estimated stalled risk can be avoided. It is not present cash.",
            "Orphan invoices, refund requests and overdue undelivered orders are excluded from recovery.",
            "Confirmed late-delivery credits assume equivalent carrier reimbursement. Contract review is required.",
            "Only outstanding confirmed balances are eligible. Resolved items are excluded. Each bundle is indivisible.",
            "Effort hours per record are documented operational heuristics (0.50h–1.00h/item), not measured timesheet data.",
            "This is a modeled counterfactual estimate, NOT confirmed cash recovered.",
        ],
    }


def export_recovery_plan_json(sim_result: dict[str, Any]) -> str:
    """Serialize simulated recovery plan as formatted JSON."""
    return json.dumps(sim_result, indent=2)


def export_recovery_plan_csv(sim_result: dict[str, Any]) -> str:
    """Export selected recovery interventions as CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "action_id",
        "title",
        "carrier",
        "category",
        "effort_hours",
        "modeled_value_usd",
        "confirmed_usd",
        "estimated_usd",
        "value_per_hour_usd",
        "affected_records",
        "rationale",
    ])
    for act in sim_result["selected_actions"]:
        writer.writerow([
            act["action_id"],
            act["title"],
            act["carrier"],
            act["claim_category"],
            f"{act['effort_hours']:.2f}",
            format_usd(act["recoverable_cents"]),
            format_usd(act["confirmed_cents"]),
            format_usd(act["estimated_cents"]),
            format_usd(act["recovery_per_hour_cents"]),
            ", ".join(act["affected_record_ids"]),
            act["selection_rationale"],
        ])
    return buf.getvalue()


def export_recovery_plan_markdown(sim_result: dict[str, Any]) -> str:
    """Export simulated recovery plan as a concise executive Markdown brief."""
    base = sim_result["baseline"]
    sim = sim_result["simulated"]
    lines = [
        "# SwiftSync Counterfactual Recovery Plan (Simulated)",
        "",
        f"- **Simulated at:** {sim_result['simulated_at']}",
        "- **Status:** MODELED SIMULATION — NOT ACTUAL RECOVERED CASH",
        f"- **Verified recovery:** {format_usd(base['verified_cents'])}",
        f"- **Baseline exposure:** {format_usd(base['total_at_risk_cents'])} ({base['exception_count']} exceptions)",
        f"- **Modeled recoverable value:** {format_usd(sim['recoverable_cents'])} "
        f"(confirmed {format_usd(sim['recoverable_confirmed_cents'])}, estimated {format_usd(sim['recoverable_estimated_cents'])})",
        f"- **Remaining exposure after recovery:** {format_usd(sim['remaining_exposure_cents'])}",
        f"- **Separate future prevention opportunity:** {format_usd(sim['future_prevention_cents'])}",
        f"- **Estimated effort:** {sim['effort_hours']:.2f} hours ({format_usd(sim['recovery_per_hour_cents'])}/hr recovery)",
        f"- **Historical SLA breach rate (unchanged):** {sim['historical_confirmed_sla_breach_rate_pct']:.2f}% "
        f"({sim['historical_confirmed_sla_breaches']}/{base['sla_eligible_orders']} confirmed)",
        "",
        "## Selected Interventions",
        "",
    ]
    if not sim_result["selected_actions"]:
        lines.append("_No interventions selected._")
    else:
        for act in sim_result["selected_actions"]:
            lines.append(
                f"- **{act['title']}** (`{act['claim_category']}`) — "
                f"{format_usd(act['recoverable_cents'])} over {act['effort_hours']:.2f}h "
                f"({format_usd(act['recovery_per_hour_cents'])}/hr). "
                f"Records: {', '.join(act['affected_record_ids'])}"
            )
    lines.extend(["", "## Assumptions & Limitations", ""])
    for note in sim_result["assumptions_and_limitations"]:
        lines.append(f"- {note}")
    return "\n".join(lines)
