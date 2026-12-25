"""Cases with a known answer.

The hidden answers say what each cause did to every unit, account and month. From them the program
works out what a perfect explanation of a case contains: which causes can be proven, which amounts
belong to them, and what must stay open because the proof is missing or the cause is not on the map.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..calc.bridge import Bridge
from ..calc.variance import ALL_STORES, load_monthly, select
from ..config import Config
from ..db.connect import database, read_only

KINDS = ("one_cause", "two_causes", "conflict", "distraction", "outside", "missing")
SINCE = ("competitor_opening", "energy_use")   # their notes give a first day only: "since 3 March"


@dataclass
class Hidden:
    """One hidden cause of a case, with its effect on the amounts to explain."""

    event: str
    cause: str
    evidence: str                          # complete, missing, conflict; or outside: not on the map
    main: bool
    effects: dict[str, float] = field(default_factory=dict)
    first_day: str = ""
    last_day: str = ""

    @property
    def provable(self) -> bool:
        return self.evidence == "complete"


@dataclass
class Truth:
    world: str
    case_id: str
    kind: str
    hidden: list[Hidden]

    @property
    def main(self) -> list[Hidden]:
        return [h for h in self.hidden if h.main]


class World:
    """One generated company, open for the test: checked data, selected variances, hidden answers."""

    def __init__(self, cfg: Config, name: str, folder: Path) -> None:
        self.cfg, self.name = cfg, name
        self.con = read_only(database(folder, "analysis"))
        self.bridge = Bridge(self.con)
        self.selected = select(load_monthly(self.con), cfg.policy.selection)
        with read_only(database(folder, "answers")) as c:
            self.events = c.execute("SELECT * FROM event ORDER BY event_id").df().set_index("event_id")
            self.impact = c.execute("SELECT event_id, unit_id, account, month, amount::DOUBLE AS amount FROM impact").df()
            self.event_documents = {d for (d,) in c.execute("SELECT doc_id FROM event_document").fetchall()}
        self._own()

    def _own(self) -> None:
        """For one store, take the part all stores share out of every hidden effect, as in the variance."""
        m = self.bridge.monthly
        stores = m[(m.kind == "store") & (m.budget != 0)][["unit_id", "account", "month", "budget"]]
        shared = []
        for event, g in self.impact.groupby("event_id"):
            if g.unit_id.nunique() < 12:
                continue
            keys = g[["account", "month"]].drop_duplicates()
            f = stores.merge(keys, on=["account", "month"]).merge(g, how="left", on=["unit_id", "account", "month"]).fillna({"amount": 0.0})
            f["share"] = f.amount / f.budget
            f["shared"] = f.groupby(["account", "month"]).share.transform("median") * f.budget
            shared.append(f.assign(event_id=event)[["event_id", "unit_id", "account", "month", "shared"]])
        f = self.impact.merge(pd.concat(shared), how="outer", on=["event_id", "unit_id", "account", "month"]) if shared else self.impact.assign(shared=0.0)
        f["own"] = f.amount.fillna(0.0) - f.shared.fillna(0.0)
        self.effects = f

    def _distracting(self, unit: str, month: str) -> bool:
        """A note of this store, in this month or the one before, that explains nothing."""
        first = pd.Timestamp(f"{month}-01") - pd.offsets.MonthBegin(1)
        found = self.con.execute("SELECT doc_id FROM document WHERE doc_type = 'store_note' AND unit_id = ? AND doc_date BETWEEN ? AND ?",
                                 [unit, first.date(), (pd.Timestamp(f"{month}-01") + pd.offsets.MonthEnd(0)).date()]).fetchall()
        return any(d not in self.event_documents for (d,) in found)

    def truth(self, case_id: str) -> Truth:
        rows = self.selected[self.selected.case_id == case_id]
        unit = rows.unit_id.iloc[0]
        total = rows.examined.abs().sum()
        first_month = min(m for x in rows.months for m in x.split(","))
        f = self.effects
        if unit == ALL_STORES:                     # without the own part of stores that have a case of their own
            s = self.selected[self.selected.basis == "month"]
            single = set(zip(s.unit_id, s.account, s.month, strict=True))
            f = f[f.unit_id.map(self.bridge.kind) == "store"]
            has_case = pd.Series([k in single for k in zip(f.unit_id, f.account, f.month, strict=True)], index=f.index, dtype=bool)
            f = f.assign(value=f.amount.fillna(0.0) - f.own.where(has_case, 0.0))
        else:
            f = f[f.unit_id == unit].assign(value=lambda d: d.own if self.bridge.kind[unit] == "store" else d.amount.fillna(0.0))
        f = pd.concat([f[(f.account == r.account) & f.month.isin(r.months.split(","))] for r in rows.itertuples()])
        hidden = []
        for event, g in f.groupby("event_id"):
            effects = {a: round(v, 2) for a, v in g.groupby("account").value.sum().items() if abs(v) >= 1}
            size, e = sum(abs(v) for v in effects.values()), self.events.loc[event]
            if size < 0.02 * total:
                continue
            evidence = e.evidence if e.in_map else "outside"
            if evidence == "conflict" and e.cause in SINCE and first_month > f"{pd.Timestamp(e.first_day):%Y-%m}":
                evidence = "complete"              # a first day that is some weeks off no longer matters in later months
            hidden.append(Hidden(event, e.cause, evidence, bool(size >= self.cfg.evaluation.main_cause_share * total), effects,
                                 str(pd.Timestamp(e.first_day).date()), str(pd.Timestamp(e.last_day).date())))
        t = Truth(self.name, case_id, "", sorted(hidden, key=lambda h: -sum(abs(v) for v in h.effects.values())))
        t.kind = self._kind(t, unit, rows.month.iloc[0])
        return t

    def _kind(self, t: Truth, unit: str, month: str) -> str:
        found = {h.evidence for h in t.main}
        for kind in ("outside", "missing", "conflict"):
            if kind in found:
                return kind
        if len(t.main) != 1:
            return "two_causes" if t.main else "none"
        return "distraction" if unit != ALL_STORES and self._distracting(unit, month) else "one_cause"

    def truths(self) -> list[Truth]:
        return [self.truth(c) for c in dict.fromkeys(self.selected.case_id)]


def choose(cfg: Config, which: str, truths: Iterable[Truth]) -> list[Truth]:
    """Draw the cases of a set: the number of each kind, and every cause often enough.

    The draw takes a case with the cause that is still the rarest, so that rare causes get their place
    before common ones fill the set.
    """
    rng, quota = np.random.default_rng(cfg.evaluation.seed), cfg.evaluation.sets[which]
    pool = sorted(truths, key=lambda t: (t.world, t.case_id))
    pool = [pool[i] for i in rng.permutation(len(pool))]
    left = {k: getattr(quota, k) for k in KINDS}
    seen: Counter = Counter({c.key: 0 for c in cfg.causes})
    everywhere = Counter(h.cause for t in pool for h in t.main if h.provable)
    chosen: list[Truth] = []

    def take(options: list[Truth]) -> None:
        def rare(t: Truth) -> tuple:
            causes = [h.cause for h in t.main if h.provable]
            return (min((seen[c] for c in causes), default=0), min((everywhere[c] for c in causes), default=0))
        t = min(options, key=rare)
        chosen.append(t)
        pool.remove(t)
        left[t.kind] -= 1
        seen.update({h.cause for h in t.main if h.provable})

    for key in sorted(seen, key=lambda c: (everywhere[c], c)):
        while seen[key] < quota.each_cause_at_least:
            options = [t for t in pool if left.get(t.kind, 0) > 0 and any(h.cause == key and h.provable for h in t.main)]
            if not options:
                raise ValueError(f"the {which} worlds have too few cases with {key}")
            take(options)
    for kind in KINDS:
        while left[kind] > 0:
            options = [t for t in pool if t.kind == kind]
            if not options:
                raise ValueError(f"the {which} worlds have too few cases of the kind {kind}")
            take(options)
    return sorted(chosen, key=lambda t: (t.world, t.case_id))
