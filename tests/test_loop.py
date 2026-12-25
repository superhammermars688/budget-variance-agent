"""The loop with replies written in advance: whatever goes wrong, a person gets the case."""

import copy

import pytest

from bva.agent.loop import run_case
from bva.agent.model import Call, ModelError, Reply, Scripted
from bva.agent.prompt import first_message, system_prompt
from bva.agent.tools import SUBMIT, Desk, definitions
from bva.control.route import CLOSE, NORMAL, route
from bva.evals.arms import run_arm
from bva.evals.trial import Knowing, give_up


@pytest.fixture
def s(solved):
    return solved(cause="store_closure")


def submit(answer):
    return Reply("tool_use", (Call("s", SUBMIT, answer),), model="scripted")


def ask(name, **args):
    return Reply("tool_use", (Call("a", name, args),), model="scripted")


def go(cfg, s, *replies, use_map=True):
    run = run_case(s.desk, Scripted(*replies), system_prompt(cfg), [], use_map)
    return run, route(cfg.policy, s.case, run)


def bad(s):
    answer = copy.deepcopy(s.answer)
    answer["summary"] = "Sales fell by 9999."
    return answer


def test_a_good_explanation_goes_to_a_person_while_the_automatic_route_is_closed(cfg, s):
    run, way = go(cfg, s, submit(s.answer))
    assert run.outcome == "submitted" and run.failed_checks == 0 and way.way in (NORMAL, CLOSE)
    assert way.way == NORMAL or way.reasons


def test_one_correction_is_allowed(cfg, s):
    run, _ = go(cfg, s, submit(bad(s)), submit(s.answer))
    assert run.outcome == "submitted" and run.failed_checks == 1 and "a digit was typed" in run.problems[0][0]


def test_a_second_failure_goes_to_close_review(cfg, s):
    run, way = go(cfg, s, submit(bad(s)), submit(bad(s)), submit(s.answer))
    assert run.outcome == "submitted, check failed" and way.way == CLOSE and not way.eligible


def test_the_model_learns_what_was_wrong(cfg, s):
    seen = []

    def second(last):
        seen.append(last)
        return submit(s.answer)
    go(cfg, s, submit(bad(s)), second)
    assert seen[0][0].error and "Not accepted" in seen[0][0].text


@pytest.mark.parametrize(("reply", "outcome"), [
    (Reply("max_tokens"), "reply cut off"), (Reply("refusal"), "model declined"), (Reply("model_context_window_exceeded"), "reply not usable: model_context_window_exceeded"),
])
def test_an_unusable_reply_goes_to_a_person(cfg, s, reply, outcome):
    run, way = go(cfg, s, reply)
    assert run.outcome == outcome and way.way == CLOSE and way.reasons == (outcome,)


def test_a_reply_that_broke_the_form_is_asked_for_again_once(cfg, s):
    run, _ = go(cfg, s, Reply("schema_enforcement_failed"), submit(s.answer))
    assert run.outcome == "submitted" and run.turns == 2
    run, way = go(cfg, s, Reply("schema_enforcement_failed"), Reply("schema_enforcement_failed"), submit(s.answer))
    assert run.outcome.startswith("reply not usable") and way.way == CLOSE


def test_a_cut_off_reply_with_a_submission_is_not_used(cfg, s):
    run, way = go(cfg, s, Reply("max_tokens", (Call("s", SUBMIT, s.answer),)))
    assert run.explanation is None and way.way == CLOSE


def test_the_model_is_reminded_once(cfg, s):
    run, _ = go(cfg, s, Reply("end_turn", text="I think the store was closed."), submit(s.answer))
    assert run.outcome == "submitted"
    run, way = go(cfg, s, Reply("end_turn"), Reply("end_turn"), submit(s.answer))
    assert run.outcome == "stopped without an explanation" and way.way == CLOSE


def test_the_number_of_turns_is_limited(cfg, s):
    run, way = go(cfg, s, *[ask("holiday_calendar")] * 40)
    assert run.turns == cfg.agent.max_turns and run.outcome == "no explanation after the last turn" and way.way == CLOSE


def test_a_tool_error_does_not_end_the_run(cfg, s):
    run, _ = go(cfg, s, ask("records", kind="returns", unit="S99", first_month="2026-01", last_month="2026-01"), submit(s.answer))
    assert run.outcome == "submitted" and any(c["error"] for c in run.calls)


def test_a_missing_model_goes_to_a_person(cfg, s):
    def broken(_):
        raise ModelError("no connection")
    run, way = go(cfg, s, broken)
    assert run.outcome == "model not available: no connection" and way.way == CLOSE


def test_evidence_must_be_opened_in_this_run(cfg, s, world):
    """The same submission without the search before it fails."""
    fresh = Desk(cfg, s.desk.q, s.case)
    run = run_case(fresh, Scripted(submit(s.answer), submit(s.answer)), system_prompt(cfg), [])
    assert run.outcome == "submitted, check failed" and any("not evidence that was opened" in p for p in run.problems[0])


def test_without_the_map_nothing_is_sent_back(cfg, s):
    run, _ = go(cfg, s, submit(bad(s)), submit(s.answer), use_map=False)
    assert run.outcome == "submitted" and len(run.submissions) == 1 and run.failed_checks == 0


def test_the_whole_way_with_a_model_that_knows(cfg, world, truths):
    t = next(t for t in truths if t.kind == "one_cause" and not t.case_id.endswith("ALL"))
    g, run = run_arm(cfg, world, t, "both", lambda d: Knowing(d, t).model())
    assert g.verdict == "right" and run.outcome == "submitted" and g.tool_calls > 5
    g, run = run_arm(cfg, world, t, "both", give_up)
    assert g.verdict == "incomplete" and g.route == CLOSE and g.amounts_right < 0.1


def test_the_first_message_is_short(cfg, s):
    assert len(first_message(s.case, Desk(cfg, s.desk.q, s.case))) < 6000
    assert len(definitions(cfg, sorted(s.desk.q.kind))) == 11
