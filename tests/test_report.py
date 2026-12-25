"""The report and the approver's page: only approved content, every euro accounted for, one decision at a time."""

import http.client
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from types import SimpleNamespace as NS

import duckdb
import pandas as pd
import pytest

from bva.agent.loop import run_case
from bva.agent.prompt import system_prompt
from bva.agent.tools import definitions
from bva.config import ROOT
from bva.control.approve import NotAllowed, Office, returned_note
from bva.control.audit import adopted, open_control, versions
from bva.control.review import server
from bva.db.connect import read_only
from bva.evals.after import compare
from bva.evals.arms import open_case
from bva.evals.trial import Knowing
from bva.export.monthly import month_page
from bva.export.replay import replay
from bva.export.report_db import NOT_APPROVED, NOT_EXAMINED, ReportError, build_report, check
from bva.export.tableau import export_csv

MONTH = "2026-10"


@pytest.fixture(scope="module")
def answered(cfg, world, truths):
    """The cases of one month, answered by the model that knows the answers."""
    out = []
    for t in truths:
        if t.case_id.startswith(MONTH):
            case, desk = open_case(cfg, world, t.case_id)
            out.append((case, desk, run_case(desk, Knowing(desk, t).model(), system_prompt(cfg), definitions(cfg, sorted(desk.q.kind)))))
    assert len(out) >= 6
    return out


@pytest.fixture
def desk(cfg, folder, answered):
    """All cases of the month wait. The analysis is the shared one; the report goes next to it."""
    (folder / "control.duckdb").unlink(missing_ok=True)
    con = open_control(folder)
    office = Office(cfg, con)
    office.adopt_rules("controlling", "test")
    for x in answered:
        office.receive(*x)
    yield office
    con.close()
    (folder / "control.duckdb").unlink(missing_ok=True)


def approve(office, case_id):
    office.decide("approver", "head of finance", case_id, "approve", "I read the evidence.")


def with_causes(office, n=1):
    return [r["case_id"] for r in office.latest() if len((json.loads(r["content"]) or {"causes": []})["causes"]) >= n]


# --------------------------------------------------------------------------- the report

def test_every_euro_has_one_place_whatever_is_decided(cfg, folder, desk, world):
    first, second, third, *_ = with_causes(desk)
    ids = [r["case_id"] for r in desk.latest()]
    for step in range(4):
        if step == 1:
            approve(desk, first)
        elif step == 2:
            cause = desk._row(second)["content"].split('"cause": "')[1].split('"')[0]
            desk.decide("approver", "head of finance", second, "amend", "The cause is not proven.", "Nobody knows the reason yet.", (cause,))
            desk.decide("approver", "head of finance", third, "return", "Look at the roster.")
        elif step == 3:
            for c in ids:
                if c not in (first, second, third):
                    approve(desk, c)
        t = build_report(cfg, folder, desk)                                                 # raises if the reasons do not add up
        m = world.bridge.monthly
        total = (m[m.month == MONTH].actual - m[m.month == MONTH].budget).sum()
        assert round(t["reason_month"].amount_eur.sum() - total, 2) == 0
        shown = set(t["explanation"].case_id)
        assert shown == [set(), {first}, {first, second}, set(ids) - {third}][step]
        waiting = t["reason_month"][t["reason_month"].reason == NOT_APPROVED]
        assert set(waiting.case_id) == set(ids) - shown
    assert cause not in set(t["cause"][t["cause"].case_id == second].cause) and t["reason_month"][(t["reason_month"].case_id == second) & (t["reason_month"].kind == "open")].amount_eur.abs().sum() > 0
    assert (t["reason_month"].reason == NOT_EXAMINED).any()


def test_words_that_were_not_approved_are_nowhere(cfg, folder, desk):
    for r in desk.latest():                                                                 # the scripted model writes the same words everywhere
        e = json.loads(r["content"])
        e["summary"] = f"Summary of {r['case_id']}."
        for c in e["causes"]:
            c["text"] = f"Text of {r['case_id']} on {c['cause']}."
        desk.con.execute("UPDATE explanation SET content = ? WHERE case_id = ?", [json.dumps(e), r["case_id"]])
    first, second, *_ = with_causes(desk)
    approve(desk, first)
    desk.decide("approver", "head of finance", second, "amend", "Too long.", "My own words.")
    t = build_report(cfg, folder, desk)
    html = month_page(cfg, t, MONTH)
    with duckdb.connect(str(folder / "report.duckdb"), read_only=True) as con:
        everything = html + " ".join(con.execute(f"SELECT * FROM {n}").df().to_string(max_colwidth=None) for (n,) in con.execute("SELECT table_name FROM information_schema.tables").fetchall())
    for r in desk.latest():
        e = json.loads(r["content"])
        assert (e["summary"] in everything) == (r["case_id"] == first)
        for c in e["causes"]:
            assert (c["text"] in everything) == (r["case_id"] == first)
    assert "My own words." in html and "Amended by head of finance" in html and "cases wait for approval" in html
    assert "SYNTHETIC DATA" in html and desk.log.head[1][:16] in html and "<script" not in html


