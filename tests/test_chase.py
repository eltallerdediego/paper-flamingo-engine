"""The statements here are invented; tests/fixtures/ holds anonymized real layouts."""

from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
from conftest import chase_doc, make_doc

from paper_flamingo_engine.anonymize import load_fixture
from paper_flamingo_engine.banks import detect
from paper_flamingo_engine.banks.chase import ChaseCard, ChaseChecking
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


CARD = [
    "Manage your account online at: Customer Service: Mobile:",
    "www.chase.com/cardhelp 1-800-555-0100",
    "New Balance",
    "Account Number: XXXX XXXX XXXX 2345 notice text",
    "Previous Balance $150.00",
    "Payment, Credits -$157.25 notice text",
    "Purchases +$98.75",
    "New Balance $92.50 more notice text",
    "Opening/Closing Date 12/20/25 - 01/19/26",
    "New Balance: $92.50",
]
CARD_ROWS = [
    "ACCOUNT ACTIVITY",
    "Date of",
    "Transaction Merchant Name or Transaction Description $ Amount",
    "PAYMENTS AND OTHER CREDITS",
    "01/03 Payment Thank You-Mobile -150.00",
    "01/04 CORNER STORE SPRINGFIELD ZZ -7.25",
    "PURCHASE",
    "12/21 MERCADO EJEMPLO CIUDAD DE MEX 28.25",
    "12/22 MEXICAN PESO",
    "540.00 X 0.052314814 (EXCHG RATE)",
    "01/02 CORNER STORE 555-0100 ZZ 70.00",
    "Order Number 123-456",
    "01/05 KIOSK SPRINGFIELD ZZ .50",
    "INTEREST CHARGED",
    "01/19 PURCHASE INTEREST CHARGE 1.00",
    "01/19 CASH ADVANCE INTEREST CHARGE 0.00",
    "2026 Totals Year-to-Date",
    "Total fees charged in 2026 $0.00",
]
POINTS = [  # layout taken from the hosted app's notes on Amazon cards, not from a real statement here
    "ACCOUNT ACTIVITY (CONTINUED)",
    "PURCHASES AND REDEMPTIONS",
    "01/06 SAMPLE SHOP 568.68 56,868",
    "01/07 not on the balance 9.99",
]


def test_card():
    doc = make_doc(CARD, CARD_ROWS)
    parser = detect(doc)
    assert (parser.bank, parser.status) == ("Chase", "experimental")
    [account] = parser.parse(doc)
    assert reconcile(account).status == "verified"
    assert (account.type, account.last_four) == ("credit_card", "2345")
    assert (account.period_start, account.period_end) == (date(2025, 12, 20), date(2026, 1, 19))
    assert (account.opening_balance, account.closing_balance) == (D("150.00"), D("92.50"))
    assert [(t.date, t.description, t.amount, t.line) for t in account.transactions] == [
        (date(2026, 1, 3), "Payment Thank You-Mobile", D("150.00"), 4),
        (date(2026, 1, 4), "CORNER STORE SPRINGFIELD ZZ", D("7.25"), 5),
        (
            date(2025, 12, 21),
            "MERCADO EJEMPLO CIUDAD DE MEX 12/22 MEXICAN PESO 540.00 X 0.052314814 (EXCHG RATE)",
            D("-28.25"),
            7,
        ),
        (date(2026, 1, 2), "CORNER STORE 555-0100 ZZ", D("-70.00"), 10),
        (date(2026, 1, 5), "KIOSK SPRINGFIELD ZZ", D("-0.50"), 12),
        (date(2026, 1, 19), "PURCHASE INTEREST CHARGE", D("-1.00"), 14),
    ]


@pytest.mark.parametrize("rows", [CARD_ROWS, CARD_ROWS[:-2]], ids=["after the totals", "no totals"])
def test_card_purchases_paid_with_points_are_left_out(rows):
    [account] = ChaseCard().parse(make_doc(CARD, rows, POINTS))
    assert reconcile(account).status == "verified"
    assert len(account.transactions) == 6


def test_card_table_across_pages():
    second = ["ACCOUNT ACTIVITY (CONTINUED)", *CARD_ROWS[10:]]
    [account] = ChaseCard().parse(make_doc(CARD, CARD_ROWS[:10], second))
    assert reconcile(account).status == "verified"


def test_real_card_layout():
    doc = load_fixture(Path(__file__).parent / "fixtures" / "chase-card-1.json")
    [account] = detect(doc).parse(doc)
    assert (account.type, reconcile(account).status) == ("credit_card", "verified")
    assert [sum(t.amount > 0 for t in account.transactions), len(account.transactions)] == [3, 22]
    # Foreign purchases: date, currency, original amount and rate are on the two lines below the row.
    assert sum(t.description.endswith("(XXXXX XXXX)") for t in account.transactions) == 15
