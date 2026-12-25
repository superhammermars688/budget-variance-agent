"""Output files. Every file the project writes carries the synthetic-data notice."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from . import SYNTHETIC_NOTICE, __version__


def write_table(df: pd.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df, preserve_index=False)
    meta = dict(table.schema.metadata or {})
    meta[b"bva.notice"] = SYNTHETIC_NOTICE.encode()
    meta[b"bva.version"] = __version__.encode()
    pq.write_table(table.replace_schema_metadata(meta), path, compression="zstd")
    return path


def read_table(path: Path) -> pd.DataFrame:
    return pq.read_table(path).to_pandas()


def write_json(obj: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"notice": SYNTHETIC_NOTICE, "version": __version__, **obj}
    path.write_text(json.dumps(payload, indent=2, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
