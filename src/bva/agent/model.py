"""The connection to the language model. This is the only file that knows a provider.

The rest of the program needs three things from it: `start` opens a conversation, `send` passes a
message on and gives back a `Reply`, `again` repeats the last request. Another model needs another
class with the same methods, and a new test.

Before each call the cost limit is checked against the highest price the call could have. The limit
is `spending_limit_usd` in config/agent.yaml; at 0 no call is made.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..config import Agent


class ModelError(RuntimeError):
    """The model could not be reached or refused the request itself."""


class SpendingLimit(ModelError):
    """The next call could pass the limit, so it was not made."""


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    text: str
    error: bool = False


@dataclass(frozen=True)
class Reply:
    stop: str                              # tool_use, end_turn, or why the reply cannot be used
    calls: tuple[Call, ...] = ()
    text: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    cost_usd: float = 0.0
    model: str = ""
    fallback: bool = False                 # another model than the chosen one answered


class Conversation(Protocol):
    def send(self, content: str | list[ToolResult]) -> Reply: ...
    def again(self) -> Reply: ...


class Model(Protocol):
    def start(self, system: str, tools: list[dict]) -> Conversation: ...


# --------------------------------------------------------------------------- money


class Spending:
    """A list of every paid call. The total counts all runs, not only this one."""

    def __init__(self, path: Path, limit_usd: float) -> None:
        self.path, self.limit = path, limit_usd
        self.lock, self.reserved = threading.Lock(), 0.0          # several cases may run at the same time

    @property
    def total(self) -> float:
        if not self.path.exists():
            return 0.0
        return sum(json.loads(line)["cost_usd"] for line in self.path.read_text(encoding="utf-8").splitlines() if line)

    def allow(self, highest_cost: float) -> None:
        """Set the highest possible cost of the next call aside, or refuse the call."""
        with self.lock:
            spent = self.total + self.reserved
            if spent + highest_cost > self.limit:
                raise SpendingLimit(f"spent or set aside USD {spent:.2f}; the next call could cost USD {highest_cost:.2f}; the limit is USD {self.limit:.2f}")
            self.reserved += highest_cost

    def release(self, highest_cost: float) -> None:
        with self.lock:
            self.reserved -= highest_cost

    def add(self, **entry: Any) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"time": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), **entry}) + "\n")


# --------------------------------------------------------------------------- Claude


class Claude:
    """Claude through the Messages API, with strict tools and prompt caching."""

    def __init__(self, cfg: Agent, spending: Spending, purpose: str, client: Any = None) -> None:
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        self.client, self.cfg, self.spending, self.purpose = client, cfg, spending, purpose

    def start(self, system: str, tools: list[dict]) -> ClaudeConversation:
        return ClaudeConversation(self, system, tools)

    def cost(self, model: str, u: Any) -> float:
        p = self.cfg.prices_usd_per_million_tokens
        p = p.get(model, p["other"])
        return (u.input_tokens * p.input + u.output_tokens * p.output + (u.cache_read_input_tokens or 0) * p.cache_read
                + (u.cache_creation_input_tokens or 0) * p.cache_write) / 1e6


class ClaudeConversation:
    """The history only grows. Changing an earlier message would make the thinking blocks invalid."""

    def __init__(self, model: Claude, system: str, tools: list[dict]) -> None:
        self.m = model
        self.system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        self.tools = tools
        self.messages: list[dict] = []
        self.size = (len(system) + len(json.dumps(tools))) / 3     # tokens, estimated on the high side

    def send(self, content: str | list[ToolResult]) -> Reply:
        if isinstance(content, str):
            blocks: Any = content
            self.size += len(content) / 3
        else:
            blocks = [{"type": "tool_result", "tool_use_id": r.call_id, "content": r.text, "is_error": r.error} for r in content]
            self.size += sum(len(r.text) for r in content) / 3
        self.messages.append({"role": "user", "content": blocks})
        return self._request()

    def again(self) -> Reply:
        """The same request once more, after a reply that could not be used and was not kept."""
        return self._request()

    def _request(self) -> Reply:
        import anthropic
        cfg = self.m.cfg
        price = cfg.prices_usd_per_million_tokens["other"]
        highest = (self.size * price.cache_write + cfg.max_tokens * price.output) / 1e6
        self.m.spending.allow(highest)
        try:
            r = self.m.client.beta.messages.create(
                model=cfg.model, max_tokens=cfg.max_tokens, output_config={"effort": cfg.effort}, system=self.system, tools=self.tools, messages=self.messages,
                cache_control={"type": "ephemeral"}, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        except anthropic.AnthropicError as e:
            raise ModelError(f"{type(e).__name__}: {e}") from e
        else:
            return self._read(r)
        finally:
            self.m.spending.release(highest)

    def _read(self, r: Any) -> Reply:
        attempts = getattr(r.usage, "iterations", None) or [r.usage]
        cost = sum(self.m.cost(getattr(a, "model", None) or r.model, a) for a in attempts)
        usage = {k: sum(getattr(a, f, 0) or 0 for a in attempts) for k, f in (("input", "input_tokens"), ("output", "output_tokens"),
                 ("cache_read", "cache_read_input_tokens"), ("cache_write", "cache_creation_input_tokens"))}
        fallback = any(getattr(a, "type", "") == "fallback_message" for a in attempts)
        self.m.spending.add(purpose=self.m.purpose, model=r.model, stop=r.stop_reason, fallback=fallback, cost_usd=round(cost, 6), **usage)
        if r.stop_reason in ("tool_use", "end_turn"):
            self.messages.append({"role": "assistant", "content": self._keep(r.content)})
            self.size += usage["output"]
        calls = tuple(Call(b.id, b.name, b.input) for b in self._keep(r.content) if b.type == "tool_use") if r.stop_reason == "tool_use" else ()
        text = "\n".join(b.text for b in r.content if b.type == "text")
        return Reply(r.stop_reason, calls, text, usage, cost, r.model, fallback)

    @staticmethod
    def _keep(content: list[Any]) -> list[Any]:
        """The reply goes back unchanged. Only what a declined attempt left before a switch of model is taken out."""
        switch = max((i for i, b in enumerate(content) if b.type == "fallback"), default=-1)
        return [b for i, b in enumerate(content) if i >= switch or b.type not in ("thinking", "redacted_thinking", "tool_use")]


# --------------------------------------------------------------------------- without a model


class Scripted:
    """Replies written in advance, for tests and for a trial of the whole process without cost."""

    def __init__(self, *replies: Any) -> None:
        self.replies = replies             # a Reply, or a function of the last message that returns one

    def start(self, system: str, tools: list[dict]) -> ScriptedConversation:
        return ScriptedConversation(self.replies, system)


class ScriptedConversation:
    def __init__(self, replies: tuple[Any, ...], system: str) -> None:
        self.replies, self.system = list(replies), system
        self.received: list[Any] = []

    def send(self, content: str | list[ToolResult]) -> Reply:
        self.received.append(content)
        return self.again()

    def again(self) -> Reply:
        if not self.replies:
            return Reply("end_turn", model="scripted")
        r = self.replies.pop(0)
        return r(self.received[-1]) if callable(r) else r
