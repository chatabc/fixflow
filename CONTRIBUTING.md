# Contributing to FixFlow

Thanks for contributing.

## Scope

FixFlow is intentionally narrow. Changes are most useful when they improve one of these areas:

- issue or webhook ingestion
- repository source resolution
- review and approval flow
- deterministic planning, patching, and validation
- publication readiness, auditability, and reviewer experience

If a change expands the scope, document the tradeoff first in `docs/`.

## Development Setup

Use Python `3.12`.

Run the test suite before opening a pull request:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -t .
```

Useful demo flows:

```powershell
$env:PYTHONPATH = "src"
python -m fixflow demo samples/issues/sql_injection.json
python -m fixflow demo samples/issues/dependency_upgrade.json
```

## Pull Request Expectations

- keep changes focused
- add or update tests for behavior changes
- update `README.md` or `docs/` when user-facing behavior changes
- avoid checking in local `.fixflow/` state or `.tmp*` artifacts
- explain tradeoffs clearly when changing workflow state, audit semantics, or publication policy

## Review Notes

PRs are easier to review when they include:

- the user-visible outcome
- the main files changed
- validation performed
- any follow-up work intentionally deferred
