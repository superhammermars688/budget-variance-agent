"""Split a variance into parts that add up to it, to the cent.

The parts say what moved: quantity, price, mix, hours, kWh, one missing invoice. They do not say why.
A cause may explain a part only if the evidence supports it.

For one store the part that all stores share is taken out of every component as well: each
component is reduced by the median of the same component in the 24 stores, in per cent of their budgets.
"""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from .variance import ALL_STORES, load_monthly, with_shared_part

REST = "Normal differences between stores"
KEYS = ["unit_id", "month"]


def _pivot(df: pd.DataFrame, value: str) -> pd.DataFrame:
    return df.pivot_table(index=KEYS, columns="product_group", values=value, aggfunc="sum", fill_value=0.0)


class Bridge:
    """All components of all variances of the year; read once from the checked database."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con
        self.year = int(con.execute("SELECT max(month) FROM monthly").fetchall()[0][0][:4])
        self.monthly = with_shared_part(load_monthly(con))
        self.kind = dict(con.execute("SELECT unit_id, kind FROM unit").fetchall())
        self.name = dict(con.execute("SELECT unit_id, unit_name FROM unit").fetchall())
        self.line = self.monthly.set_index(["account", *KEYS])
        self.parts: list[pd.DataFrame] = []
        self._trade()
        self._shrinkage()
        self._staff()
        self._items()
        self.raw = pd.concat(self.parts, ignore_index=True)
        self._own()

    def sql(self, q: str) -> pd.DataFrame:
        return self.con.execute(q).df()

    def add(self, account: str, component: str, effect: pd.Series) -> None:
        f = effect.rename("effect").rename_axis(KEYS).reset_index()
        self.parts.append(f.assign(account=account, component=component))

    # ------------------------------------------------------------------ sales and goods

    def calendar_factor(self) -> pd.Series:
        """Sales of a month with the real holidays, against the holidays the budget used (stores only).

        Weights of the weekdays and of the two weeks before Easter come from the sales of last year.
        """
        day = self.sql(f"""SELECT day, sum(paid_amount)::DOUBLE AS sales FROM trade_day JOIN unit USING (unit_id)
                           WHERE kind = 'store' AND year(day) = {self.year - 1} GROUP BY day ORDER BY day""")
        day["day"] = pd.to_datetime(day.day)
        real = self.sql("SELECT holiday, holiday_date AS day FROM holiday")
        plan = self.sql("SELECT holiday, planned_date AS day FROM budget_holiday")
        for f in (real, plan):
            f["day"] = pd.to_datetime(f.day)
        easter = {y: real[(real.holiday == "Easter Sunday") & (real.day.dt.year == y)].day.iloc[0] for y in (self.year - 1, self.year)}
        before = (easter[self.year - 1] - day.day).dt.days.between(1, 14)
        month, weekday = day.day.dt.month, day.day.dt.day_of_week
        usual = day[~before]
        level = usual.groupby(usual.day.dt.month).sales.mean()
        weight = (usual.sales / usual.day.dt.month.map(level)).groupby(usual.day.dt.day_of_week).mean()
        lift = (day.sales / month.map(level) / weekday.map(weight))[before].mean()
        days = pd.Series(pd.date_range(f"{self.year}-01-01", f"{self.year}-12-31"))

        def month_weight(closed: pd.Series, easter_sunday: pd.Timestamp) -> pd.Series:
            w = days.dt.day_of_week.map(weight).fillna(0.0).mask(days.isin(closed), 0.0)
            w = w.where(~(easter_sunday - days).dt.days.between(1, 14), w * lift)
            return w.groupby(days.dt.strftime("%Y-%m")).sum()
        planned = month_weight(plan.day, plan[plan.holiday == "Easter Sunday"].day.iloc[0])
        return month_weight(real.day, easter[self.year]) / planned

    def _trade(self) -> None:
        t = self.sql("""SELECT unit_id, strftime(day, '%Y-%m') AS month, product_group, sum(pieces)::DOUBLE AS sold, sum(returned_pieces)::DOUBLE AS back,
                               sum(paid_amount - paid_back)::DOUBLE AS net_sales, sum(goods_sold - goods_returned)::DOUBLE AS cost_of_goods FROM trade_day GROUP BY ALL""")
        now = t[t.month.str.startswith(str(self.year))]
        before = t[~t.month.str.startswith(str(self.year))].groupby("unit_id")[["sold", "back"]].sum()
        usual = before.back / before.sold                                                  # share of pieces returned last year
        plan = self.sql("SELECT unit_id, account, month, item AS product_group, quantity::DOUBLE AS q, rate_eur::DOUBLE AS r FROM budget_workpaper WHERE account IN ('net_sales', 'cost_of_goods')")
        sold, back = _pivot(now, "sold"), _pivot(now, "back")
        extra = back - sold.mul(sold.index.get_level_values("unit_id").map(usual), axis=0)  # pieces returned above the usual share
        kept = sold - back
        factor = self.calendar_factor()
        for account in ("net_sales", "cost_of_goods"):
            p = plan[plan.account == account]
            q0, r0 = _pivot(p, "q").reindex_like(kept), _pivot(p, "r").reindex_like(kept)
            value = _pivot(now, account).reindex_like(kept)
            each = value / kept.where(kept != 0)
            returns = (extra * each).fillna(0.0)
            q1, v1 = kept + extra, value + returns                                          # as if returns had been usual
            mean0 = (q0 * r0).sum(axis=1) / q0.sum(axis=1)
            quantity = (q1.sum(axis=1) - q0.sum(axis=1)) * mean0
            store = pd.Series(quantity.index.get_level_values("unit_id").map(self.kind) == "store", index=quantity.index)
            shift = (quantity.index.get_level_values("month").map(factor) - 1) * (q0 * r0).sum(axis=1) * store
            self.add(account, "Holidays on other dates than in the budget, estimate", shift)
            self.add(account, "Quantity sold, without the holiday estimate", quantity - shift)
            self.add(account, "Returns above the usual share", -returns.sum(axis=1))
            self.add(account, "Mix of the product groups", (q1 * r0).sum(axis=1) - q1.sum(axis=1) * mean0)
            self.add(account, "Price paid per piece" if account == "net_sales" else "Purchase price per piece", (v1 - q1 * r0).sum(axis=1))
            self._entry(account, (q0 * r0).sum(axis=1))

    def _entry(self, account: str, worked_out: pd.Series) -> None:
        """The budget line against its own workpaper. More than a rounding difference is an error in the budget."""
        line = self.line.loc[account].budget
        self.add(account, "Budget line differs from its workpaper", worked_out.reindex(line.index).fillna(0.0) - line)

    # ------------------------------------------------------------------ stock losses and staff

    def _shrinkage(self) -> None:
        n = self.sql(f"""SELECT unit_id, month, sum(loss_amount)::DOUBLE AS eur FROM stock_count
                         WHERE month >= '{self.year}' GROUP BY ALL""").set_index(KEYS)
        p = self.sql("SELECT unit_id, month, quantity::DOUBLE AS q, rate_eur::DOUBLE AS r FROM budget_workpaper WHERE account = 'shrinkage'").set_index(KEYS)
        self.add("shrinkage", "Pieces missing at the stock count, at purchase price", n.eur - p.q * p.r)
        self._entry("shrinkage", p.q * p.r)

    def _staff(self) -> None:
        h = self.sql("SELECT unit_id, strftime(work_date, '%Y-%m') AS month, sum(paid_hours)::DOUBLE AS paid, sum(overtime_hours)::DOUBLE AS over FROM hours_day GROUP BY ALL").set_index(KEYS)
        last = h[h.index.get_level_values("month") < str(self.year)].groupby("unit_id").sum()
        h = h[h.index.get_level_values("month") >= str(self.year)]
        usual = pd.Series(h.index.get_level_values("unit_id").map(last.over / last.paid), index=h.index)
        c = self.sql(f"SELECT unit_id, month, gl_label, sum(amount)::DOUBLE AS eur FROM ledger_entry WHERE account = 'staff' AND month >= '{self.year}' GROUP BY ALL")
        c = c.pivot_table(index=KEYS, columns="gl_label", values="eur", fill_value=0.0).reindex(h.index).fillna(0.0)
        c = c.reindex(columns=[*{"Wages", "Overtime", "Agency staff"} | set(c.columns)], fill_value=0.0)
        p = self.sql("SELECT unit_id, month, quantity::DOUBLE AS q, rate_eur::DOUBLE AS r FROM budget_workpaper WHERE account = 'staff'").set_index(KEYS).reindex(h.index)
        rate = c["Overtime"] / h.over
        normal = h.paid * (1 + usual)
        self.add("staff", "Paid hours, with the usual overtime", (normal - p.q) * p.r)
        self.add("staff", "Overtime above the usual share", (h.over - usual * h.paid) * rate)
        self.add("staff", "Agency staff", c["Agency staff"])
        self.add("staff", "Cost per hour", c["Wages"] + usual * h.paid * rate - normal * p.r)
        for other in sorted(set(c.columns) - {"Wages", "Overtime", "Agency staff"}):
            self.add("staff", f"{other}, not in the budget", c[other])
        self._entry("staff", p.q * p.r)

    # ------------------------------------------------------------------ costs that arrive as invoices

    def _items(self) -> None:
        accounts = "('energy', 'freight', 'rent', 'marketing', 'other_unit_costs', 'head_office')"
        a = self.sql(f"""SELECT e.unit_id, e.account, e.month, coalesce(i.description, e.entry_text) AS item, sum(e.amount)::DOUBLE AS eur, sum(i.quantity)::DOUBLE AS q
                         FROM ledger_entry e LEFT JOIN invoice i USING (doc_id) WHERE e.account IN {accounts} AND e.month >= '{self.year}' GROUP BY ALL""")
        p = self.sql(f"SELECT unit_id, account, month, item, quantity::DOUBLE AS q0, rate_eur::DOUBLE AS r0, unit_of_measure AS uom FROM budget_workpaper WHERE account IN {accounts}")
        f = a.merge(p, how="outer", on=["account", *KEYS, "item"])
        f["plan"] = (f.q0 * f.r0).fillna(0.0)
        f["eur"] = f.eur.fillna(0.0)
        counted = f.uom.isin(["kWh", "parcels"]) & f.q.notna()
        known = set(zip(p.account, p.item, strict=True))
        for (account, item), g in f.groupby(["account", "item"], sort=True):
            g, n = g.set_index(KEYS), counted.loc[g.index]
            if n.any():
                what = "kWh used" if item in ("Electricity", "Heating") else "number"
                use = pd.Series(np.where(n, (g.q - g.q0) * g.r0, 0.0), index=g.index)
                self.add(account, f"{item}: {what}", use)
                self.add(account, f"{item}: price", g.eur - g.plan - use)
            else:
                self.add(account, item if (account, item) in known else f"{item}, not in the budget", g.eur - g.plan)
        for account, g in p.assign(v=p.q0 * p.r0).groupby("account"):
            self._entry(account, g.groupby(KEYS).v.sum())

    # ------------------------------------------------------------------ one store without the shared part

    def _own(self) -> None:
        every = ["account", "component"]
        wide = self.raw.pivot_table(index=["account", *KEYS], columns="component", values="effect", aggfunc="sum")
        budget = self.line.budget.reindex(wide.index)
        store = wide.index.get_level_values("unit_id").map(self.kind) == "store"
        share = wide[store].fillna(0.0).div(budget[store].replace(0.0, np.nan), axis=0)
        middle = share.groupby(level=["account", "month"]).median()
        shared = middle.reindex(pd.MultiIndex.from_arrays([wide.index.get_level_values("account"), wide.index.get_level_values("month")]))
        shared.index = wide.index
        own = wide - shared.mul(budget, axis=0).where(pd.Series(store, index=wide.index), 0.0).fillna(0.0)
        self.own = own.stack().rename("effect").reset_index().sort_values(["account", *KEYS], kind="stable")
        self.order = {k: i for i, k in enumerate(dict.fromkeys(zip(self.raw.account, self.raw.component, strict=True)))}
        self.every = every

    def explain(self, unit: str, account: str, months: list[str], own: bool = True, single: pd.DataFrame | None = None) -> pd.DataFrame:
        """Components of one variance. `own`: for a store, without the part all stores share.

        `single`: for all stores together, the unit_id and month of the stores whose own part has a case of its own.

        The components are rounded to cents; the last row takes what is left, so that the sum is exact.
        """
        line = self.monthly[(self.monthly.account == account) & self.monthly.month.isin(months)]
        if unit == ALL_STORES:
            line, table = line[line.kind == "store"], self.raw
            table = table[table.unit_id.map(self.kind) == "store"]
            target = line.variance.sum()
            if single is not None and len(single):
                cases = single[KEYS].drop_duplicates()
                target -= line.merge(cases, on=KEYS).own.sum()
                extra = self.own[self.own.account == account].merge(cases, on=KEYS)
                table = pd.concat([table, extra.assign(effect=-extra.effect)], ignore_index=True)
        else:
            line = line[line.unit_id == unit]
            table = self.own if own else self.raw
            table = table[table.unit_id == unit]
            target = (line.own if own else line.variance).sum()
        table = table[(table.account == account) & table.month.isin(months)]
        out = table.groupby("component").effect.sum().round(2)
        out = out[out.abs() >= 1].reset_index()
        out = out.sort_values("component", key=lambda s: s.map(lambda c: self.order[account, c]), ignore_index=True)
        rest = round(target - out.effect.sum(), 2)
        if rest:
            out.loc[len(out)] = [REST if own and self.kind.get(unit) == "store" else "Rounding", rest]
        return out
