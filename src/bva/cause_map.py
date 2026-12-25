"""Write docs/cause_map.md from config/causes.yaml, so that the document never differs from the rules."""

from __future__ import annotations

from .config import ANY_ACCOUNT, Cause, Config

WORDS = {"up": "higher", "down": "lower", "either": "higher or lower"}


def effects_in_words(cfg: Config, cause: Cause) -> str:
    groups: dict[tuple[str, str], list[str]] = {}
    for e in cause.effects:
        name = "Any account" if e.account == ANY_ACCOUNT else cfg.company.accounts[e.account].label
        groups.setdefault((e.direction, e.units), []).append(name)
    parts = []
    for (direction, units), names in groups.items():
        where = "" if units == "any" else f" ({'stores' if units == 'store' else units})"
        parts.append(f"{', '.join(n.lower() for n in names)} {WORDS[direction]}{where}")
    text = "; ".join(parts)
    return text[0].upper() + text[1:]


def evidence_in_words(cfg: Config, kinds: list[str]) -> str:
    first, *rest = [cfg.company.evidence[k].label for k in kinds]
    return ", ".join([first, *[x[0].lower() + x[1:] for x in rest]])


def to_markdown(cfg: Config) -> str:
    lines = [
        "# The cause map",
        "",
        "The agent may explain a variance only with a cause from this map. If none fits, it says that the cause is unknown and a person takes over.",
        "",
        "- **One layer.** A business cause points straight to the accounts it moves. \"Fewer customers\" is not in the map: it is what the figures show, not why it happened.",
        "- **One cause, several accounts.** A larger promotion moves sales, cost of goods and staff cost. The agent reports it once.",
        "- **Two kinds of evidence.** The proof names the cause. The support is a set of figures, from another system, that must fit it.",
        "- **Set by hand.** Twelve months are too few to let an algorithm find the causes from the data.",
        "",
        "Costs are positive amounts, so \"higher\" means more cost.",
        "",
        "| No. | Cause | Effect against the budget | Proof | Support |",
        "|---|---|---|---|---|",
    ]
    for c in cfg.causes:
        mark = " *" if c.correction else ""
        lines.append(f"| {c.id} | {c.label}{mark} | {effects_in_words(cfg, c)} | {evidence_in_words(cfg, c.proof)} | {evidence_in_words(cfg, c.support)} |")
    lines += [
        "",
        "\\* The books or the budget must be corrected, so a person always decides.",
        "",
        "## Telling similar causes apart",
        "",
        "| No. | Cause | Easily confused with | The check |",
        "|---|---|---|---|",
    ]
    ids = {c.key: c.id for c in cfg.causes}
    for c in cfg.causes:
        lines.append(f"| {c.id} | {c.label} | {', '.join(sorted(ids[k] for k in c.similar))} | {c.tell_apart} |")
    lines += ["", "This page is written by `bva cause-map` from `config/causes.yaml`.", ""]
    return "\n".join(lines)
