# Contributing

Thanks for your interest in improving medlit-tools!

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

The tests use fixture files in `tests/fixtures/` and a fake transport, so they run **offline** and never
call NCBI.

## Guidelines

- Keep the runtime dependency-free (Python standard library only) and compatible with Python 3.10+.
- Add type hints and a test for every change in behavior.
- Keep the scope focused on generic literature tooling. **Never commit patient data, clinical case
  content, API keys or personal contact details.**
- Be kind to NCBI: don't add features that hammer the E-utilities.

## Pull requests

1. Fork the repository and create a branch for your change.
2. Make the change and add or update tests.
3. Run `pytest` and make sure everything passes.
4. Open a pull request describing what changed and why.
