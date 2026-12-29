"""Real statement -> shareable fixture: the Document with everything identifying replaced.

Works without a parser, because its main use is statements that fail to parse. Default-deny: only the phrases in
structural.py (never on a line that starts with a date) and an explicit set of symbols are kept. The rest is replaced
so that a reader, or CI, can tell from the fixture alone that it is fake: letters become x/X and digits become 0.
Money and dates must stay parseable, so they become random values of the same shape and dates shifted by whole months.
Zero amounts stay zero: they are placeholders, and a random amount there would break the arithmetic.

What a fixture still shows: layout, word lengths and letter case, how many digits an amount has, days of the month,
which amounts are zero and which are equal to each other (among dated lines, and among the rest). A person reviews every
fixture before it is shared.
"""

from __future__ import annotations

import calendar
import json
import random
import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path

from paper_flamingo_engine import banks
from paper_flamingo_engine.model import Document, Line, Page, ParsedAccount, Word
from paper_flamingo_engine.reconcile import reconcile
from paper_flamingo_engine.structural import PHRASES, WORDS

FORMAT = "paper-flamingo-fixture/1"

_SYMBOLS = frozenset(
    " !\"#$%&'()*+,-./:;<=>?@[]_{|}~\u00a9\u00ae\u2022\u2013\u2014\u2018\u2019\u201c\u201d\u2193\u29eb"
)
_OTHER = "?"  # stands in for any other symbol
_GRID = 5  # points; exact word widths can identify replaced text in a known font

_MONTHS = [m.lower() for m in calendar.month_name[1:]]
_MONTH = (
    "(?<![^\\W\\d_])(?:"
    + "|".join(form for m in _MONTHS for name in (m, m[:3]) for form in (name.capitalize(), name.upper()))
    + "|Sept|SEPT)(?![^\\W\\d_])"
)


def _phrase(text: str) -> str:
    return r"\s+".join(re.escape(part) for part in text.split())


_NUMERIC_DATE = (
    r"(?<![\d/.,$-])(?<!p\. )(?:0?[1-9]|1[0-2])/(?:(?:0?[1-9]|[12]\d|3[01])(?:/(?:20)?\d\d)?|20\d\d)(?![\d/]|[.,]\d)"
)
_NUMERIC_RANGE_END = (
    r"(?:(?<=/\d\d-)|(?<=/\d{4}-))(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|3[01])(?:/(?:20)?\d\d)?(?![\d/]|[.,]\d)"
)
_TEXT_DATE = rf"{_MONTH}(?:\.?\s+(?:20\d\d|(?:0?[1-9]|[12]\d|3[01])(?:,?\s+20\d\d)?)(?!\d|[.,/]\d))?"
# Complete enough to recognise when a word is printed right before it: "January 10, 2026throughFebruary 9, 2026"
_GLUED_DATE = rf"(?:{'|'.join(calendar.month_name[1:])}) (?:0?[1-9]|[12]\d|3[01]), 20\d\d(?!\d)"
# "May" is a full and a short name; another month on the line tells which
_FULL_MONTH = re.compile("|".join(m for m in calendar.month_name[1:] if m != "May"))
_MONEY = (
    r"(?<![\d.,/])(?:\$\s?)?(?:\d{1,3}(?:,\d{3})+|\d+)?\.\d\d(?![\d%]|[.,/-]\d)"
    r"|\$\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?!\d|[.,/]\d)"
)
_TOKEN = re.compile(
    # Phrases first: longest wins.
    "(?P<keep>(?<![^\\W\\d_])(?:(?i:"
    + "|".join(_phrase(p) for p in sorted(PHRASES, key=len, reverse=True))
    + ")|"
    + "|".join(WORDS)
    + ")(?![^\\W\\d_]))"
    rf"|(?P<date>{_NUMERIC_DATE}|{_NUMERIC_RANGE_END}|{_TEXT_DATE}|{_GLUED_DATE})"
    rf"|(?P<money>{_MONEY})"
    r"|(?P<digits>\d+)"
    rf"|(?P<letters>(?:(?!{_GLUED_DATE})[^\W\d_])+)"
    r"|(?P<symbol>.)",
    re.DOTALL,
)


_ROW = re.compile(rf"\s*(?:{_NUMERIC_DATE}|{_TEXT_DATE})")


class LeakFound(Exception):
    """Anonymized output failed a check. Carries places only, never text."""

    def __init__(self, places: list[tuple[int, int]]) -> None:
        super().__init__("leak_check_failed")
        self.places = places  # (page number, line index)


