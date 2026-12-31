"""Central configuration and synthetic contractual assumptions for SwiftSync.

All dates, exchange rates, SLA windows, penalties, and tolerances live here so
they can be inspected, documented, and adjusted in one place.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
DEFAULT_DB_PATH = DATA_DIR / "swiftsync.db"

ERP_RAW_FILE = RAW_DATA_DIR / "erp_orders.csv"
TRACKING_RAW_FILE = RAW_DATA_DIR / "tracking_events.json"
INVOICES_RAW_FILE = RAW_DATA_DIR / "carrier_invoices.csv"

# Deterministic generation and fixed reporting date (UTC)
RANDOM_SEED = 42
REPORTING_DATE_ISO = "2026-12-30T12:00:00Z"
REPORTING_DATE = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)

# Canonical carriers and known dirty-feed aliases
CANONICAL_CARRIERS = ("SwiftAir", "ApexFreight", "MetroLine", "OceanBridge")
UNKNOWN_CARRIER = "UNKNOWN_CARRIER"

CARRIER_ALIASES: dict[str, str] = {
    "swiftair": "SwiftAir",
    "swift_air": "SwiftAir",
    "swift-air": "SwiftAir",
    "swift air": "SwiftAir",
    "sa": "SwiftAir",
    "apexfreight": "ApexFreight",
    "apex_freight": "ApexFreight",
    "apex-freight": "ApexFreight",
    "apex": "ApexFreight",
    "af": "ApexFreight",
    "metroline": "MetroLine",
    "metro_line": "MetroLine",
    "metro-line": "MetroLine",
    "metro": "MetroLine",
    "ml": "MetroLine",
    "oceanbridge": "OceanBridge",
    "ocean_bridge": "OceanBridge",
    "ocean-bridge": "OceanBridge",
    "ocean": "OceanBridge",
    "ob": "OceanBridge",
}

# Customer tiers and synthetic SLA policy
CUSTOMER_TIERS = ("Enterprise", "Standard")
SLA_HOURS_BY_TIER: dict[str, int] = {
    "Enterprise": 48,
    "Standard": 96,
}
SLA_PENALTY_PCT_BY_TIER: dict[str, Decimal] = {
    "Enterprise": Decimal("0.15"),  # 15% of contracted rate
    "Standard": Decimal("0.05"),    # 5% of contracted rate
}
SLA_PENALTY_CAP_CENTS_BY_TIER: dict[str, int] = {
    "Enterprise": 25000,  # $250.00 max credit per order
    "Standard": 7500,     # $75.00 max credit per order
}

# Billing tolerance (whichever is greater: 2% of contract or $5.00)
BILLING_TOLERANCE_PCT = Decimal("0.02")
BILLING_TOLERANCE_MIN_CENTS = 500

# Stalled shipment threshold and synthetic estimated risk rate
STALLED_THRESHOLD_HOURS = 48
STALLED_RISK_PCT = Decimal("0.10")  # 10% estimated expedite/churn risk

# Synthetic fixed FX rates (1 unit of currency -> USD)
FX_RATES_TO_USD: dict[str, Decimal] = {
    "USD": Decimal("1.0000"),
    "EUR": Decimal("1.0800"),
    "GBP": Decimal("1.2700"),
    "INR": Decimal("0.0120"),
    "CAD": Decimal("0.7300"),
}

CURRENCY_SYMBOLS: dict[str, str] = {
    "$": "USD",
    "US$": "USD",
    "CA$": "CAD",
    "C$": "CAD",
    "€": "EUR",
    "£": "GBP",
    "₹": "INR",
    "RS.": "INR",
    "RS": "INR",
}

# Valid normalized statuses
VALID_ERP_STATUSES = ("PENDING", "IN_TRANSIT", "DELIVERED", "CANCELLED")
VALID_TRACKING_STATUSES = (
    "PICKED_UP",
    "IN_TRANSIT",
    "DELAYED",
    "HUB_ARRIVAL",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "EXCEPTION",
    "CANCELLED",
)

# Canonical exception categories
EXCEPTION_SLA_BREACH = "SLA_BREACH"
EXCEPTION_BILLING_OVERCHARGE = "BILLING_OVERCHARGE"
EXCEPTION_STALLED_SHIPMENT = "STALLED_SHIPMENT"
EXCEPTION_ORPHAN_CONFLICT = "ORPHAN_CONFLICT"

EXCEPTION_CATEGORIES = (
    EXCEPTION_SLA_BREACH,
    EXCEPTION_BILLING_OVERCHARGE,
    EXCEPTION_STALLED_SHIPMENT,
    EXCEPTION_ORPHAN_CONFLICT,
)
