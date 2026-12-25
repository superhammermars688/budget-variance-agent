"""The desk of the approver: who may do what, and what may enter the report.

Every explanation waits here unless it passed automatically. One decision concerns one case; there
is no way to approve several at once. Only approved, amended and automatically passed explanations
reach the report.
"""

from __future__ import annotations

import json
import math
from typing import Any

import duckdb
import numpy as np

from ..agent.case import Case
from ..agent.loop import Run
from ..agent.tools import Desk
from ..config import Config
from .audit import Log, versions
from .route import AUTOMATIC, CLOSE, Route, route

WAITING, PASSED, APPROVED, AMENDED, RETURNED = "waiting", "passed automatically", "approved", "amended", "returned"
IN_REPORT = (PASSED, APPROVED, AMENDED)
STATUS = {"approve": APPROVED, "amend": AMENDED, "return": RETURNED}


def _same(text: str | None, content: dict | None) -> bool:
    """The text of an amendment is still that of the agent."""
    return bool(content) and (text or "").split() == content["summary"].split()


def returned_note(row: dict | None) -> str:
    """What the agent is told when it explains a returned case again."""
    if not row or row["status"] != RETURNED:
        return ""
    e = json.loads(row["content"])
    before = f" Your last explanation was: {e['summary']}" if e else ""
    return f"The approver returned this case.{before}\nNote of the approver: {row['reason']}\nLook again. Your answer still needs proof and support."


class NotAllowed(PermissionError):
    """A role tried something that is not its right, or a rule of the policy was not kept."""