def test_unchanged_words_stay_the_words_of_the_agent(cfg, folder, desk):
    case_id = with_causes(desk)[0]
    summary = json.loads(desk._row(case_id)["content"])["summary"]
    with pytest.raises(NotAllowed, match="still that of the agent"):
        desk.decide("approver", "head of finance", case_id, "amend", "Better words.", f" {summary}\n")
    desk.decide("approver", "head of finance", case_id, "amend", "Better words.", "My own words.")
    desk.con.execute("UPDATE explanation SET final_text = ? WHERE case_id = ?", [summary, case_id])                     # as saved before this rule
    t = build_report(cfg, folder, desk)
    assert t["explanation"].set_index("case_id").loc[case_id].written_by == "agent" and t["cause"][t["cause"].case_id == case_id].text.str.len().min() > 0


def test_a_report_that_does_not_add_up_is_not_written(cfg, folder, desk, world):
    approve(desk, with_causes(desk)[0])
    t = build_report(cfg, folder, desk)
    approved = {x["case_id"]: x for x in desk.for_report()}
    t["reason_month"].loc[0, "amount_eur"] += 0.01
    with pytest.raises(ReportError, match=r"differ from the variance by 0.01"):
        check(cfg, t, world.bridge.monthly, approved, [MONTH])
    with pytest.raises(ReportError, match="not approved"):
        check(cfg, build_report(cfg, folder, desk), world.bridge.monthly, {}, [MONTH])
    desk.con.execute("UPDATE log SET person = 'someone else' WHERE n = 2")
    with pytest.raises(ReportError, match="log"):
        build_report(cfg, folder, desk)


def test_the_figures_are_those_of_the_analysis(cfg, folder, desk):
    build_report(cfg, folder, desk)
    with read_only(folder / "analysis.duckdb") as a, duckdb.connect(str(folder / "report.duckdb"), read_only=True) as r:
        q = "SELECT unit_id, account, month, {0}::DECIMAL(14,2), {1}::DECIMAL(14,2), {2}::DECIMAL(14,2) FROM {3} ORDER BY ALL"
        assert a.execute(q.format("actual", "budget", "prior_year", "monthly")).fetchall() == r.execute(q.format("actual_eur", "budget_eur", "last_year_eur", "account_month")).fetchall()
        assert {n for (n,) in r.execute("SELECT table_name FROM information_schema.tables").fetchall()} == {"account_month", "reason_month", "explanation", "cause", "evidence", "about", "dashboard_accounts", "dashboard_reasons"}


def test_the_dashboard_files_add_up_and_equal_the_database(cfg, folder, desk, tmp_path):
    approve(desk, with_causes(desk)[0])
    t = build_report(cfg, folder, desk)
    done = export_csv(folder, tmp_path)
    steps, why = (pd.read_csv(tmp_path / f"{n}.csv") for n in ("dashboard_accounts", "dashboard_reasons"))
    assert {k: v[0] for k, v in done.items()} == {"dashboard_accounts": len(steps), "dashboard_reasons": len(why)}
    m = t["account_month"][(t["account_month"].month == MONTH) & t["account_month"].in_store_contribution]
    assert len(steps) == m.unit_id.nunique() * 11
    ways = [steps[steps.step_kind == "account"].amount_eur.sum(), why.effect_eur.sum(), steps[steps.step == "Actual (AC)"].actual_eur.sum() - steps[steps.step == "Budget (BU)"].budget_eur.sum(), m.effect_eur.sum()]
    assert len({round(w, 2) for w in ways}) == 1
    one = steps[steps.unit_name == steps.unit_name.iloc[0]]                                 # the waterfall ends at the actual result, also for one store
    assert round(one.amount_eur.sum() - one[one.step == "Actual (AC)"].actual_eur.iloc[0], 2) == 0
    left = why[why.kind == "open"].groupby(["case_id", "reason"], as_index=False).effect_eur.sum()               # better and worse results are not netted
    assert len(left) and left.case_id.is_unique and ((left.effect_eur >= 0) == left.reason.str.contains("better")).all()


# --------------------------------------------------------------------------- a second look, and the answers

