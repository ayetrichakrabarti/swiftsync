"""Currency and money helpers using Decimal and integer cents.

Avoids floating-point rounding bugs by converting all monetary amounts to
integer cents using Decimal ROUND_HALF_UP.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from src.config import CURRENCY_SYMBOLS, FX_RATES_TO_USD


class MoneyParseError(ValueError):
    """Raised when a raw monetary value or currency cannot be parsed safely."""


def _parse_number_string(raw: str) -> Decimal:
    """Parse a numeric string that may include thousands separators or EU decimals."""
    text = raw.strip()
    # A single separator followed by three digits has two possible scales.
    if re.fullmatch(r"[+-]?\d+[,.]\d{3}", text):
        raise MoneyParseError(f"Ambiguous monetary scale: '{raw}'")
    if re.fullmatch(r"[+-]?\d+(?:[.,]\d{1,2})?", text):
        text = text.replace(",", ".")
    elif re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", text):
        text = text.replace(",", "")
    elif re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[+-]?\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?", text):
        text = text.replace(" ", "").replace(",", ".")
    else:
        raise MoneyParseError(f"Invalid monetary grouping or precision: '{raw}'")

    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise MoneyParseError(f"Invalid decimal amount: '{raw}'") from exc


def normalize_currency(raw_currency: str | None) -> str:
    """Normalize a currency code or symbol to a supported 3-letter ISO code."""
    if raw_currency is None:
        raise MoneyParseError("Missing currency")

    cleaned = str(raw_currency).strip().upper()
    if not cleaned:
        raise MoneyParseError("Empty currency")

    if cleaned in FX_RATES_TO_USD:
        return cleaned
    if cleaned in CURRENCY_SYMBOLS:
        return CURRENCY_SYMBOLS[cleaned]

    raise MoneyParseError(f"Unsupported currency: '{raw_currency}'")


def parse_money_to_cents(
    raw_amount: object,
    raw_currency: str | None = None,
    allow_zero: bool = True,
    allow_negative: bool = False,
) -> tuple[int, str]:
    """Parse raw amount + optional currency into (amount_cents, currency_code).

    Supports formats such as:
    - "450.00" with currency "USD"
    - "$1,250.75"
    - "EUR 320,50"
    - "320.50 EUR"
    - "CA$300.00"
    - "₹15,400.00"
    """
    if raw_amount is None:
        raise MoneyParseError("Missing monetary amount")

    text = str(raw_amount).strip()
    if not text:
        raise MoneyParseError("Empty monetary amount")

    detected_currency: str | None = None
    numeric_part = text

    # Check longest currency symbols first so CA$ matches before $
    for symbol in sorted(CURRENCY_SYMBOLS.keys(), key=len, reverse=True):
        if numeric_part.upper().startswith(symbol):
            detected_currency = CURRENCY_SYMBOLS[symbol]
            numeric_part = numeric_part[len(symbol):].strip()
            break

    # Check leading or trailing 3-letter ISO code (e.g., "EUR 250.00" or "250.00 GBP")
    if detected_currency is None:
        lead_match = re.match(r"^([A-Za-z]{3})\s+(.+)$", numeric_part)
        trail_match = re.match(r"^(.+?)\s+([A-Za-z]{3})$", numeric_part)
        if lead_match:
            detected_currency = lead_match.group(1).upper()
            numeric_part = lead_match.group(2).strip()
        elif trail_match:
            detected_currency = trail_match.group(2).upper()
            numeric_part = trail_match.group(1).strip()

    # Resolve final currency and reject mismatches between embedded and column currency
    if raw_currency is not None and str(raw_currency).strip():
        column_currency = normalize_currency(raw_currency)
        if detected_currency is not None:
            embedded_currency = normalize_currency(detected_currency)
            if embedded_currency != column_currency:
                raise MoneyParseError(
                    f"Currency mismatch: embedded '{embedded_currency}' vs field '{column_currency}'"
                )
        final_currency = column_currency
    elif detected_currency is not None:
        final_currency = normalize_currency(detected_currency)
    else:
        raise MoneyParseError(f"Missing currency for amount '{raw_amount}'")

    amount_dec = _parse_number_string(numeric_part)
    if abs(amount_dec) > Decimal("92233720368547758.07"):
        raise MoneyParseError("Amount exceeds SQLite integer cents range")

    if amount_dec < 0 and not allow_negative:
        raise MoneyParseError(f"Negative monetary amount not allowed: '{raw_amount}'")
    if amount_dec == 0 and not allow_zero:
        raise MoneyParseError(f"Zero monetary amount not allowed: '{raw_amount}'")

    cents = int((amount_dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if not cents and not allow_zero:
        raise MoneyParseError("Amount rounds to zero")
    return cents, final_currency


def convert_cents_to_usd(amount_cents: int, currency: str) -> int:
    """Convert integer cents from a supported currency to USD integer cents."""
    code = normalize_currency(currency)
    rate = FX_RATES_TO_USD[code]
    usd_cents = (Decimal(amount_cents) * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if abs(usd_cents) > 2**63 - 1:
        raise MoneyParseError("Converted amount exceeds SQLite integer cents range")
    return int(usd_cents)


def pct_of_cents(amount_cents: int, pct: Decimal) -> int:
    """Calculate a percentage of integer cents using ROUND_HALF_UP."""
    result = (Decimal(amount_cents) * pct).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(result)


def format_usd(cents: int | None) -> str:
    """Format integer USD cents as a human-readable currency string."""
    if cents is None:
        return "$0.00"
    sign = "-" if cents < 0 else ""
    abs_cents = abs(cents)
    dollars = abs_cents // 100
    rem = abs_cents % 100
    return f"{sign}${dollars:,}.{rem:02d}"