class ArithmeticNotKept(Exception):
    """The statement does not reconcile, or no replacement amounts of the same shape do."""


def anonymize(doc: Document, keep_arithmetic: bool = False) -> Document:
    """Replace everything identifying, or raise LeakFound.

    keep_arithmetic needs a statement that parses and reconciles; the fixture then does too. Subtotals that the parser
    does not read stay random.
    """
    replacer = _Replacer()
    if keep_arithmetic:
        replacer.balance(_verified(doc))
    result = replacer.document(doc)
    if keep_arithmetic:
        _verified(result)
    places = sorted(set(find_leaks(result)) | set(_unchanged(doc, result)))
    if places:
        raise LeakFound(places)
    return result


def _verified(doc: Document) -> list[ParsedAccount]:
    accounts = banks.detect(doc).parse(doc)
    if not accounts or any(reconcile(a).status != "verified" for a in accounts):
        raise ArithmeticNotKept
    return accounts


def find_leaks(doc: Document) -> list[tuple[int, int]]:
    """Places holding text the anonymizer would never write. Needs only the fixture, so CI runs it on every one.

    Money and dates cannot be told apart from real ones here; anonymize() compares those with the original.
    """
    return [
        (page.number, index)
        for page in doc.pages
        for index, line in enumerate(page.lines)
        if not all(_is_clean(text, _is_row(line)) for text in _texts(line, _words_match(line)))
    ]


def _words_match(line: Line) -> bool:
    return [w.text for w in line.words] == line.text.split()


def _texts(line: Line, words_match: bool) -> list[str]:
    """The strings to check: phrases and dates span words, so matching words are read as part of their line."""
    return [line.text] if words_match else [line.text, *(w.text for w in line.words)]


def _is_row(line: Line) -> bool:
    """Starts with a date, so probably a transaction: nothing is kept, a label there may be a merchant's name."""
    return _ROW.match(line.text) is not None


def _is_clean(text: str, row: bool) -> bool:
    for m in _TOKEN.finditer(text):
        kind, value = m.lastgroup, m.group()
        if kind == "keep" and row:
            return False
        if kind == "digits" and set(value) != {"0"}:
            return False
        if kind == "letters" and set(value) - {"x", "X"}:
            return False
        if kind == "symbol" and value not in _SYMBOLS:
            return False
    return True


def _unchanged(original: Document, result: Document) -> Iterator[tuple[int, int]]:
    """Places where a money or date value, other than zero, is the same as in the original."""
    for before, after in zip(original.pages, result.pages, strict=True):
        for index, (old, new) in enumerate(zip(before.lines, after.lines, strict=True)):
            match = _words_match(old)
            olds, news = _texts(old, match), _texts(new, match)
            for a, b in zip(olds, news, strict=True):
                a_values, b_values = _values(a), _values(b)
                if len(a_values) != len(b_values) or any(
                    x == y and re.search("[1-9]", x) for x, y in zip(a_values, b_values, strict=True)
                ):
                    yield before.number, index


def _values(text: str) -> list[str]:
    return [m.group() for m in _TOKEN.finditer(text) if m.lastgroup in ("date", "money")]


