"""Connections to the databases, and a fingerprint of their content.

`read_only` is what the agent gets: it cannot write, cannot open any other file and cannot
switch these limits off. DuckDB has no user accounts; a company would use the access rights of its
own database for the same purpose.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

FILES = ("sources", "analysis", "answers")


def database(folder: Path, name: str) -> Path:
    return folder / f"{name}.duckdb"


def new(path: Path) -> duckdb.DuckDBPyConnection:
    """An empty database for writing. An older file of the same name is replaced."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for p in (path, Path(f"{path}.wal")):
        p.unlink(missing_ok=True)
    return duckdb.connect(str(path))


def read_only(path: Path) -> duckdb.DuckDBPyConnection:
    if not path.exists():
        raise FileNotFoundError(f"{path.name} is missing; run `bva data` and `bva build` first")
    return duckdb.connect(str(path), read_only=True, config={"enable_external_access": "false", "lock_configuration": "true"})


def tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute("SELECT table_schema, table_name FROM information_schema.tables "
                       "WHERE table_type = 'BASE TABLE' ORDER BY ALL").fetchall()
    return [f"{s}.{t}" for s, t in rows]


def fingerprint(path: Path) -> dict[str, tuple[int, str]]:
    """Rows and content hash of every table. The order of the rows does not matter."""
    with read_only(path) as con:
        out = {}
        for t in tables(con):
            n, h = con.execute(f"SELECT count(*), sum(hash(t)::HUGEINT) FROM {t} t").fetchall()[0]
            out[t] = (n, str(h))
        return out
