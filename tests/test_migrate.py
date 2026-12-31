from pathlib import Path

import pytest

from benchline.db import migrate


def test_each_migration_runs_once(database: str, tmp_path: Path) -> None:
    (tmp_path / "9001_extra.sql").write_text("create table extra ();")
    assert migrate(database) == []
    assert migrate(database, tmp_path) == ["9001_extra.sql"]
    assert migrate(database, tmp_path) == []


def test_missing_migrations_are_an_error(database: str, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        migrate(database, tmp_path / "nowhere")
