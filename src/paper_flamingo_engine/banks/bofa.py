"""Bank of America checking and savings, alone or combined in one statement."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from paper_flamingo_engine.banks.common import LONG_DATE, parse_date, parse_long_date, parse_money
from paper_flamingo_engine.model import AccountType, Document, ParsedAccount, Transaction

_AMOUNT = r"-?\$?[\d,]*\.\d\d"
_ROW = re.compile(rf"(\d\d/\d\d/\d\d)\s+(.*?)\s*({_AMOUNT})")
_NUMBER = re.compile(r"Account number:(?:\s*\d{4})*\s*(\d{4})(?!\d)")
_PRODUCT = re.compile(r"Your .*\b(Banking|Checking|Savings)")
_BEGINNING = re.compile(rf"Beginning balance\b.*?({LONG_DATE})\s+({_AMOUNT})")
_ENDING = re.compile(rf"Ending balance\b.*?({LONG_DATE})\s+({_AMOUNT})")
_TABLE = re.compile(r"Date\b.*\bAmount")
_TABLE_END = re.compile(rf"Total\b.*{_AMOUNT}|continued on the next page")

_TYPES: dict[str, AccountType] = {"Banking": "checking", "Checking": "checking", "Savings": "savings"}


@dataclass
class _Row:
    date: date
    description: list[str]
    amount: Decimal
    page: int
    line: int


@dataclass
class _Block:
    """One account's part of the statement; opens at its "Beginning balance" line."""

    type: AccountType
    last_four: str | None
    start: date
    opening: Decimal
    end: date | None = None
    closing: Decimal | None = None
    rows: list[_Row] = field(default_factory=list)


class BofADeposit:
    bank = "Bank of America"
    account_types = ("checking", "savings")
    status = "stable"

    def detect(self, doc: Document) -> bool:
        # Page header only: other banks' rows can name Bank of America. Its credit cards print no "Beginning balance".
        header = " ".join(ln.text for ln in doc.pages[0].lines[:15])
        return ("Bank of America" in header or "bankofamerica.com" in header) and any(
            _BEGINNING.fullmatch(ln.text) for p in doc.pages for ln in p.lines
        )

    def parse(self, doc: Document) -> list[ParsedAccount]:
        return [
            ParsedAccount(
                type=b.type,
                period_start=b.start,
                period_end=b.end,
                opening_balance=b.opening,
                closing_balance=b.closing,
                transactions=tuple(
                    Transaction(
                        date=r.date, description=" ".join(r.description), amount=r.amount, page=r.page, line=r.line
                    )
                    for r in b.rows
                ),
                last_four=b.last_four,
            )
            for b in _blocks(doc)
        ]


def _blocks(doc: Document) -> list[_Block]:
    blocks: list[_Block] = []
    account_type: AccountType | None = None
    last_four: str | None = None
    for page in doc.pages:
        in_table = False  # every page repeats the column header
        for index, line in enumerate(page.lines):
            text = line.text
            if m := _NUMBER.search(text):
                last_four = m[1]
            if m := _PRODUCT.fullmatch(text):
                account_type = _TYPES[m[1]]
            elif m := _BEGINNING.fullmatch(text):
                if account_type is None:  # reconciling can't tell checking from savings, so don't guess
                    raise ValueError("unknown account type")
                blocks.append(_Block(account_type, last_four, parse_long_date(m[1]), parse_money(m[2])))
                account_type = last_four = None
            elif not blocks:
                continue
            elif m := _ENDING.fullmatch(text):
                blocks[-1].end, blocks[-1].closing = parse_long_date(m[1]), parse_money(m[2])
            elif _TABLE.fullmatch(text):
                in_table = True
                table_start = len(blocks[-1].rows)
            elif _TABLE_END.fullmatch(text):
                in_table = False
            elif in_table and (m := _ROW.fullmatch(text)):
                # The sign is printed on every subtraction, so the section isn't needed.
                blocks[-1].rows.append(_Row(parse_date(m[1]), [m[2]], parse_money(m[3]), page.number, index))
            elif in_table and len(blocks[-1].rows) > table_start:
                blocks[-1].rows[-1].description.append(text)
    return blocks
