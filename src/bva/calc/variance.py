"""Which variances are examined.

Variance = actual minus budget. First the 24 stores are looked at together: a pay rise or a holiday
that moved shows up there once instead of 24 times. Then each unit is looked at alone, without the
part all stores share. That part is the median of the stores' variances in per cent of their
budgets; one store with a problem of its own does not move a median.

No amount is examined twice: what a store has in a case of its own is taken out of the sum of the 24
stores before that sum is compared with the limits.

Small variances that nobody has examined add up over the year. They are examined in the month in
which their sum passes the limits.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from ..config import Limits, Selection

ALL_STORES = "ALL"


def load_monthly(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    df = con.execute("SELECT unit_id, kind, account, sort_order, month, actual::DOUBLE AS actual, budget::DOUBLE AS budget, prior_year::DOUBLE AS prior_year "
                     "FROM monthly JOIN unit USING (unit_id) JOIN account USING (account) ORDER BY unit_id, sort_order, month").df()
    df["variance"] = (df.actual - df.budget).round(2)
    return df


def with_shared_part(monthly: pd.DataFrame) -> pd.DataFrame:
    """Split each store's variance into the part all stores share and its own part."""
    df = monthly.copy()
    stores = df[(df.kind == "store") & (df.budget != 0)]
    share = (stores.variance / stores.budget).groupby([stores.account, stores.month]).median().rename("shared_share").reset_index()
    df = df.merge(share, how="left", on=["account", "month"])
    df["shared"] = (df.budget * df.shared_share.where(df.kind == "store", 0.0).fillna(0.0)).round(2)
    df["own"] = (df.variance - df.shared).round(2)
    return df.drop(columns="shared_share").sort_values(["unit_id", "sort_order", "month"], ignore_index=True)


def _select(df: pd.DataFrame, limits: Limits, factor: float) -> list[dict]:
    """The months of one unit and account that pass both limits, alone or added up."""
    out, open_sum, budget_sum, months = [], 0.0, 0.0, []
    for r in df.itertuples():
        budget_sum += r.budget
        item = {"unit_id": r.unit_id, "account": r.account, "month": r.month, "actual": r.actual, "budget": r.budget,
                "prior_year": r.prior_year, "variance": r.variance, "elsewhere": round(r.variance - r.own, 2)}
        if abs(r.own) > limits.share_of_budget * abs(r.budget) and abs(r.own) > limits.amount_eur:
            out.append({**item, "months": r.month, "examined": r.own, "basis": "month", "times_limit": abs(r.own) / max(limits.share_of_budget * abs(r.budget), limits.amount_eur)})
            continue
        open_sum += r.own
        months.append(r.month)
        need = max(limits.share_of_budget * abs(budget_sum), factor * limits.amount_eur)
        if abs(open_sum) > need:
            out.append({**item, "months": ",".join(months), "examined": round(open_sum, 2), "basis": "year to date", "times_limit": abs(open_sum) / need})
            open_sum, months = 0.0, []
    return out


def select(monthly: pd.DataFrame, rules: Selection) -> pd.DataFrame:
    """The variances to examine. `case_id` groups them: one unit, or all stores, in one month.

    `elsewhere` is the part of a variance that does not belong to its case: for one store the part all
    stores share, for all stores the amounts that single stores have in cases of their own.
    """
    df = with_shared_part(monthly)
    items = [x for _, g in df.groupby(["unit_id", "account"], sort=False) for x in _select(g, rules.one_unit, rules.year_to_date_factor)]
    single: dict[tuple[str, str], float] = {}
    stores = set(df[df.kind == "store"].unit_id)
    for x in items:
        if x["basis"] == "month" and x["unit_id"] in stores:
            single[x["account"], x["month"]] = single.get((x["account"], x["month"]), 0.0) + x["examined"]
    total = df[df.kind == "store"].groupby(["account", "sort_order", "month"], as_index=False)[["actual", "budget", "prior_year", "variance"]].sum()
    own = [round(r.variance - single.get((r.account, r.month), 0.0), 2) for r in total.itertuples()]
    total = total.assign(unit_id=ALL_STORES, own=own).sort_values(["sort_order", "month"])
    items = [x for _, g in total.groupby("account", sort=False) for x in _select(g, rules.all_stores, rules.year_to_date_factor)] + items
    columns = ["unit_id", "account", "month", "actual", "budget", "prior_year", "variance", "elsewhere", "months", "examined", "basis", "times_limit"]
    out = pd.DataFrame(items, columns=columns)
    out.insert(0, "case_id", out.month + "-" + out.unit_id)
    return out.sort_values(["month", "unit_id"], kind="stable", ignore_index=True)
