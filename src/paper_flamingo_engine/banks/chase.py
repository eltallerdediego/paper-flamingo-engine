"""Chase: checking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from paper_flamingo_engine.banks.common import LONG_DATE, parse_date, parse_long_date, parse_money
from paper_flamingo_engine.model import Document, ParsedAccount, Transaction

_AMOUNT = r"-?\$?[\d,]*\.\d\d"
# "through" is printed without spaces around it
_PERIOD = re.compile(rf"({LONG_DATE})\s*[a-z]+\s*({LONG_DATE})")
_NUMBER = re.compile(r"\d{11}(\d{4})")
_SUMMARY = re.compile(rf"(.+?)\s+({_AMOUNT})")
_CONTINUED = re.compile(r"\s*\(continued\)", re.IGNORECASE)
_DETAIL = "TRANSACTION DETAIL"
_DETAIL_ROW = re.compile(rf"(\d\d/\d\d)\s+(.*?)\s+({_AMOUNT})\s+({_AMOUNT})")  # amount, running balance
_SECTION_ROW = re.compile(rf"(\d\d/\d\d)\s+(.*?)\s+({_AMOUNT})")
_TABLE_END = re.compile(
    rf"(?:Total|Ending Balance)\b.*{_AMOUNT}|.?\*\w+\*.*|Page(?: \d+)? of\b.*"
)  # *end*transaction detail


@dataclass
class _Row:
    date: date
    description: list[str]
    amount: Decimal
    balance: Decimal | None
    page: int
    line: int


class ChaseChecking:
    bank = "Chase"
    account_types = ("checking",)
    status = "experimental"

    def detect(self, doc: Document) -> bool:
        # Page header only: other banks' rows can name Chase.
        first = [ln.text for ln in doc.pages[0].lines]
        return any("JPMorgan Chase" in t for t in first[:15]) and "CHECKING SUMMARY" in first

    def parse(self, doc: Document) -> list[ParsedAccount]:
        lines = [ln.text for p in doc.pages for ln in p.lines]
        if "SAVINGS SUMMARY" in lines:  # combined statements: layout not seen yet
            raise ValueError("combined statement")
        period = next((m for t in lines if (m := _PERIOD.search(t))), None)
        if period is None:  # rows print no year
            raise ValueError("no statement period")
        end = parse_long_date(period[2])
        summary = _summary(lines)
        number = next((m for t in lines if (m := _NUMBER.fullmatch(t))), None)
        return [
            ParsedAccount(
                type="checking",
                period_start=parse_long_date(period[1]),
                period_end=end,
                opening_balance=summary.get("BEGINNING BALANCE"),
                closing_balance=summary.get("ENDING BALANCE"),
                transactions=tuple(
                    Transaction(
                        date=r.date,
                        description=" ".join(r.description),
                        amount=r.amount,
                        page=r.page,
                        line=r.line,
                        balance=r.balance,
                    )
                    for r in _rows(doc, end, summary)
                ),
                last_four=number[1] if number else None,
            )
        ]


def _summary(lines: list[str]) -> dict[str, Decimal]:
    """The lines from "Beginning Balance" to "Ending Balance". Those between them name the statement's sections."""
    summary: dict[str, Decimal] = {}
    for text in lines[lines.index("CHECKING SUMMARY") + 1 :]:
        if m := _SUMMARY.fullmatch(text):
            summary[m[1].upper()] = parse_money(m[2])
        if "ENDING BALANCE" in summary:
            break
    return summary


def _rows(doc: Document, period_end: date, summary: dict[str, Decimal]) -> list[_Row]:
    """Two layouts: one table with signed amounts and a running balance, or a table per section with unsigned amounts.

    In the second, the section decides the direction; its sign is printed in the summary.
    """
    rows: list[_Row] = []
    for page in doc.pages:
        section: str | None = None  # every page repeats the section header
        table_start = 0
        for index, line in enumerate(page.lines):
            text = line.text
            header = _CONTINUED.sub("", text)
            if header == _DETAIL or (header.isupper() and header in summary):
                section, table_start = header, len(rows)
            elif section is None:
                continue
            elif _TABLE_END.fullmatch(text):
                section = None
            elif m := (_DETAIL_ROW if section == _DETAIL else _SECTION_ROW).fullmatch(text):
                amount = parse_money(m[3])
                if section != _DETAIL and summary[section] < 0:
                    amount = -amount
                balance = parse_money(m[4]) if section == _DETAIL else None
                rows.append(_Row(parse_date(m[1], period_end), [m[2]], amount, balance, page.number, index))
            elif len(rows) > table_start:
                rows[-1].description.append(text)
    return rows
