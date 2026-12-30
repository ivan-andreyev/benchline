# Benchline

An experiment queue for a lab where agents propose runs and people approve them. Every sample keeps
its full history, from preparation to result.

**Status:** early. The development harness is in place, the first slice is next. See the
[plan](docs/PLANS/001-first-slice.md).

## How it is built

Most of the code is written with coding agents, so the checks come first:

- **One gate.** `scripts/check.py` runs format, lint, types, tests and a migration check. People,
  agents and CI use the same command.
- **The gate is tested.** Tests edit a merged migration and expect red.
- **Agents get the result early.** A Stop hook runs the gate when an agent tries to finish. CI
  remains the boundary, because local hooks can be bypassed.
- **Invariants are written down.** [CLAUDE.md](CLAUDE.md) lists the rules the system must hold, and
  a reviewer agent looks for ways to break them.

## Run it

Needs [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run python scripts/check.py
uv run uvicorn benchline.app:app --app-dir src --reload
```

All data in this repository is synthetic.

## License

[MIT](LICENSE)
