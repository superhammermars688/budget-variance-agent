"""One case: one unit, or all stores together, in one month, with everything that passed the limits."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..calc.bridge import REST, Bridge
from ..calc.variance import ALL_STORES
from ..config import Config

SMALL = 0.03                   # components below 3% of the variance are put together
SMALL_PARTS = "Small differences"


@dataclass(frozen=True)
class Case:
    id: str
    unit: str
    name: str
    kind: str                  # store or webshop; all stores together count as store
    month: str
    items: pd.DataFrame        # one row per account
    parts: pd.DataFrame        # account, component, effect_eur

    @property
    def accounts(self) -> list[str]:
        return list(self.items.account)

    @property
    def to_explain(self) -> dict[str, float]:
        return dict(zip(self.items.account, self.items.to_explain_eur, strict=True))

    @property
    def months(self) -> list[str]:
        """All months behind the variances: more than one if small ones were added up."""
        return sorted({m for v in self.items.months for m in v.split(", ")})

    @property
    def times_limit(self) -> float:
        return float(self.items.times_limit.max())


def _parts(bridge: Bridge, r: object, selected: pd.DataFrame) -> pd.DataFrame:
    months = r.months.split(",")
    single = selected[(selected.account == r.account) & selected.month.isin(months) & (selected.basis == "month") & (selected.unit_id.map(bridge.kind) == "store")]
    f = bridge.explain(r.unit_id, r.account, months, single=single if r.unit_id == ALL_STORES else None)
    small = (f.effect.abs() < SMALL * abs(r.examined)) | f.component.isin([REST, "Rounding"])
    out = f[~small].reset_index(drop=True)
    left = round(r.examined - out.effect.sum(), 2)
    if left:
        out.loc[len(out)] = [SMALL_PARTS, left]
    out.insert(0, "account", r.account)
    return out.rename(columns={"effect": "effect_eur"})


def make_case(cfg: Config, bridge: Bridge, selected: pd.DataFrame, case_id: str) -> Case:
    rows = selected[selected.case_id == case_id]
    if rows.empty:
        raise KeyError(f"no such case: {case_id}")
    unit = rows.unit_id.iloc[0]
    f = rows.reset_index(drop=True)
    items = pd.DataFrame({"account": f.account, "actual_eur": f.actual, "budget_eur": f.budget, "last_year_eur": f.prior_year, "variance_eur": f.variance,
                          "variance_pct": 100 * f.variance / f.budget.where(f.budget != 0), "in_other_cases_eur": f.elsewhere, "to_explain_eur": f.examined,
                          "basis": f.basis, "months": f.months.str.replace(",", ", "), "times_limit": f.times_limit})
    parts = pd.concat([_parts(bridge, r, selected) for r in rows.itertuples()], ignore_index=True)
    if unit == ALL_STORES:
        name, kind = "all 24 stores together", "store"
    else:
        name, kind = bridge.name[unit], bridge.kind[unit]
    return Case(case_id, unit, name, kind, rows.month.iloc[0], items, parts)
