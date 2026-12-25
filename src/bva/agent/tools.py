"""What the agent can do: read with fixed queries, and submit one explanation.

Everything it reads gets a number. A table is E1, E2, …; a document keeps its own number, D01234.
Every figure in them can be named: {E3.2.net_sales_eur} is row 2 of table E3, {D01234.1} the first
figure or date in a document. The agent writes these names, never a figure, and the program puts
the figures in. So a figure in an explanation always comes from the database.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from ..config import Config
from ..db.queries import ALL, Queries, month_range
from .case import SMALL_PARTS, Case

MAX_ROWS = 48
REF = re.compile(r"\{([ED]\d+(?:\.\w+){1,2})(\|abs)?\}")
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
VALUE = re.compile(rf"\d{{1,2}} (?:{MONTHS}) \d{{4}}|EUR [\d,]+(?:\.\d+)?|\d[\d,]*(?:\.\d+)?%?")

RECORDS = {                    # name: (kinds of evidence, one unit only?)
    "opening_hours": ("opening_calendar",),
    "hours_worked": ("roster_hours", "absence_record"),
    "stock_outs": ("stock_record",),
    "stock_counts": ("stock_count",),
    "returns": ("return_record",),
    "parcels": ("shipment_record",),
    "deliveries": ("delivery_record",),
    "sales_by_channel": ("channel_sales",),
}
COMPANY_WIDE = ("deliveries", "sales_by_channel")


class ToolError(ValueError):
    """A wrong request. The agent gets the message and can try again."""


@dataclass
class Evidence:
    id: str
    kinds: tuple[str, ...]
    unit: str                              # a unit, ALL, or "company"
    first: dt.date
    last: dt.date
    title: str
    table: pd.DataFrame | None = None
    text: str = ""
    values: list[str] = field(default_factory=list)
    issued: dt.date | None = None


def show(column: str, v: Any) -> str:
    """A figure as text. The end of the column name gives the unit."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return "-"
    if isinstance(v, (pd.Timestamp, dt.date)):
        return f"{v.day} {v:%B %Y}"
    if isinstance(v, str):
        return v
    if column.endswith("_eur"):
        return f"{v:,.0f}" if abs(v) >= 0.5 else "0"
    if column.endswith("_price"):
        return f"{v:,.3f}" if abs(v) < 1 else f"{v:,.2f}"
    if column.endswith("_pct"):
        return f"{v:.1f}%"
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"


def in_text(column: str, v: Any, size_only: bool = False) -> str:
    if size_only and not isinstance(v, (str, pd.Timestamp, dt.date)):
        v = abs(v)
    s = show(column, v)
    return f"EUR {s}" if column.endswith(("_eur", "_price")) and s != "-" else s


def dates_in(text: str) -> list[dt.date]:
    return [dt.datetime.strptime(d, "%d %B %Y").date() for d in re.findall(rf"\d{{1,2}} (?:{MONTHS}) \d{{4}}", text)]


