"""PDF -> Document, via pdfplumber's line extraction."""

from __future__ import annotations

from pathlib import Path

import pdfplumber

from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.model import Document, Line, Page, Word

MIN_TEXT_CHARS = 1000  # below this the PDF is treated as a scan


def extract(path: Path) -> Document:
    try:
        with pdfplumber.open(path) as pdf:
            pages = tuple(_page(number, page) for number, page in enumerate(pdf.pages, 1))
    except Exception:  # noqa: BLE001 - any library failure means unreadable; message may quote content
        raise NotParsed("unreadable") from None
    if sum(len(line.text) for page in pages for line in page.lines) < MIN_TEXT_CHARS:
        raise NotParsed("no_text_layer")
    return Document(pages=pages)


def _page(number: int, page: pdfplumber.page.Page) -> Page:
    page = page.dedupe_chars()
    raw_lines = page.extract_text_lines(strip=True, return_chars=False)
    buckets: list[list[Word]] = [[] for _ in raw_lines]
    for w in page.extract_words():
        middle = (w["top"] + w["bottom"]) / 2
        for i, ln in enumerate(raw_lines):
            if ln["top"] <= middle <= ln["bottom"] and ln["x0"] <= w["x0"] < ln["x1"]:
                buckets[i].append(Word(text=w["text"], x0=w["x0"], x1=w["x1"]))
                break
    lines = tuple(
        Line(text=ln["text"], top=ln["top"], words=tuple(sorted(words, key=lambda w: w.x0)))
        for ln, words in zip(raw_lines, buckets, strict=True)
    )
    return Page(number=number, lines=lines)
