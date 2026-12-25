"""The report database: figures from the analysis, reasons from what a person approved.

It is written new each time. An explanation that waits or was returned does not get in: its amount
appears as "waiting for approval", without a cause and without its text. Before the file is kept,
the reasons of each month and account must add up to the variance, to the cent.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import duckdb
import pandas as pd

from .. import SYNTHETIC_NOTICE
from ..calc.variance import ALL_STORES, load_monthly, select
from ..config import Config
from ..control.approve import Office
from ..control.audit import adopted
from ..db.connect import database, new, read_only
from .html import mentioned

NOT_EXPLAINED, NOT_APPROVED, NOT_EXAMINED = "Not explained", "Waiting for approval", "Below the limits, not examined"


class ReportError(RuntimeError):
    """The report does not add up, or something in it was not approved."""


def _account_month(cfg: Config, con: duckdb.DuckDBPyConnection, monthly: pd.DataFrame) -> pd.DataFrame:
    units = con.execute("SELECT unit_id, unit_name, size FROM unit").df()
    f = monthly.merge(units, on="unit_id").rename(columns={"kind": "unit_kind", "size": "unit_size", "actual": "actual_eur", "budget": "budget_eur", "prior_year": "last_year_eur", "variance": "variance_eur"})
    a = cfg.company.accounts
    f["account_label"] = f.account.map({k: v.label for k, v in a.items()})
    f["in_store_contribution"] = f.account.map({k: v.level == "unit" for k, v in a.items()})
    f["effect_eur"] = f.variance_eur * f.account.map(sign(cfg))
    return f[["month", "unit_id", "unit_name", "unit_kind", "unit_size", "account", "account_label", "sort_order", "in_store_contribution", "actual_eur", "budget_eur", "last_year_eur", "variance_eur", "effect_eur"]]


def sign(cfg: Config) -> dict[str, int]:
    """+1 where more is good for the result (sales), -1 for costs."""
    return {k: 1 if a.type == "revenue" else -1 for k, a in cfg.company.accounts.items()}


def _reasons(cfg: Config, monthly: pd.DataFrame, approved: dict[str, dict], months: list[str]) -> pd.DataFrame:
    """Every euro of the variances of these months: a cause, not explained, waiting, or not examined."""
    items = select(monthly, cfg.policy.selection)
    items = items[items.month.isin(months) & (items.basis == "month")]                      # sums over several months stand in the text only
    rows = []
    for r in items.itertuples():
        def add(kind: str, reason: str, amount: float, r=r) -> None:
            if round(amount, 2):
                rows.append({"month": r.month, "case_id": r.case_id, "unit_id": r.unit_id, "account": r.account, "kind": kind, "reason": reason, "amount_eur": round(amount, 2)})
        x = approved.get(r.case_id)
        if x is None:
            add("waiting", NOT_APPROVED, r.examined)
            continue
        left = r.examined
        for c in (x["explanation"] or {"causes": []})["causes"]:
            if r.account in c["effects"] and c["cause"] not in x["withdrawn"]:
                add("cause", c["label"], c["effects"][r.account])
                left = round(left - c["effects"][r.account], 2)
        add("open", NOT_EXPLAINED, left)
    out = pd.DataFrame(rows, columns=["month", "case_id", "unit_id", "account", "kind", "reason", "amount_eur"])
    key = ["group", "account", "month"]                                                      # the 24 stores together, the webshop, the head office
    group_of = {r.unit_id: ALL_STORES if r.kind == "store" else r.unit_id for r in monthly.drop_duplicates("unit_id").itertuples()} | {ALL_STORES: ALL_STORES}
    total = monthly[monthly.month.isin(months)].assign(group=lambda d: d.unit_id.map(group_of)).groupby(key).variance.sum()
    seen = out.assign(group=out.unit_id.map(group_of)).groupby(key).amount_eur.sum()
    rest = total.sub(seen, fill_value=0.0).round(2).rename("amount_eur")
    rest = rest[rest != 0].reset_index().rename(columns={"group": "unit_id"}).assign(case_id="", kind="not examined", reason=NOT_EXAMINED)
    out = pd.concat([out, rest], ignore_index=True)[list(out.columns)]
    out["effect_eur"] = out.amount_eur * out.account.map(sign(cfg))
    out["account_label"] = out.account.map({k: a.label for k, a in cfg.company.accounts.items()})
    return out.sort_values(["month", "account", "case_id", "kind", "reason"], ignore_index=True)


def _texts(cfg: Config, approved: dict[str, dict], names: dict[str, str], dates: dict[str, str]) -> dict[str, pd.DataFrame]:
    explanation, cause, evidence = [], [], []
    for x in approved.values():
        e = x["explanation"] or {"summary": "", "causes": [], "unexplained": {}, "conflict": False, "conflict_text": ""}
        kept = [c for c in e["causes"] if c["cause"] not in x["withdrawn"]]
        own = x["text"] is not None                                                          # the approver's words replace all words of the agent
        explanation.append({"case_id": x["case_id"], "month": x["month"], "unit_id": x["unit_id"], "unit_name": names.get(x["unit_id"], "All 24 stores"), "status": x["status"], "way": x["way"],
                            "decided_by": x["decided_by"], "decided_on": x["decided_on"], "written_by": "approver" if own else "agent", "text": x["text"] if own else e["summary"],
                            "conflict": "" if own or not e["conflict"] else e["conflict_text"]})
        for c in kept:
            cause.append({"case_id": x["case_id"], "cause": c["cause"], "label": c["label"], "text": "" if own else c["text"], "evidence": ", ".join(dict.fromkeys(c["proof"] + c["support"])),
                          "correction": c["correction"]})
        if not own:
            cause += [{"case_id": x["case_id"], "cause": "", "label": f"{NOT_EXPLAINED}: {cfg.company.accounts[a].label}", "text": t, "evidence": "", "correction": False} for a, t in e["unexplained"].items()]
        words = x["text"] if own else " ".join([e["summary"], *(c["text"] for c in kept), *e["unexplained"].values(), e["conflict_text"] or ""])
        cited = {i for c in kept for i in c["proof"] + c["support"]} | set(mentioned(words, (d["id"] for d in x["evidence"])))
        for d in x["evidence"]:
            if d["id"] in cited:
                kinds = [k for k in d["kinds"] if k in cfg.company.evidence]
                evidence.append({"case_id": x["case_id"], "evidence_id": d["id"], "kind": ", ".join(cfg.company.evidence[k].label for k in kinds),
                                 "system": ", ".join(sorted({cfg.company.systems[cfg.system_of(k)] for k in kinds})), "title": d["title"], "issued": dates.get(d["id"]), "text": d["text"]})
    return {"explanation": pd.DataFrame(explanation, columns=["case_id", "month", "unit_id", "unit_name", "status", "way", "decided_by", "decided_on", "written_by", "text", "conflict"]),
            "cause": pd.DataFrame(cause, columns=["case_id", "cause", "label", "text", "evidence", "correction"]),
            "evidence": pd.DataFrame(evidence, columns=["case_id", "evidence_id", "kind", "system", "title", "issued", "text"])}


def _dashboard(cfg: Config, account_month: pd.DataFrame, reasons: pd.DataFrame, months: list[str]) -> dict[str, pd.DataFrame]:
    """The two tables of the Tableau dashboard, for the months with reasons.

    `dashboard_accounts` holds the steps from the budget to the actual store contribution. Each unit and month has one
    row for the budget, one for every account (its effect), and one for the actual result, whose own amount is 0
    because the steps before it already add up to it.

    `dashboard_reasons` splits what is not explained by the result of the case. As one bar, the cases that ended better
    than the budget would hide those that ended worse.
    """
    f = account_month[account_month.in_store_contribution & account_month.month.isin(months)]
    accounts = f.assign(step_kind="account").rename(columns={"account_label": "step", "sort_order": "step_order", "effect_eur": "amount_eur"})
    signs = f.account.map(sign(cfg))
    unit = ["month", "unit_id", "unit_name"]
    total = f.assign(budget_eur=f.budget_eur * signs, actual_eur=f.actual_eur * signs).groupby(unit, as_index=False)[["budget_eur", "actual_eur"]].sum()
    first = total.assign(step="Budget (BU)", step_order=0, step_kind="total", amount_eur=total.budget_eur)
    last = total.assign(step="Actual (AC)", step_order=99, step_kind="total", amount_eur=0.0)
    columns = [*unit, "step_order", "step", "step_kind", "amount_eur", "budget_eur", "actual_eur"]
    steps = pd.concat([first[columns], accounts[columns], last[columns]]).sort_values(["month", "unit_id", "step_order"], ignore_index=True)
    in_store = reasons.account.map({k: a.level == "unit" for k, a in cfg.company.accounts.items()})
    why = reasons.loc[in_store, ["month", "case_id", "unit_name", "account_label", "kind", "reason", "effect_eur"]].reset_index(drop=True)
    left = why.effect_eur.where(why.kind == "open", 0.0).groupby(why.case_id).transform("sum")
    why.loc[(why.kind == "open") & (left >= 0), "reason"] = f"{NOT_EXPLAINED}, better than budget"
    why.loc[(why.kind == "open") & (left < 0), "reason"] = f"{NOT_EXPLAINED}, worse than budget"
    return {"dashboard_accounts": steps.round(2), "dashboard_reasons": why}


def check(cfg: Config, tables: dict[str, pd.DataFrame], monthly: pd.DataFrame, approved: dict[str, dict], months: list[str]) -> None:
    faults = []
    a, r = tables["account_month"], tables["reason_month"]
    if abs(a.variance_eur.sum() - monthly.variance.sum()) > 0.005 or len(a) != len(monthly):
        faults.append("the figures differ from the analysis database")
    want = a[a.month.isin(months)].groupby(["month", "account"]).variance_eur.sum().round(2)
    got = r.groupby(["month", "account"]).amount_eur.sum().round(2)
    off = want.sub(got, fill_value=0.0).abs()
    faults += [f"{m}, {k}: the reasons differ from the variance by {v:.2f}" for (m, k), v in off[off > 0.005].items()]
    for name in ("explanation", "cause", "evidence"):
        if extra := set(tables[name].case_id) - set(approved):
            faults.append(f"{name}: not approved: {', '.join(sorted(extra))}")
    if extra := set(r[r.kind.isin(["cause", "open"])].case_id) - set(approved):
        faults.append(f"reasons that were not approved: {', '.join(sorted(extra))}")
    s, w = tables["dashboard_accounts"], tables["dashboard_reasons"]
    change = s[s.step_kind == "account"].groupby("month").amount_eur.sum()
    result = s[s.step_order == 99].groupby("month").actual_eur.sum() - s[s.step_order == 0].groupby("month").budget_eur.sum()
    for name, other in (("the reasons", w.groupby("month").effect_eur.sum()), ("actual minus budget", result)):
        if (off := change.sub(other, fill_value=0.0).abs().round(2)).max() > 0:
            faults.append(f"dashboard: the accounts and {name} differ by {off.max():.2f}")
    if faults:
        raise ReportError("; ".join(faults))


def build_report(cfg: Config, folder: Path, office: Office) -> dict[str, pd.DataFrame]:
    """Write report.duckdb. Months without any explanation of the agent get figures but no reasons."""
    if broken := office.log.broken():
        raise ReportError(f"the log is not complete: {broken}")
    with read_only(database(folder, "analysis")) as con:
        monthly = load_monthly(con)
        account_month = _account_month(cfg, con, monthly)
        dates = dict(con.execute("SELECT doc_id, doc_date::VARCHAR FROM document").fetchall())      # the recorded runs hold the end of the service period for invoices
    latest = office.latest()
    current = {(r["case_id"], int(r["run_no"])) for r in latest}
    approved = {x["case_id"]: x for x in office.for_report() if (x["case_id"], x["run_no"]) in current}
    months = sorted({r["month"] for r in latest})
    names = dict(zip(account_month.unit_id, account_month.unit_name, strict=True))
    reasons = _reasons(cfg, monthly, approved, months)
    reasons.insert(3, "unit_name", reasons.unit_id.map(names).fillna("All 24 stores"))
    n, head = office.log.head
    v = adopted(cfg, office.log)
    about = {"notice": SYNTHETIC_NOTICE, "written_on": dt.datetime.now(dt.UTC).date().isoformat(), "months_with_reasons": ", ".join(months), "cases": len(latest), "approved": len(approved),
             "model": v["model"], "prompt": v["prompt"], "cause_map": v["causes"], "policy": v["policy"], "log_entries": n, "log_last_hash": head, "roles": cfg.policy.roles.disclosure}
    tables = {"account_month": account_month, "reason_month": reasons, **_texts(cfg, approved, names, dates), **_dashboard(cfg, account_month, reasons, months),
              "about": pd.DataFrame({"item": list(about), "value": [str(x) for x in about.values()]})}
    check(cfg, tables, monthly, approved, months)
    draft = folder / "report_new.duckdb"
    with new(draft) as con:
        for name, frame in tables.items():
            con.register("frame", frame)
            con.execute(f"CREATE TABLE {name} AS SELECT * FROM frame")
            con.unregister("frame")
        for name, columns in (("account_month", ("actual_eur", "budget_eur", "last_year_eur", "variance_eur", "effect_eur")), ("reason_month", ("amount_eur", "effect_eur")),
                              ("dashboard_accounts", ("amount_eur", "budget_eur", "actual_eur")), ("dashboard_reasons", ("effect_eur",))):
            for c in columns:
                con.execute(f"ALTER TABLE {name} ALTER {c} TYPE DECIMAL(14, 2)")
    os.replace(draft, database(folder, "report"))
    return tables
