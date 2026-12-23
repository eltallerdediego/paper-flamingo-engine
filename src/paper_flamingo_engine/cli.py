"""Command-line entry point: `flamingo`."""

from __future__ import annotations

import argparse

from paper_flamingo_engine import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="flamingo",
        description="Parse US bank statement PDFs and check every account against its own balances.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.parse_args(argv)
    parser.print_help()
    return 0
