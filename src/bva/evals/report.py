"""Results of a test run: stored case by case, and summed up with the uncertainty of a small sample."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from .cases import KINDS
from .grade import INCOMPLETE, RIGHT, WRONG

LABEL = {"rules": "Rules alone", "model_alone": "Model alone", "both": "Model, cause map and check"}
KIND_LABEL = {"one_cause": "One cause", "two_causes": "Two causes", "conflict": "Evidence in conflict", "distraction": "Distracting notes", "outside": "Cause not on the map", "missing": "Proof missing"}


def interval(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval of a share (Wilson). It stays honest for small numbers and for 0 of n."""
    if n == 0:
        return 0.0, 1.0
    p, d = hits / n, 1 + z * z / n
    middle, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, middle - half), min(1.0, middle + half)


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line] if path.exists() else []


def _share(hits: int, n: int) -> str:
    lo, hi = interval(hits, n)
    return f"{hits} of {n} ({lo:.0%} to {hi:.0%})" if n else "-"


def summary(grades: list[dict]) -> dict:
    """The figures of one way. Cases answered by another model than the chosen one are left out."""
    g = [x for x in grades if x["run"] == 1 and not x["fallback"]]
    n, verdicts = len(g), Counter(x["verdict"] for x in g)
    eligible = [x for x in g if x["eligible"]]
    mean = (lambda k: sum(x[k] for x in g) / n) if n else (lambda k: 0.0)
    return {"cases": n, "left_out": sum(x["run"] == 1 and x["fallback"] for x in grades), "right": verdicts[RIGHT], "incomplete": verdicts[INCOMPLETE], "wrong": verdicts[WRONG],
            "wrong_not_flagged": sum(x["wrong_not_flagged"] for x in g), "close_review": sum(x["route"] == "close review" for x in g), "eligible": len(eligible),
            "wrong_eligible": sum(x["wrong_eligible"] for x in g), "amounts_right": mean("amounts_right"), "seconds": sorted(x["seconds"] for x in g)[n // 2] if n else 0.0,
            "cost_usd": mean("cost_usd"), "by_kind": {k: dict(Counter(x["verdict"] for x in g if x["kind"] == k)) for k in KINDS}}


def stable(grades: list[dict]) -> tuple[int, int]:
    """Cases run several times: how many gave the same causes and the same verdict every time."""
    runs = defaultdict(list)
    for x in grades:
        if not x["fallback"]:
            runs[x["world"], x["case_id"]].append((x["verdict"], tuple(sorted(x["named"]))))
    repeated = [r for r in runs.values() if len(r) > 1]
    return sum(len(set(r)) == 1 for r in repeated), len(repeated)


def markdown(results: dict[str, list[dict]]) -> str:
    s = {arm: summary(g) for arm, g in results.items() if g}
    head = ["| | " + " | ".join(LABEL[a] for a in s) + " |", "|---|" + "---|" * len(s)]

    def row(label: str, f: object) -> str:
        return f"| {label} | " + " | ".join(f(x) for x in s.values()) + " |"
    rows = [row("Cases", lambda x: str(x["cases"])), row("Right", lambda x: _share(x["right"], x["cases"])), row("Incomplete", lambda x: str(x["incomplete"])),
            row("Wrong", lambda x: str(x["wrong"])), row("**Wrong and not flagged**", lambda x: f"**{_share(x['wrong_not_flagged'], x['cases'])}**"),
            row("Money at the right cause", lambda x: f"{x['amounts_right']:.0%}"), row("Sent to close review", lambda x: str(x["close_review"])),
            row("Would pass automatically", lambda x: str(x["eligible"])), row("Wrong among these", lambda x: _share(x["wrong_eligible"], x["eligible"])),
            row("Time per case, median", lambda x: f"{x['seconds']:.0f} s"), row("Cost per case", lambda x: f"USD {x['cost_usd']:.2f}")]
    kinds = ["", "Right, by kind of case:", "", *head]
    for k in KINDS:
        kinds.append(row(KIND_LABEL[k], lambda x, k=k: f"{x['by_kind'][k].get(RIGHT, 0)} of {sum(x['by_kind'][k].values())}"))
    return "\n".join([*head, *rows, *kinds])
