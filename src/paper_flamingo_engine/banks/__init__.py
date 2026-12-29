"""Bank parsers and detection. One module per bank; register it in PARSERS."""

from __future__ import annotations

from typing import Literal, Protocol

from paper_flamingo_engine.banks.amex import Amex
from paper_flamingo_engine.banks.bofa import BofACard, BofADeposit
from paper_flamingo_engine.banks.chase import ChaseCard, ChaseChecking
from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.model import Document, ParsedAccount


class Parser(Protocol):
    bank: str
    account_types: tuple[str, ...]
    status: Literal["stable", "experimental"]

    def detect(self, doc: Document) -> bool: ...

    def parse(self, doc: Document) -> list[ParsedAccount]: ...


PARSERS: list[Parser] = [Amex(), BofADeposit(), BofACard(), ChaseChecking(), ChaseCard()]


def detect(doc: Document) -> Parser:
    matches = [p for p in PARSERS if p.detect(doc)]
    if not matches:
        raise NotParsed("unsupported_bank")
    if len(matches) > 1:
        raise NotParsed("ambiguous_bank")
    return matches[0]
