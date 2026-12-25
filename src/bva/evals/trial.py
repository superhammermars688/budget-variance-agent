"""Two scripted models that cost nothing: one knows the hidden answers, one always gives up.

They go through the same loop, tools, check, route and grading as the real model. The first must
come out near 100%, the second near 0. If not, the tools, the check or the grading are wrong, and a
paid run would measure nothing.
"""

from __future__ import annotations

from itertools import combinations

import pandas as pd

from ..agent.case import SMALL_PARTS
from ..agent.model import Call, Reply, Scripted
from ..agent.tools import SUBMIT, Desk
from .cases import Hidden, Truth

EMPTY = {"summary": "No cause was found.", "causes": [], "evidence_conflict": False, "conflict_text": None}


def give_up(desk: Desk) -> Scripted:
    answer = {**EMPTY, "unexplained": [{"account": a, "text": "Nothing was found."} for a in desk.case.accounts]}
    return Scripted(Reply("tool_use", (Call("1", SUBMIT, answer),), model="scripted"))


class Knowing:
    """Opens the evidence of the true causes and submits the true explanation."""

    def __init__(self, desk: Desk, truth: Truth) -> None:
        self.d, self.case = desk, desk.case
        self.causes = [h for h in truth.main if h.provable]
        self.causes += [h for h in truth.hidden if not h.main and h.provable and h.cause not in {x.cause for x in self.causes}
                        and sum(abs(v) for v in h.effects.values()) > 0.08 * sum(abs(v) for v in desk.case.to_explain.values())]
        merged: dict[str, Hidden] = {}
        for h in self.causes:                                  # the same cause twice in a case is one line
            if h.cause in merged:
                for a, v in h.effects.items():
                    merged[h.cause].effects[a] = merged[h.cause].effects.get(a, 0.0) + v
            else:
                merged[h.cause] = Hidden(h.event, h.cause, h.evidence, h.main, dict(h.effects), h.first_day, h.last_day)
        self.causes = list(merged.values())

    def period(self, h: Hidden) -> tuple[str, str]:
        """The days of the cause that lie in the months of the case."""
        first = pd.Period(self.case.months[0], "M").start_time.date()
        last = pd.Period(self.case.month, "M").end_time.date()
        a, b = max(first, pd.Timestamp(h.first_day).date()), min(last, pd.Timestamp(h.last_day).date())
        return (str(a), str(b)) if a <= b else (str(first), str(last))

    def calls(self) -> tuple[Call, ...]:
        unit, first, last = self.case.unit, self.case.months[0], self.case.month
        year = self.d.q.year
        out = [("find_documents", {"unit": unit, "types": [], "first_month": f"{year - 1}-11", "last_month": last})]
        if unit == "ALL":
            out.append(("find_documents", {"unit": unit, "types": ["store_note"], "first_month": first, "last_month": last}))
            out.append(("find_documents", {"unit": unit, "types": ["lease"], "first_month": f"{year}-01", "last_month": last}))
        out.append(("list_invoices", {"unit": unit, "first_month": max(str(pd.Period(first, "M") - 1), f"{year}-01"), "last_month": last}))
        for h in self.causes:
            a, b = self.period(h)
            out.append(("compare_sales", {"unit": unit, "first_day": a, "last_day": b, "product_group": None}))
            out.append(("sales", {"unit": unit, "first_day": a, "last_day": b, "by": "product_group"}))
        out += [("records", {"kind": k, "unit": unit, "first_month": first, "last_month": last}) for k in
                ("opening_hours", "hours_worked", "stock_outs", "stock_counts", "returns", "parcels", "deliveries", "sales_by_channel")]
        out.append(("holiday_calendar", {}))
        for account in self.case.accounts:
            out += [("ledger_entries", {"unit": unit, "account": account, "month": m}) for m in self.case.months]
            out += [("budget_basis", {"unit": unit, "account": account, "month": m}) for m in self.case.months]
            out.append(("account_by_month", {"unit": unit, "account": account}))
        return tuple(Call(str(i), n, a) for i, (n, a) in enumerate(out))

    # ------------------------------------------------------------------ the submission

    def _amounts(self, h: Hidden, account: str, used: set[str]) -> list[str]:
        """The computed effects that come closest to the true amount."""
        target = h.effects[account]
        options = {f"E2.{i + 1}.effect_eur": r.effect_eur for i, r in enumerate(self.case.parts.itertuples()) if r.account == account and r.component != SMALL_PARTS}
        options = {k: v for k, v in options.items() if k not in used}
        options |= {f"-{k}": -self.d.amount(k, account) for k in used if k.startswith("E") and not k.startswith("E2.") and k.endswith(f".{account}_effect_eur") and f"-{k}" not in used}
        sets = [c for n in range(1, len(options) + 1) for c in combinations(options, n)]
        best = min(sets, key=lambda c: (abs(sum(options[k] for k in c) - target), len(c)), default=())
        error = abs(sum(options[k] for k in best) - target) if best else abs(target)
        a, b = self.period(h)
        column = f"{account}_effect_eur"
        for e in self.d.evidence.values():
            if e.table is not None and column in e.table and (str(e.first), str(e.last)) == (a, b) and abs(e.table[column].sum() - target) < 0.8 * error:
                names = [f"{e.id}.{i + 1}.{column}" for i in range(len(e.table))]
                if not used & set(names):
                    return names
        return list(best)

    def _find(self, kinds: list[str], h: Hidden) -> list[str]:
        """Evidence of the right kind; for documents the one that belongs to this cause."""
        def score(e: object) -> tuple:
            near = abs((pd.Timestamp(e.issued or e.first) - pd.Timestamp(h.first_day)).days)
            return (not (e.table is not None or self._right_document(e, h)), near)
        found = sorted((e for e in self.d.evidence.values() if set(e.kinds) & set(kinds)), key=score)
        proof = [e for e in found if e.table is None or not e.table.empty]
        if kinds == self.d.cfg.cause[h.cause].proof:
            return [proof[0].id] if proof else []
        systems = {self.d.cfg.system_of(k) for k in self.d.cfg.cause[h.cause].proof}
        other = [e for e in found if not {self.d.cfg.system_of(k) for k in e.kinds} & systems]
        return [other[0].id] if other else []

    def _right_document(self, e: object, h: Hidden) -> bool:
        words = {"street_works": ("pipes", "building site", "paved"), "competitor_opening": ("home store", "furniture and decoration", "home-goods shop"), "energy_use": ("heating", "air conditioning"),
                 "pay_rise": ("agreement",), "carrier_price": ("rise by",), "supplier_price": ("therefore raise",), "rent_indexation": ("rises by",), "energy_price": ("changes from",),
                 "promotion_change": ("moves", "cancelled", "New promotion", "In addition"), "campaign_change": ("shared campaign of the stores", "is cut by", "Extra advertising")}
        return any(w in e.text for w in words.get(h.cause, ("",)))

    def _invoice(self, h: Hidden) -> list[str]:
        """The invoice that was booked in the wrong place: the largest one that fits the amount."""
        target = max((abs(v) for v in h.effects.values()), default=0.0)
        found = [e for e in self.d.evidence.values() if e.kinds == ("supplier_invoice",) and e.table is None]
        q = self.d.q
        amounts = dict(q.df("SELECT doc_id, amount::DOUBLE FROM invoice WHERE list_contains(?, unit_id)", q.units(self.case.unit)).itertuples(index=False, name=None))
        return [min(found, key=lambda e: abs(amounts.get(e.id, 0.0) - target)).id] if found else []

    def submit(self, _: object) -> Reply:
        used: set[str] = set()
        causes = []
        for h in sorted(self.causes, key=lambda h: -sum(abs(v) for v in h.effects.values())):
            m = self.d.cfg.cause[h.cause]
            effects = []
            for a in h.effects:
                if a in self.case.accounts and abs(h.effects[a]) > 0.05 * abs(self.case.to_explain[a]) and (refs := self._amounts(h, a, used)):
                    used |= set(refs)
                    effects.append({"account": a, "amounts": refs})
            proof = self._invoice(h) if m.correction and h.cause != "budget_error" else self._find(m.proof, h)
            if effects:
                causes.append({"cause": h.cause, "text": f"{m.label}.", "proof": proof, "support": self._find(m.support, h), "effects": effects})
        left = [{"account": a, "text": "No proof was found."} for a in self.case.accounts]
        answer = {"summary": "The evidence is listed below.", "causes": causes, "unexplained": left, "evidence_conflict": False, "conflict_text": None}
        return Reply("tool_use", (Call("submit", SUBMIT, answer),), model="scripted")

    def model(self) -> Scripted:
        return Scripted(Reply("tool_use", self.calls(), model="scripted"), self.submit)
