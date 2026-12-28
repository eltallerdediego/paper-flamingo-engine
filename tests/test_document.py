from pathlib import Path

import pytest

from paper_flamingo_engine.document import extract
from paper_flamingo_engine.errors import NotParsed


def test_extracts_lines_and_words(text_pdf: Path):
    doc = extract(text_pdf)
    assert len(doc.pages) == 1
    lines = doc.pages[0].lines
    assert lines[0].text == "SAMPLE BANK STATEMENT"
    assert len(lines) == 31
    assert [w.text for w in lines[1].words] == ["01/01", "Coffee", "shop", "number", "1", "4.50", "100.00"]
    assert lines[1].top < lines[2].top
    assert all(w.x0 < w.x1 for w in lines[1].words)


def test_short_text_is_no_text_layer(short_pdf: Path):
    with pytest.raises(NotParsed) as info:
        extract(short_pdf)
    assert info.value.reason == "no_text_layer"


def test_garbage_is_unreadable(tmp_path: Path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(NotParsed) as info:
        extract(bad)
    assert info.value.reason == "unreadable"
