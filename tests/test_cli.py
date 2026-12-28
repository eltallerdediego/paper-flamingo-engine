import json
import traceback
from dataclasses import replace
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

from paper_flamingo_engine import __version__, banks
from paper_flamingo_engine.cli import main
from paper_flamingo_engine.engine import parse_file
from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.model import Document, ParsedAccount, Transaction


class FakeParser:
    bank = "Sample Bank"
    account_types = ("checking", "credit_card")
    status = "experimental"

    def __init__(self, card_closing: str = "40.00") -> None:
        self.card_closing = card_closing

    def detect(self, doc: Document) -> bool:
        return doc.pages[0].lines[0].text == "SAMPLE BANK STATEMENT"

    def parse(self, doc: Document) -> list[ParsedAccount]:
        def t(amount: str, line: int, desc: str = "Coffee shop") -> Transaction:
            return Transaction(date(2026, 1, line), desc, D(amount), page=1, line=line)

        return [
            ParsedAccount(
                "checking",
                date(2026, 1, 1),
                date(2026, 1, 31),
                D("100.00"),
                D("91.00"),
                (t("-4.50", 1, "Transfer   to 123456789012\n ok"), t("-4.50", 2)),
                last_four="1111",
            ),
            ParsedAccount(
                "credit_card",
                date(2026, 1, 1),
                date(2026, 1, 31),
                D("0.00"),
                D(self.card_closing),
                (t("-40.00", 3),),
                last_four="2222",
            ),
        ]


@pytest.fixture
def fake_bank(monkeypatch):
    def install(parser=None):
        monkeypatch.setattr(banks, "PARSERS", [parser or FakeParser()])

    install()
    return install


def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"flamingo {__version__}"


def test_no_arguments_prints_help(capsys):
    assert main([]) == 0
    assert "usage: flamingo" in capsys.readouterr().out


def test_usage_error_is_64(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["parse"])
    assert exit_info.value.code == 64


def test_csv_needs_out(capsys, text_pdf):
    with pytest.raises(SystemExit) as exit_info:
        main(["parse", str(text_pdf), "--format", "csv"])
    assert exit_info.value.code == 64


def test_unsupported_bank(capsys, text_pdf):
    code, out, err = run(capsys, "parse", str(text_pdf))
    assert (code, out) == (2, "")
    assert err.strip() == "flamingo: sample.pdf: unsupported_bank"


def test_scan_is_no_text_layer(capsys, short_pdf):
    code, _, err = run(capsys, "parse", str(short_pdf))
    assert code == 2
    assert err.strip() == "flamingo: scan.pdf: no_text_layer"


def test_ambiguous_bank(capsys, monkeypatch, text_pdf):
    monkeypatch.setattr(banks, "PARSERS", [FakeParser(), FakeParser()])
    code, _, err = run(capsys, "parse", str(text_pdf))
    assert code == 2
    assert "ambiguous_bank" in err


def test_json_all_verified(capsys, fake_bank, text_pdf):
    code, out, err = run(capsys, "parse", str(text_pdf))
    assert code == 0
    assert "experimental" in err
    doc = json.loads(out)
    assert doc["bank"] == "Sample Bank" and doc["pages"] == 1 and doc["warnings"] == ["experimental_parser"]
    checking, card = doc["accounts"]
    assert checking["reconciliation"] == {
        "status": "verified",
        "computed_closing": "91.00",
        "delta": "0.00",
        "reason": None,
    }
    first = checking["transactions"][0]
    assert first["description"] == "Transfer to ************ ok"
    assert first["amount"] == "-4.50" and first["source"] == {"page": 1, "line": 1}
    assert len(first["id"]) == 16
    assert card["reconciliation"]["status"] == "verified"


def test_ids_stable_and_unique(capsys, fake_bank, text_pdf):
    ids = []
    for _ in range(2):
        _, out, _ = run(capsys, "parse", str(text_pdf))
        ids.append([t["id"] for a in json.loads(out)["accounts"] for t in a["transactions"]])
    assert ids[0] == ids[1] and len(set(ids[0])) == 3


