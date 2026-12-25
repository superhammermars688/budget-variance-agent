"""One complete set of data: the normal world, the hidden causes, the documents, the databases."""

from __future__ import annotations

from pathlib import Path

from ..config import Config, WorldSet
from ..db.sources import write_answers, write_sources
from .documents import text_quality, write_documents
from .inject import Injector
from .world import World


def generate(cfg: Config, which: int | WorldSet, folder: Path) -> dict[str, Path]:
    """`which` is a seed, or one of the sets in config/world.yaml."""
    kind = which if isinstance(which, WorldSet) else WorldSet(seed=which, use="development")
    seed = kind.seed
    world = World(cfg, seed)
    injector = Injector(world, missing=kind.missing, conflict=kind.conflict)
    events = injector.year(outside=kind.outside)
    documents = write_documents(world, events)
    if bad := text_quality(documents):
        raise ValueError(f"documents with an unfilled text: {bad[:5]}")
    return {"sources": write_sources(folder, world, events, documents),
            "answers": write_answers(folder, injector, documents, seed)}
