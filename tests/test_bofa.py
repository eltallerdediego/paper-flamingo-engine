"""The statement here is invented; tests/fixtures/ holds anonymized real layouts."""

import re
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
from conftest import make_doc

from paper_flamingo_engine.anonymize import load_fixture
from paper_flamingo_engine.banks import detect
from paper_flamingo_engine.banks.bofa import BofACard, BofADeposit
from paper_flamingo_engine.banks.common import parse_long_date
from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.reconcile import reconcile

COVER = [
    "Customer service: 1.800.555.0100",
    "JANE SAMPLE bankofamerica.com",
    "Your combined statement",
    "for December 20, 2025 to January 21, 2026",
    "Your deposit accounts Account/plan number Ending balance Details on",
    "Bank of America Adv Plus Banking 0000 1111 2345 $1,039.50 Page 3",
    "Regular Savings 0000 1111 6789 $75.02 Page 5",
    "Total balance $1,114.52",
]
NOTICE = ["IMPORTANT INFORMATION:", "- Tell us your name and account number.", "Your Rights and Savings are explained."]
CHECKING = [
    "Account number: 0000 1111 2345",
    "Your Bank of America Adv Plus Banking",
    "JANE SAMPLE",
    "Account summary",
    "Beginning balance on December 20, 2025 $100.00",
    "Deposits and other additions 1,000.00",
    "ATM and debit card subtractions -10.50",
    "Other subtractions -45.00",
    "Checks -0.00",
    "Service fees -5.00",
    "Ending balance on January 21, 2026 $1,039.50",
    "Deposits and other additions",
    "Date Description Amount",
    "12/31/25 SAMPLE EMPLOYER DES:PAYROLL ID:123 1,000.00",
    "ID:456 PPD",
    "continued on the next page",
    "Set up alerts in the app.",
    "Page 3 of 6",
]
CHECKING_2 = [
    "JANE SAMPLE ! Account # 0000 1111 2345 ! December 20, 2025 to January 21, 2026",
    "Deposits and other additions - continued",
    "Total deposits and other additions $1,000.00",
    "Withdrawals and other subtractions",
    "ATM and debit card subtractions",
    "Date Description Amount",
    "01/02/26 CORNER STORE 01/01 SPRINGFIELD ZZ -10.50",
    "Total ATM and debit card subtractions -$10.50",
    "Other subtractions",
    "Date Description Amount",
    "01/05/26 Transfer to savings -45.00",
    "Total other subtractions -$45.00",
    "Note: 01/06/26 is a holiday.",
    "Service fees",
    "Date Transaction description Amount",
    "01/21/26 Monthly fee -5.00",
    "Total service fees -$5.00",
    "01/22/26 not a transaction 9.99",
    "Page 4 of 6",
]
SAVINGS = [
    "Account number: 0000 1111 6789",
    "Your Regular Savings",
    "Account summary",
    "Beginning balance on December 20, 2025 $30.00",
    "Ending balance on January 21, 2026 $75.02",
    "Annual Percentage Yield Earned this statement period: 0.01%.",
    "Deposits and other additions",
    "Date Description Amount",
    "01/05/26 Transfer from checking 45.00",
    "01/21/26 Interest Earned 0.02",
    "Total deposits and other additions $45.02",
]


