# paper-flamingo-engine

Local-first parser for US bank statement PDFs. Every account is checked against the statement's own balances.

> **Status: early development.** `main` parses American Express credit cards, Bank of America checking, savings and credit cards, and Chase checking and credit cards; every other text PDF reports `unsupported_bank`. The PyPI release (0.0.1) only installs the `flamingo` command.

## Supported banks
| Bank | Accounts | Status |
|---|---|---|
| American Express | credit card | stable: checked on 9 real statements, 435 transactions |
| Bank of America | checking + savings (combined statement) | stable: checked on 10 real combined statements, 201 transactions (183 checking, 18 savings) |
| Bank of America | credit card | experimental: checked on 4 real statements, 26 transactions |
| Chase | checking | experimental: checked on 2 real statements, 12 transactions |
| Chase | credit card | experimental: checked on 1 real statement, 22 transactions |

Citi, Ally and Capital One are next.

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
| 2 | a file was not parsed: `no_text_layer`, `unsupported_bank`, `ambiguous_bank`, `unreadable` or `parser_error`; or `anonymize` refused to write: `leak_check_failed`, `arithmetic_not_kept` or `anonymizer_error` |
| 64 | usage error |

Amounts are strings with exact cents. Negative lowers a deposit balance or adds card debt.

## Reporting a statement that doesn't parse
```bash
flamingo anonymize statement.pdf --out fixture.json
```

This writes the statement's layout with its contents replaced, for any bank, whether or not it parses:

- Letters become `x` and digits become `0`, except in labels that banks print on every statement ("New Balance", "Payment Due Date"). On lines that start with a date, such as transactions, nothing is kept.
- Amounts become random amounts of the same shape; `$0.00` stays. All dates move by the same number of months.
- With `--keep-arithmetic`, the balances still add up, running balances included. This needs a statement that already parses and reconciles.
- If the built-in checks find anything else left over, nothing is written.

A fixture still shows word lengths, days of the month, how many digits each amount has, and which amounts are zero or equal. Read all of it before you share it; see [CONTRIBUTING.md](CONTRIBUTING.md).

Fixtures prove that a parser reads a real layout. Parsing of real PDFs is checked privately by the maintainer, because those files can't be published.

## Privacy
Statements are read locally and nothing leaves your machine. Never share real statements in issues or pull requests; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Origin
This is the open-source statement engine behind [Paper Flamingo](https://paperflamingo.com), a personal finance app. Only the engine is open source.

## License
[Apache License 2.0](LICENSE)
