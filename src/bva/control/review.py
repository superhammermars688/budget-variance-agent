"""The approver's desk as a page in the browser, on this computer or on a phone in the same network.

It shows one case at a time with the evidence the agent opened, and takes one decision at a time.
There is no button that approves several cases. The page has no rights of its own: every decision
goes through `Office.decide`, which checks the role, the reason and the state and writes the log.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Callable
from contextlib import closing
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from ..config import Config
from ..export.html import mentioned, month_name, page, table, text
from .approve import RETURNED, WAITING, NotAllowed, Office
from .route import CLOSE

HOST = "127.0.0.1"
MOST_BYTES = 100_000


class Pages:
    """The texts of the pages, from what the control database holds."""

    def __init__(self, cfg: Config, names: dict[str, str]) -> None:
        self.cfg, self.names = cfg, {**names, "ALL": "All 24 stores together"}
        self.label = {k: a.label for k, a in cfg.company.accounts.items()}

    def _tag(self, r: dict) -> str:
        if r["status"] != WAITING:
            return f'<span class="tag {"back" if r["status"] == RETURNED else "done"}">{text(r["status"])}</span>'
        return f'<span class="tag{" close" if r["way"] == CLOSE else ""}">{text(r["way"])}</span>'

    def _accounts(self, r: dict) -> list[dict]:
        """The table of the case as the agent got it (E1)."""
        e = next(x for x in json.loads(r["evidence"]) if x["id"] == "E1")
        return [dict(zip(e["columns"], row, strict=True)) for row in e["rows"]]

    # ------------------------------------------------------------------ the list

    def list(self, rows: list[dict], message: str = "") -> str:
        open_cases = [r for r in rows if r["status"] == WAITING]
        out = ['<p class="muted">Synthetic Home Retail, synthetic data</p><h1>Explanations to approve</h1>',
               f"<p>{len(rows) - len(open_cases)} of {len(rows)} decided. Close reviews come first, then the largest.</p>"]
        if message:
            out.append(f'<div class="card message">{text(message)}' + (f' <a href="/case/{text(open_cases[0]["case_id"])}">Next case</a>' if open_cases else "") + "</div>")
        for month in sorted({r["month"] for r in rows}):
            lines = []
            for r in (x for x in rows if x["month"] == month):
                accounts = ", ".join(f"{text(self.label[a['account']])} {text(a['to_explain_eur'])}" for a in self._accounts(r))
                lines.append((f'<a href="/case/{text(r["case_id"])}">{text(self.names[r["unit_id"]])}</a>', accounts, f"{r['times_limit']:.1f} x", self._tag(r),
                              text(r["reasons"]) if r["status"] == WAITING else text(r["reason"] or "")))
            out.append(f"<section><h2>{month_name(month)}</h2>" + table(("Case", "To explain, EUR", "Limit", "State", "Why this way / your reason"), lines, (2,), widths=(18, 36, 7, 14, 25), stack=True) + "</section>")
        return page("Explanations to approve", "".join(out))

    # ------------------------------------------------------------------ one case

    def _prose(self, words: str, ids: list[str]) -> str:
        """The text, with a link on every document it names."""
        return re.sub(r"\b[DE]\d+\b", lambda m: f'<a href="#{m.group()}">{m.group()}</a>' if m.group() in ids else m.group(), text(words))

    def _evidence(self, x: dict, is_open: bool) -> str:
        known = self.cfg.company.evidence
        kinds = ", ".join(f"{known[k].label} ({self.cfg.company.systems[known[k].system]})" for k in x["kinds"] if k in known)
        whose = self.names.get(x["unit"], x["unit"])
        head = f'<summary><b>{text(x["id"])}</b> {text("Price, volume and other parts of the variance" if x["id"] == "E2" else x["title"])} <span class="muted small">{text(", ".join(filter(None, (kinds, whose))))}{", " + text(x["issued"]) if x["issued"] else ""}</span></summary>'
        body = f"<blockquote>{text(x['text'])}</blockquote>" if x["rows"] is None else \
            table(["", *(c.replace("_", " ") for c in x["columns"])], [(i, *(text(c) for c in row)) for i, row in enumerate(x["rows"], 1)]) if x["rows"] else "<p>Nothing found.</p>"
        return f'<details{" open" if is_open else ""}>{head}<div id="{text(x["id"])}">{body}</div></details>'      # a link to the inner part unfolds it

    def _links(self, ids: list[str]) -> str:
        return ", ".join(f'<a href="#{text(i)}">{text(i)}</a>' for i in ids) or "none"

    def _form(self, r: dict, e: dict | None, token: str) -> str:
        close = r["way"] == CLOSE
        keep = "".join(f'<label><input type="checkbox" name="withdraw" value="{text(c["cause"])}"> withdraw: {text(c["label"])}</label>' for c in (e or {"causes": []})["causes"])
        means = "the cause is right and the evidence shows it" if keep else "I agree that the cause stays open"
        approve = f'<label><input type="radio" name="decision" value="approve" required> <b>Approve</b>: {means}.</label>' if e else ""
        return f"""<section><h2>Your decision</h2><form method="post" action="/case/{text(r["case_id"])}"><input type="hidden" name="token" value="{token}">
