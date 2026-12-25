"""The commands of the monthly work, from the agent to the log, with a scripted model."""

import re
import subprocess
import sys
from types import SimpleNamespace

import duckdb
import pytest
from typer.testing import CliRunner

import bva.cli
from bva.agent.model import Call, Reply, Scripted
from bva.agent.tools import SUBMIT
from bva.control.audit import open_control


class Unsure:
    """Says for every account that nothing was found."""

    def __init__(self, accounts):
        self.answer = {"summary": "No cause was found for {E1.1.to_explain_eur|abs}.", "causes": [], "unexplained": [{"account": a, "text": "Nothing was found."} for a in accounts],
                       "evidence_conflict": False, "conflict_text": None}

    def start(self, system, tools):
        return Scripted(Reply("tool_use", (Call("1", SUBMIT, self.answer),), model="scripted")).start(system, tools)


@pytest.fixture
def run(cfg, folder, monkeypatch):
    monkeypatch.setattr(bva.cli, "_folder", lambda world: folder)
    without_money = cfg.model_copy(update={"agent": cfg.agent.model_copy(update={"spending_limit_usd": 0})})
    monkeypatch.setattr(bva.cli, "load_config", lambda: without_money)          # whatever the limit is now

    def call(*args, model=True, code=0):
        if model:
            monkeypatch.setattr(bva.cli, "_claude", lambda purpose: Unsure(cfg.company.accounts))
        r = CliRunner().invoke(bva.cli.app, list(args))
        assert r.exit_code == code, r.output
        return r.output
    return call


def test_a_month_from_the_agent_to_the_log(run):
    run("adopt-rules", "--person", "controlling", "--reason", "first version")
    out = run("explain", "2026-05")
    ids = re.findall(r"2026-05-\w+", out)
    assert len(ids) >= 5 and out.count("close review") == len(ids)
    assert sorted(re.findall(r"2026-05-\w+", run("queue"))) == sorted(ids)
    assert "No cause was found for EUR" in run("show", ids[0]) and "Not explained" in run("show", ids[0])
    assert "a reason is required" in run("decide", ids[0], "approve", "--person", "head of finance", code=1)
    assert "may not approve" in run("decide", ids[0], "approve", "--person", "x", "--reason", "y", "--role", "configurer", code=1)
    assert "logged" in run("decide", ids[0], "return", "--person", "head of finance", "--reason", "Ask the store.")
    assert ids[0] not in run("queue")
    head = re.search(r"last hash (\w{64})", run("log")).group(1)
    assert "the chain is complete" in run("log", "--known-head", head)
    assert "entries at the end are missing" in run("log", "--known-head", "f" * 64, code=1)


def test_from_the_decision_to_the_report(run, folder, monkeypatch):
    (folder / "control.duckdb").unlink(missing_ok=True)
    run("adopt-rules", "--person", "controlling", "--reason", "first version")
    first, second, *others = re.findall(r"2026-05-\w+", run("explain", "2026-05", "--parallel", "3"))
    assert run("explain", "2026-05") == ""                                      # nothing is paid for twice
    run("decide", first, "approve", "--person", "head of finance", "--reason", "Nothing to find.")
    run("decide", second, "return", "--person", "head of finance", "--reason", "Ask the store.")
    assert f"1 approved, {len(others) + 1} waiting" in run("report")
    assert "Approved by head of finance" in (folder / "report" / "2026-05.html").read_text()
    assert re.findall(r"2026-05-\w+", run("explain", "2026-05")) == [second]     # only the returned case is explained again
    assert "the answers stay closed" in run("compare", code=1)
    for c in (second, *others):
        run("decide", c, "approve", "--person", "head of finance", "--reason", "Nothing to find.")
    assert "0 waiting" in run("report") and "agent right" in run("compare")

    def stopped():
        raise KeyboardInterrupt
    monkeypatch.setattr("bva.control.review.server", lambda cfg, office, names, person, port, host, key: SimpleNamespace(server_port=port, serve_forever=stopped))
    monkeypatch.setattr(bva.cli, "_private_address", lambda: "192.168.0.7")
    assert "http://127.0.0.1:8765" in run("review") and "closed" in run("review")
    assert re.search(r"http://192\.168\.0\.7:8765/\?key=[\w-]{24}\b", run("review", "--phone"))


def test_the_approver_can_work_while_the_agent_works(run, folder, cfg, monkeypatch):
    (folder / "control.duckdb").unlink(missing_ok=True)
    other = [sys.executable, "-c", "import sys, time, duckdb; con = duckdb.connect(sys.argv[1]); print('open', flush=True); time.sleep(float(sys.argv[2]))", str(folder / "control.duckdb")]
    seen = []

    class Slow(Unsure):
        def start(self, system, tools):
            seen.append(subprocess.run([*other, "0"], capture_output=True, text=True, timeout=30).stdout.strip())      # another program opens the file meanwhile
            return super().start(system, tools)
    run("adopt-rules", "--person", "controlling", "--reason", "first version")
    monkeypatch.setattr(bva.cli, "_claude", lambda purpose: Slow(cfg.company.accounts))
    run("explain", "2026-05", model=False)
    assert len(seen) >= 5 and set(seen) == {"open"}
    with subprocess.Popen([*other, "1.5"], stdout=subprocess.PIPE, text=True) as p:
        assert p.stdout.readline().strip() == "open"
        with pytest.raises(duckdb.IOException):
            open_control(folder, wait_seconds=0.2)
        assert "2026-05-" in run("queue")                                    # waits for its turn


def test_no_paid_run_by_accident(run):
    assert "No paid call is possible" in run("explain", "2026-05", model=False, code=1)
    assert "No paid call is possible" in run("eval", "run", "both", "--pilot", model=False, code=1)
