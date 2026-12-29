"""Bank of America: checking and savings (alone or combined in one statement), and credit cards."""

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

# Credit cards: transaction date, posting date, description, reference and account number (not on interest), amount
_CARD_ROW = re.compile(rf"(\d\d/\d\d) \d\d/\d\d\s+(.*?)(?:\s+\d{{4}} \d{{4}})?\s+({_AMOUNT})")
_CARD_NUMBER = re.compile(r"Account Number:[\d ]*?(\d{4})(?! ?\d)")
_CARD_PERIOD = re.compile(rf"([A-Z][a-z]+ \d{{1,2}}) - ({LONG_DATE})")
_CARD_TABLE = re.compile(r"Date Date Description\b.*\bAmount\b.*")
_CARD_ROW_END = re.compile(rf".*FOR THIS PERIOD\s+{_AMOUNT}|(?i:continued on\b.*)|Page \d+ of \d+")
_CARD_END = re.compile(r".*Year-to-Date|Interest Charge Calculation")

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
        # Its credit cards print no "Beginning balance".
        return _is_bofa(doc) and any(_BEGINNING.fullmatch(ln.text) for p in doc.pages for ln in p.lines)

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


class BofACard:
    bank = "Bank of America"
    account_types = ("credit_card",)
    status = "experimental"

    def detect(self, doc: Document) -> bool:
        return _is_bofa(doc) and all(_card_balance(doc, label) is not None for label in _CARD_BALANCES)

    def parse(self, doc: Document) -> list[ParsedAccount]:
        period = _find(doc, _CARD_PERIOD)
        if period is None:  # rows print no year
            raise ValueError("no statement period")
        end = parse_long_date(period[2])
        start = parse_long_date(f"{period[1]}, {end.year}")
        if start > end:
            start = start.replace(year=end.year - 1)
        number = _find(doc, _CARD_NUMBER)
        opening, closing = (_card_balance(doc, label) for label in _CARD_BALANCES)
        return [
            ParsedAccount(
                type="credit_card",
                period_start=start,
                period_end=end,
                opening_balance=opening,
                closing_balance=closing,
                transactions=tuple(_card_transactions(doc, end)),
                last_four=number[1] if number else None,
            )
        ]


_CARD_BALANCES = ("Previous Balance", "New Balance Total")


def _is_bofa(doc: Document) -> bool:
    # Page header only: other banks' rows can name Bank of America.
    header = " ".join(ln.text for ln in doc.pages[0].lines[:15])
    return "Bank of America" in header or "bankofamerica.com" in header


def _find(doc: Document, pattern: re.Pattern[str]) -> re.Match[str] | None:
    return next((m for p in doc.pages for ln in p.lines if (m := pattern.search(ln.text))), None)


def _card_balance(doc: Document, label: str) -> Decimal | None:
    m = _find(Document(pages=doc.pages[:1]), re.compile(rf"{label}\s+({_AMOUNT})(?!\d)"))
    return parse_money(m[1]) if m else None


def _card_transactions(doc: Document, period_end: date) -> list[Transaction]:
    rows: list[_Row] = []
    started = False
    for page in doc.pages:
        open_row: _Row | None = None
        for index, line in enumerate(page.lines):
            if _CARD_TABLE.fullmatch(line.text):
                started = True
            elif not started:
                continue
            elif _CARD_END.match(line.text):
                return _card_result(rows)
            elif m := _CARD_ROW.fullmatch(line.text):
                open_row = _Row(parse_date(m[1], period_end), [m[2]], parse_money(m[3]), page.number, index)
                rows.append(open_row)
            elif _CARD_ROW_END.fullmatch(line.text):
                open_row = None
            elif open_row:  # a foreign purchase's original amount
                open_row.description.append(line.text)
    return _card_result(rows)


def _card_result(rows: list[_Row]) -> list[Transaction]:
    # Printed from the card's side: charges positive, payments and credits negative.
    # Every statement lists interest per balance type, mostly as $0.00: placeholders, not transactions.
    return [
        Transaction(date=r.date, description=" ".join(r.description), amount=-r.amount, page=r.page, line=r.line)
        for r in rows
        if r.amount
    ]
