"""All statement text here is invented."""

import re
from pathlib import Path

import pytest
from conftest import amex_doc, chase_doc, make_doc, make_pdf

from paper_flamingo_engine import anonymize as anon
from paper_flamingo_engine import cli as cli
from paper_flamingo_engine.anonymize import (
    ArithmeticNotKept,
    LeakFound,
    anonymize,
    dump_fixture,
    find_leaks,
    load_fixture,
)
from paper_flamingo_engine.banks.amex import Amex
from paper_flamingo_engine.banks.chase import ChaseCard, ChaseChecking
from paper_flamingo_engine.cli import main
from paper_flamingo_engine.document import extract
from paper_flamingo_engine.model import Document, Line, Page, Word
from paper_flamingo_engine.reconcile import reconcile

FIXTURES = Path(__file__).parent / "fixtures"


def doc_of(*texts: str) -> Document:
    lines = []
    for i, text in enumerate(texts):
        words = tuple(Word(t, 10.3 + 50 * n, 48.8 + 50 * n) for n, t in enumerate(text.split()))
        lines.append(Line(text=text, top=10.0 * i, words=words))
    return Document(pages=(Page(number=1, lines=tuple(lines)),))


def run(text: str) -> str:
    return anonymize(doc_of(text)).pages[0].lines[0].text


@pytest.fixture
def months_back(monkeypatch):
    """Fix the date shift; amounts stay random."""

    def fix(months: int) -> None:
        original = anon._Replacer.__init__

        def init(self) -> None:
            original(self)
            self._months_back = months

        monkeypatch.setattr(anon._Replacer, "__init__", init)

    return fix


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("JANE Q SAMPLE", "XXXX X XXXXXX"),
        ("Peña Ávila-O'Neil 3rd", "Xxxx Xxxxx-X'Xxxx 0xx"),
        ("Account Ending8-12345", "Account Ending0-00000"),
        ("call 1-800-555-0100 or (800.555.0100)", "xxxx 0-000-000-0000 xx (000.000.0000)"),
        ("SPRINGFIELD ZZ 12345-6789", "XXXXXXXXXXX XX 00000-0000"),
        ("rate 24.99%(v)", "xxxx 00.00%(x)"),
        ("Pay Over Time⧫ Total", "Pay Over Time⧫ Total"),
        ("bullet \uf0b7 sign ₿", "xxxxxx ? xxxx ?"),
        ("jane.sample@example.com", "xxxx.xxxxxx@xxxxxxx.xxx"),
        ("p. 3/7", "x. 0/0"),
        ("*123456789012*", "*000000000000*"),
        ("order 123.4567 ref 12/3456/789", "xxxxx 000.0000 xxx 00/0000/000"),
    ],
)
def test_text_is_replaced_unless_allowed(text, expected):
    assert run(text) == expected


def test_label_words_do_not_survive_inside_names():
    assert run("NEW YORK TOTAL GYM PAY LATER") == "XXX XXXX XXXXX XXX XXX XXXXX"
    assert run("Total New Charges") == "Total New Charges"
    assert run("Subtotal Interesting") == "Xxxxxxxx Xxxxxxxxxxx"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("01/15 AMERICAN EXPRESS PMT", "XXXXXXXX XXXXXXX XXX"),
        ("01/15/26* NEW BALANCE Total Shoes", "XXX XXXXXXX Xxxxx Xxxxx"),
        ("Jan 15 Capital One 360", "Xxxxxxx Xxx 000"),
    ],
)
def test_rows_keep_no_labels(text, expected):
    assert run(text).endswith(" " + expected)


def test_fixture_check_finds_labels_in_rows():
    assert find_leaks(doc_of("New Balance", "01/15 New Balance")) == [(1, 1)]


@pytest.mark.parametrize(
    "text",
    ["$1,234.56", "-$5.00", "-$5.00⧫", "+$0.12", ".66", "1,234.56", "12.34-", "$35", "$35,000", "9.99"],
)
def test_money_keeps_its_shape_and_changes_value(text):
    new = run(text)
    assert new != text
    assert re.sub(r"\d", "9", new) == re.sub(r"\d", "9", text)