class _Replacer:
    """One per file: equal amounts stay equal, and every date moves by the same number of months."""

    def __init__(self) -> None:
        self._random = random.SystemRandom()
        self._months_back = self._random.choice([n for n in range(1, 36) if n % 12])  # 12 would keep MM/DD as it was
        # (on a dated line, has cents, digits). Dated lines are apart: a transaction equal to an amount that the bank
        # prints for everyone, such as a fee waiver's minimum, would give itself away.
        self._amounts: dict[tuple[bool, bool, int], int] = {}
        self._running: dict[tuple[int, int], int] = {}  # (page number, line index) -> running balance in cents

    def document(self, doc: Document) -> Document:
        return Document(
            pages=tuple(
                Page(
                    number=p.number,
                    lines=tuple(self._line(ln, self._running.get((p.number, i))) for i, ln in enumerate(p.lines)),
                )
                for p in doc.pages
            )
        )

    def balance(self, accounts: list[ParsedAccount]) -> None:
        """Choose amounts for which every account's closing balance and running balances are right."""
        for _ in range(1000):
            self._amounts, self._running = {}, {}
            if all(self._balance(a) for a in accounts):
                return
        raise ArithmeticNotKept

    def _balance(self, account: ParsedAccount) -> bool:
        if account.closing_balance is None or account.opening_balance is None:
            return False
        sign = -1 if account.type == "credit_card" else 1
        opening = self._replaced(account.opening_balance, row=False)
        total = sum(self._replaced(t.amount, row=True) for t in account.transactions)
        closing = opening + sign * total
        if not self._running_balances(account, opening, sign):
            return False
        old = int(account.closing_balance * 100)
        if (False, True, abs(old)) in self._amounts:  # also the opening balance
            return self._replaced(account.closing_balance, row=False) == closing
        if not _same_shape(old, closing):
            return not self._running and self._fit(account, sign, closing)
        self._amounts[False, True, abs(old)] = abs(closing)
        return True

    def _fit(self, account: ParsedAccount, sign: int, closing: int) -> bool:
        """Change one transaction so that a small closing balance, such as $0.00, keeps its shape."""
        sizes = [abs(t.amount) for t in account.transactions]
        once = [t.amount for t in account.transactions if sizes.count(abs(t.amount)) == 1]
        if not once:
            return False
        amount = max(once, key=abs)
        old = int(account.closing_balance * 100)
        target = self._amount(abs(old)) * (-1 if old < 0 else 1)
        new = self._replaced(amount, row=True) + sign * (target - closing)
        if not _same_shape(int(amount * 100), new):
            return False
        self._amounts[True, True, int(abs(amount) * 100)] = abs(new)
        self._amounts[False, True, abs(old)] = abs(target)
        return True

    def _running_balances(self, account: ParsedAccount, opening: int, sign: int) -> bool:
        """Set per line, not per amount: two equal balances need not stay equal."""
        rows = account.transactions
        first = next((t for t in rows if t.balance is not None), None)
        if first is None:
            return True
        if rows[0] is first and first.balance != account.opening_balance + sign * first.amount:
            rows = rows[::-1]  # newest first
        balance = opening
        for t in rows:
            balance += sign * self._replaced(t.amount, row=True)
            if t.balance is not None:
                if not _same_shape(int(t.balance * 100), balance):
                    return False
                self._running[t.page, t.line] = abs(balance)
        return True

    def _replaced(self, amount: Decimal, row: bool) -> int:
        """The replacement for an amount, in cents."""
        cents = int(amount * 100)
        key = (row, True, abs(cents))
        if key not in self._amounts:
            self._amounts[key] = self._amount(abs(cents))
        return self._amounts[key] if cents >= 0 else -self._amounts[key]

    def _line(self, line: Line, running: int | None) -> Line:
        row = _is_row(line)
        text = self._text(line.text, row)
        if running is not None:  # the last amount on the line
            *_, last = (m for m in _TOKEN.finditer(text) if m.lastgroup == "money")
            text = text[: last.start()] + _fill(last.group(), running) + text[last.end() :]
        # Multi-word phrases and dates are only recognised in the full line, so words take their part of its result.
        if _words_match(line):
            words = text.split()
        else:
            words = [self._text(w.text, row) for w in line.words]
        return Line(
            text=text,
            top=round(line.top, 1),
            words=tuple(
                Word(text=new, x0=_snap(old.x0), x1=_snap(old.x1)) for new, old in zip(words, line.words, strict=True)
            ),
        )

    def _text(self, text: str, row: bool) -> str:
        return _TOKEN.sub(lambda m: self._token(m, row), text)

    def _token(self, m: re.Match[str], row: bool) -> str:
        value = m.group()
        match m.lastgroup:
            case "keep":
                return "".join(_blank(c) for c in value) if row else value
            case "date":
                return self._date(value, may_is_full=_FULL_MONTH.search(m.string) is not None)
            case "money":
                return self._money(value, row)
            case _:
                return "".join(_blank(c) for c in value)

    def _money(self, value: str, row: bool) -> str:
        digits = re.sub(r"\D", "", value)
        key = (row, "." in value, int(digits))  # $35 and $0.35 are different amounts
        if key not in self._amounts:
            self._amounts[key] = self._amount(key[2])
        return _fill(value, self._amounts[key])

    def _amount(self, old: int) -> int:
        """Another number with as many digits; 0 stays 0."""
        if old == 0:
            return 0
        size = 10 ** (len(str(old)) - 1)
        while (new := self._random.randrange(size, size * 10)) == old:
            pass
        return new

    def _date(self, value: str, may_is_full: bool) -> str:
        if value[0].isdigit():
            return _shift_numeric(value, self._shift)
        return _shift_text(value, self._shift, may_is_full)

    def _shift(self, year: int | None, month: int, day: int | None) -> tuple[int | None, int, int | None]:
        months = (year or 0) * 12 + month - 1 - self._months_back
        new_month = months % 12 + 1
        new_year = months // 12 if year else None
        if day is not None:
            day = min(day, calendar.monthrange(new_year or 2023, new_month)[1])  # 2023: not a leap year
        return new_year, new_month, day


