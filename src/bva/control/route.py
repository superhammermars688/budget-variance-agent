"""Which way a checked explanation goes: automatic, normal approval or close review.

Fixed rules on computed facts. The confidence of the model plays no part.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..agent.case import Case
from ..agent.loop import Run
from ..config import Policy

AUTOMATIC, NORMAL, CLOSE = "automatic", "normal approval", "close review"


@dataclass(frozen=True)
class Route:
    way: str
    reasons: tuple[str, ...]
    eligible: bool             # would pass automatically if the automatic route were open


def close_reasons(policy: Policy, case: Case, run: Run) -> list[str]:
    rule, e, out = policy.routes.close_review, run.explanation, []
    if e is None or not run.outcome.startswith("submitted"):
        return [run.outcome]
    if run.outcome == "submitted, check failed":
        out.append("did not pass the check")
    if e.conflict:
        out.append("evidence in conflict")
    if not e.causes:
        out.append("cause unknown")
    elif e.explained_share < rule.explained_share_below:
        out.append(f"only {e.explained_share:.0%} explained")
    if case.times_limit > rule.times_amount_above:
        out.append(f"{case.times_limit:.1f} times the limit")
    return out


def route(policy: Policy, case: Case, run: Run, automatic_open: bool | None = None) -> Route:
    """`automatic_open`: whether the automatic route is open now; without it the setting in the policy counts."""
    close = close_reasons(policy, case, run)
    if close:
        return Route(CLOSE, tuple(close), False)
    e, rule, missing = run.explanation, policy.routes.automatic, []
    if any(c.correction for c in e.causes):
        missing.append("leads to a correction")
    if case.times_limit > rule.max_times_amount:
        missing.append(f"{case.times_limit:.1f} times the limit")
    if e.explained_share < rule.min_explained_share:
        missing.append(f"{e.explained_share:.0%} explained")
    if len(e.systems) < rule.min_systems_cited:
        missing.append("evidence from one system only")
    if run.failed_checks:
        missing.append("did not pass the first check")
    if missing:
        return Route(NORMAL, tuple(missing), False)
    if not (rule.enabled if automatic_open is None else automatic_open):
        return Route(NORMAL, ("the automatic route is closed",), True)
    return Route(AUTOMATIC, ("small, well explained, two systems, first check passed",), True)