def test_only_a_returned_case_is_explained_again(desk, answered):
    case, tools, run = answered[0]
    with pytest.raises(NotAllowed, match="already"):
        desk.receive(case, tools, run)
    desk.decide("approver", "head of finance", case.id, "return", "Look at the roster.")
    note = returned_note(desk._row(case.id))
    assert "Look at the roster." in note and run.explanation.summary in note
    desk.receive(case, tools, run)
    row = next(r for r in desk.latest() if r["case_id"] == case.id)
    assert row["run_no"] == 2 and row["status"] == "waiting" and returned_note(row) == ""


def test_the_note_reaches_the_agent(cfg, world, answered):
    seen = []

    class Listener:
        def start(self, system, tools):
            return NS(send=lambda message: (seen.append(message), NS(stop="refusal", usage={}, cost_usd=0, model="", fallback=False, calls=()))[1])
    case, tools = open_case(cfg, world, answered[0][0].id)
    run_case(tools, Listener(), "", [], note="Look at the roster.")
    assert seen[0].endswith("Look at the roster.")


def test_the_answers_stay_closed_until_everything_is_decided(cfg, folder, desk):
    ids = [r["case_id"] for r in desk.latest()]
    for c in ids[1:]:
        approve(desk, c)
    with pytest.raises(NotAllowed, match="1 cases are not decided"):
        compare(cfg, folder, desk)
    desk.decide("approver", "head of finance", ids[0], "return", "Once more.")
    with pytest.raises(NotAllowed, match="returned"):
        compare(cfg, folder, desk)


def test_the_comparison_counts_the_decision_of_the_person(cfg, folder, desk):
    changed = with_causes(desk)[0]
    cause = desk._row(changed)["content"].split('"cause": "')[1].split('"')[0]
    for c in (r["case_id"] for r in desk.latest()):
        if c == changed:
            desk.decide("approver", "head of finance", c, "amend", "I do not believe it.", "Open.", (cause,))
        else:
            approve(desk, c)
    rows = {r["case_id"]: r for r in compare(cfg, folder, desk)}
    assert all(r["agent"] == r["final"] for c, r in rows.items() if c != changed) and rows[changed]["agent"] == "right" and rows[changed]["final"] != "right"
    out = replay(cfg, folder, desk, build_report(cfg, folder, desk), {"both": []})                              # the file for the website says the same
    told = {c["id"]: c for c in out["cases"]}
    assert {c: x["answer"]["result"] for c, x in told.items()} == {c: r["final"] for c, r in rows.items()} and out["quarter"]["cases"] == len(rows)
    assert told[changed]["decisions"] == ["amend"] and all(x["runs"][0]["looked_at"] for x in told.values())
    result, change = out["result"], sum(r["effect_eur"] for r in out["result"]["reasons"])                       # the steps lead from the budget to the actual
    assert abs(result["actual_eur"] - result["budget_eur"] - change) < 0.01 and {c["id"] for r in result["reasons"] for c in r["cases"]} <= set(told)
    assert all(abs(sum(c["effect_eur"] for c in r["cases"]) - r["effect_eur"]) < 0.01 for r in result["reasons"] if r["kind"] != "not examined")
    assert not any(words in json.dumps(out) for words in ("I do not believe it.", "head of finance"))           # neither the person nor their notes


def test_the_report_names_the_rules_of_the_run_not_those_of_today(cfg, desk):
    before = versions(cfg)
    later = cfg.model_copy(update={"agent": cfg.agent.model_copy(update={"model": "another-model"})})
    assert versions(later) != before
    assert adopted(later, desk.log) == before


def test_the_website_shows_the_published_results():
    copies = {"demonstration.json": "data/demonstration.json", **{f"reports/2026-{m}.html": f"public/reports/2026-{m}/index.html" for m in (10, 11, 12)}}
    for name, copy in copies.items():
        assert (ROOT / "web" / copy).read_bytes() == (ROOT / "results" / name).read_bytes(), f"{name}: run bva export-web"


# --------------------------------------------------------------------------- the page

