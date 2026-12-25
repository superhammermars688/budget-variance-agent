"""The log: only ever added to, and every entry sealed with the one before.

Each entry carries a hash of its content and of the previous hash. Whoever changes, removes or
inserts an entry breaks the chain, and `broken` finds the place. Entries cut off at the end leave no
gap in the chain; the report therefore prints the last hash, and `broken` compares it.

DuckDB has no accounts, so the file itself could be replaced. A company would write the log to a
database in which nobody has the right to update or delete.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import duckdb

from ..agent.prompt import system_prompt
from ..agent.tools import definitions
from ..config import ROOT, Config

START = "0" * 64
RULE_FILES = ("policy.yaml", "causes.yaml", "agent.yaml", "company.yaml")


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def versions(cfg: Config) -> dict[str, str]:
    """What an explanation depends on. A change in any of them gives another value."""
    out = {"model": cfg.agent.model, "prompt": _hash(system_prompt(cfg))[:12], "tools": _hash(json.dumps(definitions(cfg, []), sort_keys=True))[:12]}
    return out | {name.split(".")[0]: _hash((ROOT / "config" / name).read_text(encoding="utf-8"))[:12] for name in RULE_FILES}


def adopted(cfg: Config, log: Log) -> dict[str, str]:
    """The versions the explanations were made with: those in the log, not those of the files as they are now."""
    now, entry = versions(cfg), log.last("rules in force")
    return {k: entry["versions"][k] for k in now} if entry else now


class Log:
    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con
        con.execute("CREATE TABLE IF NOT EXISTS log (n INT, time VARCHAR, role VARCHAR, person VARCHAR, action VARCHAR, case_id VARCHAR, content VARCHAR, previous VARCHAR, hash VARCHAR)")

    @property
    def head(self) -> tuple[int, str]:
        rows = self.con.execute("SELECT n, hash FROM log ORDER BY n DESC LIMIT 1").fetchall()
        return rows[0] if rows else (0, START)

    @staticmethod
    def _seal(entry: tuple) -> str:
        return _hash(json.dumps(entry, ensure_ascii=False))

    def add(self, role: str, person: str, action: str, case_id: str = "", **content: Any) -> int:
        n, previous = self.head
        entry = (n + 1, dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), role, person, action, case_id, json.dumps(content, ensure_ascii=False, sort_keys=True), previous)
        self.con.execute("INSERT INTO log VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [*entry, self._seal(entry)])
        return n + 1

    def time(self, n: int) -> str:
        return self.con.execute("SELECT time FROM log WHERE n = ?", [n]).fetchall()[0][0]

    def last(self, action: str) -> dict | None:
        rows = self.con.execute("SELECT content FROM log WHERE action = ? ORDER BY n DESC LIMIT 1", [action]).fetchall()
        return json.loads(rows[0][0]) if rows else None

    def broken(self, known_head: str | None = None) -> str | None:
        """Where the chain breaks, or None. `known_head` is a hash noted earlier, for example in a report."""
        previous, hashes = START, {START}
        for i, row in enumerate(self.con.execute("SELECT * FROM log ORDER BY n").fetchall(), 1):
            if row[0] != i:
                return f"entry {i} is missing"
            if row[7] != previous or self._seal(row[:8]) != row[8]:
                return f"entry {i} was changed"
            previous = row[8]
            hashes.add(previous)
        return "entries at the end are missing" if known_head and known_head not in hashes else None


def open_control(folder: Path, wait_seconds: float = 20.0) -> duckdb.DuckDBPyConnection:
    """The control database. The agent has no connection to it.

    Only one program can have the file open. The others wait for their turn, so nobody holds it longer than needed.
    """
    folder.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + wait_seconds
    while True:
        try:
            return duckdb.connect(str(folder / "control.duckdb"))
        except duckdb.IOException as e:
            if "lock" not in str(e).lower() or time.monotonic() >= end:
                raise
            time.sleep(0.1)