class Office:
    def __init__(self, cfg: Config, con: duckdb.DuckDBPyConnection) -> None:
        self.cfg, self.con, self.log = cfg, con, Log(con)
        con.execute("""CREATE TABLE IF NOT EXISTS explanation (case_id VARCHAR, month VARCHAR, unit_id VARCHAR, run_no INT, status VARCHAR, way VARCHAR, reasons VARCHAR, eligible BOOLEAN,
                       times_limit DOUBLE, content VARCHAR, evidence VARCHAR, final_text VARCHAR, decided_by VARCHAR, reason VARCHAR, sampled VARCHAR, withdrawn VARCHAR, decided_on VARCHAR)""")

    # ------------------------------------------------------------------ rights

    def _right(self, role: str, action: str) -> None:
        roles = self.cfg.policy.roles
        rights = getattr(roles, role).may if role in ("configurer", "approver", "program") else []
        if action not in rights:
            raise NotAllowed(f"{role} may not {action.replace('_', ' ')}")

    def _row(self, case_id: str) -> dict[str, Any]:
        f = self.con.execute("SELECT * FROM explanation WHERE case_id = ? ORDER BY run_no DESC LIMIT 1", [case_id]).df()
        if f.empty:
            raise KeyError(f"no explanation for {case_id}")
        return f.iloc[0].to_dict()

    def latest(self, month: str = "") -> list[dict[str, Any]]:
        """The last explanation of every case: close reviews first, then by size."""
        f = self.con.execute("""SELECT * FROM explanation WHERE ? IN ('', month) QUALIFY row_number() OVER (PARTITION BY case_id ORDER BY run_no DESC) = 1
                                ORDER BY month, way = ? DESC, times_limit DESC, case_id""", [month, CLOSE]).df()
        return f.to_dict("records")

    def _set(self, row: dict, **values: Any) -> None:
        names = ", ".join(f"{k} = ?" for k in values)
        self.con.execute(f"UPDATE explanation SET {names} WHERE case_id = ? AND run_no = ?", [*values.values(), row["case_id"], int(row["run_no"])])

    # ------------------------------------------------------------------ rules in force

    def adopt_rules(self, person: str, reason: str) -> None:
        """The configurer puts the present files in force. Without this entry no explanation is accepted."""
        self._right("configurer", "change_policy")
        if not reason.strip():
            raise NotAllowed("a change of the rules needs a reason")
        self.log.add("configurer", person, "rules in force", reason=reason, versions=versions(self.cfg), disclosure=self.cfg.policy.roles.disclosure)

    def _rules_logged(self) -> None:
        known = self.log.last("rules in force")
        if known is None or known["versions"] != versions(self.cfg):
            raise NotAllowed("the rules, the prompt or the model changed without an entry in the log")

    @property
    def automatic_open(self) -> bool:
        state = self.log.last("automatic route")
        return bool(self.cfg.policy.routes.automatic.enabled and state and state["open"])

    def open_automatic(self, person: str, eligible: int, wrong_among_eligible: int) -> None:
        """Only after the test: not one explanation that would have passed was wrong."""
        self._right("configurer", "change_policy")
        self._rules_logged()
        if not self.cfg.policy.routes.automatic.enabled:
            raise NotAllowed("the policy keeps the automatic route closed")
        if eligible == 0 or wrong_among_eligible > self.cfg.policy.opening.wrong_among_eligible:
            raise NotAllowed(f"{wrong_among_eligible} of {eligible} eligible test cases were wrong; the route stays closed")
        self.log.add("configurer", person, "automatic route", open=True, eligible=eligible, wrong_among_eligible=wrong_among_eligible)

    # ------------------------------------------------------------------ explanations come in

    def receive(self, case: Case, desk: Desk, run: Run) -> Route:
        """Store what the agent submitted, together with everything it opened."""
        self._rules_logged()
        if any(r["case_id"] == case.id and r["status"] != RETURNED for r in self.latest(case.month)):
            raise NotAllowed(f"{case.id} has an explanation already; only a returned case is explained again")
        way = route(self.cfg.policy, case, run, self.automatic_open)
        e = run.explanation.as_dict() if run.explanation else None
        n = self.con.execute("SELECT count(*) FROM explanation WHERE case_id = ?", [case.id]).fetchall()[0][0] + 1
        status = PASSED if way.way == AUTOMATIC else WAITING
        self.con.execute("INSERT INTO explanation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, NULL, NULL)",
                         [case.id, case.month, case.unit, n, status, way.way, "; ".join(way.reasons), way.eligible, case.times_limit, json.dumps(e, ensure_ascii=False), json.dumps(desk.export(), ensure_ascii=False)])
        self.log.add("program", "", "explanation received", case.id, run=n, outcome=run.outcome, way=way.way, reasons=way.reasons, versions=versions(self.cfg), models=run.models, fallback=run.fallback,
                     queries=[{k: c[k] for k in ("tool", "input", "error")} for c in run.calls], failed_checks=run.failed_checks, problems=run.problems, submissions=run.submissions,
                     cost_usd=run.cost_usd, seconds=run.seconds, usage=run.usage)
        return way

    # ------------------------------------------------------------------ a person decides

    def waiting(self) -> list[str]:
        """Close reviews first, then by size."""
        rows = self.con.execute("SELECT case_id FROM explanation WHERE status = ? ORDER BY way = ? DESC, times_limit DESC, case_id", [WAITING, CLOSE]).fetchall()
        return [c for (c,) in rows]

    def decide(self, role: str, person: str, case_id: str, decision: str, reason: str = "", text: str = "", withdraw: tuple[str, ...] = ()) -> None:
        """Approve, amend or return one case. A close review always needs the approver's own words.

        With an amendment the approver may withdraw causes; their amounts count as not explained.
        """
        if not isinstance(case_id, str):
            raise NotAllowed("one decision concerns one case")
        if decision not in self.cfg.policy.approval.decisions:
            raise NotAllowed(f"decisions are {', '.join(self.cfg.policy.approval.decisions)}")
        self._right(role, decision)
        row = self._row(case_id)
        if row["status"] != WAITING:
            raise NotAllowed(f"{case_id} is {row['status']}, not waiting")
        if (decision in self.cfg.policy.approval.reason_required or row["way"] == CLOSE) and not reason.strip():
            raise NotAllowed("a reason is required")
        if decision == "amend" and not text.strip():
            raise NotAllowed("an amended explanation needs its new text")
        if decision == "amend" and _same(text, json.loads(row["content"])):
            raise NotAllowed("the text is still that of the agent; write your own or approve the case")
        if decision == "approve" and json.loads(row["content"]) is None:
            raise NotAllowed("there is no explanation to approve; amend or return the case")
        known = {c["cause"] for c in (json.loads(row["content"]) or {"causes": []})["causes"]}
        if withdraw and (decision != "amend" or not set(withdraw) <= known):
            raise NotAllowed("only causes of this explanation can be withdrawn, and only with an amendment")
        n = self.log.add(role, person, decision, case_id, run=int(row["run_no"]), way=row["way"], reason=reason, text=text, withdrawn=sorted(withdraw))
        self._set(row, status=STATUS[decision], decided_by=person, reason=reason, final_text=text if decision == "amend" else None, withdrawn=json.dumps(sorted(withdraw)),
                  decided_on=self.log.time(n)[:10])

    # ------------------------------------------------------------------ sampling of what passed automatically

    def draw_sample(self, month: str) -> list[str]:
        """All cases in the first months after the opening, later a share of them."""
        rule = self.cfg.policy.sampling
        rows = self.con.execute("SELECT case_id FROM explanation WHERE month = ? AND status = ? ORDER BY case_id", [month, PASSED]).fetchall()
        passed = [c for (c,) in rows]
        months = [m for (m,) in self.con.execute("SELECT DISTINCT month FROM explanation WHERE way = ? ORDER BY month", [AUTOMATIC]).fetchall()]
        if month in months[:rule.full_review_months]:
            chosen = passed
        else:
            n = min(len(passed), max(rule.minimum, math.ceil(rule.share * len(passed))))
            rng = np.random.default_rng(int(self.log.head[1][:12], 16))          # nobody can know the draw before
            chosen = sorted(str(c) for c in rng.choice(passed, size=n, replace=False)) if n else []
        for c in chosen:
            self._set(self._row(c), sampled="drawn")
        self.log.add("program", "", "sample drawn", month=month, passed=len(passed), drawn=chosen)
        return chosen

    def review_sample(self, role: str, person: str, case_id: str, correct: bool, reason: str = "") -> None:
        """One wrong explanation closes the route and sends all that passed in its month to a person."""
        self._right(role, "review_sample")
        row = self._row(case_id)
        if row["sampled"] != "drawn":
            raise NotAllowed(f"{case_id} is not in a sample that is open")
        if not correct and not reason.strip():
            raise NotAllowed("a reason is required")
        self._set(row, sampled="correct" if correct else "wrong")
        self.log.add(role, person, "sample reviewed", case_id, correct=correct, reason=reason)
        if not correct:
            self.log.add("program", "", "automatic route", open=False, because=case_id)
            self.con.execute("UPDATE explanation SET status = ? WHERE month = ? AND status = ?", [WAITING, row["month"], PASSED])

    # ------------------------------------------------------------------ what the report may show

    def for_report(self) -> list[dict]:
        rows = self.con.execute("SELECT * FROM explanation WHERE list_contains(?, status) ORDER BY month, case_id", [list(IN_REPORT)]).df()
        return [{"case_id": r.case_id, "run_no": int(r.run_no), "month": r.month, "unit_id": r.unit_id, "status": r.status, "decided_by_person": r.status != PASSED,
                 "decided_by": r.decided_by, "decided_on": r.decided_on, "way": r.way, "reason": r.reason, "withdrawn": json.loads(r.withdrawn or "[]"),
                 "text": r.final_text if r.status == AMENDED and not _same(r.final_text, json.loads(r.content)) else None, "explanation": json.loads(r.content), "evidence": json.loads(r.evidence)} for r in rows.itertuples()]
