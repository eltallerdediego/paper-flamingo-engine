"""Helpers every parser uses for money, dates and section headers."""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

_MONEY = re.compile(
    r"([+-]?)\s*((?:\$\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)?\.\d\d|\$\s*(?:\d{1,3}(?:,\d{3})+|\d+))(-|\s*CR)?"
)

_MONTHS = list(calendar.month_name)
LONG_DATE = rf"(?:{'|'.join(_MONTHS[1:])}) \d{{1,2}}, \d{{4}}"  # January 26, 2026


def parse_money(text: str) -> Decimal:
    """`$1,234.56`, `-$5`, `.66`, `12.34-`; a trailing `CR` is a credit, so negative."""
    m = _MONEY.fullmatch(text.strip())
    if m is None:
        raise ValueError("not an amount")
    value = Decimal(re.sub(r"[$,\s]", "", m[2]))
    return -value if m[1] == "-" or m[3] else value


def parse_date(text: str, period_end: date | None = None) -> date:
    """`MM/DD/YY`, `MM/DD/YYYY`, or `MM/DD` placed in the 12 months up to period_end (Dec/Jan rollover)."""
    parts = [int(p) for p in text.split("/")]
    if len(parts) == 3:
        month, day, year = parts
        return date(year + 2000 if year < 100 else year, month, day)
    if period_end is None:
        raise ValueError("a date without a year needs the statement period")
    month, day = parts
    return date(period_end.year - (month > period_end.month), month, day)


def parse_long_date(text: str) -> date:
    """`January 26, 2026`."""
    month, day, year = text.replace(",", "").split()
    return date(int(year), _MONTHS.index(month), int(day))


def match_header(text: str, headers: Iterable[str]) -> str | None:
    """The header that text starts with, as whole words (a digit may follow directly) and in the printed letter case."""
    return next((h for h in headers if re.match(rf"{re.escape(h)}(?![^\W\d_])", text)), None)
