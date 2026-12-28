"""Command-line entry point: `flamingo`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from paper_flamingo_engine import __version__
from paper_flamingo_engine.anonymize import ArithmeticNotKept, LeakFound, anonymize, dump_fixture
from paper_flamingo_engine.document import extract
from paper_flamingo_engine.engine import parse_file
from paper_flamingo_engine.errors import NotParsed
from paper_flamingo_engine.output import csv_name, to_csv, to_dict

EXIT_VERIFIED, EXIT_UNVERIFIED, EXIT_NOT_PARSED, EXIT_USAGE = 0, 1, 2, 64


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # usage errors exit 64 (EX_USAGE), not argparse's 2
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="flamingo",
        description="Parse US bank statement PDFs and check every account against its own balances.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", parser_class=_Parser)
    p = sub.add_parser("parse", help="parse statements to JSON or CSV")
    p.add_argument("files", nargs="+", type=Path, metavar="FILE")
    p.add_argument("--format", choices=["json", "csv"], default="json")
    p.add_argument("--out", type=Path, metavar="DIR", help="write files here instead of stdout (required for csv)")
    p.add_argument("--allow-unverified", action="store_true", help="also write accounts that did not reconcile")
    a = sub.add_parser("anonymize", help="turn a statement into a fixture that can be shared after review")
    a.add_argument("file", type=Path, metavar="FILE")
    a.add_argument("--out", type=Path, required=True, metavar="FIXTURE.json")
    a.add_argument(
        "--keep-arithmetic",
        action="store_true",
        help="keep the balances consistent (only for statements that already parse and reconcile)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_VERIFIED
    if args.command == "anonymize":
        if args.out.suffix.lower() != ".json":
            parser.error("anonymize --out must end in .json")  # never overwrite a statement
        return _anonymize(args)
    if args.format == "csv" and args.out is None:
        parser.error("--format csv needs --out DIR (one CSV per account)")
    return _parse(args)


def _parse(args: argparse.Namespace) -> int:
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    code = EXIT_VERIFIED
    used: set[str] = set()
    for path in args.files:
        try:
            statement = parse_file(path)
        except NotParsed as exc:
            print(f"flamingo: {path.name}: {exc.reason}", file=sys.stderr)
            code = max(code, EXIT_NOT_PARSED)
            continue

        if "experimental_parser" in statement.warnings:
            print(f"flamingo: {path.name}: {statement.bank} support is experimental", file=sys.stderr)
        for account in statement.accounts:
            r = account.reconciliation
            if r.status != "verified":
                code = max(code, EXIT_UNVERIFIED)
                print(f"flamingo: {path.name}: {account.parsed.type} {r.status} ({r.reason})", file=sys.stderr)

        if args.format == "csv":
            for account in statement.accounts:
                name = _unique(csv_name(path.stem, account), used)
                if account.reconciliation.status == "verified" or args.allow_unverified:
                    (args.out / name).write_text(to_csv(account), encoding="utf-8")
            continue
        text = json.dumps(to_dict(statement, args.allow_unverified), indent=None if args.out is None else 2)
        if args.out:
            (args.out / _unique(f"{path.stem}.json", used)).write_text(text + "\n", encoding="utf-8")
        else:
            print(text)
    return code


def _anonymize(args: argparse.Namespace) -> int:
    name = args.file.name
    try:
        fixture = anonymize(extract(args.file), args.keep_arithmetic)
    except NotParsed as exc:
        print(f"flamingo: {name}: {exc.reason}", file=sys.stderr)
        return EXIT_NOT_PARSED
    except ArithmeticNotKept:
        print(f"flamingo: {name}: arithmetic_not_kept, nothing written", file=sys.stderr)
        return EXIT_NOT_PARSED
    except LeakFound as exc:
        where = ", ".join(f"page {page} line {line}" for page, line in exc.places)
        print(f"flamingo: {name}: leak_check_failed, nothing written ({where})", file=sys.stderr)
        return EXIT_NOT_PARSED
    except Exception:  # noqa: BLE001 - the message or traceback could quote statement text
        print(f"flamingo: {name}: anonymizer_error, nothing written", file=sys.stderr)
        return EXIT_NOT_PARSED
    args.out.write_text(dump_fixture(fixture), encoding="utf-8")
    print(f"flamingo: wrote {args.out}. Read all of it before you share it.", file=sys.stderr)
    return EXIT_VERIFIED


def _unique(name: str, used: set[str]) -> str:
    """Add -2, -3... when this run already produced the name. Case-insensitive, like macOS and Windows disks."""
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, n = name, 1
    while candidate.lower() in used:
        n += 1
        candidate = f"{stem}-{n}{suffix}"
    used.add(candidate.lower())
    return candidate
