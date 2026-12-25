"""Named, independent random streams.

Each part of the generator draws from its own stream, derived from one master seed and
the stream's name. A change in one part therefore never shifts the random numbers of
another part, and the same seed always gives the same data.
"""

from __future__ import annotations

import hashlib

import numpy as np


class Streams:
    def __init__(self, seed: int) -> None:
        self.seed = int(seed)

    def get(self, name: str) -> np.random.Generator:
        digest = hashlib.sha256(name.encode("utf-8")).digest()
        key = tuple(int.from_bytes(digest[i : i + 4], "little") for i in range(0, 16, 4))
        return np.random.default_rng(np.random.SeedSequence(entropy=self.seed, spawn_key=key))
