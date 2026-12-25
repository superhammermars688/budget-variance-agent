"""What the agent sees, and how names of figures become figures."""

import datetime as dt

import pandas as pd
import pytest

from bva.agent.prompt import first_message, system_prompt
from bva.agent.tools import SUBMIT, ToolError, definitions, in_text, show
from bva.evals.arms import open_case


@pytest.fixture
def desk(solved):
    return solved(cause="store_closure").desk


def test_every_tool_is_described_strictly_and_works(cfg, desk):
    tools = definitions(cfg, sorted(desk.q.kind))
    assert [t["name"] for t in tools][-1] == SUBMIT

    def strict(schema):
        if schema.get("type") == "object":
            assert schema["additionalProperties"] is False and set(schema["required"]) == set(schema["properties"])
        for v in [*schema.get("properties", {}).values(), *([schema["items"]] if "items" in schema else [])]:
            strict(v)
    for t in tools:
        assert t["strict"] is True
        strict(t["input_schema"])
        if t["name"] != SUBMIT:
            assert hasattr(desk, f"_{t['name']}")


def test_all_records_and_sales_views_answer(desk):
    for kind in ("opening_hours", "hours_worked", "stock_outs", "stock_counts", "returns", "parcels", "deliveries", "sales_by_channel"):
        for unit in (desk.case.unit, "ALL", "WEB"):
            text, error = desk.call("records", {"kind": kind, "unit": unit, "first_month": "2026-02", "last_month": "2026-03"})
            assert not error and text.startswith("E"), (kind, unit, text)
    for by in ("day", "week", "month", "product_group", "product"):
        assert not desk.call("sales", {"unit": desk.case.unit, "first_day": "2026-03-01", "last_day": "2026-03-31", "by": by})[1]


@pytest.mark.parametrize(("tool", "args"), [
    ("records", {"kind": "returns", "unit": "S99", "first_month": "2026-02", "last_month": "2026-02"}),
    ("records", {"kind": "gossip", "unit": "S01", "first_month": "2026-02", "last_month": "2026-02"}),
    ("ledger_entries", {"unit": "S01", "account": "bribes", "month": "2026-02"}),
    ("ledger_entries", {"unit": "S01", "account": "rent", "month": "February"}),
    ("sales", {"unit": "S01", "first_day": "2026-02-30", "last_day": "2026-03-01", "by": "day"}),
    ("sales", {"unit": "S01"}),
    ("compare_sales", {"unit": "S01", "first_day": "2025-02-01", "last_day": "2025-02-10", "product_group": None}),
    ("compare_sales", {"unit": "S01", "first_day": "2026-02-01", "last_day": "2026-02-10", "product_group": "Cars"}),
    ("find_documents", {"unit": "S01", "types": ["diary"], "first_month": "2026-02", "last_month": "2026-02"}),
    ("run_sql", {"query": "DROP TABLE monthly"}),
])
def test_a_wrong_request_is_answered_with_an_error(desk, tool, args):
    text, error = desk.call(tool, args)
    assert error and text and desk.log[-1]["error"]


def test_figures_are_put_in_by_name(desk):
    amount = desk.case.items.to_explain_eur.iloc[0]
    assert desk.fill("Sales were {E1.1.to_explain_eur|abs} below budget.") == f"Sales were EUR {abs(amount):,.0f} below budget."
    for text in ("EUR {E1.1.to_explain_eur|abs} below", "{E1.1.to_explain_eur|abs} EUR below", "EUR {E1.1.to_explain_eur|abs} EUR below"):
        assert desk.fill(text) == f"EUR {abs(amount):,.0f} below"               # the unit once, also if the model added it
    for wrong in ("E1.9.to_explain_eur", "E1.1.nothing", "E1.x.to_explain_eur", "E999.1.a", "D99999.1", "E1.1"):
        with pytest.raises(ToolError):
            desk.raw(wrong)


def test_figures_in_documents_are_numbered(desk):
    text, _ = desk.call("find_documents", {"unit": "S01", "types": ["pay_notice"], "first_month": "2025-12", "last_month": "2025-12"})
    number = text.split(" | ")[0]
    assert "EUR 24.70 [1] from 1 January 2026 [2]" in text
    assert desk.fill(f"{{{number}.1}} from {{{number}.2}}") == "EUR 24.70 from 1 January 2026"


