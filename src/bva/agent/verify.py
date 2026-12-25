"""The program's check of a submitted explanation.

It does not judge whether the story is true. It checks what a program can check: the cause may move
these accounts in this direction, the evidence was opened in this run and is of the right kind, the
amounts are computed figures and do not exceed the variance, and no figure was typed by the model.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..db.queries import month_range
from .tools import REF, Desk, Evidence, ToolError, dates_in

OVERCLAIM = 1.50               # the causes of an account may exceed the variance by up to half, because normal variation can hide a part
DATED = ("store_note", "promotion_plan")


@dataclass
class CauseLine:
    cause: str
    label: str
    correction: bool
    text: str
    proof: list[str]
    support: list[str]
    effects: dict[str, float]


@dataclass
class Explanation:
    """What is left of a submission after the program has put the figures in."""

    summary: str
    causes: list[CauseLine]
    unexplained: dict[str, str]
    conflict: bool
    conflict_text: str
    explained_share: float
    systems: list[str]
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def explained_share(to_explain: dict[str, float], claimed: dict[str, float]) -> float:
    """1 minus what stays open, as a share of all amounts to explain. Never below 0."""
    total = sum(abs(v) for v in to_explain.values())
    left = sum(abs(v - claimed.get(a, 0.0)) for a, v in to_explain.items())
    return max(0.0, 1 - left / total) if total else 0.0


def shows_nothing(e: Evidence) -> str | None:
    """A record can only prove a cause if it shows something out of the ordinary."""
    t = e.table
    if t is None:
        return None
    if t.empty:
        return "it is empty"
    if "opening_calendar" in e.kinds and not (t.days_closed_unusually + t.days_with_shorter_hours).any():
        return "it shows no unusual closing"
    if "budget_workpaper" in e.kinds:
        total, line = t.amount_eur.iloc[-2], t.amount_eur.iloc[-1]
        if abs(total - line) <= 0.01 * abs(line):
            return "the budget line agrees with its workpaper"
    return None


def dates_fit(e: Evidence, first: dt.date, last: dt.date) -> bool:
    """Do the dates in a document reach the months of the case? One date alone means: from then on."""
    days = dates_in(e.text)
    if not days:
        return e.issued is None or e.issued <= last + dt.timedelta(days=45)
    if len(days) == 2 and e.kinds[0] in DATED:
        a, b = min(days), max(days)
        overlap = (min(b, last) - max(a, first)).days + 1
        return overlap >= min(5, (b - a).days + 1)
    return min(days) <= last


class Verifier:
    def __init__(self, desk: Desk, use_map: bool = True) -> None:
        self.desk, self.cfg, self.case = desk, desk.cfg, desk.case
        self.use_map = use_map                                     # False for the test of the model alone
        self.first, self.last = month_range(self.case.months[0], self.case.month)

    def _text(self, text: str | None, where: str, problems: list[str]) -> str:
        text = re.sub(r"\{([ED]\d+)\}", r"\1", text or "")           # {D01234} without a value means the document itself
        names = {*self.desk.evidence, *self.desk.q.kind}              # numbers of evidence and of stores are names, not figures
        plain = re.sub(r"\b[A-Z]\d+\b", lambda m: "" if m.group() in names else m.group(), REF.sub("", text))
        if re.search(r"\d", plain):
            problems.append(f"{where}: a digit was typed. Use the name of the figure in braces, or words")
        if re.search(r"[{}]", plain):
            problems.append(f"{where}: braces may only hold the name of a figure, for example {{E1.1.to_explain_eur}}, or the number of a document")
        try:
            return self.desk.fill(text)
        except ToolError as e:
            problems.append(f"{where}: {e}")
            return text

    def _systems(self, e: Evidence) -> set[str]:
        return {self.cfg.system_of(k) for k in e.kinds if k in self.cfg.company.evidence}

    def _evidence(self, ids: list[str], where: str, problems: list[str]) -> list[Evidence]:
        out = []
        for i in dict.fromkeys(ids):
            if i in ("E1", "E2") or i not in self.desk.evidence:
                problems.append(f"{where}: {i} is not evidence that was opened in this case")
            else:
                out.append(self.desk.evidence[i])
        return out

    def _proof(self, key: str, c: dict, problems: list[str], conflict: bool) -> set[str]:
        """The evidence rules of the cause map. Returns the systems cited."""
        cause, unit = self.cfg.cause[key], self.case.unit
        proof, support = self._evidence(c["proof"], f"{key}, proof", problems), self._evidence(c["support"], f"{key}, support", problems)
        fits = []
        for e in proof:
            if not set(e.kinds) & set(cause.proof):
                problems.append(f"{key}: {e.id} is {e.kinds[0]}; the map asks for {' or '.join(cause.proof)} as proof")
            elif unit != "ALL" and e.unit not in (unit, "company"):
                problems.append(f"{key}: {e.id} concerns {e.unit}, not {unit}")
            elif why := shows_nothing(e):
                problems.append(f"{key}: {e.id} cannot be the proof, because {why}")
            elif e.table is None and "supplier_invoice" not in e.kinds and not dates_fit(e, self.first, self.last) and not conflict:
                problems.append(f"{key}: the dates in {e.id} do not reach the months of this case. Look for other evidence or report a conflict")
            else:
                fits.append(e)
        if not fits and not problems:
            problems.append(f"{key}: no proof is cited; the map asks for {' or '.join(cause.proof)}")
        second = [e for e in support if set(e.kinds) & set(cause.support)]
        if not second:
            problems.append(f"{key}: the map asks for {' or '.join(cause.support)} as support")
        systems = set().union(*(self._systems(e) for e in fits + second), set())
        if fits and second and len(systems) < 2:
            problems.append(f"{key}: proof and support must come from two systems")
        return systems

    def _effects(self, key: str, c: dict, used: set[str], problems: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        for effect in c["effects"]:
            account = effect["account"]
            if account not in self.case.accounts:
                problems.append(f"{key}: {account} is not an account of this case")
                continue
            for ref in effect["amounts"]:
                ref = ref.strip("{} ").split("|")[0]
                try:
                    value = self.desk.amount(ref, account)
                except ToolError as e:
                    problems.append(f"{key}: {e}")
                    continue
                if ref in used:
                    problems.append(f"{key}: {ref} is used twice")
                    continue
                used.add(ref)
                out[account] = round(out.get(account, 0.0) + value, 2)
        if not out:
            problems.append(f"{key}: no effect is given")
        for account, v in out.items():
            direction = "up" if v > 0 else "down"
            if self.use_map and not self.cfg.cause[key].allows(account, direction, self.case.kind):
                problems.append(f"{key}: this cause cannot move {account} {direction} in this unit")
        return out

    def check(self, s: dict) -> Explanation:
        problems: list[str] = []
        conflict = bool(s["evidence_conflict"])
        lines, used, systems, claimed = [], set(), set(), {}
        for c in s["causes"]:
            key = c["cause"]
            if key not in self.cfg.cause:
                problems.append(f"{key} is not on the cause map")
                continue
            if key in {x.cause for x in lines}:
                problems.append(f"{key} is given twice; put its accounts together")
            local: list[str] = []
            effects = self._effects(key, c, used, local)
            if self.use_map:
                systems |= self._proof(key, c, local, conflict)
            else:
                systems |= set().union(*(self._systems(e) for i in c["proof"] + c["support"] if (e := self.desk.evidence.get(i))), set())
            text = self._text(c["text"], key, local)
            problems += local
            for a, v in effects.items():
                claimed[a] = claimed.get(a, 0.0) + v
            cause = self.cfg.cause[key]
            lines.append(CauseLine(key, cause.label, cause.correction, text, list(dict.fromkeys(c["proof"])), list(dict.fromkeys(c["support"])), effects))
        open_text = {u["account"]: self._text(u["text"], f"unexplained, {u['account']}", problems) for u in s["unexplained"]}
        for a, v in self.case.to_explain.items():
            got = claimed.get(a, 0.0)
            if got * v > 0 and abs(got) > OVERCLAIM * abs(v):
                problems.append(f"{a}: the causes add up to {got:,.0f}, but only {v:,.0f} is to be explained. Money was probably counted twice")
            if abs(v - got) > 0.5 * abs(v) and a not in open_text:
                problems.append(f"{a}: more than half is not explained, and there is no entry under unexplained")
        note = self._text(s["conflict_text"], "conflict", problems)
        if conflict and not note:
            problems.append("a conflict is reported without saying what does not fit")
        return Explanation(self._text(s["summary"], "summary", problems), lines, open_text, conflict, note,
                           round(explained_share(self.case.to_explain, claimed), 4), sorted(systems), problems)
