"""After the approval: what the person decided, compared with the hidden answers.

The answers stay closed until every case is decided. Otherwise the approval would not be a real one.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from ..config import Config
from ..control.approve import AMENDED, APPROVED, WAITING, NotAllowed, Office
from ..control.route import CLOSE
from .arms import open_case
from .cases import World
from .grade import judge
from .runner import as_run


def compare(cfg: Config, folder: Path, office: Office) -> list[dict]:
    rows = office.latest()
    if waiting := [r["case_id"] for r in rows if r["status"] not in (APPROVED, AMENDED)]:
        raise NotAllowed(f"the answers stay closed: {len(waiting)} cases are not decided yet" if any(r["status"] == WAITING for r in rows) else f"{len(waiting)} returned cases have no new explanation yet")
    world, out = World(cfg, folder.name, folder), []
    approved = {x["case_id"]: x for x in office.for_report()}
    for r in rows:
        x, truth = approved[r["case_id"]], world.truth(r["case_id"])
        case, _ = open_case(cfg, world, r["case_id"])
        run = as_run(r["case_id"], x["explanation"])
        verdict, why, share = judge(cfg, case, truth, run)
        kept = SimpleNamespace(explanation=SimpleNamespace(causes=[c for c in run.explanation.causes if c.cause not in x["withdrawn"]], conflict=run.explanation.conflict) if run.explanation else None)
        final, final_why, _ = judge(cfg, case, truth, kept)
        out.append({"case_id": r["case_id"], "kind": truth.kind, "agent": verdict, "why": why, "money": share, "close": r["way"] == CLOSE, "status": x["status"], "final": final, "final_why": final_why,
                    "true_causes": [h.cause if h.evidence != "outside" else f"{h.cause} (not on the map)" for h in truth.main]})
    return out