def test_equal_amounts_stay_equal():
    lines = anonymize(doc_of("Total $1,234.56", "Balance 1,234.56 9.99")).pages[0].lines
    assert lines[0].text.split("$")[1] == lines[1].text.split()[1]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("01/15/26", "12/15/25"),
        ("01/15/26*", "12/15/25*"),
        ("Closing Date03/31/26", "Closing Date02/28/26"),
        ("3/31", "2/28"),
        ("01/02/2026-02/01/2026", "12/02/2025-01/01/2026"),
        ("01/2026", "12/2025"),
        ("January 15, 2026", "December 15, 2025"),
        ("Dec 24 - Jan 23, 2026", "Nov 24 - Dec 23, 2025"),
        ("MAR 5", "FEB 5"),
        ("March 2026", "February 2026"),
        ("January", "December"),
        ("January 15, 2026throughMarch 10, 2026", "December 15, 2025xxxxxxxFebruary 10, 2026"),
        ("April 9, 2026throughMay 8, 2026", "March 9, 2026xxxxxxxApril 8, 2026"),
        ("May 9, 2026 to June 8, 2026", "April 9, 2026 xx May 8, 2026"),
        ("Apr 9 - May 8, 2026", "Mar 9 - Apr 8, 2026"),
        ("you may", "xxx xxx"),
    ],
)
def test_dates_shift_together(months_back, text, expected):
    months_back(1)
    assert run(text) == expected


def test_words_match_line_and_positions_are_coarse():
    line = anonymize(doc_of("January 15, 2026 New Charges $12.34")).pages[0].lines[0]
    assert [w.text for w in line.words] == line.text.split()
    assert all(w.x0 % 5 == 0 and w.x1 % 5 == 0 for w in line.words)


def test_words_that_differ_from_the_line_are_replaced_too():
    line = Line(text="JANE SAMPLE", top=1.0, words=(Word("SAMPLE1234", 0, 1), Word("JANE", 2, 3)))
    result = anonymize(Document(pages=(Page(1, (line,)),)))
    assert [w.text for w in result.pages[0].lines[0].words] == ["XXXXXX0000", "XXXX"]


@pytest.mark.parametrize("text", ["XXXX SAMPLE", "XXXX 1234", "Account Ending0-00012", "XXX ₿"])
def test_fixture_check_finds_real_text(text):
    assert find_leaks(doc_of("Total $1.23", text)) == [(1, 1)]


def test_fixture_check_reads_words():
    line = Line(text="XXXX", top=1.0, words=(Word("JANE", 0, 1),))
    assert find_leaks(Document(pages=(Page(1, (line,)),))) == [(1, 0)]


@pytest.mark.parametrize("text", ["JANE SAMPLE", "Total $12.34", "due 01/15/26"])
def test_refuses_when_something_survives(monkeypatch, text):
    monkeypatch.setattr(anon._Replacer, "document", lambda self, doc: doc)
    with pytest.raises(LeakFound) as info:
        anonymize(doc_of(text))
    assert info.value.places == [(1, 0)]
    assert str(info.value) == "leak_check_failed"


def test_round_trip(tmp_path: Path):
    doc = anonymize(doc_of("Closing Date 01/15/26", "JANE SAMPLE $12.34⧫"))
    path = tmp_path / "f.json"
    path.write_text(dump_fixture(doc), encoding="utf-8")
    assert load_fixture(path) == doc


def test_extra_fields_in_a_fixture_are_rejected(tmp_path: Path):
    path = tmp_path / "f.json"
    text = dump_fixture(anonymize(doc_of("JANE")))
    path.write_text(text.replace('"number": 1', '"number": 1, "note": "JANE"'), encoding="utf-8")
    with pytest.raises(ValueError):
        load_fixture(path)


def test_keep_arithmetic():
    doc = amex_doc()
    [before] = Amex().parse(doc)
    [after] = Amex().parse(anonymize(doc, keep_arithmetic=True))
    assert reconcile(after).status == "verified"
    assert len(after.transactions) == len(before.transactions)
    assert after.closing_balance != before.closing_balance


@pytest.mark.parametrize("newest_first", [False, True])
def test_keep_arithmetic_with_running_balances(newest_first):
    rows = [("900.00", "1000.00"), ("-800.00", "200.00"), ("300.00", "500.00"), ("-300.00", "200.00")]
    lines = [f"01/{d:02d} CORNER STORE {amount} {balance}" for d, (amount, balance) in enumerate(rows, 10)]
    doc = chase_doc(opening="$100.00", closing="$200.00", rows=lines[::-1] if newest_first else lines)
    [after] = ChaseChecking().parse(anonymize(doc, keep_arithmetic=True))
    assert reconcile(after).status == "verified"
    assert [t.balance is not None for t in after.transactions] == [True] * 4


