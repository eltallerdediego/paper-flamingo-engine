"""American Express credit cards."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from paper_flamingo_engine.banks.common import match_header, parse_date, parse_money
from paper_flamingo_engine.model import Document, Line, Page, ParsedAccount, Transaction

_AMOUNT = r"-?\$[\d,]*\.\d\d"
# 01/15/26* DESCRIPTION -$12.34⧫   (* = posting date, ⧫ = Pay Over Time)
_ROW = re.compile(rf"(\d\d/\d\d/\d\d)\*?\s+(.*?)\s*({_AMOUNT})\s*⧫?")
_CLOSING_DATE = re.compile(r"Closing Date\s*(\d\d/\d\d/\d\d)(?!\d)")
_ACCOUNT = re.compile(r"Account Ending\s*[\d-]*?(\d-?\d-?\d-?\d)(?![\d-])")
_DAYS = re.compile(r"Days in Billing Period:?\s*(\d+)")

# Lines that can follow a transaction without being part of its description.
_HEADERS = (
    "Payments and Credits",
    "New Charges",
    "Summary",
    "Detail",
    "Payments Amount",
    "Credits Amount",
    "Amount",
    "Fees",
    "Interest Charged",
    "Card Ending",
    "Total Payments and Credits",
    "Total New Charges",
    "Total Fees",
    "Total Interest",
    "Continued on",
)
_END = re.compile(r"About Trailing Interest|.*Year-to-Date|Interest Charge Calculation|IMPORTANT NOTICES")


class Amex:
    bank = "American Express"
    account_types = ("credit_card",)
    status = "stable"

    def detect(self, doc: Document) -> bool:
        # Page header only: other banks' rows can name American Express. The labels rule out its savings accounts.
        first = doc.pages[0].lines
        return any("American Express" in ln.text or "americanexpress.com" in ln.text for ln in first[:5]) and all(
            any(label in ln.text for ln in first) for label in ("Payment Due Date", "Previous Balance", "New Balance")
        )

    def parse(self, doc: Document) -> list[ParsedAccount]:
        closing_date = _find(doc, _CLOSING_DATE)
        last_four = _find(doc, _ACCOUNT)
        days = int(_find(doc, _DAYS) or 0)
        end = parse_date(closing_date) if closing_date else None
        opening, closing = _balances(doc.pages[0])
        return [
            ParsedAccount(
                type="credit_card",
                period_start=end - timedelta(days=days - 1) if end and days else None,
                period_end=end,
                opening_balance=opening,
                closing_balance=closing,
                transactions=tuple(_transactions(doc)),
                last_four=last_four.replace("-", "") if last_four else None,
            )
        ]


def _find(doc: Document, pattern: re.Pattern[str]) -> str | None:
    return next((m[1] for p in doc.pages for ln in p.lines if (m := pattern.search(ln.text))), None)


def _balances(page: Page) -> tuple[Decimal | None, Decimal | None]:
    """From the Account Total block, or from the only block on cards without Pay Over Time."""
    texts = [ln.text for ln in page.lines]
    total = next((i for i, t in enumerate(texts) if t.endswith("Account Total")), None)
    block = texts[total:] if total is not None else texts
    openings = _labelled("Previous Balance", block)
    closings = _labelled("New Balance", block)
    if total is None and len(openings) != 1:  # several blocks and no total: don't pick one
        return None, None
    return next(iter(openings), None), next(iter(closings), None)


def _labelled(label: str, texts: list[str]) -> list[Decimal]:
    pattern = re.compile(rf"{label}\s*=?\s*({_AMOUNT})$")
    return [parse_money(m[1]) for t in texts if (m := pattern.search(t))]


def _transactions(doc: Document) -> list[Transaction]:
    rows: list[Transaction] = []
    started = False
    for page in doc.pages:
        open_row: tuple[date, list[str], Decimal, int] | None = None
        for index, line in enumerate(page.lines):
            if line.text.startswith("Payments and Credits"):
                started = True
            if not started:
                continue
            m = _ROW.fullmatch(line.text)
            header = _is_header(page.lines, index)
            if (m or header) and open_row:
                rows.append(_transaction(page, open_row))
                open_row = None
            if _END.match(line.text):
                return rows
            if m:
                open_row = (parse_date(m[1]), [m[2]], parse_money(m[3]), index)
            elif open_row:
                open_row[1].append(line.text)
        if open_row:
            rows.append(_transaction(page, open_row))
    return rows


def _is_header(lines: tuple[Line, ...], index: int) -> bool:
    text = lines[index].text
    if match_header(text, _HEADERS) or _END.match(text) or "⧫" in text:  # ⧫ outside a row: a footnote
        return True
    # A cardholder's name stands on the line above "Card Ending".
    return index + 1 < len(lines) and lines[index + 1].text.startswith("Card Ending")


def _transaction(page: Page, row: tuple[date, list[str], Decimal, int]) -> Transaction:
    when, description, printed, index = row
    # Printed from the card's side: charges positive, payments and credits negative.
    return Transaction(date=when, description=" ".join(description), amount=-printed, page=page.number, line=index)