_Shift = Callable[[int | None, int, int | None], tuple[int | None, int, int | None]]


def _shift_numeric(value: str, shift: _Shift) -> str:
    parts = value.split("/")
    if len(parts) == 2 and len(parts[1]) == 4:  # MM/YYYY
        year, month, _ = shift(int(parts[1]), int(parts[0]), None)
        return f"{_like(month, parts[0])}/{year}"
    year = 2000 + int(parts[2][-2:]) if len(parts) == 3 else None
    year, month, day = shift(year, int(parts[0]), int(parts[1]))
    new = [_like(month, parts[0]), _like(day, parts[1])]
    if len(parts) == 3:
        new.append(str(year)[-len(parts[2]) :])
    return "/".join(new)


def _shift_text(value: str, shift: _Shift, may_is_full: bool) -> str:
    name = re.match(r"[A-Za-z]+", value).group()
    numbers = re.findall(r"\d+", value)
    year = next((int(n) for n in numbers if len(n) == 4), None)
    day = next((int(n) for n in numbers if len(n) < 4), None)
    new_year, new_month, new_day = shift(year, _MONTHS.index(_full_month(name)) + 1, day)
    full = _MONTHS[new_month - 1]
    new_name = full if len(name) > 4 or name.lower() in _MONTHS and (name.lower() != "may" or may_is_full) else full[:3]
    new_name = new_name.upper() if name.isupper() else new_name.capitalize()
    rest = re.sub(r"\d+", lambda m: str(new_year) if len(m.group()) == 4 else _like(new_day, m.group()), value)
    return new_name + rest[len(name) :]


def _fill(value: str, number: int) -> str:
    """The number in the shape of value."""
    digits = iter(str(number).zfill(len(re.sub(r"\D", "", value))))
    return re.sub(r"\d", lambda _: next(digits), value)


def _same_shape(old: int, new: int) -> bool:
    """As many digits and the same sign, but another amount."""
    return new not in (0, old) and len(str(abs(new))) == len(str(abs(old))) and (new < 0) == (old < 0)


def _blank(char: str) -> str:
    if char in _SYMBOLS:
        return char
    if re.match(r"\d", char):
        return "0"
    if re.match(r"\w", char):
        return "X" if char.isupper() else "x"
    return " " if char.isspace() else _OTHER


def _full_month(name: str) -> str:
    return next(m for m in _MONTHS if m.startswith(name[:3].lower()))


def _like(number: int | None, old: str) -> str:
    """Zero-padded when the original was."""
    return str(number).zfill(2 if old.startswith("0") or len(old) == 2 else 1)


def _snap(x: float) -> int:
    return round(x / _GRID) * _GRID


def dump_fixture(doc: Document) -> str:
    """JSON with one line of the statement per row, so that a reviewer can read it and diffs stay small."""
    pages = []
    for page in doc.pages:
        rows = ",\n".join(
            "    "
            + json.dumps(
                {"text": ln.text, "top": ln.top, "words": [[w.text, w.x0, w.x1] for w in ln.words]}, ensure_ascii=False
            )
            for ln in page.lines
        )
        pages.append(f'  {{"number": {page.number}, "lines": [\n{rows}\n  ]}}')
    return f'{{"format": "{FORMAT}", "pages": [\n' + ",\n".join(pages) + "\n]}\n"


def load_fixture(path: Path) -> Document:
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    doc = Document(
        pages=tuple(
            Page(
                number=int(p["number"]),
                lines=tuple(
                    Line(
                        text=ln["text"],
                        top=float(ln["top"]),
                        words=tuple(Word(t, int(x0), int(x1)) for t, x0, x1 in ln["words"]),
                    )
                    for ln in p["lines"]
                ),
            )
            for p in data["pages"]
        )
    )
    if dump_fixture(doc) != text:  # extra fields would escape find_leaks
        raise ValueError("not a fixture written by flamingo anonymize")
    return doc
