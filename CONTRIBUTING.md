# Contributing to SaqrDir

Thanks for helping! Bug reports, docs fixes, wordlist improvements and code are all welcome.

## Ground rules

- SaqrDir is for **authorized** testing. Contributions that mainly exist to evade detection,
  bypass rate limits on other people's systems, or hide the tool's identity will be declined.
- Keep it **polite by default**. New features must not weaken the default rate limit or the
  disclaimer.
- Tests must **never hit the real internet**. Use [`respx`](https://lundberg.github.io/respx/)
  to mock HTTP, or the local `127.0.0.1` server in `tests/test_integration.py`.

## Development setup

```bash
git clone https://github.com/h76san/saqrdir.git
cd saqrdir
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Before opening a pull request

```bash
ruff check src tests
ruff format src tests
mypy                 # strict mode
pytest               # must stay above 80% coverage
```

CI runs the same checks on Python 3.10, 3.11 and 3.12 (plus Windows and macOS on 3.12).

## Style

- Full type hints. `mypy --strict` must pass.
- Small, focused modules. The engine talks to the UI only through the `Reporter` protocol.
- User-facing text goes through `rich` `Text` objects, never raw markup built from server data.
  This avoids markup and escape-sequence injection from hostile responses.
- Add an entry to `CHANGELOG.md` under **Unreleased**.

## Commit messages

Use short, imperative subjects (`Add --filter-lines flag`, `Fix recursion on 308 redirects`).
Reference issues where relevant (`Fixes #12`).

## Wordlists

`wordlists/common.txt` is meant to stay small (a few hundred entries) and generic. Larger or
technology-specific lists belong in their own files or in projects such as SecLists.
