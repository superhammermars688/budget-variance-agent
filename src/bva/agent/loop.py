"""One run: the model asks for evidence, the program answers, until an explanation is submitted.

Whatever goes wrong here ends in the same place: no explanation, and a person looks at the case.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from .model import Call, Model, ModelError, Reply, ToolResult
from .prompt import first_message
from .tools import SUBMIT, Desk
from .verify import Explanation, Verifier

REMINDER = "The case is still open. Go on with the tools, or call submit_explanation."
SEND_AGAIN = ("schema_enforcement_failed", "server_timeout")


@dataclass
class Run:
    case_id: str
    outcome: str = "running"                       # submitted, or why there is no usable explanation
    explanation: Explanation | None = None
    failed_checks: int = 0
    problems: list[list[str]] = field(default_factory=list)    # of every failed check
    submissions: list[dict] = field(default_factory=list)      # as the model wrote them
    calls: list[dict] = field(default_factory=list)
    turns: int = 0
    seconds: float = 0.0
    cost_usd: float = 0.0
    usage: dict[str, int] = field(default_factory=dict)
    models: list[str] = field(default_factory=list)
    fallback: bool = False


def _count(run: Run, reply: Reply) -> None:
    run.turns += 1
    run.cost_usd = round(run.cost_usd + reply.cost_usd, 6)
    run.fallback |= reply.fallback
    for k, v in reply.usage.items():
        run.usage[k] = run.usage.get(k, 0) + v
    if reply.model and reply.model not in run.models:
        run.models.append(reply.model)


def _results(desk: Desk, calls: tuple[Call, ...], answer: str | None) -> list[ToolResult]:
    """Answer every call of a reply, also the ones beside a submission."""
    out = []
    for c in calls:
        if c.name == SUBMIT:
            out.append(ToolResult(c.id, answer or "", error=True))
        else:
            out.append(ToolResult(c.id, *desk.call(c.name, c.input)))
    return out


def run_case(desk: Desk, model: Model, system: str, tools: list[dict], use_map: bool = True, note: str = "") -> Run:
    """`note`: what the approver wrote when returning the last explanation of this case."""
    cfg, run, start = desk.cfg.agent, Run(desk.case.id), time.monotonic()
    retries = cfg.retries_after_failed_check if use_map else 0
    verifier, conversation = Verifier(desk, use_map), model.start(system, tools)
    message: Any = first_message(desk.case, desk) + (f"\n\n{note}" if note else "")
    reminded = False
    try:
        while run.outcome == "running":
            if run.turns >= cfg.max_turns:
                run.outcome = "no explanation after the last turn"
                break
            reply = conversation.send(message)
            _count(run, reply)
            if reply.stop in SEND_AGAIN and run.turns < cfg.max_turns:
                reply = conversation.again()
                _count(run, reply)
            if reply.stop == "end_turn" and not reminded:
                message, reminded = REMINDER, True
                continue
            if reply.stop != "tool_use":
                run.outcome = {"end_turn": "stopped without an explanation", "max_tokens": "reply cut off", "refusal": "model declined"}.get(reply.stop, f"reply not usable: {reply.stop}")
                break
            submitted = next((c for c in reply.calls if c.name == SUBMIT), None)
            answer = None
            if submitted:
                run.submissions.append(submitted.input)
                run.explanation = verifier.check(submitted.input)
                if not run.explanation.problems:
                    run.outcome = "submitted"
                    break
                if use_map:
                    run.failed_checks += 1
                    run.problems.append(run.explanation.problems)
                if run.failed_checks > retries or not use_map:
                    run.outcome = "submitted, check failed" if use_map else "submitted"
                    break
                answer = "Not accepted:\n- " + "\n- ".join(run.explanation.problems) + "\nCorrect this and submit once more. If a cause cannot be proven, leave its amount unexplained."
            message = _results(desk, reply.calls, answer)
    except ModelError as e:
        run.outcome = f"model not available: {e}"
    run.calls, run.seconds = desk.log, round(time.monotonic() - start, 1)
    return run
