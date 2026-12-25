"""The demonstration quarter as one file: what the website shows about it comes from here.

It joins the log (what the agent looked at, how long it took), the report (what was approved) and,
because every case is decided, the hidden answers. It leaves out who decided at which time and the
words the approver wrote; they stay in the log.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pandas as pd

from .. import SYNTHETIC_NOTICE
from ..cause_map import effects_in_words, evidence_in_words
from ..config import Config
from ..control.approve import Office
from ..control.audit import adopted
from ..evals.after import compare
from ..evals.report import summary

QUERY = {"find_documents": "Documents", "list_invoices": "Invoices", "sales": "Sales by day, week or product", "compare_sales": "Sales against expectation",
         "account_by_month": "The account month by month", "account_by_unit": "The account in all stores", "budget_basis": "How the budget was made",
         "ledger_entries": "Entries in the ledger", "holiday_calendar": "Public holidays", "opening_hours": "Opening hours", "hours_worked": "Hours worked",
         "stock_outs": "Products out of stock", "stock_counts": "Stock counts", "returns": "Returns", "parcels": "Parcels", "deliveries": "Deliveries", "sales_by_channel": "Stores and webshop"}
TOLD = {"2026-11-ALL": "E3", "2026-10-S04": "E3", "2026-10-S19": "E11", "2026-12-S08": "E10"}      # cases the website tells, and the table of the agent it draws


def _table(evidence: list[dict], number: str) -> dict:
    e = next(x for x in evidence if x["id"] == number)
    return {"id": number, "title": e["title"], "columns": e["columns"], "rows": e["rows"]}


def _run(entry: dict) -> dict:
    queries = Counter(QUERY[q["input"]["kind"] if q["tool"] == "records" else q["tool"]] for q in entry["queries"] if not q["error"])
    return {"seconds": entry["seconds"], "cost_usd": entry["cost_usd"], "way": entry["way"], "why": entry["reasons"], "sent_back_by_the_check": entry["failed_checks"],
            "looked_at": [{"what": k, "times": n} for k, n in queries.most_common()]}


def _result(accounts: pd.DataFrame, why: pd.DataFrame) -> dict:
    """From the budget to the actual store contribution of the quarter, by reason and case. The same tables as the Tableau dashboard."""
    first, last = accounts[accounts.step_order == 0], accounts[accounts.step_order == 99]
    by_reason = []
    for (kind, reason), g in why.groupby(["kind", "reason"]):
        by_case = g[g.case_id != ""].groupby("case_id").effect_eur.sum().round(2)
        by_reason.append({"kind": kind, "reason": reason, "effect_eur": round(float(g.effect_eur.sum()), 2), "cases": [{"id": c, "effect_eur": float(v)} for c, v in by_case.items()]})
    return {"budget_eur": round(float(first.budget_eur.sum()), 2), "actual_eur": round(float(last.actual_eur.sum()), 2), "reasons": sorted(by_reason, key=lambda r: r["effect_eur"])}


def _causes(cfg: Config) -> list[dict]:
    """The cause map in words, as in docs/cause_map.md."""
    return [{"id": c.id, "label": c.label, "effect": effects_in_words(cfg, c), "proof": evidence_in_words(cfg, c.proof), "support": evidence_in_words(cfg, c.support), "correction": c.correction} for c in cfg.causes]


def replay(cfg: Config, folder: Path, office: Office, tables: dict, test: dict[str, list[dict]]) -> dict:
    """`tables` is what `build_report` returns, `test` the graded runs of each way."""
    answers = {x["case_id"]: x for x in compare(cfg, folder, office)}                       # refuses while a case is open
    label = {c.key: c.label for c in cfg.causes}
    log = [(case, action, json.loads(content)) for case, action, content in office.con.execute("SELECT case_id, action, content FROM log ORDER BY n").fetchall()]
    cause, evidence, reasons = (tables[k].astype(object).where(tables[k].notna(), None) for k in ("cause", "evidence", "reason_month"))
    kept = {r["case_id"]: json.loads(r["evidence"]) for r in office.latest()}
    cases = []
    for x in tables["explanation"].itertuples():
        a, mine = answers[x.case_id], reasons[reasons.case_id == x.case_id]
        cases.append({
            "id": x.case_id, "month": x.month, "unit": x.unit_name,
            "accounts": [dict(zip(_table(kept[x.case_id], "E1")["columns"], row, strict=True)) for row in _table(kept[x.case_id], "E1")["rows"]],
            "runs": [_run(c) for case, action, c in log if case == x.case_id and action == "explanation received"],
            "decisions": [action for case, action, _ in log if case == x.case_id and action in ("approve", "amend", "return")],
            "summary": x.text, "conflict": x.conflict or None,
            "findings": [{"label": c.label, "text": c.text, "evidence": c.evidence.split(", ") if c.evidence else []} for c in cause[cause.case_id == x.case_id].itertuples()],
            "cited": [{"id": e.evidence_id, "title": e.title, "system": e.system} for e in evidence[evidence.case_id == x.case_id].itertuples() if e.system],
            "documents": [{"id": e.evidence_id, "kind": e.kind, "issued": e.issued, "text": e.text} for e in evidence[evidence.case_id == x.case_id].itertuples() if e.text],
            "amounts": [{"account": r.account_label, "reason": r.reason, "kind": r.kind, "amount_eur": float(r.amount_eur)} for r in mine.itertuples()],
            "answer": {"result": a["final"], "true_causes": [label.get(c) or c.replace("_", " ").capitalize() for c in a["true_causes"]]},
            **({"drawn": _table(kept[x.case_id], TOLD[x.case_id])} if x.case_id in TOLD else {})})
    results = Counter(c["answer"]["result"] for c in cases)
    return {"notice": SYNTHETIC_NOTICE, "versions": adopted(cfg, office.log),
            "quarter": {"cases": len(cases), "right": results["right"], "incomplete": results["incomplete"], "wrong": results["wrong"], "close_review": sum(c["runs"][-1]["way"] == "close review" for c in cases),
                        "cost_usd": round(sum(r["cost_usd"] for c in cases for r in c["runs"]), 2)},
            "result": _result(tables["dashboard_accounts"], tables["dashboard_reasons"]), "causes": _causes(cfg),
            "test": {arm: {k: v for k, v in summary(g).items() if k != "left_out"} for arm, g in test.items()}, "cases": cases}
