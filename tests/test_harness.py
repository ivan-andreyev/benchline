"""The gate has to be able to go red, otherwise green means nothing."""

import json
import subprocess
from pathlib import Path

import pytest

from check import migration_problems
from stop_gate import decide


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    isolated = ["-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    run = subprocess.run(
        ["git", *identity, *isolated, *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return run.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "migrations").mkdir()
    (tmp_path / "migrations" / "0001_init.sql").write_text("create table sample ();\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def test_new_migration_is_allowed(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    (repo / "migrations" / "0002_more.sql").write_text("select 1;\n")
    git(repo, "add", ".")
    assert migration_problems(repo, base) == []


def test_edited_migration_is_red_before_and_after_commit(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    (repo / "migrations" / "0001_init.sql").write_text("drop table sample;\n")
    assert len(migration_problems(repo, base)) == 1
    git(repo, "commit", "-qam", "edit")
    assert len(migration_problems(repo, base)) == 1


def test_renamed_migration_is_red(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "mv", "migrations/0001_init.sql", "migrations/0001_other.sql")
    assert len(migration_problems(repo, base)) == 1


def test_unknown_base_is_red(repo: Path) -> None:
    assert migration_problems(repo, "f" * 40) == [f"cannot resolve base {'f' * 40}"]


def test_stop_hook_blocks_once_then_warns() -> None:
    assert decide(0, "", False) == (0, "", "")

    code, _, message = decide(1, "FAIL types", False)
    assert code == 2
    assert "FAIL types" in message

    code, out, _ = decide(1, "FAIL types", True)
    assert code == 0
    assert "RED" in json.loads(out)["systemMessage"]
