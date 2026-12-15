"""Small, deterministic normalizers used by every provider."""

from __future__ import annotations

import re
from datetime import date, datetime

DATE_FORMATS = ["%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y"]
CURRENCY_SYMBOLS = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR"}


def parse_date(value: str | None) -> str | None:
    """Parse a date string in one of the supported (unambiguous) formats into ISO yyyy-mm-dd."""
    if not value:
        return None
    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", value.strip().rstrip("."))
    cleaned = re.sub(r"\s+", " ", cleaned)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def to_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def parse_amount(value: str | float | int | None) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    cleaned = re.sub(r"[^\d.\-]", "", value.replace(",", ""))
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def normalize_currency(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if value in CURRENCY_SYMBOLS:
        return CURRENCY_SYMBOLS[value]
    return value.upper()[:3] if value.isalpha() else None


def digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def normalize_phone(value: str | None) -> str:
    """Compare phones on their last 10 digits (illustrative; real systems should use E.164)."""
    return digits(value)[-10:]


def normalize_network(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower()
    if v in {"amex", "american express"}:
        return "Amex"
    if v in {"mastercard", "master card", "mc"}:
        return "Mastercard"
    if v == "visa":
        return "Visa"
    if v == "discover":
        return "Discover"
    return value.strip()
