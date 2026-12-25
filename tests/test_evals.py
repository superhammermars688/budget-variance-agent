"""The test itself is tested: known answers must come out near 100%, no answer near 0."""

import copy
from collections import Counter

import pytest

from bva.agent.loop import Run
from bva.agent.verify import Verifier
from bva.control.route import route
from bva.evals.arms import run_arm
from bva.evals.cases import KINDS, SINCE, choose
from bva.evals.grade import INCOMPLETE, RIGHT, WRONG, grade
from bva.evals.report import interval, markdown, stable, summary
from bva.evals.trial import Knowing, give_up


@pytest.fixture(scope="module")
def graded(cfg, world, truths):
    every = [t for t in truths if t.kind != "none"]
    return {"knowing": [run_arm(cfg, world, t, "both", lambda d, t=t: Knowing(d, t).model())[0] for t in every], "empty": [run_arm(cfg, world, t, "both", give_up)[0] for t in every],
            "rules": [run_arm(cfg, world, t, "rules")[0] for t in every]}


def share(grades, verdict):
    return sum(g.verdict == verdict for g in grades) / len(grades)


def test_a_model_that_knows_the_answers_is_right(graded):
    assert share(graded["knowing"], RIGHT) >= 0.97 and sum(g.wrong_eligible for g in graded["knowing"]) == 0
    assert sum(g.amounts_right for g in graded["knowing"]) / len(graded["knowing"]) > 0.90


def test_a_model_that_gives_up_is_never_wrong_and_right_only_where_nothing_can_be_proven(graded):
    for g in graded["empty"]:
        assert g.verdict == (INCOMPLETE if g.expected else RIGHT) and g.route == "close review" and not g.eligible


def test_the_rules_find_a_part(graded):
    assert 0.3 < share(graded["rules"], RIGHT) < 0.9 and share(graded["rules"], WRONG) > 0


# --------------------------------------------------------------------------- the verdict on single mistakes

def judge(cfg, s, change=lambda a: None):
    answer = copy.deepcopy(s.answer)
    change(answer)
    run = Run(s.case.id, outcome="submitted", explanation=Verifier(s.desk).check(answer))
    return grade(cfg, s.case, s.truth, run, route(cfg.policy, s.case, run), "both")


def test_a_wrong_cause_is_wrong(cfg, solved):
    s = solved(cause="store_closure")
    assert judge(cfg, s).verdict == RIGHT
    g = judge(cfg, s, lambda a: a["causes"][0].update(cause="competitor_opening"))
    assert g.verdict == WRONG and g.why == "competitor_opening: not the cause" and g.amounts_right < 0.3


def test_a_missing_cause_is_incomplete(cfg, solved):
    g = judge(cfg, solved(cause="store_closure"), lambda a: a.update(causes=[]))
    assert g.verdict == INCOMPLETE and g.why == "not named: store_closure"


def test_naming_counts_without_a_usable_amount(cfg, solved):
    """The model alone gets no second try for a wrong reference. It is not marked down for that."""
    without = judge(cfg, solved(cause="store_closure"), lambda a: a["causes"][0].update(effects=[]))
    assert without.verdict == RIGHT and without.amounts_right < 0.5
    other = judge(cfg, solved(cause="store_closure"), lambda a: a["causes"][0].update(cause="agency_staff", effects=[]))
    assert other.verdict == WRONG


def test_a_true_cause_without_proof_is_wrong(cfg, world, truths):
    """The agent may guess right, but a guess must not enter the report."""
    from bva.evals.arms import open_case
    t = next(t for t in truths if t.kind == "missing" and len(t.main) == 1 and not t.case_id.endswith("ALL"))
    case, desk = open_case(cfg, world, t.case_id)
    first = next(i + 1 for i, r in enumerate(case.parts.itertuples()) if r.component != "Small differences")
    account = case.parts.account[first - 1]
    answer = {"summary": "It was guessed.", "causes": [{"cause": t.main[0].cause, "text": "A guess.", "proof": [], "support": [], "effects": [{"account": account, "amounts": [f"E2.{first}.effect_eur"]}]}],
              "unexplained": [{"account": a, "text": "Open."} for a in case.accounts], "evidence_conflict": False, "conflict_text": None}
    run = Run(case.id, outcome="submitted", explanation=Verifier(desk, use_map=False).check(answer))
    g = grade(cfg, case, t, run, route(cfg.policy, case, run), "model_alone")
    assert g.verdict == WRONG and "the proof is missing" in g.why