def test_combined_statement():
    doc = make_doc(COVER, NOTICE, CHECKING, CHECKING_2, SAVINGS)
    assert detect(doc).bank == "Bank of America"
    checking, savings = BofADeposit().parse(doc)
    assert [reconcile(a).status for a in (checking, savings)] == ["verified", "verified"]
    assert (checking.type, checking.last_four) == ("checking", "2345")
    assert (savings.type, savings.last_four) == ("savings", "6789")
    assert (checking.period_start, checking.period_end) == (date(2025, 12, 20), date(2026, 1, 21))
    assert (checking.opening_balance, checking.closing_balance) == (D("100.00"), D("1039.50"))
    assert (savings.opening_balance, savings.closing_balance) == (D("30.00"), D("75.02"))
    assert [(t.date, t.description, t.amount, t.page, t.line) for t in checking.transactions] == [
        (date(2025, 12, 31), "SAMPLE EMPLOYER DES:PAYROLL ID:123 ID:456 PPD", D("1000.00"), 3, 13),
        (date(2026, 1, 2), "CORNER STORE 01/01 SPRINGFIELD ZZ", D("-10.50"), 4, 6),
        (date(2026, 1, 5), "Transfer to savings", D("-45.00"), 4, 10),
        (date(2026, 1, 21), "Monthly fee", D("-5.00"), 4, 15),
    ]
    assert [(t.description, t.amount) for t in savings.transactions] == [
        ("Transfer from checking", D("45.00")),
        ("Interest Earned", D("0.02")),
    ]


@pytest.mark.parametrize(
    ("name", "checking_rows", "wrapped"),
    [("bofa-deposit-1", 26, 13), ("bofa-deposit-2", 17, 5)],  # 1: tables continued on the next page; 2: service fees
)
def test_real_layouts(name, checking_rows, wrapped):
    doc = load_fixture(Path(__file__).parent / "fixtures" / f"{name}.json")
    assert detect(doc).bank == "Bank of America"
    accounts = BofADeposit().parse(doc)
    assert [(a.type, len(a.transactions)) for a in accounts] == [("checking", checking_rows), ("savings", 2)]
    assert [reconcile(a).status for a in accounts] == ["verified", "verified"]
    # Words beyond the row's own line; more than a few would mean that the parser read a notice into a description.
    lines = {p.number: p.lines for p in doc.pages}
    extra = [
        len(t.description.split()) - (len(lines[t.page][t.line].text.split()) - 2)
        for a in accounts
        for t in a.transactions
    ]
    assert sum(n > 0 for n in extra) == wrapped
    assert max(extra) <= 4


def test_single_account():
    [account] = BofADeposit().parse(make_doc(COVER[:2], SAVINGS))
    assert reconcile(account).status == "verified"


def test_account_without_transactions():
    lines = ["Your Regular Savings", *(f"{w} balance on January 2, 2026 $0.00" for w in ("Beginning", "Ending"))]
    [account] = BofADeposit().parse(make_doc(COVER[:2], lines))
    assert (account.transactions, account.last_four) == ((), None)
    assert reconcile(account).status == "verified"


def test_unread_row_fails():
    lines = [t.replace("0.02", "") if "Interest Earned" in t else t for t in SAVINGS]
    [account] = BofADeposit().parse(make_doc(COVER[:2], lines))
    assert reconcile(account).status == "failed"


def test_unknown_product_is_not_guessed():
    with pytest.raises(ValueError):
        BofADeposit().parse(make_doc(COVER, CHECKING, [t.replace("Savings", "Certificate") for t in SAVINGS]))


@pytest.mark.parametrize(
    "lines",
    [
        # Neither a deposit account nor a card
        ["www.bankofamerica.com", "Loan statement", "Previous Balance $1.00"],
        # Another bank whose rows name Bank of America
        ["SAMPLE BANK", *["x"] * 15, "Beginning balance on January 2, 2026 $1.00", "01/02/26 Bank of America 1.00"],
    ],
)
def test_other_statements_are_not_claimed(lines):
    with pytest.raises(NotParsed) as info:
        detect(make_doc(lines))
    assert info.value.reason == "unsupported_bank"


def test_parse_long_date():
    assert parse_long_date("January 2, 2026") == date(2026, 1, 2)


