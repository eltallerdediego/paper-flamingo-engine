"""Check one account against its own printed balances. Exact cents.

Shared by every parser and never called inside one, so a parser cannot grade itself.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from paper_flamingo_engine.model import ParsedAccount, Reconciliation, Transaction


def reconcile(account: ParsedAccount) -> Reconciliation:
    card = account.type == "credit_card"
    txns = account.transactions
    opening, closing = account.opening_balance, account.closing_balance

    chain = _chained_orders(txns, card)
    full_chain = bool(chain) and all(t.balance is not None for t in txns)
    broken = chain == [] or (full_chain and not any(_ends_match(rows, opening, closing, card) for rows in chain))
    if opening is None or closing is None:
        if broken:
            return Reconciliation(status="failed", reason="chain_break")
        if full_chain:
            return Reconciliation(status="verified")
        return Reconciliation(status="unverifiable", reason="missing_balances")

    total = sum((t.amount for t in txns), Decimal("0"))
    computed = opening - total if card else opening + total
    delta = computed - closing
    if delta:
        return Reconciliation("failed", computed, delta, _diagnose(delta, txns))
    if broken:
        return Reconciliation("failed", computed, delta, "chain_break")
    return Reconciliation("verified", computed, delta)


def _chained_orders(txns: Sequence[Transaction], card: bool) -> list[list[Transaction]] | None:
    """The orders (printed, reversed) in which consecutive running balances chain; empty when neither does.

    None when fewer than two rows carry a balance (nothing to check).
    """
    rows = [t for t in txns if t.balance is not None]
    if len(rows) < 2:
        return None
    return [order for order in (rows, rows[::-1]) if _chains(order, card)]


def _ends_match(rows: list[Transaction], opening: Decimal | None, closing: Decimal | None, card: bool) -> bool:
    """Whichever of opening and closing is printed must agree with the ends of the chain."""
    first = rows[0]
    before_first = first.balance + first.amount if card else first.balance - first.amount
    return opening in (None, before_first) and closing in (None, rows[-1].balance)


def _chains(rows: list[Transaction], card: bool) -> bool:
    for prev, nxt in zip(rows, rows[1:], strict=False):
        expected = prev.balance - nxt.amount if card else prev.balance + nxt.amount
        if expected != nxt.balance:
            return False
    return True


def _diagnose(delta: Decimal, txns: Sequence[Transaction]) -> str:
    """One missed or duplicated row, one row with the wrong sign, or neither."""
    gap = abs(delta)
    if any(abs(t.amount) == gap for t in txns):
        return "missed_or_dup"
    if any(abs(t.amount) * 2 == gap for t in txns):
        return "sign_flip"
    return "structural"
