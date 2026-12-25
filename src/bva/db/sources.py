"""Write the source systems and the hidden answers.

Each system keeps its own unit codes, its own way to write a month and its own sign, as systems in a
company do. `build.py` brings them together. The hidden answers go to a separate file that only
the grading program opens.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from .. import SYNTHETIC_NOTICE, __version__
from ..data.documents import Document, invoice_number
from ..data.inject import FIRST, Event, Injector
from ..data.world import World
from .connect import database, new

EUR = "CAST({c} * CAST(0.01 AS DECIMAL(3,2)) AS DECIMAL(14,2))"       # cents to euro, exact


class SourceWriter:
    def __init__(self, world: World, documents: list[Document], con: duckdb.DuckDBPyConnection) -> None:
        self.x, self.docs, self.con = world, documents, con
        self.codes = [world.cfg.mapping.units[u] for u in world.unit_ids]
        self.rng = world.streams.get("source systems")
        self.month_end = [pd.Timestamp(2025 + m // 12, m % 12 + 1, 1) + pd.offsets.MonthEnd(0) for m in range(24)]

    def code(self, system: str) -> np.ndarray:
        return np.array([getattr(c, system) for c in self.codes], dtype=object)

    def table(self, name: str, df: pd.DataFrame, money: tuple[str, ...] = (), casts: dict[str, str] | None = None) -> None:
        """Create a table. Columns in `money` are in cents and become euro with two decimals."""
        self.con.register("frame", df)
        casts = casts or {}
        cols = [f"{EUR.format(c=f'CAST({c} AS DECIMAL(16,2))')} AS {c}" if c in money
                else f"CAST({c} AS {casts[c]}) AS {c}" if c in casts else c for c in df.columns]
        self.con.execute(f"CREATE TABLE {name} AS SELECT {', '.join(cols)} FROM frame")
        self.con.unregister("frame")

    def cells(self, x: np.ndarray, *names: str) -> pd.DataFrame:
        """The non-zero cells of an array as rows."""
        where = np.nonzero(x)
        return pd.DataFrame({**dict(zip(names, where, strict=True)), "value": x[where]})

    # ------------------------------------------------------------------ till, warehouse, roster

    def till(self) -> None:
        x, shop = self.x, self.code("till")
        date = x.days.strftime("%d.%m.%Y").to_numpy()
        price = x.unit_price().astype(np.int64)
        art = np.array(x.articles, dtype=object)
        for name, pieces in (("sales", x.qty), ("refunds", x.ret)):
            f = self.cells(pieces, "u", "p", "d")
            u, p, d, n = f.u.to_numpy(), f.p.to_numpy(), f.d.to_numpy(), f.value.to_numpy()
            listed, paid = n * x.list_price[p, x.year[d]], n * price[u, p, d]
            df = pd.DataFrame({"shop": shop[u], "sale_date": date[d], "article": art[p], "pieces": n})
            if name == "sales":
                df = df.assign(list_amount=listed, discount_amount=listed - paid, paid_amount=paid)
                self.table("till.sales", df, ("list_amount", "discount_amount", "paid_amount"))
            else:
                self.table("till.refunds", df.assign(paid_back=paid), ("paid_back",))
        u, d = np.nonzero(x.open_minutes >= 0)
        self.table("till.opening", pd.DataFrame({"shop": shop[u], "sale_date": date[d], "open_minutes": x.open_minutes[u, d]}))
        f = self.cells(x.receipts(), "u", "d")
        self.table("till.receipts", pd.DataFrame({"shop": shop[f.u], "sale_date": date[f.d], "receipts": f.value}))
        self.table("till.articles", pd.DataFrame({"article": art, "article_name": x.article_names,
                                                  "product_group": [x.w.groups[x.groups[g]].label for g in x.group_of]}))

    def warehouse(self) -> None:
        x, place = self.x, self.code("warehouse")
        iso = x.days.strftime("%Y-%m-%d").to_numpy()
        art = np.array(x.articles, dtype=object)
        change = np.ones_like(x.purchase, dtype=bool)
        change[:, 1:] = x.purchase[:, 1:] != x.purchase[:, :-1]
        p, d = np.nonzero(change)
        self.table("warehouse.purchase_prices", pd.DataFrame({"article": art[p], "valid_from": iso[d], "purchase_price": x.purchase[p, d]}),
                   ("purchase_price",), {"valid_from": "DATE"})
        mondays = np.flatnonzero(x.weekday == 0)
        rows = []
        sold = (x.qty - x.ret).sum(axis=0)
        for d in mondays:
            need = sold[:, d:d + 7].sum(axis=1)
            rows.append(pd.DataFrame({"delivery_date": iso[d], "article": art, "supplier": [x.w.suppliers[x.supplier_of[g]] for g in x.group_of],
                                      "pieces": np.rint(need * self.rng.uniform(0.97, 1.05, x.np) / 6).astype(int) * 6, "purchase_price": x.purchase[:, d]}))
        df = pd.concat(rows, ignore_index=True)
        df.insert(0, "delivery_no", [f"GR-{k:06d}" for k in range(1, len(df) + 1)])
        self.table("warehouse.deliveries", df, ("purchase_price",), {"delivery_date": "DATE"})
        s = pd.DataFrame(sorted(x.stock_outs), columns=["u", "p", "a", "b"])
        last = len(iso) - 1
        self.table("warehouse.stock_outs", pd.DataFrame({"location": place[s.u], "article": art[s.p], "first_day": iso[s.a],
                                                         "last_day": iso[np.minimum(s.b, last)]}), casts={"first_day": "DATE", "last_day": "DATE"})
        f = self.cells(x.ret, "u", "p", "d")
        reason = self.rng.choice(["not needed", "wrong size or colour", "damaged"], size=len(f), p=[0.5, 0.35, 0.15]).astype(object)
        for u, products, a, b in x.defects:
            hit = (f.u == u) & f.p.isin(products) & f.d.between(a, b)
            reason[hit.to_numpy() & (self.rng.random(len(f)) < 0.8)] = "defect"
        self.table("warehouse.returns", pd.DataFrame({"location": place[f.u], "return_date": iso[f.d], "article": art[f.p], "pieces": f.value, "reason": reason}),
                   casts={"return_date": "DATE"})
        u, g, m = np.nonzero(x.book_stock >= 0)
        self.table("warehouse.stock_counts", pd.DataFrame({
            "location": place[u], "count_date": [self.month_end[k] for k in m], "product_group": [x.w.groups[x.groups[k]].label for k in g],
            "book_pieces": x.book_stock[u, g, m], "counted_pieces": x.book_stock[u, g, m] - x.missing[u, g, m],
            "unit_cost": x.count_cost[g, m // 12]}), ("unit_cost",), {"count_date": "DATE"})
        u, d = np.nonzero(x.parcels + x.return_parcels)
        self.table("warehouse.parcels", pd.DataFrame({"location": place[u], "ship_date": iso[d], "carrier": x.w.carrier, "parcels_sent": x.parcels[u, d],
                                                      "parcels_returned": x.return_parcels[u, d]}), casts={"ship_date": "DATE"})

    def roster(self) -> None:
        x, team = self.x, self.code("roster")
        u, d = np.nonzero(x.regular + x.overtime + x.agency)
        hours = "DECIMAL(9,1)"
        self.table("roster.hours", pd.DataFrame({
            "team": team[u], "work_date": x.days[d], "paid_hours": x.regular[u, d], "absence_hours": x.absence[u, d], "closed_hours": x.not_worked[u, d],
            "overtime_hours": x.overtime[u, d], "agency_hours": x.agency[u, d]}),
            casts={"work_date": "DATE", "paid_hours": hours, "absence_hours": hours, "closed_hours": hours, "overtime_hours": hours, "agency_hours": hours})

    # ------------------------------------------------------------------ documents, ledger, budget

    def documents(self) -> None:
        x, store = self.x, self.code("documents")
        self.table("documents.files", pd.DataFrame({
            "doc_no": [d.id for d in self.docs], "doc_type": [d.type for d in self.docs], "store": [store[d.unit] if d.unit is not None else None for d in self.docs],
            "doc_date": [d.date for d in self.docs], "sender": [d.sender for d in self.docs], "title": [d.title for d in self.docs],
            "body": [d.body for d in self.docs]}), casts={"doc_date": "DATE", "store": "VARCHAR"})
        rows = []
        for d in self.docs:
            if (v := d.invoice) is None:
                continue
            quantity, measure, price = None, None, None
            if v.tag in ("electricity", "heat"):
                k = int(v.tag == "heat")
                quantity, measure, price = x.kwh[v.unit, k, v.service], "kWh", x.energy_price[k, v.service] / 100
            elif v.tag in ("parcels", "return_parcels"):
                k = int(v.tag == "return_parcels")
                quantity = x.by_month((x.parcels, x.return_parcels)[k])[v.unit, v.service]
                measure, price = "parcels", x.parcel_price[k, v.service] / 100
            elif v.tag == "agency":
                quantity, measure, price = round(x.by_month(x.agency)[v.unit, v.service], 1), "hours", x.w.staff["agency_hourly_price"]
            start = self.month_end[v.service].replace(day=1)
            rows.append((d.id, invoice_number(d), store[v.unit], v.vendor, d.date, start, self.month_end[v.service], v.text, quantity, measure, price, v.amount))
        self.table("documents.invoices", pd.DataFrame(rows, columns=["doc_no", "invoice_no", "store", "vendor", "invoice_date", "service_from", "service_to",
                                                                     "description", "quantity", "unit_of_measure", "unit_price", "amount"]), ("amount",),
                   {"invoice_date": "DATE", "service_from": "DATE", "service_to": "DATE", "quantity": "DECIMAL(14,1)", "unit_price": "DECIMAL(9,4)"})

    def ledger(self) -> None:
        x, centre = self.x, self.code("ledger")
        price = x.unit_price().astype(np.int64)
        parts = []

        def entries(u: np.ndarray, gl: str | np.ndarray, m: np.ndarray, date: np.ndarray, cents: np.ndarray, ref: np.ndarray | str, text: np.ndarray | str) -> None:
            parts.append(pd.DataFrame({"m": m, "posting_date": date, "cost_centre": centre[u], "gl_account": gl, "amount": cents, "reference": ref, "entry_text": text}))
        end = np.array(self.month_end, dtype="datetime64[ns]")
        z = np.array([f"Z-{d:%Y%m%d}" for d in x.days], dtype=object)
        for gl, pieces, sign, text in (("3000", x.qty, -1, "Till closing"), ("3010", x.ret, 1, "Till closing, refunds")):
            value = np.einsum("upd,upd->ud", pieces, price)
            u, d = np.nonzero(value)
            entries(u, gl, x.month[d], x.days.to_numpy()[d], sign * value[u, d], z[d], text)
        group = np.array([x.w.groups[g].label for g in x.groups], dtype=object)
        sold = x.qty - x.ret
        for g in range(x.ng):
            goods = x.by_month(np.einsum("upd,pd->ud", sold[:, x.group_of == g], x.purchase[x.group_of == g]))
            u, m = np.nonzero(goods)
            entries(u, "4000", m, end[m], goods[u, m], "Month-end", f"Goods sold, {group[g]}")
        loss = x.stock_losses()
        u, g, m = np.nonzero(loss)
        entries(u, "4900", m, end[m], loss[u, g, m], "Stock count", np.array([f"Stock difference, {t}" for t in group], dtype=object)[g])
        for gl, table, text in zip(("5000", "5010"), x.wages(), ("Wages", "Overtime"), strict=True):
            u, m = np.nonzero(table)
            entries(u, gl, m, end[m], table[u, m], "Payroll run", text)
        inv = [(d.invoice, d.id, d.date) for d in self.docs if d.invoice] + [(v, "Payroll run", None) for v in x.invoices if not v.document]
        month = np.array([v.booked for v, _, _ in inv])
        entries(np.array([v.unit for v, _, _ in inv]), np.array([v.booked_gl for v, _, _ in inv], dtype=object), month, end[month] - np.timedelta64(1, "D"),
                np.array([v.amount for v, _, _ in inv]), np.array([r for _, r, _ in inv], dtype=object),
                np.array([v.text if not v.document else f"{v.vendor}: {v.text}" for v, _, _ in inv], dtype=object))
        df = pd.concat(parts, ignore_index=True).sort_values(["posting_date", "cost_centre", "gl_account", "reference", "entry_text"], kind="stable", ignore_index=True)
        df.insert(0, "entry_no", np.arange(1, len(df) + 1) + 100000)
        df.insert(1, "period", [f"{2025 + m // 12}/{m % 12 + 1:02d}" for m in df.pop("m")])
        self.table("ledger.entries", df, ("amount",), {"posting_date": "DATE"})
        self.con.execute("CREATE TABLE ledger.control_totals AS SELECT period, gl_account, count(*) AS entries, sum(amount)::DECIMAL(14,2) AS amount "
                         "FROM ledger.entries GROUP BY ALL ORDER BY ALL")

    def budget(self) -> None:
        x, unit = self.x, self.code("budget")
        line = {v: k for k, v in x.cfg.mapping.budget_lines.items()}
        month = [pd.Timestamp(2026, m + 1, 1).strftime("%b %y") for m in range(12)]
        level = {k: a.level for k, a in x.cfg.company.accounts.items()}
        rows = [(unit[u], line[k], month[m], int(x.budget[u, a, m])) for u in range(x.nu + 1) for k, a in x.a.items()
                if (level[k] == "head_office") == (u == x.hq) for m in range(12)]
        self.table("budget.lines", pd.DataFrame(rows, columns=["unit", "line", "month", "amount"]), ("amount",))
        self.con.execute("CREATE TABLE budget.totals AS SELECT line, sum(amount)::DECIMAL(14,2) AS amount FROM budget.lines GROUP BY ALL ORDER BY ALL")
        self.table("budget.workpaper", self._workpaper(unit, line, month),
                   casts={"quantity": "DECIMAL(14,1)", "rate_eur": "DECIMAL(14,4)"})
        days = {**{k: v for k, v in x.holidays(2026, copied=self.copied).items()},
                **{f"Closed {d}": pd.Timestamp(f"2026-{d}") for d in x.w.special_days["closed"]}}
        names = {"Closed 01-01": "New Year's Day", "Closed 05-01": "Labour Day", "Closed 12-25": "Christmas Day", "Closed 12-26": "Second Day of Christmas"}
        self.table("budget.holidays", pd.DataFrame({"holiday": [names.get(k, k) for k in days], "planned_date": list(days.values())}), casts={"planned_date": "DATE"})

    copied = False

    def _workpaper(self, unit: np.ndarray, line: dict[str, str], month: list[str]) -> pd.DataFrame:
        """How the planner worked out each line: a quantity times a rate."""
        x, p, s, rows = self.x, self.x.plan, self.x.w.staff, []
        group = [x.w.groups[g].label for g in x.groups]
        rate = s["hourly_cost"][2026] * (1 + s["overtime_share"] * (s["overtime_premium"] - 1))
        for u in range(x.nu):
            keep = 1 - x.return_rate[u]
            for m in range(12):
                def add(account: str, item: str, quantity: float, measure: str, rate_eur: float, u: int = u, m: int = m) -> None:
                    rows.append((unit[u], month[m], line[account], item, quantity, measure, rate_eur))
                for g, label in enumerate(group):
                    n = p.pieces[u, g, m] * keep
                    add("net_sales", label, n, "pieces after returns", (p.sales[u, g, m] - p.returned[u, g, m]) / n / 100)
                    add("cost_of_goods", label, n, "pieces after returns", p.goods[u, g, m] / n / 100)
                add("shrinkage", "Expected stock losses", x.count_plan[u, :, FIRST + m].sum(), "pieces", p.amounts[u, x.a["shrinkage"], m] / 100 / x.count_plan[u, :, FIRST + m].sum())
                add("staff", "Paid hours", p.hours[u, m], "hours", rate)
                if x.units[u].kind == "store":
                    for k, label in enumerate(("Electricity", "Heating")):
                        add("energy", label, x.kwh_plan[u, k, FIRST + m], "kWh", x.energy_price_plan[k, FIRST + m] / 100)
                    add("freight", "Parcels sent", p.amounts[u, x.a["freight"], m] / x.parcel_price_plan[0, FIRST], "parcels", x.parcel_price_plan[0, FIRST] / 100)
                else:
                    n = p.pieces[u, :, m].sum() / x.pieces_per_parcel
                    add("freight", "Parcels sent", n, "parcels", x.parcel_price_plan[0, FIRST] / 100)
                    add("freight", "Parcels returned", n * x.return_rate[u], "parcels", x.parcel_price_plan[1, FIRST] / 100)
        for v in x.invoice_plan:
            if v.service >= FIRST:
                rows.append((unit[v.unit], month[v.service - FIRST], line[x.gl_account[v.gl]], v.text, 1, "invoice", v.amount / 100))
        return pd.DataFrame(rows, columns=["unit", "month", "line", "item", "quantity", "unit_of_measure", "rate_eur"])

    def write(self) -> None:
        for s in ("till", "warehouse", "roster", "documents", "ledger", "budget"):
            self.con.execute(f"CREATE SCHEMA {s}")
        self.con.execute("CREATE TABLE main.about AS SELECT ? AS notice, ? AS version", [SYNTHETIC_NOTICE, __version__])
        self.till()
        self.warehouse()
        self.roster()
        self.documents()
        self.ledger()
        self.budget()


def write_sources(folder: Path, world: World, events: list[Event], documents: list[Document]) -> Path:
    path = database(folder, "sources")
    with new(path) as con:
        w = SourceWriter(world, documents, con)
        w.copied = any(e.cause == "calendar_shift" for e in events)
        w.write()
    return path


def write_answers(folder: Path, injector: Injector, documents: list[Document], seed: int) -> Path:
    """The hidden answers: which causes were planted, what each one did, which documents name it."""
    x, path = injector.x, database(folder, "answers")
    with new(path) as con:
        w = SourceWriter(x, documents, con)
        con.execute("CREATE TABLE about AS SELECT ? AS notice, ? AS version, ? AS seed", [SYNTHETIC_NOTICE, __version__, seed])
        ids = {c.key: c.id for c in x.cfg.causes}

        def plain(o: object) -> object:
            return o.item() if hasattr(o, "item") else str(o)
        w.table("event", pd.DataFrame([{
            "event_id": e.id, "cause_id": ids.get(e.cause), "cause": e.cause, "in_map": e.in_map, "scope": e.scope, "evidence": e.evidence,
            "first_day": x.days[e.start], "last_day": x.days[min(e.end, len(x.days) - 1)], "units": ",".join(x.unit_ids[u] for u in e.units),
            "facts": json.dumps(e.facts, default=plain)} for e in injector.events]), casts={"first_day": "DATE", "last_day": "DATE"})
        parts = []
        for e in injector.events:
            u, a, m = np.nonzero(e.impact)
            parts.append(pd.DataFrame({"event_id": e.id, "u": u, "a": a, "m": m, "amount": e.impact[u, a, m]}))
        u, a, m = np.nonzero(np.ones_like(injector.normal))
        for name, f in (("impact", pd.concat(parts, ignore_index=True)), ("normal_variation", pd.DataFrame({"u": u, "a": a, "m": m, "amount": injector.normal[u, a, m]}))):
            f.insert(f.columns.get_loc("u"), "unit_id", [x.unit_ids[k] for k in f.pop("u")])
            f.insert(f.columns.get_loc("a"), "account", [x.accounts[k] for k in f.pop("a")])
            f.insert(f.columns.get_loc("m"), "month", [f"2026-{k + 1:02d}" for k in f.pop("m")])
            w.table(name, f, ("amount",))
        w.table("event_document", pd.DataFrame([(d.event, d.id) for d in documents if d.event], columns=["event_id", "doc_id"]))
    return path