class Desk:
    """The agent's desk for one case: it opens evidence here, and the desk remembers what was opened."""

    def __init__(self, cfg: Config, queries: Queries, case: Case) -> None:
        self.cfg, self.q, self.case = cfg, queries, case
        self.evidence: dict[str, Evidence] = {}
        self.log: list[dict] = []
        self.n = 0
        self.invoice_kinds = [k for k in cfg.company.evidence if k.endswith("_invoice")]
        self.document_kinds = [k for k, e in cfg.company.evidence.items() if e.system == "documents" and k not in self.invoice_kinds]
        first, last = month_range(case.months[0], case.month)
        self.month_end = last
        self.known_until = last + dt.timedelta(days=cfg.agent.known_days_after_month_end)      # nobody at the monthly close knows more
        self._keep(("variance",), case.unit, first, last, "The variances of this case", case.items)
        self._keep(("variance",), case.unit, first, last, "Their components; each group adds up to to_explain_eur", case.parts)

    # ------------------------------------------------------------------ evidence

    def _keep(self, kinds: tuple[str, ...], unit: str, first: dt.date, last: dt.date, title: str, table: pd.DataFrame) -> Evidence:
        self.n += 1
        e = Evidence(f"E{self.n}", kinds, unit, first, last, title, table.reset_index(drop=True))
        self.evidence[e.id] = e
        return e

    def write(self, e: Evidence, columns: list[str] | None = None) -> str:
        t = e.table if columns is None else e.table[columns]
        head = f"{e.id} | {e.title}" + (f"; the first {MAX_ROWS} of {len(t)} rows" if len(t) > MAX_ROWS else "")
        if t.empty:
            return f"{e.id} | {e.title}: nothing found. This may be cited as evidence that there is no record."
        rows = [" | ".join([str(i + 1), *(show(c, v) for c, v in zip(t.columns, r, strict=True))])
                for i, r in enumerate(t.head(MAX_ROWS).itertuples(index=False, name=None))]
        return "\n".join([head, " | ".join(["row", *t.columns]), *rows])

    def _document(self, r: Any, first: dt.date | None = None, last: dt.date | None = None) -> str:
        """A document with its figures numbered: `3.9% [1] from 1 March 2026 [2]`."""
        issued = pd.Timestamp(r.doc_date).date()
        values: list[str] = []

        def number(m: re.Match) -> str:
            values.append(m.group())
            return f"{m.group()} [{len(values)}]"
        body = VALUE.sub(number, r.body)
        days = dates_in(r.body)
        self.evidence[r.doc_id] = Evidence(r.doc_id, (r.doc_type,), r.unit, first or min(days, default=issued), last or max(days, default=issued), r.title, None, r.body, values, issued)
        whose = r.unit if r.unit == "company" else f"{r.unit} {self.q.names[r.unit]}"
        return f"{r.doc_id} | {r.doc_type} | {whose} | {show('', issued)} | {r.sender} | {r.title}\n{body}"

    def export(self) -> list[dict]:
        """Everything that was opened, in plain form, for the log and for the person who reviews."""
        out = []
        for e in self.evidence.values():
            rows = None if e.table is None else [[show(c, v) for c, v in zip(e.table.columns, r, strict=True)] for r in e.table.head(MAX_ROWS).itertuples(index=False, name=None)]
            out.append({"id": e.id, "kinds": list(e.kinds), "unit": e.unit, "first": str(e.first), "last": str(e.last), "title": e.title, "issued": str(e.issued) if e.issued else None,
                        "text": e.text, "columns": None if e.table is None else list(e.table.columns), "rows": rows})
        return out

    # ------------------------------------------------------------------ figures

    def raw(self, ref: str) -> tuple[str, Any]:
        """The column and the value behind a name such as E3.2.net_sales_eur or D01234.1."""
        source, *rest = ref.split(".")
        e = self.evidence.get(source)
        if e is None:
            raise ToolError(f"{ref}: {source} was not opened in this case")
        if e.table is None:
            if len(rest) != 1 or not rest[0].isdigit() or not 1 <= int(rest[0]) <= len(e.values):
                raise ToolError(f"{ref}: {source} has the figures 1 to {len(e.values)}" if e.values else f"{ref}: {source} contains no figures")
            return "document", e.values[int(rest[0]) - 1]
        if len(rest) != 2 or not rest[0].isdigit() or not 1 <= int(rest[0]) <= len(e.table) or rest[1] not in e.table.columns:
            raise ToolError(f"{ref}: write row and column, for example {source}.1.{e.table.columns[-1]}")
        return rest[1], e.table[rest[1]].iloc[int(rest[0]) - 1]

    def fill(self, text: str) -> str:
        text = REF.sub(lambda m: in_text(*self.raw(m.group(1)), size_only=bool(m.group(2))), text)
        return re.sub(r"(?:EUR )*EUR (-?[\d,.]*\d)(?: EUR\b(?! -?\d))?", r"EUR \1", text)       # the unit once, also if the model added it

    def amount(self, ref: str, account: str) -> float:
        """A computed effect that may be used as the amount of a cause."""
        ref, sign = ref.strip("{} "), 1
        if ref.startswith("-"):                                # takes out what another cause already explains
            ref, sign = ref[1:], -1
        column, v = self.raw(ref)
        e = self.evidence[ref.split(".")[0]]
        if e.id == "E2":
            row = e.table.iloc[int(ref.split(".")[1]) - 1]
            if column != "effect_eur" or row.account != account:
                raise ToolError(f"{ref} is not an effect on {account}")
            if row.component == SMALL_PARTS:
                raise ToolError(f"{ref}: small differences have no cause and stay unexplained")
        elif column != f"{account}_effect_eur":
            raise ToolError(f"{ref} is not a computed effect on {account}; use effect_eur in E2 or {account}_effect_eur from compare_sales")
        elif e.unit != self.case.unit or not (set(self._months(e)) & set(self.case.months)):
            raise ToolError(f"{ref} concerns another unit or month")
        return sign * float(v)

    @staticmethod
    def _months(e: Evidence) -> list[str]:
        return [str(p) for p in pd.period_range(e.first, e.last, freq="M")]

    # ------------------------------------------------------------------ the tools

    def call(self, name: str, args: dict) -> tuple[str, bool]:
        """Run one tool. Returns the text for the agent and whether it is an error."""
        try:
            if name not in READERS:
                raise ToolError(f"unknown tool: {name}")
            text, error = getattr(self, f"_{name}")(**args), False
        except (ToolError, TypeError) as e:
            text, error = str(e), True
        self.log.append({"tool": name, "input": args, "error": error, "evidence": re.findall(r"^([ED]\d+) \|", text, flags=re.M)})
        return text, error

    def _period(self, first: str, last: str, documents: bool = False) -> tuple[dt.date, dt.date]:
        if not all(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m) for m in (first, last)) or first > last:
            raise ToolError("months are written as 2026-05, the first one before the last one")
        if last > (f"{self.known_until:%Y-%m}" if documents else self.case.month):
            raise ToolError(f"{last} is not known yet: this is the monthly close of {self.case.month}")
        return month_range(first, last)

    def _days(self, first: str, last: str) -> tuple[dt.date, dt.date]:
        try:
            a, b = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
        except ValueError:
            raise ToolError("days are written as 2026-05-31") from None
        if a > b or a.year != self.q.year or b.year != self.q.year:
            raise ToolError(f"the period must lie in {self.q.year}, the first day before the last one")
        if b > self.month_end:
            raise ToolError(f"{last} is not known yet: this is the monthly close of {self.case.month}")
        return a, b

    def _units(self, unit: str) -> str:
        if unit != ALL and unit not in self.q.kind:
            raise ToolError(f"unknown unit: {unit}")
        return "all 24 stores" if unit == ALL else f"{unit} {self.q.names[unit]}"

    def _account(self, account: str) -> str:
        if account not in self.cfg.company.accounts:
            raise ToolError(f"unknown account: {account}")
        return account

    def _find_documents(self, unit: str, types: list[str], first_month: str, last_month: str) -> str:
        self._units(unit)
        unknown = set(types) - set(self.document_kinds)
        if unknown:
            raise ToolError(f"unknown types: {', '.join(sorted(unknown))}; invoices have their own tool")
        a, b = self._period(first_month, last_month, documents=True)
        f = self.q.documents(unit, types, a, min(b, self.known_until))
        if f.empty:
            return "No documents found."
        return "\n\n".join(self._document(r) for r in f.itertuples())

    def _list_invoices(self, unit: str, first_month: str, last_month: str) -> str:
        a, b = self._period(first_month, last_month)
        f = self.q.invoices(unit, first_month, last_month, self.known_until)
        title = f"Invoices by month of service, {self._units(unit)}"
        if unit == ALL:
            f = f.assign(service_month=pd.to_datetime(f.service_from_day).dt.strftime("%Y-%m")).groupby(["service_month", "vendor", "description"], as_index=False) \
                 .agg(units=("unit", "nunique"), quantity=("quantity", "sum"), average_price=("unit_price", "mean"), amount_eur=("amount_eur", "sum"))
            return self.write(self._keep(tuple(self.invoice_kinds), unit, a, b, title, f))
        for r in f.itertuples():
            self._document(r_with_date(r), pd.Timestamp(r.service_from_day).date(), pd.Timestamp(r.service_to_day).date())
        e = self._keep(tuple(dict.fromkeys(f.doc_type)), unit, a, b, title, f.drop(columns="doc_date"))
        return self.write(e, ["doc_id", "doc_type", "vendor", "description", "service_from_day", "service_to_day", "quantity", "unit_price", "amount_eur"])

    def _ledger_entries(self, unit: str, account: str, month: str) -> str:
        a, b = self._period(month, month)
        f = self.q.ledger(unit, self._account(account), month)
        return self.write(self._keep(("ledger_entry",), unit, a, b, f"Booked in {month} on {account}, {self._units(unit)}", f))

    def _account_by_month(self, unit: str, account: str) -> str:
        f = self.q.df("""SELECT month, sum(actual) FILTER (month <= ?)::DOUBLE AS actual_eur, sum(budget)::DOUBLE AS budget_eur, sum(actual - budget) FILTER (month <= ?)::DOUBLE AS variance_eur,
                                sum(prior_year)::DOUBLE AS last_year_eur
                         FROM monthly WHERE list_contains(?, unit_id) AND account = ? GROUP BY month ORDER BY month""", self.case.month, self.case.month, self.q.units(unit), self._account(account))
        a, b = month_range(f"{self.q.year}-01", self.case.month)
        return self.write(self._keep(("prior_year_ledger",), unit, a, b, f"{account} by month, {self._units(unit)}", f))

    def _account_by_unit(self, account: str, month: str) -> str:
        a, b = self._period(month, month)
        f = self.q.df("""SELECT m.unit_id AS unit, u.unit_name AS name, m.actual::DOUBLE AS actual_eur, m.budget::DOUBLE AS budget_eur, (m.actual - m.budget)::DOUBLE AS variance_eur,
                                100 * (m.actual - m.budget)::DOUBLE / nullif(m.budget, 0)::DOUBLE AS variance_pct, m.prior_year::DOUBLE AS last_year_eur
                         FROM monthly m JOIN unit u USING (unit_id) WHERE m.account = ? AND m.month = ? ORDER BY variance_eur""", self._account(account), month)
        return self.write(self._keep(("prior_year_ledger",), "company", a, b, f"{account} in {month} by unit, the largest shortfall first", f))

    def _budget_basis(self, unit: str, account: str, month: str) -> str:
        a, b = self._period(month, month) if month <= self.case.month else month_range(month, month)      # the budget is known for the whole year
        f = self.q.budget_basis(unit, self._account(account), month)
        return self.write(self._keep(("budget_workpaper",), unit, a, b, f"Workpaper behind the budget of {account} in {month}, {self._units(unit)}", f))

    def _holiday_calendar(self) -> str:
        a, b = month_range(f"{self.q.year}-01", f"{self.q.year}-12")
        return self.write(self._keep(("holiday_calendar",), "company", a, b, "Public holidays: the dates used in the budget and the real ones", self.q.holidays()))

    def _sales(self, unit: str, first_day: str, last_day: str, by: str) -> str:
        a, b = self._days(first_day, last_day)
        kinds = ("sales_detail", "prior_year_sales")
        return self.write(self._keep(kinds, unit, a, b, f"Sales by {by.replace('_', ' ')}, {self._units(unit)}; last year = the same weekdays", self.q.sales(unit, a, b, by)))

    def _compare_sales(self, unit: str, first_day: str, last_day: str, product_group: str | None) -> str:
        a, b = self._days(first_day, last_day)
        groups = [g.label for g in self.cfg.world.groups.values()]
        if product_group is not None and product_group not in groups:
            raise ToolError(f"product groups: {', '.join(groups)}")
        how = "budget x what the other stores reached (median)" if self.q.kind.get(unit) == "store" else "last year x growth in the budget"
        kinds = ("sales_detail",) if self.q.kind.get(unit) == "store" else ("sales_detail", "prior_year_sales")
        title = f"{product_group or 'All products'}, {self._units(unit)}; expected = {how}"
        return self.write(self._keep(kinds, unit, a, b, title, self.q.compare(unit, a, b, product_group)))

    def _records(self, kind: str, unit: str, first_month: str, last_month: str) -> str:
        a, b = self._period(first_month, last_month)
        if kind not in RECORDS:
            raise ToolError(f"unknown kind; there are {', '.join(RECORDS)}")
        where = self._units(unit)
        q = self.q
        f = {"opening_hours": lambda: q.opening(unit, first_month, last_month), "hours_worked": lambda: q.hours(unit, first_month, last_month),
             "stock_outs": lambda: q.stock_outs(unit, first_month, last_month), "stock_counts": lambda: q.stock_counts(unit, first_month, last_month),
             "returns": lambda: q.returns(unit, first_month, last_month), "parcels": lambda: q.parcels(unit, first_month, last_month),
             "deliveries": lambda: q.deliveries(first_month, last_month), "sales_by_channel": lambda: q.channels(first_month, last_month)}[kind]()
        shared = kind in COMPANY_WIDE
        return self.write(self._keep(RECORDS[kind], "company" if shared else unit, a, b, f"{kind.replace('_', ' ').capitalize()}, {'whole company' if shared else where}", f))


