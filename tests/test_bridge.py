"""The components of a variance add up to it, and each hidden cause moves the component it should."""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bva.agent.case import make_case

ACCOUNTS = ["net_sales", "cost_of_goods", "shrinkage", "staff", "rent", "energy", "marketing", "freight", "other_unit_costs"]


def test_components_add_up_for_every_selected_variance(cfg, world):
    for case_id in dict.fromkeys(world.selected.case_id):
        case = make_case(cfg, world.bridge, world.selected, case_id)
        sums = case.parts.groupby("account").effect_eur.sum()
        for account, amount in case.to_explain.items():
            assert sums[account] == pytest.approx(amount, abs=0.005), (case_id, account)


@settings(max_examples=60, deadline=None)
@given(unit=st.sampled_from([*[f"S{i:02d}" for i in range(1, 25)], "WEB", "ALL"]), account=st.sampled_from(ACCOUNTS), first=st.integers(1, 12), n=st.integers(1, 4), own=st.booleans())
def test_components_add_up_for_any_unit_account_and_months(world, unit, account, first, n, own):
    months = [f"2026-{m:02d}" for m in range(first, min(first + n, 13))]
    m = world.bridge.monthly
    line = m[(m.account == account) & m.month.isin(months)]
    line = line[line.kind == "store"] if unit == "ALL" else line[line.unit_id == unit]
    want = line.own.sum() if own and unit != "ALL" else line.variance.sum()
    assert world.bridge.explain(unit, account, months, own).effect.sum() == pytest.approx(want, abs=0.005)


@pytest.mark.parametrize(("cause", "account", "words"), [
    ("overtime", "staff", ("Overtime",)), ("agency_staff", "staff", ("Agency",)), ("returns_rise", "net_sales", ("Returns",)),
    ("budget_error", None, ("Budget line",)), ("product_mix", "net_sales", ("Mix",)), ("energy_use", "energy", ("kWh",)), ("stock_loss", "shrinkage", ("missing",)),
])
def test_a_cause_shows_up_in_its_component(cfg, world, truths, cause, account, words):
    found = [t for t in truths if t.kind in ("one_cause", "distraction") and t.main[0].cause == cause and not t.case_id.endswith("ALL")]
    assert found, "the test company has no such case"
    for t in found:
        parts = make_case(cfg, world.bridge, world.selected, t.case_id).parts
        parts = parts[parts.account == account] if account else parts
        largest = parts.loc[parts.effect_eur.abs().idxmax()]
        assert any(w in largest.component for w in words), (t.case_id, largest.component)


def test_no_amount_is_examined_twice(world):
    """All stores together + single stores = the variance of the 24 stores."""
    m, s = world.bridge.monthly, world.selected
    for r in s[(s.unit_id == "ALL") & (s.basis == "month")].itertuples():
        stores = m[(m.kind == "store") & (m.account == r.account) & (m.month == r.month)]
        single = s[(s.unit_id.isin(stores.unit_id)) & (s.account == r.account) & (s.month == r.month) & (s.basis == "month")]
        assert r.examined + single.examined.sum() == pytest.approx(stores.variance.sum(), abs=0.02)


def test_the_holiday_estimate_moves_sales_between_months(world):
    f = world.bridge.calendar_factor()
    assert f["2026-03"] > 1.03 and f["2026-04"] < 0.99                     # Easter came two weeks earlier than budgeted
    assert np.allclose(f[["2026-01", "2026-08", "2026-10"]], 1.0)
