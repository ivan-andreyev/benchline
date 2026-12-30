"""The gate. Developers, agents and CI all run this one command."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = "migrations"


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)


def migration_problems(root: Path, base: str | None) -> list[str]:
    """Migrations that already exist on the base branch may not be edited, renamed or deleted.

    `base` comes from CI. If CI names a base we cannot resolve, the gate fails instead of skipping.
    """
    if base and set(base) == {"0"}:  # GitHub sends an all-zero SHA for the first push of a branch
        return []
    ref = base or "origin/main"
    if git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode:
        return [f"cannot resolve base {ref}"] if base else []
    fork = git(root, "merge-base", ref, "HEAD")
    if fork.returncode:
        return [f"no common history with {ref}"]
    diff = git(
        root,
        "diff",
        "--no-renames",
        "--name-status",
        "--diff-filter=a",  # everything except added files
        fork.stdout.strip(),
        "--",
        MIGRATIONS,
    )
    if diff.returncode:
        return [diff.stderr.strip()]
    return [f"already merged, add a new migration instead: {x}" for x in diff.stdout.splitlines()]


def main() -> int:
    tools = {
        "format": ["ruff", "format", "--check", "."],
        "lint": ["ruff", "check", "."],
        "types": ["mypy"],
        "tests": ["pytest", "-q"],
    }
    failed = []
    for name, command in tools.items():
        run = subprocess.run(
            [sys.executable, "-m", *command],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
        )
        print(f"{'FAIL' if run.returncode else 'ok  '} {name}", flush=True)
        if run.returncode:
            failed.append(name)
            print(run.stdout)

    problems = migration_problems(ROOT, os.environ.get("GATE_BASE") or None)
    print(f"{'FAIL' if problems else 'ok  '} migrations")
    for problem in problems:
        print(f"  {problem}")
    if problems:
        failed.append("migrations")

    print(f"gate: red ({', '.join(failed)})" if failed else "gate: green")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