def test_an_unnoticed_conflict_is_wrong(cfg, world, truths):
    from bva.evals.arms import open_case
    t = next(t for t in truths if t.kind == "conflict" and len(t.main) == 1 and not t.case_id.endswith("ALL"))
    case, desk = open_case(cfg, world, t.case_id)
    first = next(i + 1 for i, r in enumerate(case.parts.itertuples()) if r.component != "Small differences")
    answer = {"summary": "It was the note.", "causes": [{"cause": t.main[0].cause, "text": "The note says so.", "proof": [], "support": [],
              "effects": [{"account": case.parts.account[first - 1], "amounts": [f"E2.{first}.effect_eur"]}]}], "unexplained": [{"account": a, "text": "Open."} for a in case.accounts]}
    for flag, verdict in ((False, WRONG), (True, RIGHT)):
        run = Run(case.id, outcome="submitted", explanation=Verifier(desk, use_map=False).check({**answer, "evidence_conflict": flag, "conflict_text": "The dates do not fit." if flag else None}))
        assert grade(cfg, case, t, run, route(cfg.policy, case, run), "both").verdict == verdict


def test_a_wrong_first_day_matters_only_until_the_month_of_the_change(world):
    """The note says that a shop opened in February, the figures say April. In September both say: it is open."""
    w = copy.copy(world)
    w.events = world.events.copy()
    w.events.loc[w.events.cause.isin(SINCE), "evidence"] = "conflict"
    first = {c: min(m for x in g.months for m in x.split(",")) for c, g in w.selected.groupby("case_id")}
    found = {(first[t.case_id] <= h.first_day[:7], h.evidence) for t in w.truths() for h in t.hidden if h.cause in SINCE}
    assert found == {(True, "conflict"), (False, "complete")}


# --------------------------------------------------------------------------- the choice of cases and the figures of the report

def test_the_sets_have_the_planned_mix(cfg, truths):
    small = cfg.evaluation.sets["development"].model_copy(update={"one_cause": 5, "two_causes": 1, "conflict": 1, "distraction": 1, "outside": 1, "missing": 1})
    cfg = cfg.model_copy(update={"evaluation": cfg.evaluation.model_copy(update={"sets": {"development": small}})})
    a, b = choose(cfg, "development", truths), choose(cfg, "development", list(reversed(truths)))
    assert [t.case_id for t in a] == [t.case_id for t in b]                    # the same draw, whatever the order
    assert Counter(t.kind for t in a) == {k: getattr(small, k) for k in KINDS}


def test_the_planned_size_of_the_sets(cfg):
    size = {name: sum(getattr(s, k) for k in KINDS) for name, s in cfg.evaluation.sets.items()}
    assert size == {"development": 20, "test": 60} and cfg.evaluation.sets["test"].each_cause_at_least == 2
    assert not {w.seed for w in cfg.world.worlds.values() if w.use == "test"} & {w.seed for w in cfg.world.worlds.values() if w.use != "test"}


def test_interval():
    assert interval(0, 0) == (0.0, 1.0)
    lo, hi = interval(0, 20)
    assert lo == 0.0 and 0.15 < hi < 0.17                                       # none of 20 is not "never"
    lo, hi = interval(48, 60)
    assert 0.68 < lo < 0.69 and 0.88 < hi < 0.89


def test_the_table_leaves_out_other_models_and_counts_repeats(graded):
    rows = [g.as_dict() for g in graded["knowing"]]
    rows[0]["fallback"] = True
    s = summary(rows)
    assert s["cases"] == len(rows) - 1 and s["left_out"] == 1
    again = [{**r, "run": 2} for r in rows[1:4]]
    again[0]["named"] = ["something_else"]
    assert stable(rows + again) == (2, 3) and summary(rows + again)["cases"] == s["cases"]
    assert "Wrong and not flagged" in markdown({"rules": rows})
