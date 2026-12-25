"""The route, the rights, the approval, the sample and the log."""

import dataclasses

import duckdb
import pytest

from bva.agent.loop import Run
from bva.agent.verify import Verifier
from bva.control.approve import AMENDED, APPROVED, PASSED, RETURNED, WAITING, NotAllowed, Office
from bva.control.route import AUTOMATIC, CLOSE, NORMAL, route


@pytest.fixture
def office(cfg):
    o = Office(cfg, duckdb.connect())
    o.adopt_rules("head of controlling", "first version")
    return o


@pytest.fixture
def s(solved):
    return solved(cause="store_closure")


def run_of(s, **change):
    e = Verifier(s.desk).check(s.answer)
    return Run(s.case.id, outcome="submitted", explanation=dataclasses.replace(e, **change), calls=s.desk.log)


def sized(s, times):
    """The same case with another size."""
    return dataclasses.replace(s.case, items=s.case.items.assign(times_limit=times))


def open_policy(cfg):
    """The policy with the automatic route enabled, as it could be after the test."""
    r = cfg.policy.routes
    p = cfg.policy.model_copy(update={"routes": r.model_copy(update={"automatic": r.automatic.model_copy(update={"enabled": True})})})
    return cfg.model_copy(update={"policy": p})


# --------------------------------------------------------------------------- route

SMALL = {"explained_share": 0.95, "systems": ["roster", "sales"], "conflict": False}


@pytest.mark.parametrize(("times", "change", "way", "eligible"), [
    (1.2, {}, NORMAL, True),                                       # good and small, but the route is closed
    (1.6, {}, NORMAL, False), (3.5, {}, CLOSE, False),
    (1.2, {"explained_share": 0.85}, NORMAL, False), (1.2, {"explained_share": 0.79}, CLOSE, False),
    (1.2, {"systems": ["sales"]}, NORMAL, False), (1.2, {"conflict": True}, CLOSE, False), (1.2, {"causes": []}, CLOSE, False),
])
def test_route(cfg, s, times, change, way, eligible):
    r = route(cfg.policy, sized(s, times), run_of(s, **{**SMALL, **change}))
    assert (r.way, r.eligible) == (way, eligible) and r.reasons


def test_the_first_check_must_be_passed(cfg, s):
    run = run_of(s, **SMALL)
    run.failed_checks = 1
    assert route(cfg.policy, sized(s, 1.2), run).eligible is False


@pytest.mark.parametrize("cause", ["wrong_month", "wrong_account", "budget_error"])
def test_corrections_never_pass_automatically(cfg, solved, cause):
    c = solved(cause=cause)
    run = Run(c.case.id, outcome="submitted", explanation=dataclasses.replace(Verifier(c.desk).check(c.answer), **SMALL))
    r = route(open_policy(cfg).policy, sized(c, 1.1), run)
    assert r.way == NORMAL and "leads to a correction" in r.reasons


def test_open_route(cfg, s):
    assert route(open_policy(cfg).policy, sized(s, 1.2), run_of(s, **SMALL)).way == AUTOMATIC


# --------------------------------------------------------------------------- approval

def receive(office, s, times=2.0, **change):
    office.receive(sized(s, times), s.desk, run_of(s, **{**SMALL, **change}))


def test_nothing_enters_the_report_without_a_decision(office, s):
    receive(office, s)
    assert office.waiting() == [s.case.id] and office.for_report() == []
    office.decide("approver", "head of finance", s.case.id, "approve")
    assert office.waiting() == [] and [r["status"] for r in office.for_report()] == [APPROVED]


def test_only_the_approver_decides(office, s):
    receive(office, s)
    for role in ("configurer", "program", "visitor"):
        with pytest.raises(NotAllowed):
            office.decide(role, "x", s.case.id, "approve")
    with pytest.raises(NotAllowed):
        office._right("approver", "change_policy")


def test_reasons_and_texts_are_required(office, s):
    receive(office, s)
    for decision, reason, text in (("return", "", ""), ("amend", "", "new"), ("amend", "why", ""), ("wave through", "why", "")):
        with pytest.raises(NotAllowed):
            office.decide("approver", "x", s.case.id, decision, reason, text)
    office.decide("approver", "x", s.case.id, "amend", "The date was wrong.", "The store was closed for repairs.")
    assert office.for_report()[0]["text"] == "The store was closed for repairs." and office._row(s.case.id)["status"] == AMENDED


def test_a_close_review_needs_words_even_to_approve(office, s):
    receive(office, s, times=4.0)
    with pytest.raises(NotAllowed, match="reason"):
        office.decide("approver", "x", s.case.id, "approve")
    office.decide("approver", "x", s.case.id, "approve", "I read the note and the till record.")


