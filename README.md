# paper-flamingo-engine

Local-first parser for US bank statement PDFs. Every account is checked against the statement's own balances.

> **Status: early development.** Nothing parses yet: the core (extraction, reconciliation, CLI, JSON/CSV output) is on `main`, but no bank parser is, so every text PDF reports `unsupported_bank`. The PyPI release (0.0.1) only installs the `flamingo` command.

## What it will do
- Read text-based PDF statements from major US banks and credit cards on your own computer. No network calls, no uploads.
- Extract each account's transactions and check them against the statement's printed opening and closing balances, to the cent.
- Refuse to guess: unsupported banks, scanned PDFs and statements whose balances don't reconcile are reported, not silently imported.
- Write JSON or CSV (one CSV per account, ready for [Actual Budget](https://actualbudget.org) or a spreadsheet).

## Install
```bash
pip install paper-flamingo-engine
flamingo --version
```

## Usage (on `main`, not yet on PyPI)
```bash
flamingo parse statement.pdf                          # JSON to stdout, one object per line
flamingo parse *.pdf --out parsed/                    # one JSON file per statement
flamingo parse statement.pdf --format csv --out csv/  # one CSV per account
```

Accounts that don't reconcile are listed with a reason but their transactions are left out. Add `--allow-unverified` to include them.

| Exit code | Meaning |
|---|---|
| 0 | every account verified |
| 1 | at least one account failed or could not be verified |
| 2 | a file was not parsed: `no_text_layer`, `unsupported_bank`, `ambiguous_bank`, `unreadable` or `parser_error` |
| 64 | usage error |

Amounts are strings with exact cents. Negative lowers a deposit balance or adds card debt.

## Privacy
Statements are read locally and nothing leaves your machine. Never share real statements in issues or pull requests; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Origin
This is the open-source statement engine behind [Paper Flamingo](https://paperflamingo.com), a personal finance app. Only the engine is open source.

## License
[Apache License 2.0](LICENSE)
