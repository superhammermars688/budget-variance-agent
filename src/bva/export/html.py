"""Small helpers for the pages: escaped text, tables, amounts with a sign. No script, nothing loaded from the web."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from html import escape
from typing import Any

CSS = """
:root{--ink:#14213d;--text:#334155;--muted:#5b6676;--line:#dcdad2;--paper:#f7f6f2;--good:#0b7a75;--bad:#b3261e;--accent:#1f4e8c}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--text);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1060px;margin:0 auto;padding:28px 20px 80px}h1{font-size:25px;line-height:1.25;color:var(--ink);margin:4px 0}h2{font-size:18px;color:var(--ink);margin:34px 0 8px}
h3{font-size:15.5px;color:var(--ink);margin:18px 0 2px}p{margin:6px 0}a{color:var(--accent)}.muted{color:var(--muted)}.small{font-size:13px}
section,.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin:12px 0}section>h2:first-child,section>h3:first-child{margin-top:2px}.wide{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:5px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:12.5px;color:var(--muted);font-weight:600}.n{text-align:right;white-space:nowrap}tr.sum td{font-weight:650;color:var(--ink);border-top:2px solid var(--ink)}
.good{color:var(--good)}.bad{color:var(--bad)}.tag{display:inline-block;border:1px solid var(--line);border-radius:20px;padding:1px 10px;font-size:12.5px;background:#fff;color:var(--text)}
.tag.close{border-color:var(--bad);color:var(--bad)}.tag.done{border-color:var(--good);color:var(--good)}.tag.back{border-color:var(--accent);color:var(--accent)}details{border-top:1px solid var(--line);padding:8px 0}details.all{border:0}details.all>summary{color:var(--accent)}summary{cursor:pointer;color:var(--ink)}
blockquote{margin:8px 0;padding:8px 14px;border-left:3px solid var(--accent);background:var(--paper)}textarea{width:100%;min-height:74px;font:inherit;padding:8px;border:1px solid var(--line);border-radius:8px}
button{font:inherit;padding:8px 16px;border-radius:8px;border:1px solid var(--ink);background:var(--ink);color:#fff;cursor:pointer}label{display:block;margin:8px 0}
fieldset{border:1px solid var(--line);border-radius:8px;margin:10px 0}.message{border-color:var(--accent)}.track{display:block;width:340px;padding-top:4px}.bar{height:13px;border-radius:2px;display:block}.bar.good{background:var(--good)}.bar.bad{background:var(--bad)}
.bar.open{background:repeating-linear-gradient(135deg,#9aa3b0 0 4px,#fff 4px 7px);outline:1px solid #9aa3b0}
@media(max-width:640px){main{padding:16px 10px 60px}h1{font-size:21px}section,.card{padding:12px}.wide table{min-width:600px}textarea{font-size:16px;min-height:110px}label{margin:12px 0}
input[type=radio],input[type=checkbox]{width:20px;height:20px;vertical-align:middle}button{width:100%;padding:12px}.track{width:180px}
table.stack{min-width:0}.stack colgroup,.stack thead{display:none}.stack tr{display:block;border-bottom:1px solid var(--line);padding:9px 0}.stack td{display:inline;border:0;padding:0 8px 0 0}
.stack td:nth-child(-n+2){display:block}.stack td:first-child{font-size:17px}}
@media print{body{background:#fff}main{max-width:none;padding:0}section{break-inside:avoid}}
"""


def page(title: str, body: str) -> str:
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>'
            f"<style>{CSS}</style></head><body><main>{body}</main></body></html>\n")


def text(value: Any) -> str:
    """Escaped, with the line breaks kept."""
    return escape("" if value is None else str(value)).replace("\n", "<br>")


def mentioned(words: str, ids: Iterable[str]) -> list[str]:
    """The numbers of documents and tables (D01234, E5) that a text names, if they were opened."""
    known = set(ids)
    return [i for i in dict.fromkeys(re.findall(r"\b[DE]\d+\b", words)) if i in known]


def signed(v: float) -> str:
    """+1,234 or -1,234; IBCS asks for the sign on every variance."""
    return "0" if abs(v) < 0.5 else f"{v:+,.0f}"


def effect(v: float) -> str:
    """A variance as its effect on the store contribution: green helps, red harms. The sign says the same without colour."""
    return f'<span class="{"good" if v > 0 else "bad"}">{signed(v)}</span>' if abs(v) >= 0.5 else "0"


def table(head: Sequence[str], rows: Iterable[Sequence[Any]], numbers: Iterable[int] = (), last_is_sum: bool = False, widths: Sequence[int] = (), stack: bool = False) -> str:
    """Cells are HTML already. `numbers`: the columns set to the right. `widths`: in percent, so that tables below each other line up. `stack`: one block for each row on a phone."""
    right, rows = set(numbers), list(rows)

    def line(cells: Sequence[Any], tag: str, extra: str = "") -> str:
        return f"<tr{extra}>" + "".join(f'<{tag}{" class=n" if i in right else ""}>{c}</{tag}>' for i, c in enumerate(cells)) + "</tr>"
    body = "".join(line(r, "td", ' class="sum"' if last_is_sum and i == len(rows) - 1 else "") for i, r in enumerate(rows))
    kind = ' class="stack"' if stack else ""
    cols = "".join(f'<col style="width:{w}%">' for w in widths)
    return f'<div class="wide"><table{kind}><colgroup>{cols}</colgroup><thead>{line([escape(h) for h in head], "th")}</thead><tbody>{body}</tbody></table></div>'


def month_name(month: str) -> str:
    names = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
    return f"{names[int(month[5:7]) - 1]} {month[:4]}"