def test_unverified_account_withheld_by_default(capsys, fake_bank, text_pdf):
    fake_bank(FakeParser(card_closing="99.00"))
    code, out, err = run(capsys, "parse", str(text_pdf))
    assert code == 1
    assert "credit_card failed (structural)" in err
    checking, card = json.loads(out)["accounts"]
    assert card["transactions"] is None and card["reconciliation"]["delta"] == "-59.00"
    assert len(checking["transactions"]) == 2

    code, out, _ = run(capsys, "parse", str(text_pdf), "--allow-unverified")
    assert code == 1
    assert len(json.loads(out)["accounts"][1]["transactions"]) == 1


def test_csv_one_file_per_account(capsys, fake_bank, text_pdf, tmp_path: Path):
    out_dir = tmp_path / "out"
    code, out, _ = run(capsys, "parse", str(text_pdf), "--format", "csv", "--out", str(out_dir))
    assert (code, out) == (0, "")
    assert sorted(p.name for p in out_dir.iterdir()) == ["sample-checking-1111.csv", "sample-credit_card-2222.csv"]
    rows = (out_dir / "sample-checking-1111.csv").read_text().splitlines()
    assert rows[0] == "date,payee,amount,period_end,id"
    assert rows[2].startswith("2026-01-02,Coffee shop,-4.50,2026-01-31,")


def test_csv_skips_unverified(capsys, fake_bank, text_pdf, tmp_path: Path):
    fake_bank(FakeParser(card_closing="99.00"))
    out_dir = tmp_path / "out"
    assert run(capsys, "parse", str(text_pdf), "--format", "csv", "--out", str(out_dir))[0] == 1
    assert [p.name for p in out_dir.iterdir()] == ["sample-checking-1111.csv"]


def test_json_out_dir_and_worst_exit_code(capsys, fake_bank, text_pdf, short_pdf, tmp_path: Path):
    out_dir = tmp_path / "out"
    code, out, _ = run(capsys, "parse", str(text_pdf), str(short_pdf), "--out", str(out_dir))
    assert (code, out) == (2, "")
    assert [p.name for p in out_dir.iterdir()] == ["sample.json"]


@pytest.mark.parametrize("method", ["detect", "parse"])
def test_bank_module_errors_never_show_statement_text(capsys, fake_bank, text_pdf, method):
    def boom(doc):
        raise ValueError("SECRET statement text")

    parser = FakeParser()
    setattr(parser, method, boom)
    fake_bank(parser)
    code, _, err = run(capsys, "parse", str(text_pdf))
    assert (code, err.strip()) == (2, "flamingo: sample.pdf: parser_error")
    with pytest.raises(NotParsed) as exc_info:
        parse_file(text_pdf)
    assert "SECRET" not in "".join(traceback.format_exception(exc_info.value))


def test_no_accounts_is_not_success(capsys, fake_bank, text_pdf):
    parser = FakeParser()
    parser.parse = lambda doc: []
    fake_bank(parser)
    code, out, err = run(capsys, "parse", str(text_pdf))
    assert (code, out, err.strip()) == (2, "", "flamingo: sample.pdf: parser_error")


def test_csv_same_type_without_last_four_keeps_both(capsys, fake_bank, text_pdf, tmp_path: Path):
    parser = FakeParser()
    checking = replace(parser.parse(None)[0], last_four=None)
    parser.parse = lambda doc: [checking, checking]
    fake_bank(parser)
    out_dir = tmp_path / "out"
    assert run(capsys, "parse", str(text_pdf), "--format", "csv", "--out", str(out_dir))[0] == 0
    assert sorted(p.name for p in out_dir.iterdir()) == ["sample-checking-2.csv", "sample-checking.csv"]


@pytest.mark.parametrize(("fmt", "count"), [("json", 2), ("csv", 4)])
def test_same_file_name_in_two_folders_keeps_both(capsys, fake_bank, text_pdf, tmp_path: Path, fmt, count):
    other = tmp_path / "other" / "SAMPLE.pdf"
    other.parent.mkdir()
    other.write_bytes(text_pdf.read_bytes())
    out_dir = tmp_path / "out"
    assert run(capsys, "parse", str(text_pdf), str(other), "--format", fmt, "--out", str(out_dir))[0] == 0
    assert len(list(out_dir.iterdir())) == count
