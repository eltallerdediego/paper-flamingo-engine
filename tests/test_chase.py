"""The statements here are invented; tests/fixtures/ holds anonymized real layouts."""

from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
from conftest import chase_doc, make_doc

from paper_flamingo_engine.anonymize import load_fixture
from paper_flamingo_engine.banks import detect
from paper_flamingo_engine.banks.chase import ChaseChecking
from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.reconcile import reconcile

RUNNING_ROWS = [
    "12/31 Sample Employer Payroll PPD ID: 123 1,000.00 1,100.00",
    "01/02 01/02 Online Transfer To Chk ...2345 -45.50 1,054.50",
    "Transaction#: 678",
    "01/05 Corner Store -.50 1,054.00",
]
SECTIONS = [
    "December 20, 2025throughJanuary 21, 2026",
    "JPMorgan Chase Bank, N.A.",
    "CHECKING SUMMARY",
    "AMOUNT",
    "Beginning Balance $100.00",
    "Deposits and Additions 1,000.00",
    "ATM & Debit Card Withdrawals -10.50",
    "Electronic Withdrawals -45.00",
    "Fees -5.00",
    "Ending Balance $1,039.50",
    "*end*summary",
    "No fee with $500.00+ in electronic deposits",
    "Page 1 of 2",
]
SECTIONS_2 = [
    "DEPOSITS AND ADDITIONS",
    "DATE DESCRIPTION AMOUNT",
    "12/31 Sample Employer Payroll PPD ID: 123 $990.00",
    "01/02 Corner Store refund 10.00",
    "Total Deposits and Additions $1,000.00",
    "*end*deposits and additions",
    "ATM & DEBIT CARD WITHDRAWALS",
    "DATE DESCRIPTION AMOUNT",
    "01/02 Card Purchase 01/01 Corner Store Springfield ZZ $10.50",
    "Total ATM & Debit Card Withdrawals $10.50",
    "ELECTRONIC WITHDRAWALS",
    "DATE DESCRIPTION AMOUNT",
    "01/05 01/05 Online Transfer To Sav ...6789 $40.00",
    "Page 2 of 2",
]
SECTIONS_3 = [
    "ELECTRONIC WITHDRAWALS (continued)",
    "DATE DESCRIPTION AMOUNT",
    "01/06 Sample Utility 5.00",
    "Total Electronic Withdrawals $45.00",
    "FEES",
    "DATE DESCRIPTION AMOUNT",
    "01/21 Monthly Service Fee $5.00",
    "Total Fees $5.00",
    "01/22 not a transaction 9.99",
]


def test_running_balance_layout():
    doc = chase_doc("$100.00", "$1,054.00", RUNNING_ROWS)
    parser = detect(doc)
    assert (parser.bank, parser.status) == ("Chase", "experimental")
    [account] = parser.parse(doc)
    assert reconcile(account).status == "verified"
    assert (account.type, account.last_four) == ("checking", "2345")
    assert (account.period_start, account.period_end) == (date(2025, 12, 20), date(2026, 1, 21))
    assert (account.opening_balance, account.closing_balance) == (D("100.00"), D("1054.00"))
    assert [(t.date, t.description, t.amount, t.balance, t.line) for t in account.transactions] == [
        (date(2025, 12, 31), "Sample Employer Payroll PPD ID: 123", D("1000.00"), D("1100.00"), 15),
        (date(2026, 1, 2), "01/02 Online Transfer To Chk ...2345 Transaction#: 678", D("-45.50"), D("1054.50"), 16),
        (date(2026, 1, 5), "Corner Store", D("-0.50"), D("1054.00"), 18),
    ]


def test_section_layout():
    doc = make_doc(SECTIONS, SECTIONS_2, SECTIONS_3)
    [account] = detect(doc).parse(doc)
    assert reconcile(account).status == "verified"
    assert [(t.date, t.description, t.amount, t.balance) for t in account.transactions] == [
        (date(2025, 12, 31), "Sample Employer Payroll PPD ID: 123", D("990.00"), None),
        (date(2026, 1, 2), "Corner Store refund", D("10.00"), None),
        (date(2026, 1, 2), "Card Purchase 01/01 Corner Store Springfield ZZ", D("-10.50"), None),
        (date(2026, 1, 5), "01/05 Online Transfer To Sav ...6789", D("-40.00"), None),
        (date(2026, 1, 6), "Sample Utility", D("-5.00"), None),
        (date(2026, 1, 21), "Monthly Service Fee", D("-5.00"), None),
    ]


@pytest.mark.parametrize(
    ("name", "directions", "running"),
    [("chase-checking-1", "+-+--", True), ("chase-checking-2", "+++----", False)],  # 2: unsigned amounts
)
def test_real_layouts(name, directions, running):
    doc = load_fixture(Path(__file__).parent / "fixtures" / f"{name}.json")
    [account] = detect(doc).parse(doc)
    assert reconcile(account).status == "verified"
    assert "".join("+" if t.amount > 0 else "-" for t in account.transactions) == directions
    assert all((t.balance is not None) == running for t in account.transactions)


def test_section_missing_from_the_summary_fails():
    first = [t for t in SECTIONS if not t.startswith("Fees")]
    [account] = ChaseChecking().parse(make_doc(first, SECTIONS_2, SECTIONS_3))
    assert reconcile(account).status == "failed"


@pytest.mark.parametrize(
    "lines",
    [[*SECTIONS, "SAVINGS SUMMARY"], [t for t in SECTIONS if "through" not in t]],
    ids=["combined", "no period"],
)
def test_not_guessed(lines):
    with pytest.raises(ValueError):
        ChaseChecking().parse(make_doc(lines))


def test_other_statements_are_not_claimed():
    with pytest.raises(NotParsed) as info:
        detect(make_doc(["SAMPLE BANK", "CHECKING SUMMARY", *["x"] * 15, "01/02 JPMorgan Chase transfer 1.00"]))
    assert info.value.reason == "unsupported_bank"
