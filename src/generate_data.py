"""Deterministic synthetic dataset generator for SwiftSync.

Creates three disconnected, intentionally messy source feeds:
- data/raw/erp_orders.csv       (>= 100 valid orders + dirty/duplicate rows)
- data/raw/tracking_events.json (>= 400 events incl. duplicates, out-of-order, orphans, malformed)
- data/raw/carrier_invoices.csv (>= 120 invoices incl. overcharges, duplicates, orphans, malformed)

All random choices use RANDOM_SEED from src/config.py and timestamps are anchored
to REPORTING_DATE so every run generates identical files.
"""

from __future__ import annotations

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from src.config import (
    CANONICAL_CARRIERS,
    ERP_RAW_FILE,
    FX_RATES_TO_USD,
    INVOICES_RAW_FILE,
    RANDOM_SEED,
    RAW_DATA_DIR,
    REPORTING_DATE,
    SLA_HOURS_BY_TIER,
    TRACKING_RAW_FILE,
)

CUSTOMERS = [
    ("CUST-001", "Northstar Retail Corp", "Enterprise"),
    ("CUST-002", "Helios MedTech", "Enterprise"),
    ("CUST-003", "Vanguard Industrial", "Enterprise"),
    ("CUST-004", "Apex Electronics", "Enterprise"),
    ("CUST-005", "Beacon Home Goods", "Standard"),
    ("CUST-006", "Cedar Apparel", "Standard"),
    ("CUST-007", "Delta Hardware", "Standard"),
    ("CUST-008", "Evergreen Outdoors", "Standard"),
    ("CUST-009", "Harbor Parts Co", "Standard"),
    ("CUST-010", "Summit Office Supply", "Standard"),
]

CITIES = [
    "Chicago, IL",
    "Dallas, TX",
    "Atlanta, GA",
    "Newark, NJ",
    "Seattle, WA",
    "Denver, CO",
    "Phoenix, AZ",
    "Columbus, OH",
    "Boston, MA",
    "Houston, TX",
]

CARRIER_DIRTY_VARIANTS = {
    "SwiftAir": ["SwiftAir", "SWIFTAIR", "swift_air", "SWIFT-AIR", "SA"],
    "ApexFreight": ["ApexFreight", "APEX", "apex_freight", "AF"],
    "MetroLine": ["MetroLine", "METRO", "metro-line", "ML"],
    "OceanBridge": ["OceanBridge", "ocean_bridge", "OCEANBRIDGE", "OB"],
}

CURRENCY_CHOICES = ["USD", "USD", "USD", "EUR", "GBP", "CAD", "INR"]


def _format_mixed_date(dt: datetime, style_idx: int) -> str:
    """Render a UTC datetime using one of several realistic mixed feed formats."""
    style = style_idx % 6
    if style == 0:
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if style == 1:
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    if style == 2:
        return dt.strftime("%d-%b-%Y %H:%M")
    if style == 3:
        return dt.strftime("%m/%d/%Y %H:%M")
    if style == 4:
        return dt.strftime("%b %d, %Y %I:%M %p")
    # Timezone offset (+05:30 IST) representing the same instant in time
    ist = timezone(timedelta(hours=5, minutes=30))
    return dt.astimezone(ist).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def _usd_cents_to_currency(usd_cents: int, currency: str) -> Decimal:
    """Convert USD cents to a rounded Decimal amount in the target currency."""
    rate = FX_RATES_TO_USD[currency]
    amount_usd = Decimal(usd_cents) / Decimal("100")
    local = amount_usd / rate
    return local.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _format_mixed_money(amount: Decimal, currency: str, style_idx: int) -> tuple[str, str]:
    """Return (raw_amount_string, raw_currency_column) using mixed formats."""
    style = style_idx % 5
    symbols = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "CA$", "INR": "₹"}
    if style == 0:
        return f"{amount:,.2f}", currency
    if style == 1:
        return f"{symbols[currency]}{amount:,.2f}", ""
    if style == 2:
        return f"{currency} {amount:.2f}", ""
    if style == 3:
        return f"{amount:.2f} {currency}", currency
    # European decimal comma style for EUR/GBP, standard otherwise
    if currency in ("EUR", "GBP"):
        eu = f"{amount:.2f}".replace(".", ",")
        return eu, currency
    return f"{symbols[currency]}{amount:,.2f}", currency


