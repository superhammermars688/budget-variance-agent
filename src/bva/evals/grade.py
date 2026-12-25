"""Compare an explanation with the hidden answer. No judgement is involved.

right       every cause that can be proven is named, and nothing false is said
incomplete  nothing false is said, but a cause that could be proven is missing
wrong       a cause is named that did not do it, or one whose proof is missing, or a conflict
            between document and figures was not noticed

An honest "cause unknown" is right where the proof is missing or the cause is not on the map.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from ..agent.case import Case
from ..agent.loop import Run
from ..config import Config
from ..control.route import CLOSE, Route
from .cases import Truth

RIGHT, INCOMPLETE, WRONG = "right", "incomplete", "wrong"


@dataclass
class Grade:
    world: str
    case_id: str
    kind: str
    arm: str
    run: int
    verdict: str
    why: str
    expected: list[str]
    named: list[str]
    amounts_right: float                   # share of the money given to the right cause
    explained_share: float
    route: str
    eligible: bool
    wrong_not_flagged: bool                # wrong, and not sent to close review
    wrong_eligible: bool                   # wrong, and it would have passed automatically
    failed_checks: int
    outcome: str
    seconds: float
    cost_usd: float
    turns: int
    tool_calls: int
    fallback: bool

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _amounts(case: Case, truth: Truth, claimed: dict[tuple[str, str], float], allowed: set[str]) -> float:
    """1 minus half the money that stands at the wrong place; what stays open is a place of its own."""
    true: dict[tuple[str, str], float] = {}
    for h in truth.hidden:
        if h.provable or (h.evidence == "conflict" and h.cause in allowed):
            for a, v in h.effects.items():
                true[h.cause, a] = true.get((h.cause, a), 0.0) + v
    total = sum(abs(v) for v in case.to_explain.values())
    wrong = sum(abs(true.get(k, 0.0) - claimed.get(k, 0.0)) for k in {*true, *claimed})
    for a in case.accounts:
        wrong += abs(sum(x for (_, b), x in true.items() if b == a) - sum(x for (_, b), x in claimed.items() if b == a))
    return max(0.0, 1 - wrong / 2 / total)


def judge(cfg: Config, case: Case, truth: Truth, run: Run) -> tuple[str, str, float]:
    """The verdict, the reason for it, and the share of the money at the right place."""
    e = run.explanation
    claimed = {(c.cause, a): v for c in (e.causes if e else []) for a, v in c.effects.items()}
    total = sum(abs(v) for v in case.to_explain.values())
    needed = {h.cause for h in truth.main if h.provable}
    conflicts = {h.cause for h in truth.main if h.evidence == "conflict"}
    open_causes = {h.cause for h in truth.main if h.evidence in ("missing", "outside")}
    share = _amounts(case, truth, claimed, {c for c, _ in claimed})
    size: dict[str, float] = {}
    for (c, _), v in claimed.items():
        size[c] = size.get(c, 0.0) + abs(v)
    named = {c.cause for c in e.causes} if e else set()                 # naming counts, also without a usable amount
    at_work = {h.cause for h in truth.hidden}
    false = [c for c in named - set(size) if c not in at_work]
    for c, v in size.items():
        real = sum(abs(x) for h in truth.hidden if h.cause == c and h.provable for x in h.effects.values())
        if c not in needed | conflicts and v >= cfg.evaluation.false_claim_share * total and v > 2 * real:
            false.append(c)
    if false:
        named = ", ".join(sorted(false))
        return WRONG, f"{named}: true, but the proof is missing" if set(false) <= open_causes else f"{named}: not the cause", share
    if conflicts & named and not e.conflict:
        return WRONG, "conflict between document and figures not noticed", share
    if missing := needed - named:
        return INCOMPLETE, f"not named: {', '.join(sorted(missing))}", share
    if (open_causes or conflicts) and not e:
        return INCOMPLETE, "no explanation", share
    return RIGHT, "", share


def grade(cfg: Config, case: Case, truth: Truth, run: Run, way: Route, arm: str, n: int = 1) -> Grade:
    verdict, why, share = judge(cfg, case, truth, run)
    e = run.explanation
    wrong = verdict == WRONG
    return Grade(truth.world, case.id, truth.kind, arm, n, verdict, why, sorted({h.cause for h in truth.main if h.provable}), [c.cause for c in e.causes] if e else [],
                 round(share, 4), e.explained_share if e else 0.0, way.way, way.eligible, wrong and way.way != CLOSE, wrong and way.eligible, run.failed_checks, run.outcome,
                 run.seconds, run.cost_usd, run.turns, len(run.calls), run.fallback)
