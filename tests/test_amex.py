"""The amex_doc statement is invented; tests/fixtures/ holds anonymized real layouts."""

from dataclasses import replace
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
from conftest import amex_doc, make_doc

from paper_flamingo_engine.anonymize import load_fixture
from paper_flamingo_engine.banks import detect
from paper_flamingo_engine.banks.amex import Amex
from paper_flamingo_engine.banks.common import match_header, parse_date, parse_money
from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.reconcile import reconcile


def parse(doc):
    [account] = Amex().parse(doc)
    return account


def test_statement():
    doc = amex_doc()
    assert detect(doc).bank == "American Express"
    account = parse(doc)
    assert reconcile(account).status == "verified"
    assert (account.type, account.last_four) == ("credit_card", "2345")
    assert (account.period_start, account.period_end) == (date(2025, 12, 21), date(2026, 1, 20))
    assert (account.opening_balance, account.closing_balance) == (D("150.00"), D("222.75"))
    assert [(t.date, t.description, t.amount, t.page, t.line) for t in account.transactions] == [
        (date(2025, 12, 28), "ONLINE PAYMENT - THANK YOU", D("150.00"), 2, 5),
        (date(2026, 1, 2), "CORNER STORE SPRINGFIELD ZZ", D("7.25"), 2, 7),
        (date(2025, 12, 30), "CORNER STORE SPRINGFIELD ZZ 800-555-0100 GROCERY STORE", D("-80.00"), 2, 13),
        (date(2026, 1, 5), "BOOKSHOP", D("-100.00"), 2, 19),
        (date(2026, 1, 20), "ANNUAL FEE", D("-40.00"), 3, 3),
        (date(2026, 1, 20), "INTEREST CHARGE", D("-10.00"), 3, 8),
    ]


@pytest.mark.parametrize(("name", "rows", "credits"), [("amex-1", 23, 2), ("amex-2", 48, 2)])
def test_real_layouts(name, rows, credits):
    doc = load_fixture(Path(__file__).parent / "fixtures" / f"{name}.json")
    assert detect(doc).bank == "American Express"
    account = parse(doc)
    assert reconcile(account).status == "verified"
    assert len(account.transactions) == rows
    assert sum(t.amount > 0 for t in account.transactions) == credits
    # Labels are kept in fixtures, so one inside a description means that the parser read past the row.
    assert not any(set(t.description.lower()) & set("abcdefghijklmnopqrstuvwyz") for t in account.transactions)


def without_total_block(doc, drop: slice):
    first = doc.pages[0]
    lines = list(first.lines)
    del lines[drop]
    return replace(doc, pages=(replace(first, lines=tuple(lines)), *doc.pages[1:]))


def test_single_summary_block():
    account = parse(without_total_block(amex_doc(), slice(5, 11)))
    assert (account.opening_balance, account.closing_balance) == (D("150.00"), D("222.75"))


def test_several_blocks_without_a_total_are_not_guessed():
    account = parse(without_total_block(amex_doc(), slice(10, 13)))
    assert (account.opening_balance, account.closing_balance) == (None, None)
    assert reconcile(account).status == "unverifiable"


@pytest.mark.parametrize(
    "lines",
    [
        # Another card whose rows name American Express
        ["SAMPLE BANK", "Payment Due Date", "Previous Balance", "New Balance", "x", "01/02 AMERICAN EXPRESS PMT"],
        ["American Express High Yield Savings", "Beginning Balance $1.00"],
    ],
)
def test_other_statements_are_not_claimed(lines):
    with pytest.raises(NotParsed) as info:
        detect(make_doc(lines))
    assert info.value.reason == "unsupported_bank"


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("$1,234.56", "1234.56"),
        ("-$5.00", "-5.00"),
        ("-$5", "-5"),
        ("$35,000", "35000"),
        (".66", "0.66"),
        ("- $5.00", "-5.00"),
        ("12.34-", "-12.34"),
        ("12.34 CR", "-12.34"),
        ("+$1.00", "1.00"),
    ],
)
def test_parse_money(text, value):
    assert parse_money(text) == D(value)


@pytest.mark.parametrize("text", ["", "5", "$", "1.234.56", "12.345", "1,23.45"])
def test_parse_money_rejects(text):
    with pytest.raises(ValueError):
        parse_money(text)


def test_parse_date():
    end = date(2026, 1, 20)
    assert parse_date("12/28", end) == date(2025, 12, 28)
    assert parse_date("01/02", end) == date(2026, 1, 2)
    assert parse_date("01/02/26") == parse_date("01/02/2026") == date(2026, 1, 2)
    with pytest.raises(ValueError):
        parse_date("01/02")


def test_match_header():
    assert match_header("Fees Amount", ["Detail", "Fees"]) == "Fees"
    assert match_header("Card Ending8-12345", ["Card Ending"]) == "Card Ending"
    assert match_header("FEES", ["Fees"]) is None
    assert match_header("Feesible", ["Fees"]) is None
