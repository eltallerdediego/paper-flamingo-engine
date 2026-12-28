"""Statement -> JSON dict and per-account CSV."""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Any

from paper_flamingo_engine.model import Account, Statement


def _money(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


def to_dict(statement: Statement, allow_unverified: bool = False) -> dict[str, Any]:
    return {
        "engine_version": statement.engine_version,
        "file": statement.file,
        "source_sha256": statement.source_sha256,
        "pages": statement.pages,
        "bank": statement.bank,
        "accounts": [_account(a, allow_unverified) for a in statement.accounts],
        "warnings": list(statement.warnings),
    }


def _account(account: Account, allow_unverified: bool) -> dict[str, Any]:
    p, r = account.parsed, account.reconciliation
    written = r.status == "verified" or allow_unverified
    return {
        "type": p.type,
        "last_four": p.last_four,
        "period_start": _iso(p.period_start),
        "period_end": _iso(p.period_end),
        "opening_balance": _money(p.opening_balance),
        "closing_balance": _money(p.closing_balance),
        "reconciliation": {
            "status": r.status,
            "computed_closing": _money(r.computed_closing),
            "delta": _money(r.delta),
            "reason": r.reason,
        },
        "transactions": [
            {
                "date": t.date.isoformat(),
                "description": t.description,
                "amount": str(t.amount),
                "balance": _money(t.balance),
                "source": {"page": t.page, "line": t.line},
                "id": t.id,
            }
            for t in p.transactions
        ]
        if written
        else None,
    }


def csv_name(stem: str, account: Account) -> str:
    parts = [stem, account.parsed.type] + ([account.parsed.last_four] if account.parsed.last_four else [])
    return "-".join(parts) + ".csv"


def to_csv(account: Account) -> str:
    """One row per transaction: date,payee,amount,period_end,id. Maps directly in Actual Budget's CSV import."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["date", "payee", "amount", "period_end", "id"])
    period_end = _iso(account.parsed.period_end) or ""
    for t in account.parsed.transactions:
        writer.writerow([t.date.isoformat(), t.description, str(t.amount), period_end, t.id])
    return buf.getvalue()