def r_with_date(r: Any) -> Any:
    """An invoice row in the shape of a document row."""
    return type("Row", (), {"doc_id": r.doc_id, "doc_type": r.doc_type, "unit": r.unit, "doc_date": r.doc_date, "sender": r.vendor, "title": r.description, "body": r.body})


# --------------------------------------------------------------------------- what the model is told about the tools

READERS = ("find_documents", "list_invoices", "ledger_entries", "account_by_month", "account_by_unit", "budget_basis", "holiday_calendar", "sales", "compare_sales", "records")
SUBMIT = "submit_explanation"


def _tool(name: str, description: str, **properties: dict) -> dict:
    return {"name": name, "description": description, "strict": True,
            "input_schema": {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}}


def definitions(cfg: Config, units: list[str]) -> list[dict]:
    """The tool list. It is the same for every case, so that the model provider can keep it in its cache."""
    text = {"type": "string"}
    unit = {"type": "string", "enum": [*units, ALL], "description": "One unit, or ALL for the 24 stores together (without the webshop)"}
    account = {"type": "string", "enum": list(cfg.company.accounts)}
    month, day = {"type": "string", "description": "For example 2026-05"}, {"type": "string", "description": "For example 2026-05-31"}
    types = [k for k, e in cfg.company.evidence.items() if e.system == "documents" and not k.endswith("_invoice")]
    refs = {"type": "array", "items": text}

    def objects(**p: dict) -> dict:
        return {"type": "array", "items": {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}}
    return [
        _tool("find_documents", "Notes, plans, letters, contracts and notices issued in a period, with their full text: those of the unit and those for the whole company. "
              "Yearly contracts and plans were issued in November and December of the year before.",
              unit=unit, types={"type": "array", "items": {"type": "string", "enum": types}, "description": "Empty for all types. With unit ALL, notes of single stores are shown only if their type is named."},
              first_month=month, last_month=month),
        _tool("list_invoices", "Invoices by the month of the service, whatever month they were booked in. With unit ALL, added up by kind.", unit=unit, first_month=month, last_month=month),
        _tool("ledger_entries", "What was booked on one account in one month.", unit=unit, account=account, month=month),
        _tool("account_by_month", "Actual, budget, variance and last year of one account for all months of the year.", unit=unit, account=account),
        _tool("account_by_unit", "Actual, budget, variance and last year of one account in one month for every store and the webshop. Shows whether many stores or only a few moved.", account=account, month=month),
        _tool("budget_basis", "The workpaper behind one budget line: quantity, rate and amount, its total and the line as entered.", unit=unit, account=account, month=month),
        _tool("holiday_calendar", "The holiday dates used in the budget beside the real dates."),
        _tool("sales", "Receipts, pieces, average price, discount, returns and sales over time or by product, beside last year.",
              unit=unit, first_day=day, last_day=day, by={"type": "string", "enum": ["day", "week", "month", "product_group", "product"]}),
        _tool("compare_sales", "What a period sold above or below expectation: the effect on net sales and on cost of goods, by month. Use it to test whether sales changed on the dates in a document, "
              "and to measure one cause when several overlap.",
              unit=unit, first_day=day, last_day=day, product_group={"type": ["string", "null"], "description": "One product group, or null for all"}),
        _tool("records", "Records of the shops and the warehouse. opening_hours: days closed or shorter than the other stores. hours_worked: paid, overtime, agency and absence hours. "
              "stock_outs: products without stock. stock_counts: missing pieces. returns: share returned and defects. parcels: number sent and returned. "
              "deliveries: purchase prices by supplier (whole company). sales_by_channel: stores against webshop (whole company).",
              kind={"type": "string", "enum": list(RECORDS)}, unit=unit, first_month=month, last_month=month),
        _tool(SUBMIT, "Submit the explanation of this case. Call it once, when the evidence is complete.",
              summary={"type": "string", "description": "Two or three sentences for the monthly report"},
              causes=objects(cause={"type": "string", "enum": [c.key for c in cfg.causes]},
                             text={"type": "string", "description": "What happened and how the evidence shows it"},
                             proof={**refs, "description": "Numbers of the evidence that names the cause, for example D01234 or E5"},
                             support={**refs, "description": "Numbers of the evidence from another system whose figures fit"},
                             effects=objects(account=account, amounts={**refs, "description": "Names of computed effects that add up to the amount, for example E2.3.effect_eur; a minus sign in front takes one out"})),
              unexplained=objects(account=account, text={"type": "string", "description": "What was looked at and why no cause is proven"}),
              evidence_conflict={"type": "boolean", "description": "True if a document and the figures do not fit together"},
              conflict_text={"type": ["string", "null"], "description": "What does not fit, or null"}),
    ]