def generate_datasets(output_dir: Path = RAW_DATA_DIR, seed: int = RANDOM_SEED) -> dict[str, Path]:
    """Generate deterministic raw ERP, tracking, and invoice files."""
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    erp_rows: list[dict[str, str]] = []
    tracking_rows: list[dict[str, object]] = []
    invoice_rows: list[dict[str, str]] = []

    event_counter = 1
    invoice_counter = 1

    def next_event_id() -> str:
        nonlocal event_counter
        eid = f"EVT-{event_counter:05d}"
        event_counter += 1
        return eid

    def next_invoice_id() -> str:
        nonlocal invoice_counter
        iid = f"INV-{invoice_counter:05d}"
        invoice_counter += 1
        return iid

    # Deterministic scenario plan for 104 clean-schema ERP orders:
    # 0..45   (46): Clean on-time delivered
    # 46..59  (14): Delivered late (Confirmed SLA breach)
    # 60..66   (7): Overdue & still in transit (Estimated SLA breach; 3 also stalled)
    # 67..74   (8): Stalled in transit (>48h without update, not yet overdue)
    # 75..81   (7): Rate overcharge beyond billing tolerance
    # 82..86   (5): Duplicate distinct invoice on same order
    # 87..91   (5): Cancelled order erroneously billed
    # 92..94   (3): Cancelled order NOT billed (healthy control group)
    # 95..98   (4): Status conflicts (ERP vs tracking mismatch)
    # 99..101  (3): Delivered late AND rate overcharge (tests no double-counting)
    # 102..103 (2): Missing carrier_code on ERP order (preserved as UNKNOWN_CARRIER)
    total_orders = 104

    for idx in range(total_orders):
        order_id = f"ORD-{1001 + idx}"
        cust_id, cust_name, tier = rng.choice(CUSTOMERS)
        # Ensure high-impact late & overcharge examples include both Enterprise and Standard
        if idx in (46, 47, 48, 60, 61, 75, 76, 82, 87, 99, 100):
            cust_id, cust_name, tier = CUSTOMERS[idx % 4]  # Enterprise
        elif idx in (49, 50, 62, 77, 83, 88, 101):
            cust_id, cust_name, tier = CUSTOMERS[4 + (idx % 6)]  # Standard

        # Weight SwiftAir and ApexFreight slightly higher for realistic carrier variance
        if idx in (46, 47, 60, 75, 76, 82, 87, 99):
            carrier = "SwiftAir" if idx % 2 == 0 else "ApexFreight"
        else:
            carrier = rng.choice(CANONICAL_CARRIERS)

        origin = rng.choice(CITIES)
        dest = rng.choice([c for c in CITIES if c != origin])

        sla_hours = SLA_HOURS_BY_TIER[tier]
        currency = rng.choice(CURRENCY_CHOICES)
        if idx in (75, 76, 82, 87, 99):
            # High-value orders for realistic top-3 diagnosis
            contracted_usd_cents = rng.randint(120000, 260000)
        elif tier == "Enterprise":
            contracted_usd_cents = rng.randint(60000, 210000)
        else:
            contracted_usd_cents = rng.randint(18000, 95000)

        contracted_local = _usd_cents_to_currency(contracted_usd_cents, currency)
        raw_rate, raw_curr = _format_mixed_money(contracted_local, currency, idx)

        raw_carrier = rng.choice(CARRIER_DIRTY_VARIANTS[carrier])
        if idx in (102, 103):
            raw_carrier = ""

        # Default timeline (clean delivered on time)
        created_at = REPORTING_DATE - timedelta(days=rng.randint(8, 22), hours=rng.randint(0, 12))
        shipped_at = created_at + timedelta(hours=rng.randint(4, 12))
        promised_at = shipped_at + timedelta(hours=sla_hours)
        erp_status = "DELIVERED"

        events_for_order: list[tuple[str, datetime, str, str]] = []  # (status, ts, loc, carrier_raw)
        invoices_for_order: list[tuple[int, str, datetime]] = []  # (usd_cents, raw_curr_override, inv_date)

        def add_standard_journey(deliv_dt: datetime, carrier_override: str | None = None) -> None:
            c_raw = raw_carrier if carrier_override is None else carrier_override
            span_hours = max((deliv_dt - shipped_at).total_seconds() / 3600.0, 6.0)
            p_ts = shipped_at
            t_ts = shipped_at + timedelta(hours=span_hours * 0.30)
            h_ts = shipped_at + timedelta(hours=span_hours * 0.65)
            o_ts = deliv_dt - timedelta(hours=min(3.0, span_hours * 0.15))
            events_for_order.extend([
                ("PICKED_UP", p_ts, origin, c_raw),
                ("IN_TRANSIT", t_ts, "Regional Sort Hub", c_raw),
                ("HUB_ARRIVAL", h_ts, dest, c_raw),
                ("OUT_FOR_DELIVERY", o_ts, dest, c_raw),
                ("DELIVERED", deliv_dt, dest, c_raw),
            ])

        if idx <= 45:
            # On-time delivered (include occasional tiny billing variance within tolerance)
            deliv_dt = promised_at - timedelta(hours=rng.randint(2, min(24, sla_hours // 2)))
            add_standard_journey(deliv_dt)
            variance = rng.randint(-150, 350)  # always within max(2%, $5.00)
            inv_cents = max(1000, contracted_usd_cents + variance)
            invoices_for_order.append((inv_cents, currency, deliv_dt + timedelta(days=1)))

        elif 46 <= idx <= 59:
            # Delivered late -> Confirmed SLA breach
            delay_hours = rng.randint(6, 54)
            deliv_dt = promised_at + timedelta(hours=delay_hours)
            add_standard_journey(deliv_dt)
            invoices_for_order.append((contracted_usd_cents, currency, deliv_dt + timedelta(days=1)))

        elif 60 <= idx <= 66:
            # Overdue and still undelivered -> Estimated SLA breach
            erp_status = "IN_TRANSIT"
            # Force Enterprise/Standard SLA windows to already be past REPORTING_DATE
            hours_overdue = rng.randint(8, 40)
            promised_at = REPORTING_DATE - timedelta(hours=hours_overdue)
            shipped_at = promised_at - timedelta(hours=sla_hours)
            created_at = shipped_at - timedelta(hours=6)
            if idx in (60, 61, 62):
                # Also stalled (>48h since last event) -> tests SLA + Stalled dedup!
                last_evt = REPORTING_DATE - timedelta(hours=rng.randint(54, 78))
            else:
                last_evt = REPORTING_DATE - timedelta(hours=rng.randint(6, 30))
            events_for_order.extend([
                ("PICKED_UP", shipped_at, origin, raw_carrier),
                ("IN_TRANSIT", shipped_at + timedelta(hours=12), "Regional Sort Hub", raw_carrier),
                ("HUB_ARRIVAL", last_evt, "Transit Facility", raw_carrier),
            ])
            invoices_for_order.append((contracted_usd_cents, currency, shipped_at + timedelta(days=1)))

        elif 67 <= idx <= 74:
            # Stalled in transit (>48h without update, NOT yet overdue)
            erp_status = "IN_TRANSIT"
            # Use Standard-like buffer if needed so promised_at is still in future
            tier = "Standard"
            cust_id, cust_name, _ = CUSTOMERS[4 + (idx % 6)]
            sla_hours = SLA_HOURS_BY_TIER[tier]
            shipped_at = REPORTING_DATE - timedelta(hours=rng.randint(60, 74))
            created_at = shipped_at - timedelta(hours=6)
            promised_at = shipped_at + timedelta(hours=sla_hours)  # still > 20h in future
            last_evt = REPORTING_DATE - timedelta(hours=rng.randint(50, 60))
            if idx == 74:
                # Special case: IN_TRANSIT with zero tracking events >48h after ship
                events_for_order = []
            else:
                events_for_order.extend([
                    ("PICKED_UP", shipped_at, origin, raw_carrier),
                    ("IN_TRANSIT", last_evt, "Midwest Hub", raw_carrier),
                ])

        elif 75 <= idx <= 81:
            # Billing overcharge beyond tolerance
            deliv_dt = promised_at - timedelta(hours=rng.randint(4, 18))
            add_standard_journey(deliv_dt)
            if idx == 75:
                overcharge_cents = 94500  # prominent top overcharge ($945.00)
            elif idx == 76:
                overcharge_cents = 68200  # $682.00
            else:
                overcharge_cents = rng.randint(12000, 48000)
            invoices_for_order.append((contracted_usd_cents + overcharge_cents, currency, deliv_dt + timedelta(days=1)))

        elif 82 <= idx <= 86:
            # Duplicate distinct invoice billing the same order twice
            deliv_dt = promised_at - timedelta(hours=rng.randint(3, 16))
            add_standard_journey(deliv_dt)
            invoices_for_order.append((contracted_usd_cents, currency, deliv_dt + timedelta(days=1)))
            invoices_for_order.append((contracted_usd_cents, currency, deliv_dt + timedelta(days=3)))

        elif 87 <= idx <= 91:
            # Cancelled order erroneously billed
            erp_status = "CANCELLED"
            promised_at = created_at + timedelta(hours=sla_hours)
            events_for_order.append(("CANCELLED", created_at + timedelta(hours=3), origin, raw_carrier))
            invoices_for_order.append((contracted_usd_cents, currency, created_at + timedelta(days=2)))

        elif 92 <= idx <= 94:
            # Cancelled order NOT billed (clean control)
            erp_status = "CANCELLED"
            promised_at = created_at + timedelta(hours=sla_hours)
            events_for_order.append(("CANCELLED", created_at + timedelta(hours=2), origin, raw_carrier))

        elif 95 <= idx <= 98:
            # Status conflicts between ERP and tracking
            if idx == 95:
                # ERP says CANCELLED, tracking says DELIVERED
                erp_status = "CANCELLED"
                deliv_dt = promised_at - timedelta(hours=5)
                add_standard_journey(deliv_dt)
            elif idx == 96:
                # ERP says DELIVERED, tracking stuck IN_TRANSIT (no DELIVERED event)
                erp_status = "DELIVERED"
                last_evt = REPORTING_DATE - timedelta(hours=18)
                events_for_order.extend([
                    ("PICKED_UP", shipped_at, origin, raw_carrier),
                    ("IN_TRANSIT", last_evt, "Regional Sort Hub", raw_carrier),
                ])
                invoices_for_order.append((contracted_usd_cents, currency, shipped_at + timedelta(days=2)))
            elif idx == 97:
                # ERP says IN_TRANSIT, tracking already says DELIVERED
                erp_status = "IN_TRANSIT"
                deliv_dt = promised_at - timedelta(hours=4)
                add_standard_journey(deliv_dt)
                invoices_for_order.append((contracted_usd_cents, currency, deliv_dt + timedelta(days=1)))
            else:
                # ERP says DELIVERED, zero tracking events
                erp_status = "DELIVERED"
                events_for_order = []
                invoices_for_order.append((contracted_usd_cents, currency, promised_at))

        elif 99 <= idx <= 101:
            # Delivered late AND rate overcharge (both valid confirmed discrepancies)
            delay_hours = rng.randint(14, 42)
            deliv_dt = promised_at + timedelta(hours=delay_hours)
            add_standard_journey(deliv_dt)
            extra = 52000 if idx == 99 else rng.randint(18000, 35000)
            invoices_for_order.append((contracted_usd_cents + extra, currency, deliv_dt + timedelta(days=1)))

        else:
            # Missing carrier_code on ERP order (102..103) — preserved, not dropped
            deliv_dt = promised_at - timedelta(hours=6)
            add_standard_journey(deliv_dt, carrier_override="")
            invoices_for_order.append((contracted_usd_cents, currency, deliv_dt + timedelta(days=1)))

        erp_rows.append({
            "order_id": order_id,
            "customer_id": cust_id,
            "customer_name": cust_name,
            "customer_tier": tier,
            "carrier_code": raw_carrier,
            "origin_city": origin,
            "destination_city": dest,
            "status": erp_status,
            "order_created_at": _format_mixed_date(created_at, idx),
            "shipped_at": "" if erp_status == "CANCELLED" and idx in (87, 88, 89, 90, 91, 92, 93, 94) else _format_mixed_date(shipped_at, idx + 1),
            "promised_delivery_at": _format_mixed_date(promised_at, idx + 2),
            "contracted_rate": raw_rate,
            "currency": raw_curr,
        })

        for ev_offset, (ev_status, ev_ts, ev_loc, ev_carrier) in enumerate(events_for_order):
            # Intentionally drop carrier_code on a few tracking events
            final_ev_carrier = "" if (idx in (10, 22, 35) and ev_offset == 1) else ev_carrier
            tracking_rows.append({
                "event_id": next_event_id(),
                "order_id": order_id,
                "carrier_code": final_ev_carrier,
                "status": ev_status,
                "event_timestamp": _format_mixed_date(ev_ts, idx + ev_offset),
                "location": ev_loc,
            })

        for inv_offset, (inv_usd_cents, inv_curr, inv_dt) in enumerate(invoices_for_order):
            inv_local = _usd_cents_to_currency(inv_usd_cents, inv_curr)
            inv_raw_amt, inv_raw_curr = _format_mixed_money(inv_local, inv_curr, idx + inv_offset)
            # Intentionally omit carrier_code on two invoices
            inv_carrier = "" if idx in (12, 28) else raw_carrier
            invoice_rows.append({
                "invoice_id": next_invoice_id(),
                "order_id": order_id,
                "carrier_code": inv_carrier,
                "invoice_date": _format_mixed_date(inv_dt, idx + inv_offset + 1),
                "invoice_amount": inv_raw_amt,
                "currency": inv_raw_curr,
                "invoice_status": "BILLED",
            })

    # Add extra valid tracking events (intermediate scan hops) so valid tracking exceeds 400 easily
    for idx in range(36):
        order_id = f"ORD-{1001 + idx}"
        base_ts = REPORTING_DATE - timedelta(days=12 + (idx % 6), hours=idx % 9)
        tracking_rows.append({
            "event_id": next_event_id(),
            "order_id": order_id,
            "carrier_code": rng.choice(CANONICAL_CARRIERS),
            "status": "IN_TRANSIT",
            "event_timestamp": _format_mixed_date(base_ts, idx),
            "location": "Linehaul Checkpoint",
        })

    # Add exact duplicate ERP rows (tests idempotent deduplication)
    erp_rows.append(dict(erp_rows[0]))
    erp_rows.append(dict(erp_rows[5]))

    # Add malformed ERP rows (must be quarantined)
    erp_rows.extend([
        {
            "order_id": "",
            "customer_id": "CUST-001",
            "customer_name": "Northstar Retail Corp",
            "customer_tier": "Enterprise",
            "carrier_code": "SwiftAir",
            "origin_city": "Chicago, IL",
            "destination_city": "Dallas, TX",
            "status": "DELIVERED",
            "order_created_at": "2026-12-10T10:00:00Z",
            "shipped_at": "2026-12-10T15:00:00Z",
            "promised_delivery_at": "2026-12-12T15:00:00Z",
            "contracted_rate": "500.00",
            "currency": "USD",
        },
        {
            "order_id": "ORD-BAD-RATE",
            "customer_id": "CUST-002",
            "customer_name": "Helios MedTech",
            "customer_tier": "Enterprise",
            "carrier_code": "ApexFreight",
            "origin_city": "Atlanta, GA",
            "destination_city": "Newark, NJ",
            "status": "DELIVERED",
            "order_created_at": "2026-12-11T10:00:00Z",
            "shipped_at": "2026-12-11T14:00:00Z",
            "promised_delivery_at": "2026-12-13T14:00:00Z",
            "contracted_rate": "NOT_A_NUMBER",
            "currency": "USD",
        },
        {
            "order_id": "ORD-BAD-CURR",
            "customer_id": "CUST-003",
            "customer_name": "Vanguard Industrial",
            "customer_tier": "Standard",
            "carrier_code": "MetroLine",
            "origin_city": "Denver, CO",
            "destination_city": "Phoenix, AZ",
            "status": "IN_TRANSIT",
            "order_created_at": "2026-12-20T08:00:00Z",
            "shipped_at": "2026-12-20T12:00:00Z",
            "promised_delivery_at": "2026-12-24T12:00:00Z",
            "contracted_rate": "400.00",
            "currency": "ZZZ",
        },
        {
            "order_id": "ORD-BAD-DATE",
            "customer_id": "CUST-004",
            "customer_name": "Apex Electronics",
            "customer_tier": "Enterprise",
            "carrier_code": "OceanBridge",
            "origin_city": "Seattle, WA",
            "destination_city": "Boston, MA",
            "status": "DELIVERED",
            "order_created_at": "2026-13-45",
            "shipped_at": "2026-12-12T10:00:00Z",
            "promised_delivery_at": "2026-12-14T10:00:00Z",
            "contracted_rate": "$750.00",
            "currency": "USD",
        },
    ])

    # Add orphan tracking events (valid schema, order_id does not exist in ERP)
    for orphan_idx in range(5):
        tracking_rows.append({
            "event_id": next_event_id(),
            "order_id": f"ORD-ORPHAN-{901 + orphan_idx}",
            "carrier_code": CANONICAL_CARRIERS[orphan_idx % len(CANONICAL_CARRIERS)],
            "status": "IN_TRANSIT" if orphan_idx % 2 == 0 else "DELIVERED",
            "event_timestamp": _format_mixed_date(REPORTING_DATE - timedelta(hours=20 + orphan_idx * 10), orphan_idx),
            "location": "Unmatched Hub Scan",
        })

    # Add exact duplicate webhook event IDs (tests idempotent webhook ingestion)
    for dup_idx in range(18):
        tracking_rows.append(dict(tracking_rows[dup_idx * 7]))

    # Add malformed tracking events (must be quarantined)
    tracking_rows.extend([
        {
            "event_id": "",
            "order_id": "ORD-1001",
            "carrier_code": "SwiftAir",
            "status": "IN_TRANSIT",
            "event_timestamp": "2026-12-20T12:00:00Z",
            "location": "Chicago Hub",
        },
        {
            "event_id": "EVT-BAD-ORDER",
            "order_id": "",
            "carrier_code": "ApexFreight",
            "status": "IN_TRANSIT",
            "event_timestamp": "2026-12-21T08:00:00Z",
            "location": "Dallas Hub",
        },
        {
            "event_id": "EVT-BAD-DATE",
            "order_id": "ORD-1002",
            "carrier_code": "MetroLine",
            "status": "DELIVERED",
            "event_timestamp": "32-NotAMonth-2026",
            "location": "Atlanta Hub",
        },
        {
            "event_id": "EVT-BAD-STATUS",
            "order_id": "ORD-1003",
            "carrier_code": "OceanBridge",
            "status": "TELEPORTED",
            "event_timestamp": "2026-12-22T09:00:00Z",
            "location": "Unknown",
        },
        "CORRUPTED_NON_OBJECT_WEBHOOK_PAYLOAD",
    ])

    # Shuffle tracking events deterministically so events arrive out of order
    rng.shuffle(tracking_rows)

    # Add extra clean supplemental invoices (e.g., fuel/accessorial adjustment) — wait,
    # to avoid accidental duplicate invoice detection on clean orders, use orphan + valid clean mix!
    # Add orphan invoices (valid schema, order_id missing in ERP -> preserved + flagged ORPHAN_INVOICE)
    orphan_amounts_usd = [42500, 61800, 28900, 51200]
    for o_idx, amt_cents in enumerate(orphan_amounts_usd):
        curr = ["USD", "EUR", "GBP", "CAD"][o_idx]
        amt_local = _usd_cents_to_currency(amt_cents, curr)
        raw_amt, raw_curr = _format_mixed_money(amt_local, curr, o_idx)
        invoice_rows.append({
            "invoice_id": next_invoice_id(),
            "order_id": f"ORD-ORPHAN-{950 + o_idx}",
            "carrier_code": CANONICAL_CARRIERS[o_idx],
            "invoice_date": _format_mixed_date(REPORTING_DATE - timedelta(days=3 + o_idx), o_idx),
            "invoice_amount": raw_amt,
            "currency": raw_curr,
            "invoice_status": "BILLED",
        })

    # Add duplicate *distinct* invoices on a few more clean orders so invoices >= 120 easily
    # (Wait: let's count first! 46 + 14 + 7 + 7 + 10 + 5 + 3 + 3 + 2 = 97 + 4 orphan = 101 so far!)
    # Let's add 20 extra valid clean ERP orders? Even better, let's check:
    # We currently have 104 ERP orders -> ~100 clean + 4 malformed + 2 dups.
    # To reach >= 120 clean carrier invoices cleanly, let's add 22 extra clean on-time delivered
    # ERP orders (with tracking + invoices) OR generate 120 ERP orders in the main loop!
    # Let's add 20 clean delivered orders here with deterministic IDs ORD-1105..ORD-1124 so
    # every single clean invoice maps to a real order and the total easily exceeds 120 invoices,
    # 120 ERP orders, and 500 tracking events!
    for extra in range(20):
        idx = total_orders + extra
        order_id = f"ORD-{1001 + idx}"
        cust_id, cust_name, tier = CUSTOMERS[extra % len(CUSTOMERS)]
        carrier = CANONICAL_CARRIERS[extra % len(CANONICAL_CARRIERS)]
        origin = CITIES[extra % len(CITIES)]
        dest = CITIES[(extra + 3) % len(CITIES)]
        sla_hours = SLA_HOURS_BY_TIER[tier]
        currency = CURRENCY_CHOICES[extra % len(CURRENCY_CHOICES)]
        contracted_usd_cents = 35000 + (extra * 4500)
        contracted_local = _usd_cents_to_currency(contracted_usd_cents, currency)
        raw_rate, raw_curr = _format_mixed_money(contracted_local, currency, extra)
        raw_carrier = rng.choice(CARRIER_DIRTY_VARIANTS[carrier])

        created_at = REPORTING_DATE - timedelta(days=10 + (extra % 10), hours=extra % 8)
        shipped_at = created_at + timedelta(hours=5)
        promised_at = shipped_at + timedelta(hours=sla_hours)
        deliv_dt = promised_at - timedelta(hours=6)

        erp_rows.append({
            "order_id": order_id,
            "customer_id": cust_id,
            "customer_name": cust_name,
            "customer_tier": tier,
            "carrier_code": raw_carrier,
            "origin_city": origin,
            "destination_city": dest,
            "status": "DELIVERED",
            "order_created_at": _format_mixed_date(created_at, extra),
            "shipped_at": _format_mixed_date(shipped_at, extra + 1),
            "promised_delivery_at": _format_mixed_date(promised_at, extra + 2),
            "contracted_rate": raw_rate,
            "currency": raw_curr,
        })

        for ev_offset, (ev_status, ev_ts, ev_loc) in enumerate([
            ("PICKED_UP", shipped_at, origin),
            ("IN_TRANSIT", shipped_at + timedelta(hours=14), "Regional Sort Hub"),
            ("HUB_ARRIVAL", deliv_dt - timedelta(hours=8), dest),
            ("DELIVERED", deliv_dt, dest),
        ]):
            tracking_rows.append({
                "event_id": next_event_id(),
                "order_id": order_id,
                "carrier_code": raw_carrier,
                "status": ev_status,
                "event_timestamp": _format_mixed_date(ev_ts, extra + ev_offset),
                "location": ev_loc,
            })

        inv_local = _usd_cents_to_currency(contracted_usd_cents, currency)
        inv_raw_amt, inv_raw_curr = _format_mixed_money(inv_local, currency, extra)
        invoice_rows.append({
            "invoice_id": next_invoice_id(),
            "order_id": order_id,
            "carrier_code": raw_carrier,
            "invoice_date": _format_mixed_date(deliv_dt + timedelta(days=1), extra),
            "invoice_amount": inv_raw_amt,
            "currency": inv_raw_curr,
            "invoice_status": "BILLED",
        })

    # Re-shuffle tracking events so extra orders are also out of order
    rng.shuffle(tracking_rows)

    # Add exact duplicate invoice_id rows (tests idempotent invoice ingestion)
    for dup_i in range(6):
        invoice_rows.append(dict(invoice_rows[dup_i * 5]))

    # Add malformed invoice rows (must be quarantined)
    invoice_rows.extend([
        {
            "invoice_id": "",
            "order_id": "ORD-1001",
            "carrier_code": "SwiftAir",
            "invoice_date": "2026-12-20",
            "invoice_amount": "500.00",
            "currency": "USD",
            "invoice_status": "BILLED",
        },
        {
            "invoice_id": "INV-BAD-AMT",
            "order_id": "ORD-1002",
            "carrier_code": "ApexFreight",
            "invoice_date": "2026-12-21",
            "invoice_amount": "-150.00",
            "currency": "USD",
            "invoice_status": "BILLED",
        },
        {
            "invoice_id": "INV-BAD-CURR",
            "order_id": "ORD-1003",
            "carrier_code": "MetroLine",
            "invoice_date": "2026-12-22",
            "invoice_amount": "300.00",
            "currency": "XYZ",
            "invoice_status": "BILLED",
        },
        {
            "invoice_id": "INV-BAD-DATE",
            "order_id": "ORD-1004",
            "carrier_code": "OceanBridge",
            "invoice_date": "not-a-real-date",
            "invoice_amount": "$420.00",
            "currency": "USD",
            "invoice_status": "BILLED",
        },
        {
            "invoice_id": "INV-CURR-MISMATCH",
            "order_id": "ORD-1005",
            "carrier_code": "SwiftAir",
            "invoice_date": "2026-12-22",
            "invoice_amount": "€400.00",
            "currency": "USD",
            "invoice_status": "BILLED",
        },
    ])

    erp_path = output_dir / ERP_RAW_FILE.name
    tracking_path = output_dir / TRACKING_RAW_FILE.name
    invoices_path = output_dir / INVOICES_RAW_FILE.name

    erp_fields = [
        "order_id",
        "customer_id",
        "customer_name",
        "customer_tier",
        "carrier_code",
        "origin_city",
        "destination_city",
        "status",
        "order_created_at",
        "shipped_at",
        "promised_delivery_at",
        "contracted_rate",
        "currency",
    ]
    with erp_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=erp_fields)
        writer.writeheader()
        writer.writerows(erp_rows)

    with tracking_path.open("w", encoding="utf-8") as fh:
        json.dump(tracking_rows, fh, indent=2, ensure_ascii=False)

    inv_fields = [
        "invoice_id",
        "order_id",
        "carrier_code",
        "invoice_date",
        "invoice_amount",
        "currency",
        "invoice_status",
    ]
    with invoices_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=inv_fields)
        writer.writeheader()
        writer.writerows(invoice_rows)

    return {
        "erp_orders": erp_path,
        "tracking_events": tracking_path,
        "carrier_invoices": invoices_path,
    }


if __name__ == "__main__":
    paths = generate_datasets()
    for name, path in paths.items():
        print(f"Generated {name}: {path}")
