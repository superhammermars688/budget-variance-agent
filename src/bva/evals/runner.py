"""Run a set of cases, one way after the other, and keep every result.

The results of a set lie in data/results, one file for each way and version of the prompt. A case
that is finished is not run again. A case that failed because the model could not be reached, or
because the cost limit was near, is not a result and is not stored.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np

from ..agent.loop import Run
from ..agent.model import Model
from ..agent.verify import CauseLine, Explanation
from ..config import ROOT, Config
from ..control.audit import versions
from ..control.route import CLOSE
from ..db.connect import database
from .arms import ARMS, open_case, run_arm
from .cases import KINDS, Truth, World, choose
from .grade import WRONG, Grade, judge
from .report import load, markdown, stable, summary
from .trial import Knowing, give_up


def open_worlds(cfg: Config, which: str) -> dict[str, World]:
    """The companies of a set. They are generated and built if they are missing."""
    out = {}
    for name, w in cfg.world.worlds.items():
        if w.use == which:
            folder = ROOT / "data" / name
            if not database(folder, "analysis").exists():
                from ..data.generate import generate
                from ..db.build import build
                generate(cfg, w, folder)
                build(cfg, folder)
            out[name] = World(cfg, name, folder)
    return out


def cases_of(cfg: Config, which: str, worlds: dict[str, World]) -> list[Truth]:
    return choose(cfg, which, [t for w in worlds.values() for t in w.truths()])


def pilot_cases(cfg: Config, chosen: list[Truth]) -> list[Truth]:
    """One case of each kind first, so that a few cases show as much as possible."""
    first = [next(t for t in chosen if t.kind == k) for k in KINDS if any(t.kind == k for t in chosen)]
    return first[:cfg.evaluation.pilot]


def repeated(cfg: Config, chosen: list[Truth]) -> list[Truth]:
    rng = np.random.default_rng(cfg.evaluation.seed)
    return [chosen[i] for i in sorted(rng.choice(len(chosen), size=min(cfg.evaluation.repeats.cases, len(chosen)), replace=False))]


def _file(cfg: Config, which: str, arm: str) -> Path:
    mark = "" if arm == "rules" else f"_{versions(cfg)['prompt']}"
    return ROOT / "data" / "results" / f"{which}_{arm}{mark}.jsonl"


def _line(cfg: Config, g: Grade, r: Run) -> str:
    entry = {**g.as_dict(), "versions": versions(cfg), "models": r.models, "usage": r.usage, "problems": r.problems, "submissions": r.submissions, "calls": r.calls,
             "explanation": asdict(r.explanation) if r.explanation else None}
    return json.dumps(entry, ensure_ascii=False)


def run_set(cfg: Config, which: str, arm: str, model: Model | None, pilot: bool = False, parallel: int = 1, only: tuple[str, ...] = ()) -> Iterator[str]:
    if arm not in ARMS:
        raise ValueError(f"ways: {', '.join(ARMS)}")
    worlds = open_worlds(cfg, which)
    chosen = cases_of(cfg, which, worlds)
    jobs = [(t, 1) for t in (pilot_cases(cfg, chosen) if pilot else chosen)]
    if which == "test" and arm == "both" and not pilot:
        jobs += [(t, n) for n in range(2, cfg.evaluation.repeats.runs + 1) for t in repeated(cfg, chosen)]
    if only:
        jobs = [(t, n) for t, n in jobs if t.case_id in only and n == 1]
    path = _file(cfg, which, arm)
    done = {(x["world"], x["case_id"], x["run"]) for x in load(path)}
    jobs = [(t, n) for t, n in jobs if (t.world, t.case_id, n) not in done]
    path.parent.mkdir(parents=True, exist_ok=True)

    def one(job: tuple[Truth, int]) -> tuple[Grade, Run]:
        t, n = job
        return run_arm(cfg, worlds[t.world], t, arm, lambda _: model, n)
    # the first case runs alone: it fills the cache of the provider for all others
    for batch in (jobs[:1], jobs[1:]):
        with ThreadPoolExecutor(max(1, parallel)) as pool:
            for g, r in pool.map(one, batch):
                if r.outcome.startswith("model not available"):
                    yield f"{g.world} {g.case_id}: {r.outcome}"
                    return
                with path.open("a", encoding="utf-8") as f:
                    f.write(_line(cfg, g, r) + "\n")
                note = f"{g.verdict:10} {g.why}" if which == "development" else "done"
                yield f"{g.world:7} {g.case_id:12} run {g.run}  {g.seconds:4.0f} s  USD {g.cost_usd:.2f}  {g.route:16} {note}"


def as_run(case_id: str, e: dict | None) -> Run:
    """A stored explanation as the grading needs it."""
    return Run(case_id, explanation=Explanation(**{**e, "causes": [CauseLine(**c) for c in e["causes"]]}) if e else None)


def regrade(cfg: Config, which: str) -> Iterator[str]:
    """Grade the stored answers again after a change of the grading. No model is asked."""
    worlds = open_worlds(cfg, which)
    for path in sorted((ROOT / "data" / "results").glob(f"{which}_*.jsonl")):
        entries = load(path)
        for x in entries:
            run = as_run(x["case_id"], x["explanation"])
            case, _ = open_case(cfg, worlds[x["world"]], x["case_id"])
            verdict, why, share = judge(cfg, case, worlds[x["world"]].truth(x["case_id"]), run)
            if verdict != x["verdict"]:
                yield f"{path.stem}: {x['world']} {x['case_id']}: {x['verdict']} -> {verdict} {why}"
            wrong = verdict == WRONG
            x.update(kind=worlds[x["world"]].truth(x["case_id"]).kind, verdict=verdict, why=why, amounts_right=round(share, 4), wrong_not_flagged=wrong and x["route"] != CLOSE, wrong_eligible=wrong and x["eligible"])
        path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in entries), encoding="utf-8")


def found(cfg: Config, which: str) -> dict[str, list[dict]]:
    """The stored runs of each way."""
    return {arm: load(_file(cfg, which, arm)) for arm in ARMS}


def results(cfg: Config, which: str) -> str:
    stored = found(cfg, which)
    same, repeats = stable(stored["both"])
    return markdown(stored) + (f"\n\nRepeated cases with the same causes and verdict every time: {same} of {repeats}" if repeats else "")


def trial(cfg: Config, which: str) -> dict[str, dict]:
    """The proof that tools, check and grading work: known answers in, about 100% out; nothing in, nothing out."""
    worlds = open_worlds(cfg, which)
    chosen = cases_of(cfg, which, worlds)
    knowing = [run_arm(cfg, worlds[t.world], t, "both", lambda d, t=t: Knowing(d, t).model())[0].as_dict() for t in chosen]
    empty = [run_arm(cfg, worlds[t.world], t, "both", give_up)[0].as_dict() for t in chosen]
    return {"knows the answers": summary(knowing), "always gives up": summary(empty)}
