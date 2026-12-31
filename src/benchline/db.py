import os
from pathlib import Path

import psycopg

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://benchline:benchline@127.0.0.1:55432/benchline"
)
MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def migrate(url: str = DATABASE_URL, directory: Path = MIGRATIONS) -> list[str]:
    """Apply new migrations in name order, all in one transaction. Return the applied names."""
    if not directory.is_dir():
        raise FileNotFoundError(directory)
    applied = []
    with psycopg.connect(url) as conn:
        conn.execute("select pg_advisory_xact_lock(hashtext('benchline.migrate'))")
        conn.execute("create table if not exists schema_migration (name text primary key)")
        done = {name for (name,) in conn.execute("select name from schema_migration")}
        for path in sorted(directory.glob("*.sql")):
            if path.name not in done:
                conn.execute(path.read_bytes())
                conn.execute("insert into schema_migration values (%s)", [path.name])
                applied.append(path.name)
    return applied


if __name__ == "__main__":
    print("\n".join(migrate()) or "up to date")
