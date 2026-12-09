"""Currency and number formatting utilities for RETAILPULSE AI.

Preserves internal numeric precision and formats values exclusively at the
presentation layer. Supports Indian Numbering System (lakhs/crores: ₹1,25,000.00)
for INR as well as international comma grouping for USD, EUR, GBP, AED, SGD.
"""

from __future__ import annotations

from typing import Dict, Optional

SUPPORTED_CURRENCIES: Dict[str, Dict[str, str]] = {
    "INR": {"symbol": "₹", "name": "Indian Rupee (INR)", "style": "indian"},
    "USD": {"symbol": "$", "name": "US Dollar (USD)", "style": "western"},
    "EUR": {"symbol": "€", "name": "Euro (EUR)", "style": "western"},
    "GBP": {"symbol": "£", "name": "British Pound (GBP)", "style": "western"},
    "AED": {"symbol": "AED ", "name": "UAE Dirham (AED)", "style": "western"},
    "SGD": {"symbol": "S$", "name": "Singapore Dollar (SGD)", "style": "western"},
}


def get_currency_symbol(currency: str = "INR") -> str:
    """Return display symbol for a supported currency code."""
    code = (currency or "INR").strip().upper()
    return SUPPORTED_CURRENCIES.get(code, SUPPORTED_CURRENCIES["INR"])["symbol"]


def format_indian_number(value: float, decimals: int = 2) -> str:
    """Format a numeric value using Indian comma grouping (XX,XX,XXX.XX)."""
    neg = value < 0
    abs_val = abs(float(value))
    formatted = f"{abs_val:.{decimals}f}"
    if "." in formatted:
        int_part, dec_part = formatted.split(".")
    else:
        int_part, dec_part = formatted, ""

    if len(int_part) <= 3:
        grouped = int_part
    else:
        last_three = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        grouped = ",".join(groups) + "," + last_three

    res = f"{grouped}.{dec_part}" if decimals > 0 else grouped
    return f"-{res}" if neg else res


def format_currency(
    value: Optional[float],
    currency: str = "INR",
    decimals: int = 2,
    signed: bool = False,
    unavailable_text: str = "N/A",
) -> str:
    """Format a monetary amount with the configured currency symbol and grouping."""
    if value is None:
        return unavailable_text
    code = (currency or "INR").strip().upper()
    meta = SUPPORTED_CURRENCIES.get(code, SUPPORTED_CURRENCIES["INR"])
    symbol = meta["symbol"]
    style = meta["style"]

    num = float(value)
    sign_prefix = ""
    if num < 0:
        sign_prefix = "-"
        num = abs(num)
    elif signed and num > 0:
        sign_prefix = "+"

    if style == "indian":
        num_str = format_indian_number(num, decimals=decimals)
    else:
        num_str = f"{num:,.{decimals}f}"

    return f"{sign_prefix}{symbol}{num_str}"