def test_no_bulk_and_no_second_decision(office, s):
    receive(office, s)
    with pytest.raises(NotAllowed):
        office.decide("approver", "x", [s.case.id, s.case.id], "approve")
    office.decide("approver", "x", s.case.id, "return", "Look at the roster too.")
    assert office._row(s.case.id)["status"] == RETURNED and office.for_report() == []
    with pytest.raises(NotAllowed):
        office.decide("approver", "x", s.case.id, "approve")


def test_a_case_without_an_explanation_cannot_be_approved(office, s):
    office.receive(s.case, s.desk, Run(s.case.id, outcome="reply cut off"))
    with pytest.raises(NotAllowed, match="no explanation"):
        office.decide("approver", "x", s.case.id, "approve", "fine")


def test_changed_rules_must_be_logged_first(cfg, office, s, monkeypatch):
    changed = cfg.model_copy(update={"agent": cfg.agent.model_copy(update={"model": "another-model"})})
    other = Office(changed, office.con)
    with pytest.raises(NotAllowed, match="without an entry in the log"):
        receive(other, s)
    other.adopt_rules("head of controlling", "new model, tested")
    receive(other, s)


# --------------------------------------------------------------------------- automatic route and sample

def test_the_route_opens_only_on_a_clean_test(cfg, office):
    with pytest.raises(NotAllowed, match="policy"):
        office.open_automatic("x", 12, 0)
    o = Office(open_policy(cfg), office.con)
    for eligible, wrong in ((0, 0), (12, 1)):
        with pytest.raises(NotAllowed):
            o.open_automatic("x", eligible, wrong)
    assert not o.automatic_open
    o.open_automatic("x", 12, 0)
    assert o.automatic_open


def passed(o, s, n, month="2026-05"):
    for i in range(n):
        case = dataclasses.replace(sized(s, 1.2), id=f"{month}-X{i:02d}", month=month)
        o.receive(case, s.desk, run_of(s, **SMALL))


def test_first_everything_is_sampled_later_a_part(cfg, office, s):
    o = Office(open_policy(cfg), office.con)
    o.open_automatic("x", 12, 0)
    for month in ("2026-05", "2026-06", "2026-07"):
        passed(o, s, 6, month)
        assert len(o.draw_sample(month)) == 6
    passed(o, s, 20, "2026-08")
    passed(o, s, 4, "2026-09")
    assert len(o.draw_sample("2026-08")) == 4 and len(o.draw_sample("2026-09")) == 3


def test_one_error_closes_the_route_and_the_month_is_reviewed(cfg, office, s):
    o = Office(open_policy(cfg), office.con)
    o.open_automatic("x", 12, 0)
    passed(o, s, 3)
    assert {o._row(c)["status"] for c in o.draw_sample("2026-05")} == {PASSED} and len(o.for_report()) == 3
    o.review_sample("approver", "x", "2026-05-X00", True)
    with pytest.raises(NotAllowed):
        o.review_sample("approver", "x", "2026-05-X01", False)
    o.review_sample("approver", "x", "2026-05-X01", False, "The store was not closed.")
    assert not o.automatic_open and len(o.waiting()) == 3 and o.for_report() == []
    passed(o, s, 1, "2026-06")
    assert o._row("2026-06-X00")["status"] == WAITING


# --------------------------------------------------------------------------- log

def test_every_step_is_in_the_log(office, s):
    receive(office, s)
    office.decide("approver", "head of finance", s.case.id, "approve")
    actions = [a for (a,) in office.con.execute("SELECT action FROM log ORDER BY n").fetchall()]
    assert actions == ["rules in force", "explanation received", "approve"] and office.log.broken() is None
    entry = office.log.last("explanation received")
    assert entry["versions"]["prompt"] and entry["queries"] and entry["way"] == NORMAL


@pytest.mark.parametrize("change", [
    "UPDATE log SET content = replace(content, 'approval', 'xxx') WHERE n = 2", "UPDATE log SET person = 'someone else' WHERE n = 3", "DELETE FROM log WHERE n = 2",
    "UPDATE log SET time = '2020-01-01' WHERE n = 1", "INSERT INTO log SELECT n + 1, time, role, person, action, case_id, content, previous, hash FROM log WHERE n = 3",
])
def test_a_changed_log_is_noticed(office, s, change):
    receive(office, s)
    office.decide("approver", "head of finance", s.case.id, "approve")
    office.con.execute(change)
    assert office.log.broken()


def test_a_log_cut_short_is_noticed_with_the_last_hash(office, s):
    receive(office, s)
    head = office.log.head[1]
    office.con.execute("DELETE FROM log WHERE n = 2")
    assert office.log.broken() is None and office.log.broken(head) == "entries at the end are missing"
