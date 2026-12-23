# Contributing

Thanks for helping. This project reads bank statements, so one rule comes before everything else.

## Never share real statement data
Do not add, attach or paste real bank statements, or any text, numbers or screenshots taken from them, anywhere in this project: commits, pull requests, issues, discussions or test fixtures. This includes "redacted" copies; removing a name rarely removes everything that identifies a person. Git history keeps files even after they are deleted.

`*.pdf` is git-ignored for this reason. Tests generate their own synthetic PDFs.

To report a statement the engine can't read, describe the bank, account type and what went wrong. An anonymizer that turns a statement into a shareable fixture is planned; until it exists, please don't share the file.

## Development
Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+.

```bash
uv sync
uv run pytest
uv run ruff check
uv run ruff format --check
```

## Pull requests
- One bank or one feature per pull request.
- Add or update tests with synthetic data only.
- CI must pass on Python 3.11, 3.12 and 3.13.
