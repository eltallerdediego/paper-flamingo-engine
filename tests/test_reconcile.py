from datetime import date
from decimal import Decimal as D

from paper_flamingo_engine.model import ParsedAccount, Transaction
from paper_flamingo_engine.reconcile import reconcile


def txn(amount: str, balance: str | None = None, line: int = 0) -> Transaction:
    return Transaction(
        date(2026, 1, 2), "x", D(amount), page=1, line=line, balance=None if balance is None else D(balance)
    )


def account(kind, opening, closing, *txns) -> ParsedAccount:
    return ParsedAccount(
        type=kind,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        opening_balance=None if opening is None else D(opening),
        closing_balance=None if closing is None else D(closing),
        transactions=tuple(txns),
    )


def test_deposit_verified():
    r = reconcile(account("checking", "100.00", "80.50", txn("-25.00"), txn("5.50")))
    assert (r.status, r.computed_closing, r.delta) == ("verified", D("80.50"), D("0.00"))


def test_card_verified_balance_is_amount_owed():
    # purchase -40 adds debt, payment +100 pays it down
    r = reconcile(account("credit_card", "200.00", "140.00", txn("-40.00"), txn("100.00")))
    assert r.status == "verified"


def test_exact_cents_no_tolerance():
    r = reconcile(account("checking", "100.00", "100.01", txn("0.00")))
    assert (r.status, r.delta) == ("failed", D("-0.01"))


def test_missed_or_dup():
    r = reconcile(account("checking", "100.00", "80.00", txn("-10.00")))
    assert (r.status, r.reason) == ("failed", "missed_or_dup")


def test_sign_flip():
    r = reconcile(account("checking", "100.00", "95.00", txn("5.00")))
    assert (r.status, r.reason) == ("failed", "sign_flip")


def test_structural():
    r = reconcile(account("checking", "100.00", "0.00", txn("-7.00")))
    assert (r.status, r.reason) == ("failed", "structural")


def test_chain_break_with_balanced_totals():
    r = reconcile(account("checking", "100.00", "90.00", txn("-5.00", "95.00"), txn("-5.00", "91.00")))
    assert (r.status, r.reason) == ("failed", "chain_break")


def test_chain_newest_first():
    r = reconcile(account("checking", "100.00", "90.00", txn("-5.00", "90.00"), txn("-5.00", "95.00")))
    assert r.status == "verified"


def test_card_chain():
    r = reconcile(account("credit_card", "0.00", "30.00", txn("-10.00", "10.00"), txn("-20.00", "30.00")))
    assert r.status == "verified"


def test_missing_balances_verified_by_full_chain():
    r = reconcile(account("checking", None, None, txn("-5.00", "95.00"), txn("-5.00", "90.00")))
    assert r.status == "verified"


def test_missing_balances_partial_chain_unverifiable():
    r = reconcile(account("checking", None, "90.00", txn("-5.00", "95.00"), txn("-5.00")))
    assert (r.status, r.reason) == ("unverifiable", "missing_balances")


def test_missing_balances_broken_chain_fails():
    r = reconcile(account("checking", None, None, txn("-5.00", "95.00"), txn("-5.00", "80.00")))
    assert (r.status, r.reason) == ("failed", "chain_break")


def test_one_printed_balance_must_match_the_chain():
    rows = (txn("-5.00", "95.00"), txn("-5.00", "90.00"))
    assert reconcile(account("checking", "100.00", None, *rows)).status == "verified"
    assert reconcile(account("checking", None, "90.00", *rows)).status == "verified"
    assert reconcile(account("checking", "100.00", None, *rows[::-1])).status == "verified"
    for opening, closing in (("120.00", None), (None, "70.00")):  # first or last row missing
        r = reconcile(account("checking", opening, closing, *rows))
        assert (r.status, r.reason) == ("failed", "chain_break")


def test_one_printed_balance_must_match_the_card_chain():
    rows = (txn("-10.00", "10.00"), txn("-20.00", "30.00"))
    assert reconcile(account("credit_card", "0.00", None, *rows)).status == "verified"
    assert reconcile(account("credit_card", "5.00", None, *rows)).status == "failed"


def test_full_chain_must_match_both_printed_balances():
    r = reconcile(account("checking", "100.00", "90.00", txn("-5.00", "195.00"), txn("-5.00", "190.00")))
    assert (r.status, r.reason) == ("failed", "chain_break")
