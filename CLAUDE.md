# CLAUDE.md

Public, open-source repo. Local-first Python package that parses US bank statement PDFs and reconciles each account against the statement's own balances.

## Hard rules
- **No real statement data, ever:** no PDFs, extracted text, amounts, dates, names or account numbers from real statements in commits, PRs, issues, test output or logs. `*.pdf` is git-ignored; tests use synthetic data only.
- Errors and logs never include extracted text or exception messages that could quote PDF content.
- Money is `decimal.Decimal`, never float.
- Branch + PR for every change; never push to `main`; never merge without the owner's approval.

## Commands
- `uv sync`, `uv run pytest`, `uv run ruff check`, `uv run ruff format --check`, `uv build`

## Context
- v0.1 design and real-statement parity checks live in the private Paper Flamingo repo (`docs/roadmap/oss-engine-v0.1-design.md`, `scripts/`).
- PDF text via pdfplumber, pinned exactly.
