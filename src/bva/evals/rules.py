"""Fixed rules alone: what a careful programmer can do without a language model.

The rules use every figure, and the kind, date and unit of a document. They do not read its text.
That is their limit: a store note counts as a store note, whether it is about road works or about a
new lamp, so causes that only a note can prove stay open.

The result has the same form as the agent's submission and goes through the same check.
"""

from __future__ import annotations

import pandas as pd

from ..agent.case import SMALL_PARTS
from ..agent.loop import Run
from ..agent.tools import Desk
from ..agent.verify import Verifier
from ..db.queries import month_range

Found = tuple[str, list[str], list[str], dict[str, list[str]]]      # cause, proof, support, amounts by account
SHARE = 0.20                   # a component matters from this share of the variance on


class Rules:
    def __init__(self, desk: Desk) -> None:
        self.d, self.case, self.unit = desk, desk.case, desk.case.unit
        self.month, self.first = desk.case.month, desk.case.months[0]
        self.free = {f"E2.{i + 1}.effect_eur": r for i, r in enumerate(desk.case.parts.itertuples()) if r.component != SMALL_PARTS}
        self.found: list[Found] = []

    # ------------------------------------------------------------------ help

    def ask(self, name: str, **args: object) -> str:
        """Use a tool and return the number of the last evidence it opened."""
        self.d.call(name, args)
        ids = self.d.log[-1]["evidence"]
        return ids[-1] if ids else ""

    def table(self, evidence: str) -> pd.DataFrame:
        e = self.d.evidence.get(evidence)
        return e.table if e is not None and e.table is not None else pd.DataFrame()

    def documents(self, kind: str, back: int = 2) -> list[str]:
        """Documents of a kind issued up to `back` months before the case, without the yearly plans and price lists."""
        start = max(str(pd.Period(self.first, "M") - back), f"{self.d.q.year - 1}-11")
        self.d.call("find_documents", {"unit": self.unit, "types": [kind], "first_month": start, "last_month": self.month})
        return [i for i in self.d.log[-1]["evidence"] if kind == "lease" or self.d.evidence[i].issued.year == self.d.q.year]

    def parts(self, account: str, *words: str, up: bool | None = None) -> list[str]:
        """Components of an account that are large enough and not used yet."""
        need = SHARE * abs(self.case.to_explain.get(account, 0.0))
        return [ref for ref, r in self.free.items() if r.account == account and abs(r.effect_eur) >= need and (up is None or (r.effect_eur > 0) == up)
                and (not words or any(w in r.component for w in words))]

    def add(self, cause: str, proof: list[str], support: list[str], amounts: dict[str, list[str]]) -> None:
        amounts = {a: free for a, refs in amounts.items() if (free := [r for r in refs if r in self.free])}     # no amount is used twice
        if not (proof and proof[0] and support and support[0] and amounts):
            return
        if any(c == cause for c, *_ in self.found):
            return
        for refs in amounts.values():
            for ref in refs:
                self.free.pop(ref)
        self.found.append((cause, proof, support, amounts))

    # ------------------------------------------------------------------ corrections first

    def budget(self) -> None:
        amounts, proof, support = {}, [], []
        for a in self.case.accounts:
            if refs := self.parts(a, "Budget line differs"):
                amounts[a] = refs
                proof.append(self.ask("budget_basis", unit=self.unit, account=a, month=self.month))
                support.append(self.ask("account_by_month", unit=self.unit, account=a))
        self.add("budget_error", proof, support, amounts)

    def bookings(self) -> None:
        """An invoice of this unit whose month or account is not the one it was booked in."""
        if self.unit == "ALL" or not any(self.parts(a) for a in self.case.accounts if a not in ("net_sales", "cost_of_goods", "staff", "shrinkage")):
            return
        q = self.d.q
        f = q.df("""SELECT e.doc_id, e.account, e.month AS booked, strftime(i.service_from, '%Y-%m') AS service, i.description, e.amount::DOUBLE AS amount,
                           (SELECT any_value(w.account) FROM budget_workpaper w WHERE w.unit_id = e.unit_id AND w.item = i.description) AS planned
                    FROM ledger_entry e JOIN invoice i USING (doc_id) JOIN document d USING (doc_id) WHERE d.doc_date <= ? AND e.unit_id = ? AND (e.month = ? OR strftime(i.service_from, '%Y-%m') = ?)""", self.d.known_until, self.unit, self.month, self.month)
        for cause, rows in (("wrong_month", f[f.booked != f.service]), ("wrong_account", f[f.planned.notna() & (f.planned != f.account)])):
            for r in rows.itertuples():
                amounts = {a: [ref for ref in self.parts(a) if r.description in self.free[ref].component] for a in {r.account, r.planned or r.account} & set(self.case.accounts)}
                if not any(amounts.values()):
                    continue
                self.ask("list_invoices", unit=self.unit, first_month=r.service, last_month=r.service)
                self.add(cause, [r.doc_id], [self.ask("ledger_entries", unit=self.unit, account=r.account, month=min(r.booked, self.month))], amounts)

    # ------------------------------------------------------------------ costs

    def costs(self) -> None:
        def ledger(a: str) -> str:
            return self.ask("ledger_entries", unit=self.unit, account=a, month=self.month)
        case = self.case.to_explain
        if "rent" in case and self.parts("rent", up=True):
            self.add("rent_indexation", self.documents("lease", 11), [ledger("rent")], {"rent": self.parts("rent", up=True)})
        if "marketing" in case and self.parts("marketing"):
            self.add("campaign_change", self.documents("campaign_plan"), [ledger("marketing")], {"marketing": self.parts("marketing")})
        if "energy" in case and self.parts("energy", ": price"):
            self.add("energy_price", self.documents("energy_contract", 11), [ledger("energy")], {"energy": self.parts("energy", ": price")})
        if "freight" in case and self.parts("freight", ": price", up=True):
            self.add("carrier_price", self.documents("carrier_notice", 11), [self.ask("records", kind="parcels", unit=self.unit, first_month=self.month, last_month=self.month)],
                     {"freight": self.parts("freight", ": price", up=True)})
        if "shrinkage" in case and self.parts("shrinkage", up=True):
            self.add("stock_loss", [self.ask("records", kind="stock_counts", unit=self.unit, first_month=self.first, last_month=self.month)], [ledger("shrinkage")],
                     {"shrinkage": self.parts("shrinkage", up=True)})
        if "staff" in case:
            hours = self.ask("records", kind="hours_worked", unit=self.unit, first_month=self.first, last_month=self.month)
            if self.parts("staff", "Agency", up=True):
                self.ask("list_invoices", unit=self.unit, first_month=self.first, last_month=self.month)
                bills = [i for i in self.d.log[-1]["evidence"] if "agency_invoice" in self.d.evidence[i].kinds]
                self.add("agency_staff", [hours], bills[:1], {"staff": self.parts("staff", "Agency", up=True)})
            if self.parts("staff", "Overtime", up=True):
                self.add("overtime", [hours], [ledger("staff")], {"staff": self.parts("staff", "Overtime", up=True)})
            if self.parts("staff", "Cost per hour", up=True):
                self.add("pay_rise", self.documents("pay_notice", 11), [hours], {"staff": self.parts("staff", "Cost per hour", up=True)})

    # ------------------------------------------------------------------ sales and cost of goods

    def sales(self) -> None:
        accounts = [a for a in ("net_sales", "cost_of_goods") if a in self.case.to_explain]
        if not accounts:
            return
        first, last = month_range(self.first, self.month)

        def compare(a: object = first, b: object = last, group: str | None = None) -> str:
            return self.ask("compare_sales", unit=self.unit, first_day=str(a), last_day=str(b), product_group=group)

        def every(*words: str, up: bool | None = None) -> dict[str, list[str]]:
            return {a: self.parts(a, *words, up=up) for a in accounts}
        if any(every("Purchase price", up=True).values()):
            self.add("supplier_price", self.documents("supplier_letter", 11), [self.ask("records", kind="deliveries", unit=self.unit, first_month=self.first, last_month=self.month)],
                     every("Purchase price", up=True))
        if any(every("Returns").values()):
            self.add("returns_rise", [self.ask("records", kind="returns", unit=self.unit, first_month=self.first, last_month=self.month)], [compare()], every("Returns", up=False))
        if any(every("Holidays").values()):
            self.add("calendar_shift", [self.ask("holiday_calendar")], [compare() if self.unit == "ALL" else self.ask("sales", unit=self.unit, first_day=str(first), last_day=str(last), by="month")],
                     every("Holidays"))
        less, everything = every("Quantity", "Mix", up=False), every("Quantity", "Mix", "Price paid")
        if any(less.values()):
            closed = self.ask("records", kind="opening_hours", unit=self.unit, first_month=self.first, last_month=self.month)
            t = self.table(closed)
            if self.unit != "ALL" and len(t) and (t.days_closed_unusually + t.days_with_shorter_hours).any():
                self.add("store_closure", [closed], [self.ask("records", kind="hours_worked", unit=self.unit, first_month=self.first, last_month=self.month)], less)
            empty = self.ask("records", kind="stock_outs", unit=self.unit, first_month=self.first, last_month=self.month)
            t = self.table(empty)
            if len(t):
                gone = t[(t["products"] == t.products_in_group) & (t.units >= (20 if self.unit == "ALL" else 1))]
                effect = {a: 0.0 for a in accounts}
                shown = ""
                for group in gone.product_group.unique():                      # what the empty shelves cost, from the sales of these groups
                    shown = compare(group=group)
                    for a in accounts:
                        effect[a] += self.table(shown)[f"{a}_effect_eur"].sum()
                if shown and sum(effect.values()) < 0.5 * sum(self.case.to_explain[a] for a in accounts):
                    self.add("stock_out", [empty], [shown], less)
        if self.unit in ("ALL", "WEB"):
            channel = self.ask("records", kind="sales_by_channel", unit=self.unit, first_month=self.month, last_month=self.month)
            t = self.table(channel)
            if len(t) and t.stores_against_budget_pct.iloc[-1] < -2 and t.webshop_against_budget_pct.iloc[-1] > 10:
                self.add("web_share", [channel], [self.ask("records", kind="parcels", unit="WEB", first_month=self.month, last_month=self.month)], every("Quantity"))
        parts = self.case.parts[self.case.parts.account == "net_sales"].set_index("component").effect_eur
        price, pieces = parts.get("Price paid per piece", 0.0), sum(v for k, v in parts.items() if k.startswith("Quantity"))
        if price * pieces < 0 and abs(price) > 0.15 * abs(pieces) and (plans := self.documents("promotion_plan")):
            self.add("promotion_change", plans[-1:], [compare()], everything)              # price and quantity move against each other
        quantity = sum(abs(self.free[r].effect_eur) for a in accounts for r in self.parts(a, "Quantity"))
        mix = every("Mix")
        if sum(abs(self.free[r].effect_eur) for refs in mix.values() for r in refs) > 2 * quantity:
            groups = self.ask("sales", unit=self.unit, first_day=str(first), last_day=str(last), by="product_group")
            self.add("product_mix", [groups], [self.ask("budget_basis", unit=self.unit, account="net_sales", month=self.month)], mix)

    def submission(self) -> dict:
        self.budget()
        self.bookings()
        self.costs()
        self.sales()
        names = self.d.cfg.cause
        causes = [{"cause": c, "text": f"{names[c].label}.", "proof": p, "support": s, "effects": [{"account": a, "amounts": refs} for a, refs in amounts.items()]}
                  for c, p, s, amounts in self.found]
        left = [{"account": a, "text": "No rule applies."} for a in self.case.accounts]
        return {"summary": " ".join(c["text"] for c in causes) or "No rule applies.", "causes": causes, "unexplained": left, "evidence_conflict": False, "conflict_text": None}


def run_rules(desk: Desk) -> Run:
    run = Run(desk.case.id, outcome="submitted", models=["rules"])
    s = Rules(desk).submission()
    run.submissions, run.explanation, run.calls = [s], Verifier(desk).check(s), desk.log
    if run.explanation.problems:
        run.outcome, run.failed_checks, run.problems = "submitted, check failed", 1, [run.explanation.problems]
    return run