@pytest.fixture
def site(cfg, folder, desk):
    with read_only(folder / "analysis.duckdb") as con:
        names = dict(con.execute("SELECT unit_id, unit_name FROM unit").fetchall())
    s = server(cfg, lambda: Office(cfg, desk.con.cursor()), names, "head of finance", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    root = f"http://127.0.0.1:{s.server_port}"

    def ask(path, form=None, **headers):
        r = urllib.request.Request(root + path, data=urllib.parse.urlencode(form, doseq=True).encode() if form is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=20) as a:
                return a.status, a.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
    yield ask
    s.shutdown()
    s.server_close()


def test_in_the_network_nobody_gets_in_without_the_key(cfg, desk, monkeypatch):
    with pytest.raises(ValueError, match="needs a key"):
        server(cfg, lambda: desk, {}, "head of finance", 0, "0.0.0.0")
    key = "k" * 24
    s = server(cfg, lambda: Office(cfg, desk.con.cursor()), {}, "head of finance", 0, key=key)           # this computer stands in for the network
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def ask(method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=20)
        c.request(method, path, body, headers)
        r = c.getresponse()
        return r.status, r.getheader("Set-Cookie") or "", r.read().decode()
    case_id = desk.latest()[0]["case_id"]
    for method, path in (("GET", "/"), ("GET", "/?key=wrong"), ("GET", f"/case/{case_id}"), ("POST", f"/case/{case_id}?key={key}")):
        status, cookie, text = ask(method, path)
        assert status == 403 and not cookie and case_id not in text, path
    assert ask("GET", "/", Cookie="key=wrong")[0] == 403
    status, cookie, _ = ask("GET", f"/?key={key}")
    assert status == 303 and cookie.startswith(f"key={key};") and "HttpOnly" in cookie
    s.shutdown()
    s.server_close()


def token_of(html):
    return html.split('name="token" value="')[1].split('"')[0]


def test_a_case_is_read_and_decided_on_the_page(site, desk):
    status, home = site("/")
    ids = [r["case_id"] for r in desk.latest()]
    assert status == 200 and all(f"/case/{c}" in home for c in ids) and f"0 of {len(ids)} decided" in home
    case_id = with_causes(desk)[0]
    _, html = site(f"/case/{case_id}")
    assert "What differs from the budget" in html and "Evidence the explanation refers to" in html and "Your decision" in html and "<script" not in html
    form = {"token": token_of(html), "run": "1", "decision": "return", "reason": ""}
    status, again = site(f"/case/{case_id}", form)
    assert status == 409 and "a reason is required" in again and desk._row(case_id)["status"] == "waiting"
    status, home = site(f"/case/{case_id}", {**form, "decision": "approve", "reason": "I read <b>the note</b>."})
    assert status == 200 and f"1 of {len(ids)} decided" in home and "I read &lt;b&gt;the note" in home
    assert desk._row(case_id)["status"] == "approved" and desk.log.last("approve")["reason"] == "I read <b>the note</b>." and desk.log.broken() is None
    assert "Your decision" not in site(f"/case/{case_id}")[1]
    assert site(f"/case/{case_id}", {**form, "decision": "approve", "reason": "twice"})[0] == 409


def test_the_page_takes_other_words_and_withdraws_a_cause(site, desk, cfg, folder):
    case_id = with_causes(desk)[0]
    html = site(f"/case/{case_id}")[1]
    cause = html.split('name="withdraw" value="')[1].split('"')[0]
    form = {"token": token_of(html), "run": "1", "reason": "Not proven.", "text": "The reason is open.", "withdraw": [cause]}
    assert site(f"/case/{case_id}", {**form, "decision": "approve"})[0] == 200                                             # what belongs to another decision is left out
    assert desk._row(case_id)["final_text"] is None and desk.log.last("approve")["withdrawn"] == []
    case_id = with_causes(desk)[1]
    html = site(f"/case/{case_id}")[1]
    form["withdraw"] = [html.split('name="withdraw" value="')[1].split('"')[0]]
    assert site(f"/case/{case_id}", {**form, "decision": "amend"})[0] == 200
    t = build_report(cfg, folder, desk)
    row = t["explanation"].set_index("case_id").loc[case_id]
    assert row.text == "The reason is open." and row.written_by == "approver" and form["withdraw"][0] not in set(t["cause"][t["cause"].case_id == case_id].cause)


def test_the_page_refuses_strangers(site, desk):
    case_id = desk.latest()[0]["case_id"]
    token = token_of(site(f"/case/{case_id}")[1])
    good = {"run": "1", "decision": "approve", "reason": "fine"}
    assert site(f"/case/{case_id}", good)[0] == 403 and site(f"/case/{case_id}", {**good, "token": "x"})[0] == 403      # a form from elsewhere
    assert site("/", Host="evil.example")[0] == 403 and site(f"/case/{case_id}", {**good, "token": token}, Host="evil.example")[0] == 403
    assert site(f"/case/{case_id}", {**good, "token": token, "run": "7"})[0] == 409                                        # an older explanation was on the screen
    assert site("/case/2026-10-S99")[0] == 404 and desk._row(case_id)["status"] == "waiting"
