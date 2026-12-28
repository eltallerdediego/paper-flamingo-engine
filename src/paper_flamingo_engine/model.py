"""Data model. Money is Decimal everywhere; no floats, no tolerance."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

AccountType = Literal["checking", "savings", "money_market", "cd", "credit_card"]
Status = Literal["verified", "failed", "unverifiable"]


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    x1: float


@dataclass(frozen=True)
class Line:
    text: str
    top: float
    words: tuple[Word, ...]


@dataclass(frozen=True)
class Page:
    number: int  # 1-based
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Document:
    pages: tuple[Page, ...]


@dataclass(frozen=True)
class Transaction:
    date: date
    description: str
    amount: Decimal  # negative lowers a deposit balance or adds card debt
    page: int
    line: int  # 0-based index into Page.lines
    balance: Decimal | None = None  # running balance, when printed
    id: str = ""  # set by the engine


@dataclass(frozen=True)
class ParsedAccount:
    """What a parser returns. Balances as printed; card balance = amount owed, positive."""

    type: AccountType
    period_start: date | None
    period_end: date | None
    opening_balance: Decimal | None
    closing_balance: Decimal | None
    transactions: tuple[Transaction, ...]
    last_four: str | None = None


@dataclass(frozen=True)
class Reconciliation:
    status: Status
    computed_closing: Decimal | None = None
    delta: Decimal | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Account:
    parsed: ParsedAccount
    reconciliation: Reconciliation


@dataclass(frozen=True)
class Statement:
    engine_version: str
    file: str
    source_sha256: str
    pages: int
    bank: str
    accounts: tuple[Account, ...]
    warnings: tuple[str, ...] = field(default=())
