# Benchline

An experiment queue for a lab where agents propose runs and people approve them. Every sample keeps
its full history, from preparation to result.

**Status:** early. The harness and the database schema are in place, the API is next. See the
[plan](docs/PLANS/001-first-slice.md).

## How it is built

Most of the code is written with coding agents, so the checks come first:

- **One gate.** `scripts/check.py` runs format, lint, types, tests and a migration check. People,
  agents and CI use the same command.
- **The gate is tested.** Tests edit a merged migration and expect red.
- **Agents get the result early.** A Stop hook runs the gate when an agent tries to finish. CI
  remains the boundary, because local hooks can be bypassed.
- **Invariants live in the database.** [CLAUDE.md](CLAUDE.md) lists the rules the system must hold.
  The [schema](migrations) enforces them with constraints and triggers, and the
  [tests](tests/test_invariants.py) attack each rule with plain SQL. The database cannot tell who
  is behind a connection: proving that a caller is a person is the job of the API, which does not
  exist yet.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```
uv sync
docker compose up -d --wait
uv run python scripts/check.py
uv run uvicorn benchline.app:app --app-dir src --reload
```

All data in this repository is synthetic.

## License

[MIT](LICENSE)
