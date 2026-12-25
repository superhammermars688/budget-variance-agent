"""The rows behind the Tableau dashboard as CSV files.

Tableau Public reads text files, Tableau Desktop the report database itself. The files are copies of
two tables of that database, with the same names, so a workbook can be moved from one to the other.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import duckdb

from ..db.connect import database, read_only

TABLES = ("dashboard_accounts", "dashboard_reasons")


def _totals(con: duckdb.DuckDBPyConnection, source: str, column: str) -> tuple[int, Decimal]:
    return con.execute(f"SELECT count(*), sum(CAST({column} AS DECIMAL(14, 2))) FROM {source}").fetchall()[0]


def export_csv(folder: Path, out: Path) -> dict[str, tuple[int, Decimal]]:
    """Write one file for each table, read it again and compare rows and amounts with the database."""
    out.mkdir(parents=True, exist_ok=True)
    done = {}
    with read_only(database(folder, "report")) as con, duckdb.connect() as check:
        for name in TABLES:
            path = out / f"{name}.csv"
            frame = con.execute(f"SELECT * FROM {name}").df()
            frame.to_csv(path, index=False, float_format="%.2f", lineterminator="\n")
            column = "amount_eur" if "amount_eur" in frame else "effect_eur"
            in_file, in_db = _totals(check, f"read_csv('{path}')", column), _totals(con, name, column)
            if in_file != in_db:
                raise RuntimeError(f"{path.name}: {in_file} in the file, {in_db} in the database")
            done[name] = in_db
    return done
