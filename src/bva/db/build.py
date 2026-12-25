"""From the source systems to one checked database.

Every code is translated with `config/mapping.yaml`, every total is compared with the system it came
from. The new database only gets its name when all checks have passed, so a failed build leaves
nothing that the agent or a report could use.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import duckdb
import pandas as pd

from .. import SYNTHETIC_NOTICE, __version__
from ..config import Config
from .connect import database, new


class BuildError(RuntimeError):
    """The sources do not agree. The message lists every check that failed."""


# Dates of the till are written DD.MM.YYYY, periods of the ledger YYYY/MM, months of the budget "May 26".
TILL_DATE = "CAST(strptime(sale_date, '%d.%m.%Y') AS DATE)"
BUDGET_MONTH = "strftime(strptime('01 ' || month, '%d %b %y'), '%Y-%m')"

UNITS = {"till": "shop", "warehouse": "location", "roster": "team", "ledger": "cost_centre", "budget": "unit", "documents": "store"}
UNIT_TABLES = {"till": ("sales", "refunds", "receipts", "opening"), "warehouse": ("stock_outs", "returns", "stock_counts", "parcels"),
               "roster": ("hours",), "ledger": ("entries",), "budget": ("lines", "workpaper"), "documents": ("files", "invoices")}
KEYS = {"till.sales": "shop, sale_date, article", "till.refunds": "shop, sale_date, article", "till.receipts": "shop, sale_date",
        "till.opening": "shop, sale_date", "warehouse.deliveries": "delivery_no", "warehouse.purchase_prices": "article, valid_from",
        "warehouse.stock_outs": "location, article, first_day", "warehouse.returns": "location, return_date, article",
        "warehouse.stock_counts": "location, count_date, product_group", "warehouse.parcels": "location, ship_date", "roster.hours": "team, work_date",
        "documents.files": "doc_no", "documents.invoices": "invoice_no", "ledger.entries": "entry_no", "budget.lines": "unit, line, month"}


class Builder:
    def __init__(self, cfg: Config, con: duckdb.DuckDBPyConnection) -> None:
        self.cfg, self.con = cfg, con
        self.results: list[tuple[str, str, bool, str]] = []

    def frame(self, name: str, df: pd.DataFrame, temp: bool = False) -> None:
        self.con.register("frame", df)
        self.con.execute(f"CREATE {'TEMP ' if temp else ''}TABLE {name} AS SELECT * FROM frame")
        self.con.unregister("frame")

    def check(self, step: str, name: str, sql: str, describe: Callable[[pd.DataFrame], str] | None = None) -> None:
        """`sql` returns the rows that are wrong. No rows: passed."""
        bad = self.con.execute(sql).df()
        text = "" if bad.empty else (describe(bad) if describe else f"{len(bad)} rows, first: " + ", ".join(f"{k}={v}" for k, v in bad.iloc[0].items()))
        self.results.append((step, name, bad.empty, text))

    def stop_if_wrong(self) -> None:
        failed = [f"- {step}: {name} ({text})" for step, name, ok, text in self.results if not ok]
        if failed:
            raise BuildError("The sources do not agree, no database was built.\n" + "\n".join(failed))

    # ------------------------------------------------------------------ 1 codes, duplicates, completeness

    def master_data(self) -> None:
        cfg, c = self.cfg, self.cfg.company
        sizes = [(size, u.kind) for size, u in c.units.items() for _ in range(u.count)] + [("head_office", "head_office")]
        area = {k: u.area_m2 for k, u in cfg.world.units.items()}
        self.frame("unit", pd.DataFrame([(k, m.documents, kind, size, area.get(size, 0)) for (k, m), (size, kind) in zip(cfg.mapping.units.items(), sizes, strict=True)],
                                        columns=["unit_id", "unit_name", "kind", "size", "area_m2"]))
        self.frame("account", pd.DataFrame([(n, k, a.label, a.type, a.level) for n, (k, a) in enumerate(c.accounts.items(), 1)],
                                           columns=["sort_order", "account", "label", "type", "level"]))
        self.frame("map_unit", pd.DataFrame([(k, s, getattr(m, s)) for k, m in cfg.mapping.units.items() for s in UNITS if getattr(m, s)],
                                            columns=["unit_id", "system", "code"]), temp=True)
        self.frame("map_gl", pd.DataFrame([(k, v.label, v.account) for k, v in cfg.mapping.ledger_accounts.items()], columns=["gl_account", "gl_label", "account"]), temp=True)
        self.frame("map_line", pd.DataFrame(list(cfg.mapping.budget_lines.items()), columns=["line", "account"]), temp=True)

    def codes(self) -> None:
        step = "1 codes"
        for system, names in UNIT_TABLES.items():
            col = UNITS[system]
            for t in names:
                self.check(step, f"units in {system}.{t}", f"SELECT {col} AS code, count(*) AS n FROM src.{system}.{t} WHERE {col} IS NOT NULL AND {col} NOT IN "
                           f"(SELECT code FROM map_unit WHERE system = '{system}') GROUP BY ALL ORDER BY ALL")
        self.check(step, "accounts in the ledger", "SELECT DISTINCT gl_account AS code FROM src.ledger.entries WHERE gl_account NOT IN (SELECT gl_account FROM map_gl)")
        self.check(step, "lines in the budget", "SELECT DISTINCT line AS code FROM src.budget.lines WHERE line NOT IN (SELECT line FROM map_line)")
        for t in ("till.sales", "till.refunds", "warehouse.deliveries", "warehouse.purchase_prices", "warehouse.stock_outs", "warehouse.returns"):
            self.check(step, f"articles in {t}", f"SELECT DISTINCT article AS code FROM src.{t} WHERE article NOT IN (SELECT article FROM src.till.articles)")
        for t, key in KEYS.items():
            self.check("2 duplicates", t, f"SELECT {key}, count(*) AS n FROM src.{t} GROUP BY ALL HAVING count(*) > 1")
        years = f"{self.cfg.company.company.reference_year} AND {self.cfg.company.company.fiscal_year}"
        step = "3 completeness"
        self.con.execute(f"CREATE TEMP TABLE all_months AS SELECT strftime(make_date(y, m, 1), '%Y-%m') AS month FROM range({years.split()[0]}, {int(years.split()[2]) + 1}) t(y), range(1, 13) s(m)")
        self.check(step, "sales in the ledger for every unit and month", """
            SELECT unit_id, month FROM unit, all_months WHERE kind <> 'head_office' EXCEPT
            SELECT unit_id, replace(period, '/', '-') FROM src.ledger.entries JOIN map_unit ON system = 'ledger' AND code = cost_centre WHERE gl_account = '3000' ORDER BY ALL""")
        self.check(step, "sales in the till for every unit and month", f"""
            SELECT unit_id, month FROM unit, all_months WHERE kind <> 'head_office' EXCEPT
            SELECT unit_id, strftime({TILL_DATE}, '%Y-%m') FROM src.till.sales JOIN map_unit ON system = 'till' AND code = shop ORDER BY ALL""")
        self.check(step, "budget for every unit, account and month", f"""
            SELECT unit_id, account, month FROM unit, account, all_months
            WHERE month >= '{self.cfg.company.company.fiscal_year}' AND (level = 'head_office') = (kind = 'head_office') EXCEPT
            SELECT unit_id, account, {BUDGET_MONTH} FROM src.budget.lines b JOIN map_unit ON system = 'budget' AND code = unit JOIN map_line USING (line) ORDER BY ALL""")

    # ------------------------------------------------------------------ 2 clean tables

    def translate(self) -> None:
        run, join = self.con.execute, "JOIN map_unit mu ON mu.system = '{0}' AND mu.code = {1}"
        till, wh = join.format("till", "shop"), join.format("warehouse", "location")
        run("CREATE TABLE product AS SELECT a.article, a.article_name, a.product_group, d.supplier FROM src.till.articles a "
            "LEFT JOIN (SELECT DISTINCT article, supplier FROM src.warehouse.deliveries) d USING (article) ORDER BY article")
        run(f"""CREATE TABLE sales_day AS SELECT unit_id, {TILL_DATE} AS sale_date, article, pieces, list_amount, discount_amount, paid_amount
                FROM src.till.sales {till} ORDER BY ALL""")
        run(f"""CREATE TABLE return_day AS SELECT unit_id, return_date, article, r.pieces, reason, paid_back FROM src.warehouse.returns r {wh}
                LEFT JOIN (SELECT unit_id, {TILL_DATE} AS return_date, article, paid_back FROM src.till.refunds {till}) t USING (unit_id, return_date, article) ORDER BY ALL""")
        run(f"CREATE TABLE receipt_day AS SELECT unit_id, {TILL_DATE} AS sale_date, receipts FROM src.till.receipts {till} ORDER BY ALL")
        run(f"CREATE TABLE opening_day AS SELECT unit_id, {TILL_DATE} AS sale_date, open_minutes FROM src.till.opening {till} ORDER BY ALL")
        run("CREATE TABLE purchase_price AS SELECT article, valid_from, purchase_price FROM src.warehouse.purchase_prices ORDER BY ALL")
        run("CREATE TABLE delivery AS SELECT delivery_no, delivery_date, article, supplier, pieces, purchase_price FROM src.warehouse.deliveries ORDER BY ALL")
        run(f"CREATE TABLE stock_out AS SELECT unit_id, article, first_day, last_day FROM src.warehouse.stock_outs {wh} ORDER BY ALL")
        run(f"""CREATE TABLE stock_count AS SELECT unit_id, strftime(count_date, '%Y-%m') AS month, product_group, book_pieces, counted_pieces, unit_cost,
                ((book_pieces - counted_pieces) * unit_cost)::DECIMAL(14,2) AS loss_amount FROM src.warehouse.stock_counts {wh} ORDER BY ALL""")
        run(f"CREATE TABLE parcel_day AS SELECT unit_id, ship_date, carrier, parcels_sent, parcels_returned FROM src.warehouse.parcels {wh} ORDER BY ALL")
        run(f"""CREATE TABLE hours_day AS SELECT unit_id, work_date, paid_hours, absence_hours, closed_hours, overtime_hours, agency_hours,
                (paid_hours - absence_hours - closed_hours + overtime_hours + agency_hours)::DECIMAL(9,1) AS worked_hours
                FROM src.roster.hours {join.format('roster', 'team')} ORDER BY ALL""")
        run("""CREATE TABLE document AS SELECT doc_no AS doc_id, doc_type, unit_id, doc_date, sender, title, body FROM src.documents.files
               LEFT JOIN map_unit ON system = 'documents' AND code = store ORDER BY doc_id""")
        run("""CREATE TABLE invoice AS SELECT doc_no AS doc_id, invoice_no, unit_id, vendor, invoice_date, service_from, service_to, description, quantity, unit_of_measure,
               unit_price, amount FROM src.documents.invoices JOIN map_unit ON system = 'documents' AND code = store ORDER BY doc_id""")
        run("""CREATE TABLE trade_day AS
                WITH m AS (SELECT unit_id, sale_date AS day, article, pieces, 0 AS back, list_amount AS listed, paid_amount AS paid, 0 AS refund FROM sales_day UNION ALL
                           SELECT unit_id, return_date, article, 0, pieces, 0, 0, paid_back FROM return_day)
                SELECT unit_id, day, product_group, sum(m.pieces)::INT AS pieces, sum(back)::INT AS returned_pieces, sum(listed)::DECIMAL(14,2) AS list_amount,
                       sum(paid)::DECIMAL(14,2) AS paid_amount, sum(refund)::DECIMAL(14,2) AS paid_back,
                       sum(m.pieces * p.purchase_price)::DECIMAL(14,2) AS goods_sold, sum(back * p.purchase_price)::DECIMAL(14,2) AS goods_returned
                FROM m ASOF JOIN purchase_price p ON m.article = p.article AND m.day >= p.valid_from JOIN product ON product.article = m.article
                GROUP BY ALL ORDER BY ALL""")
        # one sign for all: sales and costs are positive amounts
        run(f"""CREATE TABLE ledger_entry AS SELECT entry_no, unit_id, account, gl_account, gl_label, replace(period, '/', '-') AS month, posting_date,
                (CASE WHEN a.type = 'revenue' THEN -amount ELSE amount END)::DECIMAL(14,2) AS amount,
                CASE WHEN reference SIMILAR TO 'D[0-9]{{5}}' THEN reference END AS doc_id, reference, entry_text
                FROM src.ledger.entries {join.format('ledger', 'cost_centre')} JOIN map_gl USING (gl_account) JOIN account a USING (account) ORDER BY entry_no""")
        run(f"""CREATE TABLE budget_line AS SELECT unit_id, account, {BUDGET_MONTH} AS month, amount
                FROM src.budget.lines {join.format('budget', 'unit')} JOIN map_line USING (line) ORDER BY ALL""")
        run(f"""CREATE TABLE budget_workpaper AS SELECT unit_id, account, {BUDGET_MONTH} AS month, item, quantity, unit_of_measure, rate_eur
                FROM src.budget.workpaper {join.format('budget', 'unit')} JOIN map_line USING (line) ORDER BY ALL""")
        run("CREATE TABLE budget_holiday AS SELECT holiday, planned_date FROM src.budget.holidays ORDER BY planned_date")
        year = self.cfg.company.company.fiscal_year
        run(f"""CREATE TABLE monthly AS
                WITH led AS (SELECT unit_id, account, month, sum(amount) AS amount FROM ledger_entry GROUP BY ALL)
                SELECT b.unit_id, b.account, b.month, coalesce(n.amount, 0)::DECIMAL(14,2) AS actual, b.amount AS budget, coalesce(p.amount, 0)::DECIMAL(14,2) AS prior_year
                FROM budget_line b JOIN account USING (account) LEFT JOIN led n USING (unit_id, account, month)
                LEFT JOIN led p ON p.unit_id = b.unit_id AND p.account = b.account AND p.month = '{year - 1}' || substr(b.month, 5) ORDER BY b.unit_id, sort_order, b.month""")

    # ------------------------------------------------------------------ 3 reconciliation

    def reconcile(self) -> None:
        def differs(d: pd.DataFrame) -> str:
            r = d.iloc[0]
            return f"{len(d)} differences, first: {r.iloc[0]} {r.iloc[1]}, {r.iloc[2]} against {r.iloc[3]}"
        month = "strftime({0}, '%Y-%m')"
        self.check("4 sales", "ledger and till, by unit and month", f"""
            WITH l AS (SELECT unit_id, month, sum(amount) AS ledger FROM ledger_entry WHERE account = 'net_sales' GROUP BY ALL),
                 t AS (SELECT unit_id, month, sum(v) AS till FROM (SELECT unit_id, {month.format('sale_date')} AS month, paid_amount AS v FROM sales_day UNION ALL
                       SELECT unit_id, {month.format('return_date')}, -paid_back FROM return_day) GROUP BY ALL)
            SELECT unit_id, month, ledger, till FROM l FULL JOIN t USING (unit_id, month) WHERE ledger IS DISTINCT FROM till ORDER BY ALL""", differs)
        self.check("4 sales", "refunds of the till and returns of the warehouse, by unit and month", f"""
            WITH w AS (SELECT unit_id, {month.format('return_date')} AS month, sum(pieces) AS warehouse FROM return_day GROUP BY ALL),
                 t AS (SELECT unit_id, {month.format(TILL_DATE)} AS month, sum(pieces) AS till FROM src.till.refunds JOIN map_unit ON system = 'till' AND code = shop GROUP BY ALL)
            SELECT unit_id, month, warehouse, till FROM w FULL JOIN t USING (unit_id, month) WHERE warehouse IS DISTINCT FROM till ORDER BY ALL""", differs)
        self.check("5 cost of goods", "ledger, and pieces times purchase price, by unit and month", f"""
            WITH m AS (SELECT unit_id, sale_date AS d, article, pieces FROM sales_day UNION ALL SELECT unit_id, return_date, article, -pieces FROM return_day),
                 g AS (SELECT unit_id, {month.format('m.d')} AS month, sum(m.pieces * p.purchase_price)::DECIMAL(14,2) AS goods
                       FROM m ASOF JOIN purchase_price p ON m.article = p.article AND m.d >= p.valid_from GROUP BY ALL),
                 l AS (SELECT unit_id, month, sum(amount) AS ledger FROM ledger_entry WHERE account = 'cost_of_goods' GROUP BY ALL)
            SELECT unit_id, month, ledger, goods FROM l FULL JOIN g USING (unit_id, month) WHERE ledger IS DISTINCT FROM goods ORDER BY ALL""", differs)
        self.check("5 cost of goods", "stock differences in the ledger and in the stock counts", """
            WITH c AS (SELECT unit_id, month, sum(loss_amount) AS counted FROM stock_count GROUP BY ALL),
                 l AS (SELECT unit_id, month, sum(amount) AS ledger FROM ledger_entry WHERE account = 'shrinkage' GROUP BY ALL)
            SELECT unit_id, month, ledger, counted FROM l FULL JOIN c USING (unit_id, month) WHERE ledger IS DISTINCT FROM counted ORDER BY ALL""", differs)
        # The month or the account of a booking may be wrong; that is for the analysis to find. The amount may not.
        self.check("6 invoices", "every invoice is booked once, for the same unit and amount", """
            SELECT coalesce(i.doc_id, l.doc_id) AS doc_id, coalesce(i.unit_id, l.unit_id) AS unit_id, l.amount AS ledger, i.amount AS invoice
            FROM invoice i FULL JOIN (SELECT doc_id, unit_id, sum(amount)::DECIMAL(14,2) AS amount, count(*) AS n FROM ledger_entry WHERE doc_id IS NOT NULL GROUP BY ALL) l
              ON i.doc_id = l.doc_id AND i.unit_id = l.unit_id WHERE i.amount IS DISTINCT FROM l.amount OR l.n <> 1 ORDER BY ALL""", differs)
        self.check("6 invoices", "quantity times price is the amount of the invoice", """
            SELECT doc_id, unit_id, amount, round(quantity * unit_price, 2) AS computed FROM invoice
            WHERE quantity IS NOT NULL AND abs(amount - quantity * unit_price) > 0.011 ORDER BY ALL""", differs)
        self.check("7 totals", "sales and goods by day and product group, and the ledger", """
            WITH d AS (SELECT strftime(day, '%Y-%m') AS month, sum(paid_amount - paid_back) AS sales, sum(goods_sold - goods_returned) AS goods FROM trade_day GROUP BY ALL),
                 l AS (SELECT month, sum(amount) FILTER (account = 'net_sales') AS sales, sum(amount) FILTER (account = 'cost_of_goods') AS goods FROM ledger_entry GROUP BY ALL)
            SELECT month, 'all units' AS units, d.sales + d.goods AS by_day, l.sales + l.goods AS ledger FROM d FULL JOIN l USING (month)
            WHERE d.sales IS DISTINCT FROM l.sales OR d.goods IS DISTINCT FROM l.goods ORDER BY ALL""", differs)
        self.check("7 totals", "ledger entries and the ledger's own control totals", """
            WITH e AS (SELECT period, gl_account, sum(amount)::DECIMAL(14,2) AS booked FROM src.ledger.entries GROUP BY ALL)
            SELECT period, gl_account, e.booked, t.amount AS control FROM e FULL JOIN src.ledger.control_totals t USING (period, gl_account)
            WHERE e.booked IS DISTINCT FROM t.amount ORDER BY ALL""", differs)
        self.check("7 totals", "budget lines and the total of the budget file", """
            WITH b AS (SELECT line, sum(amount)::DECIMAL(14,2) AS lines FROM src.budget.lines GROUP BY ALL)
            SELECT line, 'year' AS period, lines, t.amount AS total FROM b FULL JOIN src.budget.totals t USING (line) WHERE lines IS DISTINCT FROM t.amount ORDER BY ALL""", differs)
        self.check("7 totals", "the monthly table contains the whole ledger of the year", f"""
            WITH m AS (SELECT account, sum(actual) AS monthly FROM monthly GROUP BY ALL),
                 l AS (SELECT account, sum(amount) AS ledger FROM ledger_entry WHERE month >= '{self.cfg.company.company.fiscal_year}' GROUP BY ALL)
            SELECT account, 'year' AS period, monthly, ledger FROM m FULL JOIN l USING (account) WHERE monthly IS DISTINCT FROM ledger ORDER BY ALL""", differs)

    LOADS = {"sales_day": "till.sales", "return_day": "warehouse.returns", "receipt_day": "till.receipts", "opening_day": "till.opening", "product": "till.articles",
             "purchase_price": "warehouse.purchase_prices", "delivery": "warehouse.deliveries", "stock_out": "warehouse.stock_outs", "stock_count": "warehouse.stock_counts",
             "parcel_day": "warehouse.parcels", "hours_day": "roster.hours", "document": "documents.files", "invoice": "documents.invoices", "ledger_entry": "ledger.entries",
             "budget_line": "budget.lines", "budget_workpaper": "budget.workpaper", "budget_holiday": "budget.holidays"}

    def load_log(self) -> None:
        rows = [(t, s, *self.con.execute(f"SELECT (SELECT count(*) FROM src.{s}), (SELECT count(*) FROM {t})").fetchall()[0]) for t, s in self.LOADS.items()]
        self.frame("load_log", pd.DataFrame(rows, columns=["table_name", "source", "rows_in_source", "rows_loaded"]))
        self.check("8 loading", "rows loaded and rows in the source", "SELECT table_name, source, rows_loaded, rows_in_source FROM load_log WHERE rows_loaded <> rows_in_source")

    def calendar(self) -> None:
        """The real holidays of the two years, to compare with the dates the budget used, and one row for every day."""
        sp, rows = self.cfg.world.special_days, []
        for year, easter in sp["easter_sunday"].items():
            e = pd.Timestamp(easter)
            rows += [(n, e + pd.Timedelta(days=k)) for n, k in (("Good Friday", -2), ("Easter Sunday", 0), ("Easter Monday", 1), ("Ascension Day", 39), ("Whit Monday", 50))]
            rows += [(n, pd.Timestamp(f"{year}-{d}")) for n, d in zip(("New Year's Day", "Labour Day", "Christmas Day", "Second Day of Christmas"), sp["closed"], strict=True)]
        self.frame("holiday_frame", pd.DataFrame(rows, columns=["holiday", "holiday_date"]), temp=True)
        self.con.execute("CREATE TABLE holiday AS SELECT holiday, holiday_date::DATE AS holiday_date FROM holiday_frame ORDER BY holiday_date")
        first, last = self.cfg.company.company.reference_year, self.cfg.company.company.fiscal_year
        self.con.execute(f"""CREATE TABLE calendar AS
                WITH d AS (SELECT unnest(generate_series(DATE '{first}-01-01', DATE '{last}-12-31', INTERVAL 1 DAY))::DATE AS day)
                SELECT day, dayname(day) AS weekday, strftime(day, '%Y-%m') AS month, quarter(day)::INT AS quarter, year(day)::INT AS year,
                       string_agg(holiday, ', ') AS holiday
                FROM d LEFT JOIN holiday ON holiday_date = day GROUP BY day ORDER BY day""")

    def run(self) -> None:
        self.con.execute("CREATE TABLE about AS SELECT ? AS notice, ? AS version", [SYNTHETIC_NOTICE, __version__])
        self.master_data()
        self.codes()
        self.stop_if_wrong()          # the next steps need clean codes
        self.calendar()
        self.translate()
        self.reconcile()
        self.load_log()
        self.stop_if_wrong()
        self.frame("check_log", pd.DataFrame(self.results, columns=["step", "check_name", "passed", "detail"]))


def build(cfg: Config, folder: Path) -> pd.DataFrame:
    """Build `analysis.duckdb` from `sources.duckdb`. Returns the log of the checks."""
    source, target = database(folder, "sources"), database(folder, "analysis")
    if not source.exists():
        raise FileNotFoundError(f"{source} is missing; run `bva data` first")
    target.unlink(missing_ok=True)
    draft = folder / "analysis.draft.duckdb"
    con = new(draft)
    try:
        con.execute(f"ATTACH '{str(source).replace(chr(39), chr(39) * 2)}' AS src (READ_ONLY)")
        b = Builder(cfg, con)
        b.run()
        log = con.execute("SELECT * FROM check_log").df()
        con.execute("DETACH src")
        con.close()
        draft.rename(target)
        return log
    finally:
        con.close()
        draft.unlink(missing_ok=True)