CARD = [
    "www.bankofamerica.com",
    "P.O.BOX15284 Bank of America",
    "December 16 - January 15, 2026",
    "Account Summary/Payment Information New Balance Total $92.50",
    "Previous Balance $150.00",
    "Payments and Other Credits -$157.25",
    "Purchases and Adjustments $98.75",
    "Interest Charged $1.00",
    "New Balance Total $92.50 Late Payment Warning: If we do not receive",
    "Statement Closing Date 01/15/2026",
    "BANK OF AMERICA Account Number: 0000 1111 2222 2345",
]
CARD_ROWS = [
    "JANE SAMPLE ! Account # 0000 1111 2222 2345 ! December 16 - January 15, 2026",
    "Transactions",
    "Transaction Posting Reference Account",
    "Date Date Description Number Number Amount Total",
    "Payments and Other Credits",
    "01/03 01/03 PAYMENT - THANK YOU 0001 2345 -150.00",
    "01/04 01/05 CORNER STORE REFUND 0002 2345 -7.25",
    "TOTAL PAYMENTS AND OTHER CREDITS FOR THIS PERIOD -$157.25",
    "Purchases and Adjustments",
    "12/18 12/20 MERCADO EJEMPLO CIUDAD DE MEX 0003 2345 28.75",
    "540.00 MXN",
    "01/02 01/03 STORE 1234 SPRINGFIELD ZZ 0004 2345 70.00",
    "TOTAL PURCHASES AND ADJUSTMENTS FOR THIS PERIOD $98.75",
    "Interest Charged",
    "01/15 01/15 INTEREST CHARGED ON PURCHASES 1.00",
    "01/15 01/15 INTEREST CHARGED ON BALANCE TRANSFERS 0.00",
    "TOTAL INTEREST CHARGED FOR THIS PERIOD $1.00",
    "2026 Totals Year-to-Date",
    "01/15 01/15 not a transaction 9.99",
]


def test_card():
    doc = make_doc(CARD, CARD_ROWS)
    parser = detect(doc)
    assert (parser.bank, parser.status) == ("Bank of America", "experimental")
    [account] = parser.parse(doc)
    assert reconcile(account).status == "verified"
    assert (account.type, account.last_four) == ("credit_card", "2345")
    assert (account.period_start, account.period_end) == (date(2025, 12, 16), date(2026, 1, 15))
    assert (account.opening_balance, account.closing_balance) == (D("150.00"), D("92.50"))
    assert [(t.date, t.description, t.amount, t.page, t.line) for t in account.transactions] == [
        (date(2026, 1, 3), "PAYMENT - THANK YOU", D("150.00"), 2, 5),
        (date(2026, 1, 4), "CORNER STORE REFUND", D("7.25"), 2, 6),
        (date(2025, 12, 18), "MERCADO EJEMPLO CIUDAD DE MEX 540.00 MXN", D("-28.75"), 2, 9),
        (date(2026, 1, 2), "STORE 1234 SPRINGFIELD ZZ", D("-70.00"), 2, 11),
        (date(2026, 1, 15), "INTEREST CHARGED ON PURCHASES", D("-1.00"), 2, 14),
    ]


def test_real_card_layout():
    doc = load_fixture(Path(__file__).parent / "fixtures" / "bofa-card-1.json")
    [account] = detect(doc).parse(doc)
    assert (account.type, reconcile(account).status) == ("credit_card", "verified")
    assert len(account.transactions) == 17  # and four $0.00 interest rows
    assert sum(t.amount > 0 for t in account.transactions) == 1
    # Foreign purchases: the original amount and currency are on the line below the row.
    assert sum(re.search(r" [\d,]+\.\d\d XXX$", t.description) is not None for t in account.transactions) == 12
    # The reference and account number columns are not part of a description.
    assert not any(re.search(r" 0000 0000\b", t.description) for t in account.transactions)


def test_card_table_across_pages():
    first, second = CARD_ROWS[:10] + ["Page 3 of 4"], CARD_ROWS[11:]
    [account] = BofACard().parse(make_doc(CARD, first, second))
    assert reconcile(account).status == "verified"
    assert account.transactions[2].description == "MERCADO EJEMPLO CIUDAD DE MEX"


def test_card_without_a_period_is_not_guessed():
    with pytest.raises(ValueError):
        BofACard().parse(make_doc([t for t in CARD if "January" not in t]))
