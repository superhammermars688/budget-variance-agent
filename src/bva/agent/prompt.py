"""Put the prompt together from prompt.md, the cause map and the list of evidence."""

from __future__ import annotations

import re
from pathlib import Path

from ..config import Cause, Config
from .case import Case
from .tools import RECORDS, Desk

FOLDER = Path(__file__).parent

TOOL_OF = {
    "sales_detail": "sales, compare_sales", "prior_year_sales": "sales (columns last_year)", "ledger_entry": "ledger_entries", "prior_year_ledger": "account_by_month",
    "budget_workpaper": "budget_basis", "holiday_calendar": "holiday_calendar", **{k: f"records, {name}" for name, kinds in RECORDS.items() for k in kinds},
}


def evidence_list(cfg: Config) -> str:
    out = []
    for key, e in cfg.company.evidence.items():
        tool = TOOL_OF.get(key, "list_invoices" if key.endswith("_invoice") else "find_documents")
        out.append(f"- {key} ({e.system}): {tool}")
    return "\n".join(out)


def _effects(c: Cause) -> str:
    return "; ".join(f"{'any account' if e.account == '*' else e.account} {'up or down' if e.direction == 'either' else e.direction}"
                     + ("" if e.units == "any" else f" ({e.units})") for e in c.effects)


def cause_list(cfg: Config) -> str:
    return "\n\n".join(f"{c.key}: {c.label}\n  Moves: {_effects(c)}\n  Proof: {', '.join(c.proof)}. Support: {', '.join(c.support)}\n  Tell apart from {', '.join(c.similar)}: {c.tell_apart}"
                       for c in cfg.causes)


def system_prompt(cfg: Config, with_map: bool = True) -> str:
    """The prompt of the agent. Without the map: the same text for the test of the model alone.

    Parts between <map> and </map> belong to the cause map, parts between <names> and </names>
    replace them where the model gets only the names of the causes.
    """
    text = (FOLDER / "prompt.md").read_text(encoding="utf-8")
    keep, drop = ("map", "names") if with_map else ("names", "map")
    text = re.sub(rf"<{drop}>.*?</{drop}>\n?", "", text, flags=re.S)
    text = re.sub(rf"</?{keep}>\n?", "", text)
    names = "\n".join(f"- {c.key}: {c.label}" for c in cfg.causes)
    return text.replace("{{evidence}}", evidence_list(cfg)).replace("{{causes}}", cause_list(cfg)).replace("{{names}}", names)


def first_message(case: Case, desk: Desk) -> str:
    what = f"{case.unit}, {case.name}" if case.unit != "ALL" else "ALL, the 24 stores together, without the webshop"
    return "\n\n".join([f"Case {case.id}: {what}, month {case.month}. Figures and records end on {desk.month_end.day} {desk.month_end:%B %Y}, documents on {desk.known_until.day} {desk.known_until:%B %Y}.", desk.write(desk.evidence["E1"]), desk.write(desk.evidence["E2"])])
