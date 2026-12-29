from __future__ import annotations

from pathlib import Path

import pytest

from paper_flamingo_engine.model import Document, Line, Page, Word


def make_pdf(path: Path, lines: list[str]) -> Path:
    """Write a minimal one-page PDF with Helvetica text, one string per line. Synthetic data only."""
    esc = [s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for s in lines]
    stream = "BT /F1 9 Tf 11 TL 40 760 Td " + " ".join(f"({s}) Tj T*" for s in esc) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("latin-1"))
    return path


SAMPLE_LINES = ["SAMPLE BANK STATEMENT"] + [f"01/{d:02d} Coffee shop number {d} 4.50 100.00" for d in range(1, 31)]


@pytest.fixture
def text_pdf(tmp_path: Path) -> Path:
    return make_pdf(tmp_path / "sample.pdf", SAMPLE_LINES)


@pytest.fixture
def short_pdf(tmp_path: Path) -> Path:
    return make_pdf(tmp_path / "scan.pdf", ["too little text"])


def make_doc(*pages: list[str]) -> Document:
    return Document(
        pages=tuple(
            Page(
                number=n,
                lines=tuple(
                    Line(
                        text=t, top=10.0 * i, words=tuple(Word(w, 50 * k, 50 * k + 40) for k, w in enumerate(t.split()))
                    )
                    for i, t in enumerate(lines)
                ),
            )
            for n, lines in enumerate(pages, 1)
        )
    )


def amex_doc(closing: str = "$222.75") -> Document:
    """An invented statement in the layout American Express prints."""
    return make_doc(
        [
            "American Express® Gold Card p. 1/3",
            "Closing Date01/20/26",
            "Account Ending8-12345",
            "Payment Due Date 02/14/26",
            "Account Summary",
            "Pay In Full",
            "some notice text Previous Balance $0.00",
            "New Balance = $0.00",
            "more notice text Previous Balance $150.00",
            "New Balance = $222.75",
            "$35,000 Account Total",
            "$30 1 year Previous Balance $150.00",
            f"New Balance {closing}",
        ],
        [
            "Payments and Credits",
            "Summary",
            "Payments $0.00 -$150.00 -$150.00",
            "Detail *Indicates posting date",
            "Payments Amount",
            "12/28/25* ONLINE PAYMENT - THANK YOU -$150.00",
            "Credits Amount",
            "01/02/26 CORNER STORE SPRINGFIELD ZZ -$7.25⧫",
            "New Charges",
            "Detail ⧫ - Pay Over Time and/or Cash Advance features",
            "JANE SAMPLE",
            "Card Ending8-12345",
            "Amount",
            "12/30/25 CORNER STORE SPRINGFIELD ZZ $80.00⧫",
            "800-555-0100",
            "GROCERY STORE",
            "JOHN SAMPLE",
            "Card Ending8-54321",
            "Amount",
            "01/05/26 BOOKSHOP $100.00",
            "Continued on next page",
        ],
        [
            "JANE SAMPLE Account Ending 8-12345 p. 3/3",
            "Fees",
            "Amount",
            "01/20/26 ANNUAL FEE $40.00",
            "Learn more about eligible charges marked ⧫",
            "on our website.",
            "Total Fees for this Period $40.00",
            "Interest Charged",
            "01/20/26 INTEREST CHARGE $10.00",
            "Total Interest Charged for this Period $10.00",
            "About Trailing Interest",
            "01/21/26 not a transaction $5.00",
            "Days in Billing Period:31",
        ],
    )


def chase_doc(opening: str, closing: str, rows: list[str]) -> Document:
    """An invented Chase checking statement with a running balance."""
    return make_doc(
        [
            "December 20, 2025throughJanuary 21, 2026",
            "JPMorgan Chase Bank, N.A.",
            "Account Number:",
            "000000111112345",
            "*start*summary",
            "CHECKING SUMMARY",
            "AMOUNT",
            f"Beginning Balance {opening}",
            "Deposits and Additions 1,200.00",
            "Electronic Withdrawals -1,100.00",
            f"Ending Balance {closing}",
            "*end*summary",
            "TRANSACTION DETAIL",
            "DATE DESCRIPTION AMOUNT BALANCE",
            f"Beginning Balance {opening}",
            *rows,
            f"Ending Balance {closing}",
            "*end*transaction detail",
            "01/22 not a transaction 9.99 9.99",
        ]
    )
