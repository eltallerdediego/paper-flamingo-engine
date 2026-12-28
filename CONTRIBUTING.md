# Contributing

Thanks for helping. This project reads bank statements, so one rule comes before everything else.

## Never share real statement data
Do not add, attach or paste real bank statements, or any text, numbers or screenshots taken from them, anywhere in this project: commits, pull requests, issues, discussions or test fixtures. This includes "redacted" copies; removing a name rarely removes everything that identifies a person. Git history keeps files even after they are deleted.

`*.pdf` is git-ignored for this reason. Tests generate their own synthetic PDFs.

The one exception is a fixture written by `flamingo anonymize`, which replaces the contents and keeps the layout.

To report a statement the engine can't read:
1. Run `flamingo anonymize statement.pdf --out fixture.json`.
2. Read the whole file. If you recognize anything (a name, a place, an amount), don't share it; open an issue that says what kind of text survived, without quoting it.
3. Open an issue with the bank, the account type, what went wrong and the fixture.

Don't edit a fixture by hand. The maintainer reviews every fixture before it is committed to `tests/fixtures/`, and CI checks each one for leftover text.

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
- Add or update tests with synthetic data or reviewed fixtures only.
- CI must pass on Python 3.11, 3.12 and 3.13.