def test_amounts_must_be_computed_effects_of_the_same_account(solved):
    s = solved(cause="store_closure")
    d, first = s.desk, s.case.parts.iloc[0]
    assert d.amount("E2.1.effect_eur", first.account) == pytest.approx(first.effect_eur)
    assert d.amount("-E2.1.effect_eur", first.account) == pytest.approx(-first.effect_eur)
    other = "rent" if first.account != "rent" else "staff"
    small = s.case.parts.index[s.case.parts.component == "Small differences"][0] + 1
    for ref, account in (("E1.1.actual_eur", first.account), ("E2.1.effect_eur", other), (f"E2.{small}.effect_eur", s.case.parts.account[small - 1])):
        with pytest.raises(ToolError):
            d.amount(ref, account)
    d.call("compare_sales", {"unit": "WEB", "first_day": f"{s.case.month}-01", "last_day": f"{s.case.month}-20", "product_group": None})
    with pytest.raises(ToolError, match="another unit"):
        d.amount(f"E{d.n}.1.net_sales_effect_eur", "net_sales")


def test_how_figures_look():
    assert show("a_eur", 1234.4) == "1,234" and in_text("a_eur", -1234.4) == "EUR -1,234" and in_text("a_eur", -1234.4, True) == "EUR 1,234"
    assert show("a_pct", 12.34) == "12.3%" and show("a_price", 0.2) == "0.200" and show("n", 3.0) == "3" and show("n", None) == "-"
    assert show("a_day", dt.date(2026, 5, 3)) == "3 May 2026"


def test_the_agent_reads_nothing_about_the_test(cfg, world, truths):
    """No name of a hidden event, no cause outside the map and no word about answers in what the agent gets."""
    case, desk = open_case(cfg, world, truths[0].case_id)
    text = system_prompt(cfg) + first_message(case, desk)
    for word in ("hidden", "synthetic data", "seed", "large_order", "street_festival", "transport_strike", "new_levy", "answers.duckdb"):
        assert word not in text


def test_the_two_prompts_differ_only_in_the_map(cfg):
    with_map, alone = system_prompt(cfg), system_prompt(cfg, with_map=False)
    assert "<map>" not in with_map + alone and "{{" not in with_map + alone
    assert "Proof: opening_calendar" in with_map and "Proof:" not in alone and "Tell apart" not in alone
    assert all(c.key in alone for c in cfg.causes)
    shared = [line for line in with_map.splitlines() if line in alone.splitlines() and line]
    assert len(shared) > 20


def test_the_future_is_not_known(cfg, world, truths):
    """The agent works at the monthly close: nothing from later months, no document issued later."""
    t = next(t for t in truths if t.case_id.startswith("2026-04-S"))
    case, desk = open_case(cfg, world, t.case_id)
    late = [("ledger_entries", {"unit": case.unit, "account": "rent", "month": "2026-05"}), ("account_by_unit", {"account": "rent", "month": "2026-05"}),
            ("records", {"kind": "returns", "unit": case.unit, "first_month": "2026-04", "last_month": "2026-05"}), ("sales", {"unit": case.unit, "first_day": "2026-04-20", "last_day": "2026-05-02", "by": "day"}),
            ("compare_sales", {"unit": case.unit, "first_day": "2026-05-01", "last_day": "2026-05-02", "product_group": None}), ("list_invoices", {"unit": case.unit, "first_month": "2026-04", "last_month": "2026-05"}),
            ("find_documents", {"unit": case.unit, "types": [], "first_month": "2026-04", "last_month": "2026-06"})]
    for tool, args in late:
        text, error = desk.call(tool, args)
        assert error and "not known yet" in text, tool
    assert desk.known_until == dt.date(2026, 5, 20)
    desk.call("find_documents", {"unit": "ALL", "types": ["store_note"], "first_month": "2026-04", "last_month": "2026-05"})
    desk.call("list_invoices", {"unit": case.unit, "first_month": "2026-03", "last_month": "2026-04"})
    issued = [e.issued for e in desk.evidence.values() if e.issued]
    assert issued and max(issued) <= desk.known_until
    dates = desk.q.df("SELECT doc_id, doc_date FROM document").set_index("doc_id").doc_date
    assert all(e.issued == pd.Timestamp(dates[i]).date() for i, e in desk.evidence.items() if e.issued)      # not the end of the service period
    desk.call("account_by_month", {"unit": case.unit, "account": "rent"})
    table = desk.evidence[f"E{desk.n}"].table
    assert table[table.month > "2026-04"].actual_eur.isna().all() and table.budget_eur.notna().all()
    assert not desk.call("budget_basis", {"unit": case.unit, "account": "rent", "month": "2026-09"})[1]