<input type="hidden" name="run" value="{int(r["run_no"])}">{approve}
<label><input type="radio" name="decision" value="amend" required> <b>Amend</b>: I write the explanation myself.</label>
<label><input type="radio" name="decision" value="return" required> <b>Return</b>: the agent has to look again. My reason goes to the agent.</label>
<label>Reason{" (required: this is a close review)" if close else " (required to amend or return)"}<textarea name="reason" maxlength="2000"></textarea></label>
<fieldset><legend>Only to amend</legend><label>New text for the report<textarea name="text" maxlength="4000">{text(e["summary"]).replace("<br>", chr(10)) if e else ""}</textarea></label>{keep}</fieldset>
<button>Save this decision</button> <span class="muted small">It is written to the log and cannot be changed here.</span></form></section>"""

    def case(self, r: dict, token: str, message: str = "") -> str:
        e, opened = json.loads(r["content"]), json.loads(r["evidence"])
        name = f"{self.names[r['unit_id']]}, {month_name(r['month'])}"
        size = "" if "times the limit" in r["reasons"] else f"{r['times_limit']:.1f} times the limit; "
        out = [f'<p><a href="/">All cases</a></p><h1>{text(name)}</h1><p>{self._tag(r)} <span class="muted">{text(r["case_id"])}, {size}{text(r["reasons"])}</span></p>']
        if message:
            out.append(f'<div class="card message bad">{text(message)}</div>')
        a = self._accounts(r)
        ids = [x["id"] for x in opened]
        out.append('<section id="E1"><h2>What differs from the budget</h2>' + table(
            ("Account", "To explain, EUR", "Variance", "In other cases", "Actual", "Budget", "%", "Last year"),
            [(text(self.label[x["account"]]), f"<b>{text(x['to_explain_eur'])}</b>", *(text(x[k]) for k in ("variance_eur", "in_other_cases_eur", "actual_eur", "budget_eur", "variance_pct", "last_year_eur"))) for x in a], range(1, 8))
            + '<p class="muted small">Actual minus budget. Costs are positive amounts, so a plus means a higher cost. In other cases: what is explained elsewhere, for one store the part that all stores share.</p></section>')
        cited: list[str] = []
        if e is None:
            out.append("<section><h2>Explanation</h2><p>The agent gave no usable explanation.</p></section>")
        else:
            out.append(f"<section><h2>Explanation of the agent</h2><p><b>{self._prose(e['summary'], ids)}</b></p>")
            for c in e["causes"]:
                amounts = ", ".join(f"{text(self.label[k])} {v:+,.0f} EUR" for k, v in c["effects"].items())
                out.append(f"<h3>{text(c['label'])}: {amounts}</h3><p>{self._prose(c['text'], ids)}</p><p class='small muted'>Proof: {self._links(c['proof'])}. Support: {self._links(c['support'])}</p>")
                cited += c["proof"] + c["support"]
            out += [f"<h3>Not explained: {text(self.label[k])}</h3><p>{self._prose(t, ids)}</p>" for k, t in e["unexplained"].items()]
            cited += mentioned(" ".join([e["summary"], *(c["text"] for c in e["causes"]), *e["unexplained"].values(), e["conflict_text"] or ""]), ids)
            if e["conflict"]:
                out.append(f'<h3 class="bad">The evidence does not fit together</h3><p>{self._prose(e["conflict_text"], ids)}</p>')
            out += [f'<p class="bad">The program found a fault: {text(p)}</p>' for p in e["problems"]]
            out.append(f"<p class='muted small'>{e['explained_share']:.0%} of the amount is explained.</p></section>")
        used = [x for x in opened if x["id"] in cited and x["id"] != "E1"]
        rest = [x for x in opened if x["id"] not in cited and x["id"] != "E1"]
        out.append("<section><h2>Evidence the explanation refers to</h2>" + ("".join(self._evidence(x, x["rows"] is None) for x in used) or "<p>None.</p>"))
        out.append(f'<details class="all"><summary>{len(rest)} more that the agent opened and does not refer to</summary>{"".join(self._evidence(x, False) for x in rest)}</details></section>')
        if r["status"] == WAITING:
            out.append(self._form(r, e, token))
        else:
            out.append(f"<section><h2>Decision</h2><p>{text(r['status'])} by {text(r['decided_by'])} on {text(r['decided_on'])}. {text(r['reason'] or '')}</p>"
                       + (f"<blockquote>{text(r['final_text'])}</blockquote>" if r["final_text"] else "") + "</section>")
        return page(name, "".join(out))


def server(cfg: Config, office: Callable[[], Office], names: dict[str, str], person: str, port: int, host: str = HOST, key: str = "") -> ThreadingHTTPServer:
    """`office` opens the control database for one request, so that other commands can use it in between.

    Outside this computer a key is needed: it stands in the link, and the browser keeps it as a cookie.
    """
    if host != HOST and len(key) < 16:
        raise ValueError("a page that others in the network can reach needs a key")
    pages, token, one_at_a_time = Pages(cfg, names), secrets.token_urlsafe(24), Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 20                                                    # browsers open connections they do not use

        def _send(self, body: str, status: int = HTTPStatus.OK) -> None:
            data = body.encode()
            self.send_response(status)
            for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
                         ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _allowed(self) -> bool:
            """Refuses a page elsewhere that points its own name at this computer, and everyone without the key."""
            own = {f"{host}:{self.server.server_port}"} | ({f"localhost:{self.server.server_port}"} if host == HOST else set())
            if self.headers.get("Host") in own:
                kept = SimpleCookie(self.headers.get("Cookie", "")).get("key")
                if not key or (kept and secrets.compare_digest(kept.value.encode(), key.encode())):
                    return True
                url = urlsplit(self.path)
                if self.command == "GET" and secrets.compare_digest(parse_qs(url.query).get("key", [""])[0].encode(), key.encode()):
                    self.send_response(HTTPStatus.SEE_OTHER)                # the key leaves the address at once
                    self.send_header("Set-Cookie", f"key={key}; HttpOnly; SameSite=Lax; Path=/")
                    self.send_header("Location", "/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return False
            self._send(page("Refused", "<p>Refused.</p>"), HTTPStatus.FORBIDDEN)
            return False

        def _row(self, desk: Office, case_id: str) -> dict[str, Any] | None:
            row = next((r for r in desk.latest() if r["case_id"] == case_id), None)
            if row is None:
                self._send(page("Not found", '<p>No such case. <a href="/">All cases</a></p>'), HTTPStatus.NOT_FOUND)
            return row

        def do_GET(self) -> None:
            if not self._allowed():
                return
            url = urlsplit(self.path)
            with one_at_a_time, closing((desk := office()).con):
                if url.path == "/":
                    saved = parse_qs(url.query).get("saved", [""])[0]
                    self._send(pages.list(desk.latest(), f"Saved: {saved}." if saved else ""))
                elif (row := self._row(desk, unquote(url.path.removeprefix("/case/")))) is not None:
                    self._send(pages.case(row, token))

        def do_POST(self) -> None:
            if not self._allowed():
                return
            size = int(self.headers.get("Content-Length") or 0)
            form = parse_qs(self.rfile.read(size).decode(), keep_blank_values=True) if 0 < size <= MOST_BYTES else {}
            if not secrets.compare_digest(form.get("token", [""])[0].encode(), token.encode()):
                self._send(page("Refused", '<p>This form is out of date. <a href="/">Open the list again</a></p>'), HTTPStatus.FORBIDDEN)
                return
            one = {k: form.get(k, [""])[0].replace("\r\n", "\n").strip() for k in ("decision", "reason", "text", "run")}
            with one_at_a_time, closing((desk := office()).con):
                row = self._row(desk, unquote(urlsplit(self.path).path.removeprefix("/case/")))
                if row is None:
                    return
                try:
                    if one["run"] != str(row["run_no"]):
                        raise NotAllowed("the agent has explained this case again since you opened it")
                    amend = one["decision"] == "amend"
                    desk.decide("approver", person, row["case_id"], one["decision"], one["reason"], one["text"] if amend else "", tuple(form.get("withdraw", ())) if amend else ())
                except NotAllowed as e:
                    self._send(pages.case(row, token, f"Not saved: {e}."), HTTPStatus.CONFLICT)
                    return
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", f"/?saved={row['case_id']}")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args: Any) -> None:
            """No protocol on the screen; decisions are in the log."""

    return ThreadingHTTPServer((host, port), Handler)
