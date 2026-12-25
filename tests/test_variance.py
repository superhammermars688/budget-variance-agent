"""Two steps: all stores together, then one unit without the shared part."""

import pandas as pd
import pytest

from bva.calc.variance import select, with_shared_part


def company(change=None, months=2, budget=100_000.0):
    """24 stores and a webshop, one account; `change(unit, month)` is the variance in per cent."""
    rows = []
    for u in range(25):
        for m in range(1, months + 1):
            v = budget * (change(u, m) if change else 0) / 100
            rows.append((f"S{u + 1:02d}" if u < 24 else "WEB", "store" if u < 24 else "webshop", "staff", 1, f"2026-{m:02d}", budget + v, budget, budget, v))
    return pd.DataFrame(rows, columns=["unit_id", "kind", "account", "sort_order", "month", "actual", "budget", "prior_year", "variance"])


def cases(df, cfg):
    return sorted(select(df, cfg.policy.selection).case_id)


def test_nothing_happens(cfg):
    assert cases(company(), cfg) == []


def test_a_shared_change_is_one_case_not_24(cfg):
    assert cases(company(lambda u, m: 6 if m == 1 and u < 24 else 0), cfg) == ["2026-01-ALL"]


def test_one_store_is_seen_beside_a_shared_change(cfg):
    df = company(lambda u, m: (6 if u < 24 else 0) + (-9 if u == 4 else 0) if m == 1 else 0)
    items = select(df, cfg.policy.selection)
    assert sorted(items.case_id) == ["2026-01-ALL", "2026-01-S05"]
    own = items[items.unit_id == "S05"].iloc[0]
    assert (own.variance, own.elsewhere, own.examined) == pytest.approx((-3000, 6000, -9000))


def test_both_limits_must_be_passed(cfg):
    assert cases(company(lambda u, m: 4.9 if (u, m) == (3, 1) else 0), cfg) == []                       # amount passed, share not
    assert cases(company(lambda u, m: 12 if (u, m) == (3, 1) else 0, budget=10_000.0), cfg) == []        # share passed, amount not
    assert cases(company(lambda u, m: 5.1 if (u, m) == (3, 1) else 0), cfg) == ["2026-01-S04"]


def test_small_variances_add_up(cfg):
    df = company(lambda u, m: 4.9 if u == 3 and m <= 4 else 0, months=6, budget=30_000.0)
    assert cases(df, cfg) == []                       # 5% of the year to date is not reached
    df = company(lambda u, m: 6 if u == 3 else 0, months=8, budget=30_000.0)
    item = select(df, cfg.policy.selection)           # 1,800 a month stays below 2,000; the sum passes 6,000 in April
    assert item.month.tolist() == ["2026-04"] and item.basis.tolist() == ["year to date"]
    assert item.examined.tolist() == [7200]           # what is examined is not counted again


def test_the_shared_part_leaves_the_total_unchanged(cfg):
    df = with_shared_part(company(lambda u, m: (u % 5) - 1.5))
    assert (df.shared + df.own - df.variance).abs().max() < 0.011
    assert (df[df.kind == "webshop"].shared == 0).all()
