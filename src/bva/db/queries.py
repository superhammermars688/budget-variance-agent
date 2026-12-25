"""The fixed queries. The agent chooses one and its parameters; it never writes SQL.

Each function returns a table. The end of a column name gives its unit: `_eur`, `_price` (euro with
decimals), `_pct`, `_day`. Every number the agent may cite comes from one of these tables.
"""

from __future__ import annotations

import datetime as dt

import duckdb
import pandas as pd

ALL = "ALL"
TRADE = ("net_sales", "cost_of_goods")


def month_range(first: str, last: str) -> tuple[dt.date, dt.date]:
    end = pd.Timestamp(f"{last}-01") + pd.offsets.MonthEnd(0)
    return dt.date.fromisoformat(f"{first}-01"), end.date()


class Queries:
    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con
        self.kind = dict(con.execute("SELECT unit_id, kind FROM unit").fetchall())
        self.names = dict(con.execute("SELECT unit_id, unit_name FROM unit").fetchall())
        self.year = int(con.execute("SELECT max(month) FROM monthly").fetchall()[0][0][:4])
        self.stores = sorted(k for k, v in self.kind.items() if v == "store")

    def df(self, sql: str, *p: object) -> pd.DataFrame:
        return self.con.execute(sql, list(p)).df()

    def units(self, unit: str) -> list[str]:
        return self.stores if unit == ALL else [unit]

    # ------------------------------------------------------------------ documents and invoices

    def documents(self, unit: str, types: list[str], first: dt.date, last: dt.date, limit: int = 30) -> pd.DataFrame:
        """Documents of the unit and of the whole company. Store notes of all stores only when asked for."""
        return self.df("""SELECT doc_id, doc_type, coalesce(unit_id, 'company') AS unit, doc_date, sender, title, body FROM document
                          WHERE doc_date BETWEEN ? AND ? AND doc_type NOT LIKE '%_invoice' AND (len(?) = 0 OR list_contains(?, doc_type))
                            AND (unit_id IS NULL OR unit_id = ? OR (? = 'ALL' AND list_contains(?, doc_type))) ORDER BY doc_date, doc_id LIMIT ?""",
                       first, last, types, types, unit, unit, types, limit)

    def invoices(self, unit: str, first: str, last: str, known_until: dt.date) -> pd.DataFrame:
        a, b = month_range(first, last)
        return self.df("""SELECT i.doc_id, doc_type, i.unit_id AS unit, vendor, description, service_from AS service_from_day, service_to AS service_to_day,
                                 quantity::DOUBLE AS quantity, unit_of_measure, unit_price::DOUBLE AS unit_price, amount::DOUBLE AS amount_eur, d.body, doc_date
                          FROM invoice i JOIN document d USING (doc_id) WHERE list_contains(?, i.unit_id) AND service_from BETWEEN ? AND ? AND doc_date <= ? ORDER BY service_from, i.doc_id""",
                       self.units(unit), a, b, known_until)

    # ------------------------------------------------------------------ ledger and budget

    def ledger(self, unit: str, account: str, month: str) -> pd.DataFrame:
        if unit == ALL or account in TRADE:
            return self.df("""SELECT gl_label AS ledger_account, coalesce(i.description, entry_text) AS text, count(DISTINCT e.unit_id) AS units, count(*) AS entries, sum(e.amount)::DOUBLE AS amount_eur
                              FROM ledger_entry e LEFT JOIN invoice i USING (doc_id) WHERE list_contains(?, e.unit_id) AND account = ? AND month = ? GROUP BY ALL ORDER BY amount_eur DESC""",
                           self.units(unit), account, month)
        return self.df("""SELECT entry_no::VARCHAR AS entry_no, posting_date AS posting_day, gl_label AS ledger_account, entry_text AS text, doc_id, amount::DOUBLE AS amount_eur
                          FROM ledger_entry WHERE unit_id = ? AND account = ? AND month = ? ORDER BY entry_no""", unit, account, month)

    def budget_basis(self, unit: str, account: str, month: str) -> pd.DataFrame:
        f = self.df("""SELECT item, sum(quantity)::DOUBLE AS quantity, any_value(unit_of_measure) AS unit_of_measure, (sum(quantity * rate_eur) / sum(quantity))::DOUBLE AS rate_price,
                              sum(quantity * rate_eur)::DOUBLE AS amount_eur
                       FROM budget_workpaper WHERE list_contains(?, unit_id) AND account = ? AND month = ? GROUP BY item ORDER BY amount_eur DESC""", self.units(unit), account, month)
        line = self.df("SELECT sum(amount)::DOUBLE AS n FROM budget_line WHERE list_contains(?, unit_id) AND account = ? AND month = ?", self.units(unit), account, month).n[0]
        f.loc[len(f)] = ["Total of the workpaper", None, None, None, f.amount_eur.sum()]
        f.loc[len(f)] = ["Budget line as entered", None, None, None, line]
        return f

    def holidays(self) -> pd.DataFrame:
        return self.df("""SELECT h.holiday, l.holiday_date AS last_year_day, b.planned_date AS used_in_budget_day, h.holiday_date AS real_day
                          FROM holiday h JOIN budget_holiday b USING (holiday) JOIN holiday l ON l.holiday = h.holiday AND year(l.holiday_date) = ? - 1
                          WHERE year(h.holiday_date) = ? ORDER BY real_day""", self.year, self.year)

    # ------------------------------------------------------------------ sales

    def sales(self, unit: str, first: dt.date, last: dt.date, by: str) -> pd.DataFrame:
        """Sales by week, day, month, product group or product, beside the same weekdays one year before."""
        units, year = self.units(unit), dt.timedelta(days=364)
        if by in ("product_group", "product"):
            key = "p.product_group" if by == "product_group" else "p.product_group || ', ' || p.article"
            f = self.df(f"""WITH s AS (SELECT {key} AS k, sum(pieces)::DOUBLE AS pieces, sum(paid_amount)::DOUBLE AS paid, sum(list_amount)::DOUBLE AS listed
                                       FROM sales_day JOIN product p USING (article) WHERE list_contains(?, unit_id) AND sale_date BETWEEN ? AND ? GROUP BY ALL),
                                 l AS (SELECT {key} AS k, sum(pieces)::DOUBLE AS pieces, sum(paid_amount)::DOUBLE AS paid
                                       FROM sales_day JOIN product p USING (article) WHERE list_contains(?, unit_id) AND sale_date BETWEEN ? AND ? GROUP BY ALL)
                            SELECT k, coalesce(s.pieces, 0) AS pieces, l.pieces AS pieces_last_year, s.paid / s.pieces AS average_price, l.paid / l.pieces AS average_last_year_price,
                                   100 * (1 - s.paid / s.listed) AS discount_pct, coalesce(s.paid, 0) AS gross_sales_eur, l.paid AS gross_sales_last_year_eur,
                                   100 * coalesce(s.paid, 0) / sum(s.paid) OVER () AS share_pct
                            FROM l LEFT JOIN s USING (k) ORDER BY k""", units, first, last, units, first - year, last - year).rename(columns={"k": by})
            if by == "product_group":
                plan = self.df("""SELECT item, sum(quantity * rate_eur)::DOUBLE AS eur FROM budget_workpaper WHERE list_contains(?, unit_id) AND account = 'net_sales'
                                  AND month BETWEEN ? AND ? GROUP BY item""", units, f"{first:%Y-%m}", f"{last:%Y-%m}")
                f["share_in_budget_pct"] = f.product_group.map(plan.set_index("item").eur / plan.eur.sum() * 100)
            return f
        step = {"day": "day", "week": "date_trunc('week', day)::DATE", "month": "date_trunc('month', day)::DATE"}[by]
        return self.df(f"""WITH t AS (SELECT day, sum(pieces)::DOUBLE AS pieces, sum(returned_pieces)::DOUBLE AS back, sum(paid_amount)::DOUBLE AS paid, sum(list_amount)::DOUBLE AS listed,
                                             sum(paid_amount - paid_back)::DOUBLE AS net FROM trade_day WHERE list_contains(?, unit_id) GROUP BY day),
                                r AS (SELECT sale_date AS day, sum(receipts)::DOUBLE AS receipts FROM receipt_day WHERE list_contains(?, unit_id) GROUP BY ALL),
                                d AS (SELECT unnest(generate_series(?::DATE, ?::DATE, INTERVAL 1 DAY))::DATE AS day),
                                x AS (SELECT d.day, r.receipts, t.*, lr.receipts AS receipts_ly, lt.net AS net_ly
                                      FROM d LEFT JOIN t ON t.day = d.day LEFT JOIN r ON r.day = d.day LEFT JOIN t lt ON lt.day = d.day - 364 LEFT JOIN r lr ON lr.day = d.day - 364)
                           SELECT {step} AS first_day, coalesce(sum(receipts), 0) AS receipts, sum(receipts_ly) AS receipts_last_year, coalesce(sum(pieces), 0) AS pieces,
                                  sum(paid) / sum(pieces) AS average_price, 100 * (1 - sum(paid) / sum(listed)) AS discount_pct, 100 * sum(back) / sum(pieces) AS returned_pct,
                                  coalesce(sum(net), 0) AS net_sales_eur, sum(net_ly) AS net_sales_last_year_eur
                           FROM x GROUP BY 1 ORDER BY 1""", units, units, first, last)

    def compare(self, unit: str, first: dt.date, last: dt.date, group: str | None) -> pd.DataFrame:
        """Sales and goods of a period against what was to be expected, month by month.

        One store: its budget, times what the other stores reached of their budgets in the same days
        (median). All stores together or the webshop: the same weekdays of last year, times the
        growth in the budget.
        """
        rows = []
        for m in pd.period_range(first, last, freq="M"):
            a, b = max(first, m.start_time.date()), min(last, m.end_time.date())
            now = self.df("""SELECT unit_id, product_group, sum(paid_amount - paid_back)::DOUBLE AS net_sales, sum(goods_sold - goods_returned)::DOUBLE AS cost_of_goods
                             FROM trade_day WHERE day BETWEEN ? AND ? AND (? IS NULL OR product_group = ?) GROUP BY ALL""", a, b, group, group)
            row = {"month": str(m), "from_day": a, "to_day": b}
            for account in TRADE:
                actual = now[now.unit_id.isin(self.units(unit))][account].sum()
                if self.kind.get(unit) == "store":
                    plan = self.df("SELECT unit_id, item AS product_group, (quantity * rate_eur)::DOUBLE AS plan FROM budget_workpaper WHERE account = ? AND month = ? AND (? IS NULL OR item = ?)",
                                   account, str(m), group, group)
                    f = plan[plan.unit_id.isin(self.stores)].merge(now, how="left", on=["unit_id", "product_group"]).fillna(0.0)
                    f["reached"] = f[account] / f.plan
                    others = f[f.unit_id != unit].groupby("product_group").reached.median()
                    mine = f[f.unit_id == unit].set_index("product_group").plan
                    expected = (mine * others).sum()
                else:
                    expected = self._from_last_year(unit, account, a, b, group)
                name = "sales" if account == "net_sales" else "goods"
                row |= {f"{name}_eur": actual, f"{name}_expected_eur": expected, f"{account}_effect_eur": actual - expected,
                        **({"sales_change_pct": 100 * (actual / expected - 1) if expected else None} if account == "net_sales" else {})}
            rows.append(row)
        return pd.DataFrame(rows)

    def _from_last_year(self, unit: str, account: str, a: dt.date, b: dt.date, group: str | None) -> float:
        column = "paid_amount - paid_back" if account == "net_sales" else "goods_sold - goods_returned"
        f = self.df(f"""WITH y AS (SELECT product_group, sum({column})::DOUBLE AS v, sum({column}) FILTER (day BETWEEN ? AND ?)::DOUBLE AS part
                                   FROM trade_day WHERE list_contains(?, unit_id) AND year(day) = ? GROUP BY ALL),
                             p AS (SELECT item AS product_group, sum(quantity * rate_eur)::DOUBLE AS plan FROM budget_workpaper WHERE list_contains(?, unit_id) AND account = ? GROUP BY ALL)
                        SELECT sum(coalesce(part, 0) * plan / v) AS n FROM y JOIN p USING (product_group) WHERE ? IS NULL OR product_group = ?""",
                    a - dt.timedelta(days=364), b - dt.timedelta(days=364), self.units(unit), self.year - 1, self.units(unit), account, group, group)
        return float(f.n[0] or 0.0)

    def channels(self, first: str, last: str) -> pd.DataFrame:
        return self.df("""WITH s AS (SELECT month, sum(actual) FILTER (kind = 'store')::DOUBLE AS a, sum(budget) FILTER (kind = 'store')::DOUBLE AS b, sum(prior_year) FILTER (kind = 'store')::DOUBLE AS l,
                                            sum(actual) FILTER (kind = 'webshop')::DOUBLE AS wa, sum(budget) FILTER (kind = 'webshop')::DOUBLE AS wb, sum(prior_year) FILTER (kind = 'webshop')::DOUBLE AS wl
                                     FROM monthly JOIN unit USING (unit_id) WHERE account = 'net_sales' GROUP BY month)
                          SELECT month, a AS stores_eur, 100 * (a / b - 1) AS stores_against_budget_pct, wa AS webshop_eur, 100 * (wa / wb - 1) AS webshop_against_budget_pct,
                                 100 * wa / (a + wa) AS webshop_share_pct, 100 * wb / (b + wb) AS webshop_share_in_budget_pct, 100 * wl / (l + wl) AS webshop_share_last_year_pct
                          FROM s WHERE month BETWEEN ? AND ? ORDER BY month""", first, last)

    # ------------------------------------------------------------------ warehouse and roster

    def opening(self, unit: str, first: str, last: str) -> pd.DataFrame:
        """Days on which a store was open for less time than the others."""
        a, b = month_range(first, last)
        return self.df("""WITH o AS (SELECT unit_id, sale_date, open_minutes, median(open_minutes) OVER (PARTITION BY sale_date) AS usual FROM opening_day
                                     WHERE unit_id <> 'WEB' AND sale_date BETWEEN ? AND ?),
                               s AS (SELECT *, open_minutes < usual AS short FROM o)
                          SELECT unit_id AS unit, strftime(sale_date, '%Y-%m') AS month, count(*) FILTER (open_minutes > 0) AS days_open, count(*) FILTER (usual > 0) AS usual_days_open,
                                 count(*) FILTER (short AND open_minutes = 0) AS days_closed_unusually, count(*) FILTER (short AND open_minutes > 0) AS days_with_shorter_hours,
                                 min(sale_date) FILTER (short) AS first_such_day, max(sale_date) FILTER (short) AS last_such_day, sum(usual - open_minutes)::DOUBLE / 60 AS hours_less
                          FROM s WHERE ? = 'ALL' OR unit_id = ? GROUP BY ALL HAVING ? <> 'ALL' OR count(*) FILTER (short) > 0 ORDER BY 1, 2""", a, b, unit, unit, unit)

    def hours(self, unit: str, first: str, last: str) -> pd.DataFrame:
        a, b = month_range(first, last)
        weekly = first == last
        step = "date_trunc('week', work_date)::DATE" if weekly else "date_trunc('month', work_date)::DATE"
        f = self.df(f"""SELECT {step} AS first_day, sum(paid_hours)::DOUBLE AS paid_hours, sum(overtime_hours)::DOUBLE AS overtime_hours, sum(agency_hours)::DOUBLE AS agency_hours,
                               sum(absence_hours)::DOUBLE AS absence_hours, sum(closed_hours)::DOUBLE AS paid_while_closed_hours, 100 * sum(absence_hours)::DOUBLE / sum(paid_hours)::DOUBLE AS absence_pct
                        FROM hours_day WHERE list_contains(?, unit_id) AND work_date BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""", self.units(unit), a, b)
        f.insert(0, "period", ["week" if weekly else "month"] * len(f))
        total = self.df("""SELECT sum(paid_hours)::DOUBLE AS paid_hours, sum(overtime_hours)::DOUBLE AS overtime_hours, sum(agency_hours)::DOUBLE AS agency_hours, sum(absence_hours)::DOUBLE AS absence_hours,
                                  sum(closed_hours)::DOUBLE AS paid_while_closed_hours, 100 * sum(absence_hours)::DOUBLE / sum(paid_hours)::DOUBLE AS absence_pct
                           FROM hours_day WHERE list_contains(?, unit_id) AND year(work_date) = ? AND month(work_date) BETWEEN ? AND ?""", self.units(unit), self.year - 1, a.month, b.month)
        f = pd.concat([f, total.assign(period="same months last year")], ignore_index=True)
        plan = self.df("SELECT sum(quantity)::DOUBLE AS q FROM budget_workpaper WHERE list_contains(?, unit_id) AND account = 'staff' AND month BETWEEN ? AND ?", self.units(unit), first, last).q[0]
        return pd.concat([f, pd.DataFrame([{"period": "budget, all hours", "paid_hours": plan}])], ignore_index=True)

    def stock_outs(self, unit: str, first: str, last: str) -> pd.DataFrame:
        a, b = month_range(first, last)
        return self.df("""SELECT product_group, first_day AS out_from_day, least(last_day, ?) AS out_to_day, count(DISTINCT s.article) AS products, 6 AS products_in_group, count(DISTINCT unit_id) AS units,
                                 any_value(unit_id) AS example_unit FROM stock_out s JOIN product USING (article)
                          WHERE list_contains(?, unit_id) AND first_day <= ? AND last_day >= ? GROUP BY ALL ORDER BY products DESC, units DESC, out_from_day LIMIT 25""", b, self.units(unit), b, a)

    def stock_counts(self, unit: str, first: str, last: str) -> pd.DataFrame:
        return self.df("""WITH c AS (SELECT month, product_group, sum(book_pieces - counted_pieces)::DOUBLE AS n, sum(loss_amount)::DOUBLE AS eur FROM stock_count
                                     WHERE list_contains(?, unit_id) GROUP BY ALL)
                          SELECT c.month, product_group, n AS missing_pieces, eur AS loss_eur, u.usual AS usual_loss_eur
                          FROM c JOIN (SELECT product_group, median(eur) AS usual FROM c GROUP BY ALL) u USING (product_group) WHERE month BETWEEN ? AND ? ORDER BY month, eur - u.usual DESC""",
                       self.units(unit), first, last)

    def returns(self, unit: str, first: str, last: str) -> pd.DataFrame:
        a, b = month_range(first, last)
        return self.df("""WITH t AS (SELECT product_group, sum(pieces) FILTER (day BETWEEN ? AND ?)::DOUBLE AS sold, sum(returned_pieces) FILTER (day BETWEEN ? AND ?)::DOUBLE AS back,
                                            100 * sum(returned_pieces) FILTER (year(day) = ?)::DOUBLE / sum(pieces) FILTER (year(day) = ?)::DOUBLE AS usual,
                                            sum(paid_back) FILTER (day BETWEEN ? AND ?)::DOUBLE AS eur FROM trade_day WHERE list_contains(?, unit_id) GROUP BY ALL),
                               r AS (SELECT product_group, 100 * sum(pieces) FILTER (reason = 'defect')::DOUBLE / sum(pieces)::DOUBLE AS defect FROM return_day JOIN product USING (article)
                                     WHERE list_contains(?, unit_id) AND return_date BETWEEN ? AND ? GROUP BY ALL)
                          SELECT product_group, sold AS pieces_sold, back AS pieces_returned, 100 * back / sold AS returned_pct, usual AS returned_last_year_pct, eur AS paid_back_eur,
                                 coalesce(defect, 0) AS because_of_a_defect_pct FROM t LEFT JOIN r USING (product_group) ORDER BY returned_pct DESC""",
                       a, b, a, b, self.year - 1, self.year - 1, a, b, self.units(unit), self.units(unit), a, b)

    def deliveries(self, first: str, last: str) -> pd.DataFrame:
        """Purchase prices of the goods received. The index compares each product with January."""
        a, b = month_range(first, last)
        return self.df("""WITH j AS (SELECT article, max_by(purchase_price, valid_from)::DOUBLE AS base FROM purchase_price WHERE valid_from <= make_date(?, 1, 1) GROUP BY ALL)
                          SELECT supplier, strftime(delivery_date, '%Y-%m') AS month, sum(pieces)::DOUBLE AS pieces, sum(pieces * purchase_price)::DOUBLE / sum(pieces) AS average_price,
                                 100 * sum(pieces * purchase_price)::DOUBLE / sum(pieces * base) AS price_index_january_100
                          FROM delivery JOIN j USING (article) WHERE delivery_date BETWEEN ? AND ? GROUP BY ALL ORDER BY supplier, month""", self.year, a, b)

    def parcels(self, unit: str, first: str, last: str) -> pd.DataFrame:
        a, b = month_range(first, last)
        return self.df("""SELECT strftime(p.ship_date, '%Y-%m') AS month, sum(parcels_sent)::DOUBLE AS parcels_sent, sum(parcels_returned)::DOUBLE AS parcels_returned,
                                 any_value(l.sent) AS sent_last_year, any_value(l.back) AS returned_last_year
                          FROM parcel_day p JOIN (SELECT month(ship_date) AS m, sum(parcels_sent)::DOUBLE AS sent, sum(parcels_returned)::DOUBLE AS back FROM parcel_day
                                                  WHERE list_contains(?, unit_id) AND year(ship_date) = ? GROUP BY ALL) l ON l.m = month(p.ship_date)
                          WHERE list_contains(?, unit_id) AND ship_date BETWEEN ? AND ? GROUP BY ALL ORDER BY 1""", self.units(unit), self.year - 1, self.units(unit), a, b)