@pytest.mark.parametrize("closing", ["$0.00", "$0.03", "-$0.03"])
def test_keep_arithmetic_with_a_small_closing_balance(closing):
    cents = {"$0.00": 0, "$0.03": 3, "-$0.03": -3}[closing]
    lines = [
        "www.chase.com/cardhelp",
        "Previous Balance $900.00",
        f"New Balance {closing}",
        "Opening/Closing Date 12/20/25 - 01/19/26",
        "ACCOUNT ACTIVITY",
        f"01/02 Payment Thank You -{950 - cents / 100:.2f}",
        "01/03 CORNER STORE 25.00",
        "01/04 CORNER STORE 25.00",
    ]
    [after] = ChaseCard().parse(anonymize(make_doc(lines), keep_arithmetic=True))
    assert reconcile(after).status == "verified"
    assert after.transactions[1].amount == after.transactions[2].amount


def test_transactions_do_not_show_that_they_equal_a_printed_amount():
    lines = (
        anonymize(doc_of("no fee with $15000.00 or more", "01/15 DEPOSIT 15000.00", "01/16 DEPOSIT 15000.00"))
        .pages[0]
        .lines
    )
    fee, *deposits = (re.search(r"\d+\.\d\d", ln.text)[0] for ln in lines)
    assert deposits[0] == deposits[1] != fee


def test_keep_arithmetic_needs_a_statement_that_reconciles(capsys, monkeypatch, statement: Path, tmp_path: Path):
    with pytest.raises(ArithmeticNotKept):
        anonymize(amex_doc(closing="$999.99"), keep_arithmetic=True)

    out = tmp_path / "f.json"
    args = ["anonymize", str(statement), "--out", str(out), "--keep-arithmetic"]
    assert main(args) == 2
    assert "unsupported_bank" in capsys.readouterr().err
    monkeypatch.setattr(cli, "extract", lambda path: amex_doc(closing="$999.99"))
    assert main(args) == 2
    assert "arithmetic_not_kept" in capsys.readouterr().err
    assert not out.exists()


@pytest.fixture
def statement(tmp_path: Path) -> Path:
    lines = ["JANE SAMPLE Account Ending 8-12345"] + [f"01/{d:02d}/26 CORNER STORE {d} $4.{d}" for d in range(10, 31)]
    return make_pdf(tmp_path / "jane-sample.pdf", lines + ["SPRINGFIELD " * 6] * 10)


def test_cli_writes_a_clean_fixture(capsys, statement: Path, tmp_path: Path):
    out = tmp_path / "fixture.json"
    assert main(["anonymize", str(statement), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert not re.search("jane|sample|corner|springfield|12345", text, re.IGNORECASE)
    fixture = load_fixture(out)
    assert find_leaks(fixture) == []
    assert len(fixture.pages[0].lines) == len(extract(statement).pages[0].lines)
    assert capsys.readouterr().out == ""


def test_cli_writes_nothing_on_a_leak(capsys, monkeypatch, statement: Path, tmp_path: Path):
    monkeypatch.setattr(anon._Replacer, "document", lambda self, doc: doc)
    out = tmp_path / "fixture.json"
    assert main(["anonymize", str(statement), "--out", str(out)]) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert "leak_check_failed" in err and "page 1 line 0" in err and "SAMPLE" not in err


def test_cli_errors_never_show_statement_text(capsys, monkeypatch, statement: Path, tmp_path: Path):
    def boom(self, doc):
        raise ValueError("SECRET statement text")

    monkeypatch.setattr(anon._Replacer, "document", boom)
    out = tmp_path / "fixture.json"
    assert main(["anonymize", str(statement), "--out", str(out)]) == 2
    assert not out.exists()
    assert capsys.readouterr().err.strip() == "flamingo: jane-sample.pdf: anonymizer_error, nothing written"


def test_cli_scan(capsys, short_pdf: Path, tmp_path: Path):
    out = tmp_path / "fixture.json"
    assert main(["anonymize", str(short_pdf), "--out", str(out)]) == 2
    assert not out.exists() and "no_text_layer" in capsys.readouterr().err


def test_cli_never_writes_over_a_pdf(statement: Path):
    before = statement.read_bytes()
    with pytest.raises(SystemExit) as info:
        main(["anonymize", str(statement), "--out", str(statement)])
    assert info.value.code == 64 and statement.read_bytes() == before


def test_every_committed_fixture_is_clean():
    files = [p for p in FIXTURES.rglob("*") if p.is_file()]
    assert all(p.suffix == ".json" for p in files)
    for path in files:
        assert find_leaks(load_fixture(path)) == [], path.name


def test_zero_amounts_stay_zero():
    doc = anonymize(doc_of("Interest $0.00", "Fees .00 -0.00 $0.05"))
    assert doc.pages[0].lines[0].text == "Interest $0.00"
    assert doc.pages[0].lines[1].text.startswith("Fees .00 -0.00 $0.0")
    assert doc.pages[0].lines[1].text[-1] not in "05"
