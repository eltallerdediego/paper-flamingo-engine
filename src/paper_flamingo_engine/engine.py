"""PDF file -> reconciled Statement."""

from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from pathlib import Path

from paper_flamingo_engine import __version__, banks
from paper_flamingo_engine.document import extract
from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.model import Account, ParsedAccount, Statement
from paper_flamingo_engine.reconcile import reconcile

_LONG_DIGITS = re.compile(r"\d{6,}")
_SPACES = re.compile(r"\s+")


def parse_file(path: Path) -> Statement:
    try:
        data = path.read_bytes()
    except OSError:
        raise NotParsed("unreadable") from None
    sha = hashlib.sha256(data).hexdigest()
    doc = extract(path)
    try:
        parser = banks.detect(doc)
        parsed = [_finish(p, sha, i) for i, p in enumerate(parser.parse(doc))]
        accounts = tuple(Account(parsed=p, reconciliation=reconcile(p)) for p in parsed)
    except NotParsed:
        raise
    except Exception:  # noqa: BLE001 - a parser bug is reported by code, never by message
        raise NotParsed("parser_error") from None  # hide the cause: tracebacks could quote statement text
    if not accounts:
        raise NotParsed("parser_error")  # nothing to verify must not read as verified
    warnings = ("experimental_parser",) if parser.status == "experimental" else ()
    return Statement(
        engine_version=__version__,
        file=path.name,
        source_sha256=sha,
        pages=len(doc.pages),
        bank=parser.bank,
        accounts=accounts,
        warnings=warnings,
    )


def clean_description(text: str) -> str:
    """One line, whitespace collapsed, digit runs of 6+ masked (no consumer needs a full account number)."""
    return _LONG_DIGITS.sub(lambda m: "*" * len(m.group()), _SPACES.sub(" ", text).strip())


def _finish(account: ParsedAccount, sha: str, index: int) -> ParsedAccount:
    txns = tuple(
        replace(
            t,
            description=clean_description(t.description),
            id=hashlib.sha256(f"{sha}|{index}|{t.page}|{t.line}".encode()).hexdigest()[:16],
        )
        for t in account.transactions
    )
    return replace(account, transactions=txns)
