"""Random streams and output files."""

import json

import pandas as pd
import pyarrow.parquet as pq

from bva import SYNTHETIC_NOTICE
from bva.io import read_table, sha256, write_json, write_table
from bva.rng import Streams


def test_same_seed_same_numbers_and_streams_are_independent():
    a, b = Streams(7), Streams(7)
    b.get("other").random(1000)
    assert (a.get("sales").random(50) == b.get("sales").random(50)).all()
    assert (a.get("sales").random(50) != a.get("staff").random(50)).any()
    assert (a.get("sales").random(50) != Streams(8).get("sales").random(50)).any()


def test_every_file_carries_the_notice(tmp_path):
    df = pd.DataFrame({"store": ["S01", "S02"], "amount": [1.5, 2.5]})
    a, b = write_table(df, tmp_path / "a.parquet"), write_table(df, tmp_path / "b.parquet")
    assert pq.read_schema(a).metadata[b"bva.notice"].decode() == SYNTHETIC_NOTICE
    assert read_table(a).equals(df) and sha256(a) == sha256(b)
    text = write_json({"rows": 2}, tmp_path / "x.json").read_text(encoding="utf-8")
    assert json.loads(text)["notice"] == SYNTHETIC_NOTICE
