# Benchline

An experiment queue for a lab. Agents propose runs, a person approves them, and every sample keeps
its full history. Python, FastAPI, PostgreSQL, React.

## Commands

- `uv sync`: install
- `docker compose up -d --wait`: start PostgreSQL, the tests need it
- `uv run python -m benchline.db`: apply migrations (with `PYTHONPATH=src`)
- `uv run python scripts/check.py`: the gate (format, lint, types, tests, migrations)
- `uv run uvicorn benchline.app:app --app-dir src --reload`: run the API

A change is done when the gate is green. CI runs the same command. The Stop hook runs it too, but
hooks only give fast feedback: CI is the boundary.

## Invariants

These hold no matter which client, agent or bug is calling. Enforce them in the database first, in
code only when the database cannot express them. Each one needs a test that tries to break it.

1. A run cannot start without an approval, and only a person can approve.
2. An approval covers one exact revision of a run. A changed run needs a new approval.
3. Two runs never hold the same instrument at the same time.
4. Sample history is append-only. A correction is a new event that points to the old one.
5. Every result points to one run and one sample.
6. Repeating a request with the same idempotency key changes nothing.

## Rules

- Write the failing test first. For a bug, reproduce it in a test before touching the code.
- Never edit, rename or delete a merged migration. Add a new one.
- Never make the gate pass by weakening it: no skipped tests, no blanket `ignore`, no looser config.
- Synthetic data only. No real lab, company or personal data in code, fixtures or commits.
- Delete what nobody uses. No abstraction until there is a second caller.
- Changes to the schema, run lifecycle, approvals or agent API go through the `invariant-reviewer`
  agent before merge.
- Plans live in `docs/PLANS/`. Update the checkbox in the same commit as the work.
