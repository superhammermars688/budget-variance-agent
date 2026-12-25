"""Hide causes in 2026 and record what each one did, to the cent.

An event changes the arrays of the world (or the budget) and nothing else. Its effect is measured
as the change in "actual minus budget" for every unit, account and month. The effects therefore add
up exactly: variance = normal variation + sum of all events.

Most events concern one store or the webshop. Some concern all stores together. A few have a cause
that is not in the cause map, a few lack their document, and in a few the document does not fit
the figures. The agent must notice that.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from .world import ELECTRICITY, HEAT, Invoice, World

FIRST = 12                 # January 2026 in the month axis of the world
OUTSIDE = ("large_order", "street_festival", "transport_strike", "new_levy")


@dataclass
class Event:
    cause: str                                   # key of the cause map, or one of OUTSIDE
    units: list[int]
    start: int                                   # day index
    end: int                                     # day index, inclusive
    scope: str                                   # one_unit or all_stores
    evidence: str = "complete"                   # complete, missing or conflict
    facts: dict = field(default_factory=dict)    # what the documents say
    impact: np.ndarray | None = None             # units and head office, accounts, 12 months, cents
    id: str = ""

    @property
    def in_map(self) -> bool:
        return self.cause not in OUTSIDE


class Injector:
    """Draws events, applies them to a world and measures their effect."""

    def __init__(self, world: World, missing: float = 0.09, conflict: float = 0.09) -> None:
        self.x, self.a = world, world.a
        self.modes = [1 - missing - conflict, missing, conflict]
        self.rng = world.streams.get("events")
        self.events: list[Event] = []
        self.late: list[tuple[Event, Callable[[], None]]] = []   # corrections, after everything else
        self.normal = world.ledger_amounts()[:, :, FIRST:] - world.budget
        self.busy: dict[tuple[int, int], int] = {}               # (unit, month) -> number of events
        self.used_invoices: set[tuple[int, str, int]] = set()
        self.once: set[tuple[str, int]] = set()                  # what happens to a store once a year

    # ------------------------------------------------------------------ helpers

    def days(self, m: int) -> tuple[int, int]:
        """First and last day of month m (0-11 in 2026)."""
        s = self.x.starts
        return int(s[FIRST + m]), int(s[FIRST + m + 1] - 1) if m < 11 else len(self.x.days) - 1

    def need(self, unit: int, account: str, m: int, low: float = 1.3, high: float = 2.6) -> float:
        """An amount in cents that clearly passes the limits for one unit."""
        limit = self.x.cfg.policy.selection.one_unit
        budget = self.x.budget[unit, self.a[account], m]
        return max(limit.share_of_budget * budget, limit.amount_eur * 100) * self.rng.uniform(low, high)

    def sales_factor(self, unit: int, m: int, start: int, end: int) -> float:
        """Share of the sales between two days that must move so that month m passes the limits."""
        a, b = self.days(m)
        weight = self.x.demand[unit, :, a:b + 1].sum(axis=0)
        part = weight[max(start - a, 0):end - a + 1].sum() / weight.sum()
        return self.need(unit, "net_sales", m) / self.x.budget[unit, self.a["net_sales"], m] / max(part, 1e-6)

    def scale(self, units: list[int] | slice, products: np.ndarray | slice, d: slice, factor: float | np.ndarray) -> None:
        """Multiply the pieces sold; returns follow the sales."""
        x = self.x
        for u in range(x.nu)[units] if isinstance(units, slice) else units:
            q = x.qty[u, products, d]
            share = np.divide(x.ret[u, products, d], q, out=np.zeros(q.shape), where=q > 0)
            new = np.floor(q * factor + self.rng.random(q.shape)).astype(np.int64)
            x.qty[u, products, d] = new
            x.ret[u, products, d] = np.minimum(np.floor(new * share + self.rng.random(q.shape) * (share > 0)).astype(np.int64), new)

    def record(self, event: Event, change: Callable[[], None]) -> None:
        x = self.x
        actual, budget = x.ledger_amounts()[:, :, FIRST:], x.budget.copy()
        change()
        event.impact = (x.ledger_amounts()[:, :, FIRST:] - actual) - (x.budget - budget)
        self.events.append(event)

    def free(self, m: int, months: int = 1, sizes: tuple[str, ...] = ("large", "medium", "small"), limit: int = 1) -> int | None:
        x = self.x
        options = [i for i, u in enumerate(x.units) if u.size in sizes
                   and all(self.busy.get((i, k), 0) < limit for k in range(m, min(m + months, 12)))]
        return int(self.rng.choice(options)) if options else None

    def occupy(self, unit: int, m: int, months: int = 1) -> None:
        for k in range(m, min(m + months, 12)):
            self.busy[unit, k] = self.busy.get((unit, k), 0) + 1

    def pick_mode(self, conflict: bool = True) -> str:
        return str(self.rng.choice(["complete", "missing", "conflict" if conflict else "complete"], p=self.modes))

    def period(self, m: int, low: int, high: int) -> tuple[int, int]:
        """A period that starts in the first ten days of month m."""
        a, _ = self.days(m)
        start = a + int(self.rng.integers(0, 10))
        return start, min(start + int(self.rng.integers(low, high + 1)) - 1, len(self.x.days) - 1)

    # ------------------------------------------------------------------ one store or the webshop

    def store_closure(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        x, a = self.x, self.days(m)[0]
        shorter = self.rng.random() < 0.35
        start = a + int(self.rng.integers(2, 9))
        if shorter:
            end = start + int(self.rng.integers(13, 19))
            cut = min(self.sales_factor(u, m, start, end), 0.45)
        else:
            end, cut = start, 1.0
            while self.sales_factor(u, m, start, end) > 1 and end < start + 9:
                end += 1
        d = slice(start, end + 1)

        def change() -> None:
            self.scale([u], slice(None), d, 1 - cut)
            minutes = x.open_minutes[u, d]
            x.not_worked[u, d] = np.rint((x.regular[u, d] - x.absence[u, d]) * cut * 10) / 10
            x.open_minutes[u, d] = np.rint(minutes * (1 - cut) / 30).astype(np.int64) * 30
        why = str(self.rng.choice(["a burst water pipe", "a failure of the heating", "repairs to the sprinkler system", "a power failure"]))
        self.record(Event("store_closure", [u], start, end, "one_unit", facts={"why": why, "shorter": shorter}), change)
        self.occupy(u, m)
        return True

    def _fewer_customers(self, cause: str, m: int, low: int, high: int, months: int) -> bool:
        if (u := self.free(m, months)) is None:
            return False
        start, end = self.period(m, low, high)
        month_end = self.days(m)[1]
        cut = min(self.sales_factor(u, m, start, min(end, month_end)), 0.42)
        mode = self.pick_mode()
        self.record(Event(cause, [u], start, end, "one_unit", mode), lambda: self.scale([u], slice(None), slice(start, end + 1), 1 - cut))
        self.occupy(u, m, months)
        return True

    def street_works(self, m: int) -> bool:
        return self._fewer_customers("street_works", m, 20, 42, 2)

    def transport_strike(self, m: int) -> bool:
        return self._fewer_customers("transport_strike", m, 9, 14, 1)

    def competitor_opening(self, m: int) -> bool:
        if (u := self.free(m, 3)) is None or ("competitor", u) in self.once:
            return False
        self.once.add(("competitor", u))
        start, end = self.period(m, 400, 400)
        cut = min(self.sales_factor(u, m, start, self.days(m)[1]), 0.30)
        # customers try the new store for two months; a smaller part stays away for good
        fade = np.where(np.arange(end - start + 1) < 60, cut, cut * 0.35)
        self.record(Event("competitor_opening", [u], start, end, "one_unit", self.pick_mode()),
                    lambda: self.scale([u], slice(None), slice(start, end + 1), 1 - fade[None, :]))
        self.occupy(u, m, 3)
        return True

    def street_festival(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        start, end = self.period(m, 8, 13)
        plus = min(self.sales_factor(u, m, start, end), 0.7)
        self.record(Event("street_festival", [u], start, end, "one_unit"),
                    lambda: self.scale([u], slice(None), slice(start, end + 1), 1 + plus))
        self.occupy(u, m)
        return True

    def stock_out(self, m: int) -> bool:
        if (u := self.free(m, 2)) is None:
            return False
        x = self.x
        big = [g for g in range(x.ng) if x.w.groups[x.groups[g]].share >= 0.13]
        chosen = sorted(int(g) for g in self.rng.choice(big, size=2 if self.rng.random() < 0.4 else 1, replace=False))
        start, end = self.period(m, 16, 32)
        products = np.flatnonzero(np.isin(x.group_of, chosen))
        event = Event("stock_out", [u], start, end, "one_unit", facts={"groups": chosen})
        self.record(event, lambda: self._no_stock([u], products, start, end))
        self.occupy(u, m, 2)
        return True

    def _no_stock(self, units: list[int], products: np.ndarray, start: int, end: int) -> None:
        self.scale(units, products, slice(start, end + 1), 0.0)
        for u in units:                              # an entry that lies inside the longer one is dropped
            self.x.stock_outs = [s for s in self.x.stock_outs if not (s[0] == u and s[1] in products and s[2] <= end and s[3] >= start)]
            self.x.stock_outs += [(u, int(p), start, end) for p in products]

    def promotion_change(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        start, end = self.period(m, 6, 9)
        rate = float(self.rng.choice([0.20, 0.25]))
        groups = [int(g) for g in range(self.x.ng)]
        event = Event("promotion_change", [u], start, end, "one_unit", self.pick_mode(), {"kind": "added", "groups": groups, "discount": rate})
        self.record(event, lambda: self._set_discount([u], groups, slice(start, end + 1), rate, extra_hours=True))
        self.occupy(u, m)
        return True

    def _set_discount(self, units: list[int], groups: list[int], d: slice, rate: float, extra_hours: bool = False) -> None:
        x = self.x
        for g in groups:
            old = x.discount[units[0], g, d]
            factor = (1 + x.uplift * rate) / (1 + x.uplift * old)
            self.scale(units, np.flatnonzero(x.group_of == g), d, factor[None, :])
            for u in units:
                x.discount[u, g, d] = rate
        if extra_hours:
            for u in units:
                x.overtime[u, d] = np.rint((x.overtime[u, d] + 0.06 * x.regular[u, d]) * 10) / 10

    def product_mix(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        a, b = self.days(m)
        up = self.rng.random() < 0.4
        event = Event("product_mix", [u], a, b, "one_unit", facts={"up": up})
        self.record(event, lambda: self._shift_mix([u], slice(a, b + 1), up, self.rng.uniform(0.30, 0.45)))
        self.occupy(u, m)
        return True

    def _shift_mix(self, units: list[int], d: slice, up: bool, size: float) -> None:
        """Customers buy more of the dear and less of the cheap groups, or the reverse. Pieces stay the same."""
        x = self.x
        dear = np.isin([x.groups[g] for g in x.group_of], ["furniture", "lighting", "textiles"])
        cheap = np.isin([x.groups[g] for g in x.group_of], ["candles", "tableware", "decoration"])
        for u in units:
            many, few = x.qty[u][cheap][:, d].sum(), x.qty[u][dear][:, d].sum()
            moved = few * size
            sign = 1 if up else -1
            self.scale([u], np.flatnonzero(dear), d, 1 + sign * size)
            self.scale([u], np.flatnonzero(cheap), d, 1 - sign * moved / many)

    def returns_rise(self, m: int) -> bool:
        x = self.x
        web = self.rng.random() < 0.4 and self.busy.get((x.web, m), 0) < 1
        u = x.web if web else self.free(m)
        if u is None:
            return False
        big = [g for g in range(x.ng) if x.w.groups[x.groups[g]].share >= 0.13]
        chosen = sorted(int(g) for g in self.rng.choice(big, size=2, replace=False))
        a, b = self.days(m)
        products = np.flatnonzero(np.isin(x.group_of, chosen))
        sold = (x.qty - x.ret)[u][products][:, a:b + 1] * x.unit_price()[u][products][:, a:b + 1]
        rate = min(self.need(u, "net_sales", m, 1.3, 2.0) / sold.sum(), 0.6)

        def change() -> None:
            q, r = x.qty[u][products][:, a:b + 1], x.ret[u][products][:, a:b + 1]
            extra = np.floor((q - r) * rate + self.rng.random(q.shape)).astype(np.int64)
            block = x.ret[u, :, a:b + 1]
            block[products] = np.minimum(r + extra, q)
            x.defects.append((u, products, a, b))
            if u == x.web:
                x.ship_web_orders()
        self.record(Event("returns_rise", [u], a, b, "one_unit", facts={"groups": chosen}), change)
        self.occupy(u, m)
        return True

    def large_order(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        x, a = self.x, self.days(m)[0]
        day = a + int(self.rng.integers(6, 20))
        while x.open_minutes[u, day] == 0:
            day += 1
        products = np.flatnonzero(np.isin([x.groups[g] for g in x.group_of], ["textiles", "tableware", "kitchen"]))
        amount = self.need(u, "net_sales", m, 1.3, 2.2)
        price = x.unit_price()[u, products, day]
        pieces = np.maximum(np.rint(amount / len(products) / price), 1).astype(np.int64)

        def change() -> None:
            x.qty[u, products, day] += pieces
            x.bulk[u, day] += pieces.sum()
        self.record(Event("large_order", [u], day, day, "one_unit"), change)
        self.occupy(u, m)
        return True

    def stock_loss(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        x, g = self.x, int(self.rng.integers(0, self.x.ng))
        pieces = int(self.need(u, "shrinkage", m, 1.3, 3.0) / x.count_cost[g, 1])

        def change() -> None:
            x.missing[u, g, FIRST + m] += pieces
            x.book_stock[u, g, FIRST + m] = max(x.book_stock[u, g, FIRST + m], int(x.missing[u, g, FIRST + m] * 1.6))
        a, b = self.days(m)
        event = Event("stock_loss", [u], b - int(self.rng.integers(3, 15)), b, "one_unit", facts={"group": g, "water": self.rng.random() < 0.6})
        self.record(event, change)
        self.occupy(u, m)
        return True

    def overtime(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        x, (a, b) = self.x, self.days(m)
        hours = self.need(u, "staff", m) / (x.hourly[FIRST + m] * x.w.staff["overtime_premium"])
        shape = x.regular[u, a:b + 1] / x.regular[u, a:b + 1].sum()

        def change() -> None:
            x.overtime[u, a:b + 1] = np.rint((x.overtime[u, a:b + 1] + hours * shape) * 10) / 10
        self.record(Event("overtime", [u], a, b, "one_unit"), change)
        self.occupy(u, m)
        return True

    def agency_staff(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        x, (a, b) = self.x, self.days(m)
        start = a + int(self.rng.integers(0, 6))
        end = min(start + int(self.rng.integers(17, 24)), b)
        hours = self.need(u, "staff", m) / (x.w.staff["agency_hourly_price"] * 100)
        d = slice(start, end + 1)
        shape = x.regular[u, d] / x.regular[u, d].sum()

        def change() -> None:
            x.agency[u, d] = np.rint((x.agency[u, d] + hours * shape) * 10) / 10
            x.absence[u, d] = np.rint(np.minimum(x.absence[u, d] + hours * shape * 1.05, x.regular[u, d]) * 10) / 10
        self.record(Event("agency_staff", [u], start, end, "one_unit"), change)
        self.occupy(u, m)
        return True

    def campaign_change(self, m: int) -> bool:
        x = self.x
        web = self.rng.random() < 0.3 and self.busy.get((x.web, m), 0) < 1
        u = x.web if web else self.free(m)
        if u is None:
            return False
        a, b = self.days(m)
        amount = int(self.need(u, "marketing", m, 1.3, 2.8) // 100 * 100)
        cancelled = web and self.rng.random() < 0.5
        mode = self.pick_mode()

        def change() -> None:
            if cancelled:
                inv = self.find(u, "leaflets", FIRST + m)
                inv.amount -= amount
            else:
                what = "Extra online advertising" if web else "Extra local campaign: radio and posters"
                x.invoices.append(Invoice(u, "6200", "Brightline Media", FIRST + m, amount, what, "extra_campaign", planned=False))
        event = Event("campaign_change", [u], a, b, "one_unit", mode, {"kind": "reduced" if cancelled else "added", "amount": amount})
        self.record(event, change)
        self.occupy(u, m)
        return True

    def new_levy(self, m: int) -> bool:
        if (u := self.free(m)) is None:
            return False
        a, b = self.days(m)
        amount = int(self.need(u, "other_unit_costs", m, 1.3, 2.2))
        self.record(Event("new_levy", [u], a, b, "one_unit", facts={"amount": amount}),
                    lambda: self.x.invoices.append(Invoice(u, "6420", "Municipality", FIRST + m, amount,
                                                           "New levy on packaging and street cleaning", "levy", planned=False)))
        self.occupy(u, m)
        return True

    def rent_indexation(self, m: int) -> bool:
        """One index step a year for a store, and none if all leases already had theirs."""
        if (u := self.free(m, 2, ("large",))) is None or ("rent", u) in self.once or len(self.once & {("rent", k) for k in self.stores}) >= 3:
            return False
        self.once.add(("rent", u))
        rate = float(np.round(self.rng.uniform(0.085, 0.12), 3))
        a, _ = self.days(m)
        self.record(Event("rent_indexation", [u], a, len(self.x.days) - 1, "one_unit", facts={"rate": rate}),
                    lambda: self._raise_rent([u], m, rate))
        self.occupy(u, m, 2)
        return True

    def _raise_rent(self, units: list[int], m: int, rate: float) -> None:
        for inv in self.x.invoices:
            if inv.tag == "rent" and inv.unit in units and inv.service >= FIRST + m:
                inv.amount = int(round(inv.amount * (1 + rate)))

    def energy_use(self, m: int) -> bool:
        if (u := self.free(m, 1, ("large", "medium"))) is None:
            return False
        x = self.x
        k = HEAT if m in (0, 1, 2, 10, 11) else ELECTRICITY
        extra = np.rint(self.need(u, "energy", m, 1.25, 1.9) / x.energy_price[k, FIRST + m])
        a, b = self.days(m)

        def change() -> None:
            x.kwh[u, k, FIRST + m] += extra
        event = Event("energy_use", [u], a + int(self.rng.integers(0, 6)), b, "one_unit", self.pick_mode(), {"kind": "fault", "carrier": k})
        self.record(event, change)
        self.occupy(u, m)
        return True

    def carrier_price(self, m: int) -> bool:
        x, u = self.x, self.x.web
        rate = float(np.round(self.rng.uniform(0.07, 0.13), 3))
        a, _ = self.days(m)

        def change() -> None:
            x.parcel_price[:, FIRST + m:] = np.rint(x.parcel_price[:, FIRST + m:] * (1 + rate))
        self.record(Event("carrier_price", [u], a, len(x.days) - 1, "one_unit", facts={"rate": rate}), change)
        return True

    # ------------------------------------------------------------------ corrections, applied last

    def find(self, unit: int, tag: str, service: int) -> Invoice:
        return next(i for i in self.x.invoices if (i.unit, i.tag, i.service) == (unit, tag, service))

    def _candidates(self, m: int, tags: tuple[str, ...], months: tuple[int, ...]) -> list[Invoice]:
        """Invoices of month m that are large enough to pass the limits in all given months."""
        x, limit = self.x, self.x.cfg.policy.selection.one_unit
        out = []
        for inv in x.invoices:
            if inv.tag in tags and inv.service == FIRST + m and (inv.unit, inv.tag, inv.service) not in self.used_invoices:
                account = self.a[x.gl_account[inv.gl]]
                need = [max(limit.share_of_budget * x.budget[inv.unit, account, k], limit.amount_eur * 100) for k in months]
                if inv.amount > 1.25 * max(need) and all(self.busy.get((inv.unit, k), 0) < 1 for k in months):
                    out.append(inv)
        return out

    def wrong_month(self, m: int) -> bool:
        if m > 10:
            return False
        options = self._candidates(m, ("service", "campaign", "leaflets", "audit", "insurance", "rent"), (m, m + 1))
        options = [i for i in options if i.tag != "rent" or self.rng.random() < 0.15]
        if not options:
            return False
        inv = options[int(self.rng.integers(0, len(options)))]
        self.used_invoices.add((inv.unit, inv.tag, inv.service))
        event = Event("wrong_month", [inv.unit], self.days(m)[0], self.days(m + 1)[1], "one_unit", facts={"tag": inv.tag})

        def change() -> None:
            inv.booked = inv.service + 1
        self.late.append((event, change))
        for k in (m, m + 1):
            self.occupy(inv.unit, k)
        return True

    def wrong_account(self, m: int) -> bool:
        confused = {"service": "6100", "campaign": "6300", "leaflets": "6430"}
        options = self._candidates(m, tuple(confused), (m,))
        if not options:
            return False
        inv = options[int(self.rng.integers(0, len(options)))]
        self.used_invoices.add((inv.unit, inv.tag, inv.service))
        a, b = self.days(m)
        event = Event("wrong_account", [inv.unit], a, b, "one_unit", facts={"tag": inv.tag, "gl": confused[inv.tag]})

        def change() -> None:
            inv.booked_gl = confused[inv.tag]
        self.late.append((event, change))
        self.occupy(inv.unit, m)
        return True

    def budget_error(self, m: int) -> bool:
        x = self.x
        u = self.free(m)
        if u is None:
            return False
        service = m + 1 in x.w.other_costs["service_months"] and x.units[u].size != "small"
        account = "other_unit_costs" if service else str(self.rng.choice(["staff", "rent"]))
        k = self.a[account]
        old = int(x.budget[u, k, m])
        if service:
            new = old - next(i.amount for i in x.invoice_plan if (i.unit, i.tag, i.service) == (u, "service", FIRST + m)) // 1000 * 1000
            kind = "forgotten"
        else:
            digits = str(old // 1000)                   # tens of euro, as entered: two digits change places
            swaps = [int(digits[:i] + digits[i + 1] + digits[i] + digits[i + 2:]) * 1000 for i in range(len(digits) - 1)]
            swaps = [s for s in swaps if self.need(u, account, m, 1.15, 1.15) < abs(s - old) < 0.6 * old]
            if not swaps:
                return False
            new, kind = int(self.rng.choice(swaps)), "digits"
        a, b = self.days(m)

        def change() -> None:
            x.budget[u, k, m] = new
        self.late.append((Event("budget_error", [u], a, b, "one_unit", facts={"kind": kind, "account": account}), change))
        self.occupy(u, m)
        return True

    # ------------------------------------------------------------------ all stores together

    @property
    def stores(self) -> list[int]:
        return list(range(self.x.web))

    def all_calendar(self) -> None:
        x = self.x

        def change() -> None:
            right = x.plan
            x.plan = x.make_plan(copied=True)
            x.budget += x.plan.amounts - right.amounts
        self.record(Event("calendar_shift", self.stores, self.days(2)[0], self.days(5)[1], "all_stores"), change)

    def all_stock_out(self, m: int) -> None:
        x = self.x
        g = int(self.rng.choice([g for g in range(x.ng) if 0.12 <= x.w.groups[x.groups[g]].share <= 0.17]))
        start, end = self.period(m, 11, 19)
        products = np.flatnonzero(x.group_of == g)
        self.record(Event("stock_out", self.stores, start, end, "all_stores", facts={"groups": [g]}),
                    lambda: self._no_stock(self.stores, products, start, end))

    def all_promotion(self, m: int) -> None:
        """A planned promotion is cancelled or moved to the next month, or a new one is added."""
        x = self.x
        planned = [p for p in x.w.promotions["plan"] if int(p["start"][:2]) == m + 1]
        d = None
        if planned:
            p = planned[0]
            groups, rate = [x.groups.index(g) for g in p["groups"]], p["discount"]
            d = x.promo_days(p["start"], p["days"], 2026)
            moved = m < 11 and self.rng.random() < 0.6
            new = slice(d.start + 35, d.stop + 35) if moved and d.stop + 35 <= len(x.days) else None
            kind = "moved" if new else "cancelled"
        else:
            groups = sorted(int(g) for g in self.rng.choice(x.ng, size=3, replace=False))
            rate, (start, end) = 0.20, self.period(m, 11, 14)
            new, kind = slice(start, end + 1), "added"

        def change() -> None:
            if d:
                self._set_discount(self.stores, groups, d, 0.0)
            if new:
                self._set_discount(self.stores, groups, new, rate, extra_hours=True)
        facts = {"kind": kind, "groups": groups, "discount": rate, "name": planned[0]["name"] if planned else "Autumn offers" if m > 7 else "Fresh start",
                 "old": (d.start, d.stop - 1) if d else None, "new": (new.start, new.stop - 1) if new else None}
        start = d.start if d else new.start
        self.record(Event("promotion_change", self.stores, start, (new or d).stop - 1, "all_stores", facts=facts), change)

    def all_supplier_price(self, m: int) -> None:
        x = self.x
        s = str(self.rng.choice(list(x.w.suppliers)))
        rate, (a, _) = float(np.round(self.rng.uniform(0.10, 0.15), 3)), self.days(m)
        products = np.flatnonzero(np.isin(x.group_of, [g for g in range(x.ng) if x.supplier_of[g] == s]))

        def change() -> None:
            x.purchase[products, a:] = np.rint(x.purchase[products, a:] * (1 + rate)).astype(np.int64)
        self.record(Event("supplier_price", [*self.stores, x.web], a, len(x.days) - 1, "all_stores", facts={"supplier": s, "rate": rate}), change)

    def all_web_share(self, m: int) -> None:
        x, months = self.x, int(self.rng.integers(2, 4))
        a, b = self.days(m)[0], self.days(min(m + months - 1, 11))[1]
        cut = self.rng.uniform(0.032, 0.045)
        d = slice(a, b + 1)

        def change() -> None:
            sales = x.budget[:, self.a["net_sales"], m]
            self.scale(self.stores, slice(None), d, 1 - cut)
            self.scale([x.web], slice(None), d, 1 + cut * sales[:x.web].sum() / sales[x.web] * 0.9)
            x.ship_web_orders()
        self.record(Event("web_share", [*self.stores, x.web], a, b, "all_stores"), change)

    def all_pay_rise(self, m: int) -> None:
        x, rate = self.x, float(np.round(self.rng.uniform(0.03, 0.045), 3))

        def change() -> None:
            x.hourly[FIRST + m:] = np.rint(x.hourly[FIRST + m:] * (1 + rate))
        self.record(Event("pay_rise", [*self.stores, x.web], self.days(m)[0], len(x.days) - 1, "all_stores", facts={"rate": rate}), change)

    def all_campaign(self, m: int) -> None:
        x = self.x
        later = m + 1 <= 11 and self.rng.random() < 0.6

        def change() -> None:
            for u in self.stores:
                inv = self.find(u, "campaign", FIRST + m)
                if later:
                    inv.service += 1
                    inv.booked += 1
                else:
                    x.invoices.remove(inv)
        facts = {"kind": "moved" if later else "cancelled", "from": m, "to": m + 1 if later else None}
        self.record(Event("campaign_change", self.stores, self.days(m)[0], self.days(m + 1 if later else m)[1], "all_stores", facts=facts), change)
        self.used_invoices |= {(u, "campaign", FIRST + k) for u in self.stores for k in (m, m + 1)}

    def all_rent(self, m: int) -> None:
        rate = float(np.round(self.rng.uniform(0.034, 0.05), 3))
        self.once |= {("rent", u) for u in self.stores}
        self.record(Event("rent_indexation", self.stores, self.days(m)[0], len(self.x.days) - 1, "all_stores", facts={"rate": rate}),
                    lambda: self._raise_rent(self.stores, m, rate))

    def all_energy_price(self, m: int) -> None:
        x, up = self.x, self.rng.random() < 0.7
        rate = float(np.round(self.rng.uniform(0.38, 0.55) if up else self.rng.uniform(-0.42, -0.36), 2))

        def change() -> None:
            x.energy_price[ELECTRICITY, FIRST + m:] = np.round(x.energy_price[ELECTRICITY, FIRST + m:] * (1 + rate), 1)
        self.record(Event("energy_price", self.stores, self.days(m)[0], len(x.days) - 1, "all_stores", facts={"rate": rate}), change)

    def all_weather(self, m: int) -> None:
        x, cold = self.x, self.rng.random() < 0.6
        factor = self.rng.uniform(1.42, 1.6) if cold else self.rng.uniform(0.45, 0.58)

        def change() -> None:
            x.kwh[:, HEAT, FIRST + m] = np.rint(x.kwh[:, HEAT, FIRST + m] * factor)
        self.record(Event("energy_use", self.stores, *self.days(m), "all_stores", facts={"kind": "cold" if cold else "mild", "carrier": HEAT}), change)

    # ------------------------------------------------------------------ a year of events

    ONE_UNIT = ("store_closure", "street_works", "competitor_opening", "stock_out", "promotion_change", "product_mix",
                "returns_rise", "stock_loss", "overtime", "agency_staff", "campaign_change", "rent_indexation",
                "energy_use", "wrong_month", "wrong_account", "budget_error")

    def year(self, per_month: tuple[int, int] = (6, 8), outside: float = 0.08) -> list[Event]:
        """Events for a whole year: a few for all stores, the others spread over units and months."""
        rng = self.rng
        self.all_calendar()
        lasting = [str(c) for c in rng.permutation(["all_supplier_price", "all_pay_rise", "all_rent", "all_energy_price"])[:3]]
        for name, (lo, hi) in zip(lasting, ((1, 4), (5, 8), (8, 11)), strict=True):
            getattr(self, name)(int(rng.integers(lo, hi)))
        promo = int(rng.choice([0, 8, 10]))
        self.all_promotion(promo)
        self.all_promotion(int(rng.choice([6, 7])))
        free = [k for k in (0, 1, 6, 7, 8, 9, 10) if k not in (promo, promo + 1)]
        web_start, stock = (int(v) for v in rng.choice(free, size=2, replace=False))
        self.all_web_share(web_start)
        self.all_stock_out(stock)
        self.all_campaign(int(rng.choice([k - 1 for k in self.x.w.marketing["campaign_months"]])))
        self.all_weather(int(rng.choice([0, 1, 10, 11])))
        self.carrier_price(int(rng.integers(3, 10)))

        queue: list[str] = []
        for m in range(12):
            wanted, tries = int(rng.integers(per_month[0], per_month[1] + 1)), 0
            while wanted and tries < 60:
                tries += 1
                if rng.random() < outside:
                    placed = getattr(self, str(rng.choice(OUTSIDE)))(m)
                else:
                    if len(queue) < 6:
                        queue += [str(c) for c in rng.permutation(self.ONE_UNIT)]
                    name = queue[0]
                    placed = getattr(self, name)(m)
                    queue.remove(name)
                    if not placed:
                        queue.append(name)
                wanted -= placed
        for event, change in self.late:
            self.record(event, change)
        order = sorted(range(len(self.events)), key=lambda k: (self.events[k].start, self.events[k].cause, self.events[k].units[0]))
        self.events = [self.events[k] for k in order]
        for n, e in enumerate(self.events, 1):
            e.id = f"E{n:03d}"
        return self.events
