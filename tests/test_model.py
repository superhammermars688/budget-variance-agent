"""The connection to Claude, with a client that answers from memory. Nothing is sent, nothing is paid."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace as NS

import anthropic
import pytest

from bva.agent.loop import run_case
from bva.agent.model import Claude, ModelError, Spending, SpendingLimit, ToolResult
from bva.agent.prompt import system_prompt
from bva.agent.tools import SUBMIT, definitions


def usage(**k):
    return NS(**{"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "iterations": None, **k})


def message(stop="tool_use", content=None, model="claude-opus-5-6", **u):
    content = content or [NS(type="thinking", thinking="", signature="x"), NS(type="tool_use", id="t1", name="holiday_calendar", input={})]
    return NS(stop_reason=stop, content=content, model=model, usage=usage(**u))


class Client:
    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []
        self.beta = NS(messages=self)

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


@pytest.fixture
def start(cfg, tmp_path):
    def make(*answers, limit=5.0):
        client = Client(*answers)
        model = Claude(cfg.agent, Spending(tmp_path / "spending.jsonl", limit), "test", client)
        return model.start("You explain variances.", [{"name": "holiday_calendar"}]), client, model
    return make


@pytest.mark.skipif("CI" not in os.environ, reason="on the author's computer the limit may be above 0")
def test_the_project_is_shared_with_a_limit_of_zero(cfg):
    assert cfg.agent.spending_limit_usd == 0


def test_no_call_is_made_without_a_limit(start):
    c, client, _ = start(message(), limit=0.0)
    with pytest.raises(SpendingLimit):
        c.send("case")
    assert client.requests == []


def test_the_limit_counts_all_earlier_runs(start):
    c, client, model = start(message(), message(), limit=1.0)
    model.spending.add(purpose="earlier", cost_usd=0.5)
    with pytest.raises(SpendingLimit):                             # 0.5 spent, and one reply could cost 0.8
        c.send("case")
    assert client.requests == []


def test_every_call_is_written_down_with_its_cost(start):
    c, _, model = start(message(cache_read_input_tokens=10_000, cache_creation_input_tokens=2_000))
    r = c.send("case")
    want = (1000 * 4 + 200 * 20 + 10_000 * 0.2 + 2_000 * 5) / 1e6
    assert r.cost_usd == pytest.approx(want) and model.spending.total == pytest.approx(want)
    assert model.spending.reserved == pytest.approx(0)
    assert json.loads(model.spending.path.read_text().splitlines()[0])["purpose"] == "test"


def test_the_request_has_the_form_the_model_expects(cfg, start):
    c, client, _ = start(message())
    c.send("case")
    q = client.requests[0]
    assert q["model"] == "claude-opus-5-6" and q["output_config"] == {"effort": "medium"} and q["fallbacks"] == "default"
    assert "thinking" not in q and "tool_choice" not in q and "temperature" not in q
    assert q["system"][0]["cache_control"] == {"type": "ephemeral"} == q["cache_control"]


def test_the_history_only_grows(start):
    first = message()
    c, client, _ = start(first, message(), message("end_turn", [NS(type="text", text="done")]))
    c.send("case")
    c.send([ToolResult("t1", "table")])
    c.send([ToolResult("t1", "wrong month", error=True)])
    a, b, last = (q["messages"] for q in client.requests)
    assert b[:len(a)] == a and last[:len(b)] == b
    assert b[1]["content"] == first.content                        # sent back unchanged, with the empty thinking block
    assert last[-1]["content"][0] == {"type": "tool_result", "tool_use_id": "t1", "content": "wrong month", "is_error": True}


def test_an_unusable_reply_is_paid_but_not_kept(start):
    c, client, model = start(message("schema_enforcement_failed"), message())
    r = c.send("case")
    assert r.stop == "schema_enforcement_failed" and r.calls == () and model.spending.total > 0
    c.again()
    assert client.requests[0]["messages"] == client.requests[1]["messages"]


def test_a_reply_of_another_model_is_marked_and_priced_apart(start):
    attempts = [NS(type="message", model="claude-opus-5-6", **vars(usage())), NS(type="fallback_message", model="claude-opus-4-8", **vars(usage()))]
    content = [NS(type="thinking"), NS(type="tool_use", id="old", name="a", input={}), NS(type="fallback"), NS(type="tool_use", id="new", name="holiday_calendar", input={})]
    c, client, _ = start(message(content=content, model="claude-opus-4-8", iterations=attempts), message())
    r = c.send("case")
    assert r.fallback and r.model == "claude-opus-4-8"
    assert r.cost_usd == pytest.approx((1000 * 4 + 200 * 20 + 1000 * 10 + 200 * 50) / 1e6)
    c.send([ToolResult("new", "table")])
    assert [b.type for b in client.requests[1]["messages"][1]["content"]] == ["fallback", "tool_use"]


def test_only_calls_after_the_switch_are_run(start):
    content = [NS(type="tool_use", id="old", name="a", input={}), NS(type="fallback"), NS(type="tool_use", id="new", name="b", input={})]
    c, _, _ = start(message(content=content))
    assert [x.id for x in c.send("case").calls] == ["new"]


def test_an_error_of_the_service_becomes_a_clear_error(start):
    c, _, model = start(anthropic.APIConnectionError(request=NS()))
    with pytest.raises(ModelError, match="APIConnectionError"):
        c.send("case")
    assert model.spending.reserved == pytest.approx(0)


# --------------------------------------------------------------------------- the real client library against a server on this computer

class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, dict(self.headers), body))
        data = json.dumps(self.server.answers.pop(0)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def answer(n, name, args):
    return {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": "tool_use", "stop_sequence": None,
            "content": [{"type": "thinking", "thinking": "", "signature": "sig"}, {"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": args}],
            "usage": {"input_tokens": 500, "output_tokens": 100, "cache_read_input_tokens": 4000, "cache_creation_input_tokens": 300}}


def test_a_whole_case_through_the_real_client_library(cfg, solved, tmp_path):
    """The library builds the requests and reads the replies; the server on this computer plays the model."""
    s = solved(cause="store_closure")
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.seen, server.answers = [], [answer(1, "holiday_calendar", {}), answer(2, SUBMIT, s.answer)]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = anthropic.Anthropic(api_key="not-a-key", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0)
        model = Claude(cfg.agent, Spending(tmp_path / "spending.jsonl", 10.0), "test", client)
        run = run_case(s.desk, model, system_prompt(cfg), definitions(cfg, sorted(s.desk.q.kind)))
    finally:
        server.shutdown()
        server.server_close()
    assert run.outcome == "submitted" and run.turns == 2 and run.models == ["claude-opus-5-6"]
    assert run.cost_usd == pytest.approx(2 * (500 * 4 + 100 * 20 + 4000 * 0.2 + 300 * 5) / 1e6)
    (path, headers, first), (_, _, second) = server.seen
    assert path.startswith("/v1/messages") and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    assert first["fallbacks"] == "default" and first["cache_control"] == {"type": "ephemeral"} and all(t["strict"] for t in first["tools"])
    assert second["messages"][0] == first["messages"][0] and second["system"] == first["system"] and second["tools"] == first["tools"]
    assert second["messages"][1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    assert second["messages"][2]["content"][0]["tool_use_id"] == "toolu_1"
