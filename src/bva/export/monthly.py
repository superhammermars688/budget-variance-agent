"""The monthly report as a page: the figures, the reasons, and each approved explanation.

The order is fixed: what differs from the budget, why, and then the cases. The notation follows
docs/dashboard.md: AC, BU and PY, a sign on every variance, colour for the effect on the result.
"""

from __future__ import annotations

import pandas as pd

from ..config import Config
from .html import effect, month_name, page, signed, table, text
from .report_db import sign


def _figures(f: pd.DataFrame, sign: dict[str, int]) -> str:
    rows, unit = [], f[f.in_store_contribution]
    g = f.groupby(["sort_order", "account_label", "in_store_contribution"], as_index=False)[["actual_eur", "budget_eur", "last_year_eur", "variance_eur", "effect_eur"]].sum()

    def line(name: str, budget: float, actual: float, last: float, variance: float, good: float) -> tuple:
        shown = f'<span class="{"good" if good > 0 else "bad"}">{signed(variance)}</span>' if abs(variance) >= 0.5 else "0"
        return name, f"{budget:,.0f}", f"{actual:,.0f}", shown, f"{100 * variance / abs(budget):+.1f}%" if budget else "", f"{last:,.0f}"
    for r in g[g.in_store_contribution].itertuples():
        rows.append(line(text(r.account_label), r.budget_eur, r.actual_eur, r.last_year_eur, r.variance_eur, r.effect_eur))
    c = {k: (unit[k] * unit.account.map(sign)).sum() for k in ("budget_eur", "actual_eur", "last_year_eur")}
    rows.append(line("Store contribution", c["budget_eur"], c["actual_eur"], c["last_year_eur"], c["actual_eur"] - c["budget_eur"], unit.effect_eur.sum()))
    head = ("", "BU", "AC", "AC - BU", "%", "PY")
    out = table(head, rows, range(1, 6), last_is_sum=True)
    for r in g[~g.in_store_contribution].itertuples():
        out += f"<p class='small muted'>{text(r.account_label)}, not part of the store contribution: BU {r.budget_eur:,.0f}, AC {r.actual_eur:,.0f}, AC - BU {signed(r.variance_eur)}, PY {r.last_year_eur:,.0f}.</p>"
    return out


def _why(f: pd.DataFrame) -> str:
    """One bar for every reason, by its effect on the store contribution: to the right it helps, to the left it harms."""
    g = f.groupby(["kind", "reason"], as_index=False).effect_eur.sum()
    g["last"] = g.kind.map({"cause": 0, "open": 1, "waiting": 2, "not examined": 3})
    g = g.assign(size=g.effect_eur.abs()).sort_values(["last", "size"], ascending=[True, False])
    left = max(-g.effect_eur.min(), 0.0)
    span = max(left + max(g.effect_eur.max(), 0.0), 1.0)
    rows = []
    for reason, kind, value, size in g[["reason", "kind", "effect_eur", "size"]].itertuples(index=False, name=None):
        colour = "open" if kind != "cause" else "good" if value > 0 else "bad"
        rows.append((text(reason), effect(value), f'<span class="track"><span class="bar {colour}" style="margin-left:{100 * (left + min(value, 0)) / span:.1f}%;width:{max(100 * size / span, 0.5):.1f}%"></span></span>'))
    rows.append(("Store contribution, AC - BU", effect(g.effect_eur.sum()), ""))
    return table(("Reason", "Effect, EUR", ""), rows, (1,), last_is_sum=True)


def month_page(cfg: Config, t: dict[str, pd.DataFrame], month: str) -> str:
    figures, reasons, cases = (t[k][t[k].month == month] for k in ("account_month", "reason_month", "explanation"))
    effects = t["dashboard_reasons"][t["dashboard_reasons"].month == month]
    name, about = month_name(month), dict(zip(t["about"].item, t["about"].value, strict=True))
    out = [f"<p class='muted'>{text(cfg.company.company.name)} ({text(cfg.company.company.short)}), synthetic data</p><h1>Store contribution in EUR, {name}</h1>",
           "<p class='muted'>24 stores and webshop. AC actual, BU budget, PY last year.</p>",
           f"<section><h2>What differs from the budget</h2>{_figures(figures, sign(cfg))}</section>",
           f"<section><h2>Why</h2>{_why(effects)}<p class='small muted'>Effect on the store contribution, added up over all cases, so plus and minus of one cause can offset each other. Striped: no approved cause.</p></section>", "<h2>Approved explanations</h2>"]
    if waiting := reasons[reasons.kind == "waiting"].case_id.nunique():
        out.append(f"<p>{waiting} {'case waits' if waiting == 1 else 'cases wait'} for approval and {'is' if waiting == 1 else 'are'} not shown.</p>")
    for r in cases.itertuples():
        mine = reasons[reasons.case_id == r.case_id]
        amounts = ", ".join(f"{text(a)} {signed(v)}" for a, v in mine.groupby("account_label", sort=False).amount_eur.sum().items())
        out.append(f"<section><h3>{text(r.unit_name)} <span class='muted small'>{amounts}</span></h3><p><b>{text(r.text)}</b></p>")
        for c in t["cause"][t["cause"].case_id == r.case_id].itertuples():
            out.append(f"<h3>{text(c.label)}</h3>" + (f"<p>{text(c.text)}</p>" if c.text else "") + (f"<p class='small muted'>Evidence: {text(c.evidence)}</p>" if c.evidence else ""))
        if r.conflict:
            out.append(f"<h3>The evidence does not fit together</h3><p>{text(r.conflict)}</p>")
        cited = t["evidence"][t["evidence"].case_id == r.case_id]
        if len(cited):
            out.append("<details><summary>Evidence</summary>" + table(("No.", "Kind", "System", "Content"), [(text(e.evidence_id), text(e.kind), text(e.system), text(e.text or e.title)) for e in cited.itertuples()]) + "</details>")
        who = f"{r.status[:1].upper()}{r.status[1:]} by {r.decided_by} on {r.decided_on}" if r.decided_by else "Passed automatically, not approved by a person"
        out.append(f"<p class='small muted'>{text(r.case_id)}. {text(who)}. Written by the {text(r.written_by)}.</p></section>")
    out.append(f"<p class='small muted'>{text(about['notice'])} Model {text(about['model'])}, prompt {text(about['prompt'])}, cause map {text(about['cause_map'])}. "
               f"Log: {text(about['log_entries'])} entries, last hash {text(about['log_last_hash'][:16])}. {text(about['roles'])}</p>")
    return page(f"Monthly report, {name}", "".join(out))
