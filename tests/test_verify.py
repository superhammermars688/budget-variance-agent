"""The program's check: what it lets through and what it stops."""

import copy

import pytest

from bva.agent.verify import Verifier, dates_fit, explained_share


@pytest.fixture
def s(solved):
    return solved(cause="store_closure")


def problems(s, change):
    answer = copy.deepcopy(s.answer)
    change(answer)
    return " | ".join(Verifier(s.desk).check(answer).problems)


def test_a_proven_explanation_passes(s):
    e = Verifier(s.desk).check(s.answer)
    assert not e.problems and e.causes[0].cause == "store_closure" and e.explained_share > 0.6 and len(e.systems) >= 2


def test_typed_figures_are_stopped(s):
    assert "a digit was typed" in problems(s, lambda a: a.update(summary="Sales fell by 12,000 euro."))
    assert "a digit was typed" in problems(s, lambda a: a["causes"][0].update(text="Closed for 3 days."))
    assert not problems(s, lambda a: a.update(summary="Sales were {E1.1.to_explain_eur|abs} below budget."))


def test_nothing_of_the_notation_reaches_the_report(s):
    opened = s.answer["causes"][0]["proof"][0]
    for wrong in (f"See {{{opened}|abs}}.", "See {E1.1.to_explain_eur.", "See {the note}."):
        assert "braces may only hold" in problems(s, lambda a, w=wrong: a["causes"][0].update(text=w)), wrong


def test_numbers_of_evidence_and_stores_are_names(s):
    opened = s.answer["causes"][0]["proof"][0]
    assert not problems(s, lambda a: a.update(summary=f"Store {s.case.unit} was closed, see {opened} and {{{opened}}}."))
    assert "a digit was typed" in problems(s, lambda a: a.update(summary="See D99999 and store S77."))


def test_invented_evidence_is_stopped(s):
    assert "not evidence that was opened" in problems(s, lambda a: a["causes"][0].update(proof=["D00001"]))
    assert "was not opened" in problems(s, lambda a: a.update(summary="It cost {E99.1.amount_eur}."))
    assert "not evidence that was opened" in problems(s, lambda a: a["causes"][0].update(proof=["E1"]))


def test_a_cause_needs_the_proof_named_in_the_map(s):
    assert "the map asks for opening_calendar" in problems(s, lambda a: a["causes"][0].update(proof=a["causes"][0]["support"]))
    assert "as support" in problems(s, lambda a: a["causes"][0].update(support=[]))


def test_a_cause_off_the_map_is_stopped(s):
    assert "not on the cause map" in problems(s, lambda a: a["causes"][0].update(cause="bad_weather_mood"))


def test_a_cause_cannot_move_an_account_against_the_map(s):
    assert "cannot move" in problems(s, lambda a: a["causes"][0].update(cause="supplier_price"))


def test_money_is_not_counted_twice(s):
    def twice(a):
        a["causes"].append({**copy.deepcopy(a["causes"][0]), "cause": "stock_out"})
    assert "used twice" in problems(s, twice)

    def same(a):
        a["causes"].append(copy.deepcopy(a["causes"][0]))
    assert "given twice" in problems(s, same)


def test_an_account_may_not_be_forgotten(s):
    def nothing(a):
        a["causes"], a["unexplained"] = [], []
    assert "no entry under unexplained" in problems(s, nothing)
    assert not problems(s, lambda a: a.update(causes=[]))                      # honest: unknown, and said so


def test_a_conflict_must_be_described(s):
    assert "without saying what" in problems(s, lambda a: a.update(evidence_conflict=True))


def test_a_record_that_shows_nothing_is_no_proof(cfg, s):
    other = next(u for u in ("S01", "S02", "S03", "S04") if u != s.case.unit)
    s.desk.call("records", {"kind": "opening_hours", "unit": other, "first_month": s.case.month, "last_month": s.case.month})
    assert f"concerns {other}" in problems(s, lambda a: a["causes"][0].update(proof=[f"E{s.desk.n}"]))


def test_a_note_with_other_dates_is_reported_as_a_conflict(cfg, world, truths):
    """In a conflict the dates of the note lie weeks before the change in the figures."""
    from bva.evals.arms import open_case
    found = 0
    for t in truths:
        h = t.main[0] if t.main else None
        if h is None or h.evidence != "conflict" or h.cause != "street_works" or t.case_id.endswith("ALL"):
            continue
        case, desk = open_case(cfg, world, t.case_id)
        desk.call("find_documents", {"unit": case.unit, "types": ["store_note"], "first_month": "2025-11", "last_month": case.month})
        note = next(e for e in desk.evidence.values() if e.table is None and any(w in e.text for w in ("pipes", "building site", "paved")))
        v = Verifier(desk)
        found += not dates_fit(note, v.first, v.last)
    assert found or not any(h.evidence == "conflict" and h.cause == "street_works" for t in truths for h in t.main)


def test_explained_share():
    assert explained_share({"a": -100.0}, {"a": -90.0}) == pytest.approx(0.9)
    assert explained_share({"a": -100.0}, {"a": -120.0}) == pytest.approx(0.8)       # too much counts like too little
    assert explained_share({"a": -100.0, "b": 100.0}, {"a": -100.0}) == pytest.approx(0.5)
    assert explained_share({"a": 100.0}, {"a": -100.0}) == 0.0
