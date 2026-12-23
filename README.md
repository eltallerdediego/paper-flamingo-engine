# paper-flamingo-engine

Local-first parser for US bank statement PDFs. Every account is checked against the statement's own balances.

> **Status: planning.** Nothing parses yet. This release only installs the `flamingo` command.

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

## Privacy
Statements are read locally and nothing leaves your machine. Never share real statements in issues or pull requests; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Origin
This is the open-source statement engine behind [Paper Flamingo](https://paperflamingo.com), a personal finance app. Only the engine is open source.

## License
[Apache License 2.0](LICENSE)
