"""Load and check the YAML files in `config/`.

The configuration is the single place where the company, the cause map and the approval
rules are written down. Every cross-reference is checked here, so that a wrong account or
an unknown kind of evidence fails at once with a clear message.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
ANY_ACCOUNT = "*"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --------------------------------------------------------------------------- company


class Company(_Model):
    name: str
    short: str
    sector: str
    currency: Literal["EUR"]
    target_net_sales: int = Field(gt=0)
    fiscal_year: int
    reference_year: int
    demo_months: list[str]


class Unit(_Model):
    label: str
    count: int = Field(gt=0)
    kind: Literal["store", "webshop"]


class Account(_Model):
    label: str
    type: Literal["revenue", "cost"]
    level: Literal["unit", "head_office"]


class Evidence(_Model):
    label: str
    system: str


class CompanyFile(_Model):
    company: Company
    units: dict[str, Unit]
    accounts: dict[str, Account]
    systems: dict[str, str]
    evidence: dict[str, Evidence]


# --------------------------------------------------------------------------- cause map


class Effect(_Model):
    account: str
    direction: Literal["up", "down", "either"]
    units: Literal["any", "store", "webshop"]


class Cause(_Model):
    id: str = Field(pattern=r"^C\d{2}$")
    key: str = Field(pattern=r"^[a-z_]+$")
    label: str
    effects: list[Effect] = Field(min_length=1)
    proof: list[str] = Field(min_length=1)
    support: list[str] = Field(min_length=1)
    similar: list[str] = Field(min_length=1)
    tell_apart: str
    correction: bool = False

    def allows(self, account: str, direction: str, kind: str) -> bool:
        """Can this cause move the account of such a unit in this direction?"""
        return any(
            e.account in (account, ANY_ACCOUNT)
            and e.direction in (direction, "either")
            and e.units in (kind, "any")
            for e in self.effects
        )


class CausesFile(_Model):
    causes: list[Cause]


# --------------------------------------------------------------------------- policy


class Limits(_Model):
    share_of_budget: float = Field(gt=0, lt=1)
    amount_eur: float = Field(gt=0)


class Selection(_Model):
    all_stores: Limits
    one_unit: Limits
    shared_part: Literal["median"]
    year_to_date_factor: float = Field(ge=1)

    @model_validator(mode="after")
    def _ordered(self) -> Selection:
        if self.all_stores.amount_eur <= self.one_unit.amount_eur:
            raise ValueError("the amount for all stores together must be above the amount for one unit")
        return self


class Automatic(_Model):
    enabled: bool
    max_times_amount: float = Field(ge=1)
    min_explained_share: float = Field(gt=0, le=1)
    min_systems_cited: int = Field(ge=2)
    passed_first_check: Literal[True]


class CloseReview(_Model):
    explained_share_below: float = Field(gt=0, lt=1)
    times_amount_above: float = Field(gt=1)
    failed_checks: int = Field(ge=1)
    cause_unknown: Literal[True]
    evidence_conflict: Literal[True]


class Routes(_Model):
    automatic: Automatic
    close_review: CloseReview

    @model_validator(mode="after")
    def _ordered(self) -> Routes:
        if self.automatic.max_times_amount >= self.close_review.times_amount_above:
            raise ValueError("the automatic route must end below the amount that needs a close review")
        if self.automatic.min_explained_share <= self.close_review.explained_share_below:
            raise ValueError("the automatic route must ask for a higher explained share than the close review")
        return self


class Opening(_Model):
    wrong_among_eligible: Literal[0]
    decision_logged: Literal[True]


class Sampling(_Model):
    full_review_months: int = Field(ge=1)
    share: float = Field(gt=0, le=1)
    minimum: int = Field(ge=1)
    on_error: Literal["close_and_review_month"]


class Approval(_Model):
    decisions: list[Literal["approve", "amend", "return"]]
    reason_required: list[Literal["approve", "amend", "return"]]
    bulk_approval: Literal[False]


class Role(_Model):
    may: list[str] = Field(min_length=1)


class Roles(_Model):
    configurer: Role
    approver: Role
    program: Role
    separated: list[tuple[str, str]] = Field(min_length=1)
    disclosure: str

    @model_validator(mode="after")
    def _separate(self) -> Roles:
        for a, b in self.separated:
            shared = set(getattr(self, a).may) & set(getattr(self, b).may)
            if shared:
                raise ValueError(f"{a} and {b} must not share a right: {sorted(shared)}")
        return self


class Policy(_Model):
    selection: Selection
    routes: Routes
    opening: Opening
    sampling: Sampling
    approval: Approval
    roles: Roles


# --------------------------------------------------------------------------- agent


class Price(_Model):
    input: float = Field(gt=0)
    output: float = Field(gt=0)
    cache_read: float = Field(gt=0)
    cache_write: float = Field(gt=0)


class Agent(_Model):
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"]
    max_tokens: int = Field(gt=0)
    max_turns: int = Field(gt=0)
    retries_after_failed_check: int = Field(ge=0)
    known_days_after_month_end: int = Field(ge=0, le=31)
    spending_limit_usd: float = Field(ge=0)
    prices_usd_per_million_tokens: dict[str, Price]

    @model_validator(mode="after")
    def _priced(self) -> Agent:
        if not {self.model, "other"} <= set(self.prices_usd_per_million_tokens):
            raise ValueError(f"prices are needed for {self.model} and for other")
        return self


# --------------------------------------------------------------------------- test


class CaseSet(_Model):
    one_cause: int
    two_causes: int
    conflict: int
    distraction: int
    outside: int
    missing: int
    each_cause_at_least: int = Field(ge=0)


class Repeats(_Model):
    cases: int = Field(ge=1)
    runs: int = Field(ge=2)


class Evaluation(_Model):
    seed: int
    main_cause_share: float = Field(gt=0, lt=1)
    false_claim_share: float = Field(gt=0, lt=1)
    sets: dict[Literal["development", "test"], CaseSet]
    repeats: Repeats
    pilot: int = Field(ge=1)


# --------------------------------------------------------------------------- data


class WorldUnit(_Model):
    net_sales: int = Field(gt=0)
    area_m2: int = Field(ge=0)
    staff: float
    rent: float
    marketing: float
    freight: float
    other: float
    shrinkage: float


class Group(_Model):
    label: str
    share: float = Field(gt=0, lt=1)
    prices: tuple[float, float]
    cost: float = Field(gt=0, lt=1)
    supplier: str
    christmas: float


class WorldSet(_Model):
    """One set of data: its seed and how often evidence is missing, does not fit, or the cause is not on the map."""

    seed: int
    use: Literal["demonstration", "development", "test"]
    missing: float = 0.09
    conflict: float = 0.09
    outside: float = 0.08


class World(_Model):
    """The assumptions behind the synthetic data."""

    worlds: dict[str, WorldSet]
    store_names: list[str]
    units: dict[str, WorldUnit]
    cost_of_goods: float
    head_office: int
    month_index: list[float] = Field(min_length=12, max_length=12)
    weekday_store: list[float] = Field(min_length=7, max_length=7)
    weekday_webshop: list[float] = Field(min_length=7, max_length=7)
    special_days: dict[str, Any]
    change_2026: dict[str, float]
    groups: dict[str, Group]
    products_per_group: int = Field(gt=0)
    suppliers: dict[str, str]
    carrier: str
    energy_supplier: str
    agency: str
    promotions: dict[str, Any]
    returns: dict[str, float]
    pieces_per_receipt: float
    staff: dict[str, Any]
    energy: dict[str, Any]
    freight: dict[str, dict[int, float]]
    rent_step_2026: float
    marketing: dict[str, Any]
    other_costs: dict[str, Any]
    head_office_costs: dict[str, Any]
    noise: dict[str, float]


class UnitCodes(_Model):
    ledger: str
    till: str | None
    warehouse: str | None
    roster: str | None
    documents: str
    budget: str


class LedgerAccount(_Model):
    label: str
    account: str


class Mapping(_Model):
    """How each source system names the same unit and account."""

    units: dict[str, UnitCodes]
    ledger_accounts: dict[str, LedgerAccount]
    budget_lines: dict[str, str]
    formats: dict[str, dict[str, str]]


# --------------------------------------------------------------------------- everything


class Config(_Model):
    company: CompanyFile
    causes: list[Cause]
    policy: Policy
    agent: Agent
    world: World
    mapping: Mapping
    evaluation: Evaluation

    @property
    def cause(self) -> dict[str, Cause]:
        return {c.key: c for c in self.causes}

    def system_of(self, evidence: str) -> str:
        return self.company.evidence[evidence].system

    @model_validator(mode="after")
    def _references(self) -> Config:
        errors = cross_check(self)
        if errors:
            raise ValueError("; ".join(errors))
        return self


def cross_check(cfg: Config) -> list[str]:
    """References between the files, and rules that need more than one file."""
    c, errors = cfg.company, []
    if c.company.reference_year != c.company.fiscal_year - 1:
        errors.append("reference_year must be the year before fiscal_year")
    errors += [f"demo month {m} is outside the fiscal year" for m in c.company.demo_months
               if not m.startswith(f"{c.company.fiscal_year}-")]
    errors += [f"evidence {k}: unknown system {e.system}" for k, e in c.evidence.items()
               if e.system not in c.systems]

    keys = [x.key for x in cfg.causes]
    if len(set(keys)) != len(keys) or len({x.id for x in cfg.causes}) != len(keys):
        errors.append("cause ids and keys must be unique")
    for x in cfg.causes:
        unknown = [e for e in x.proof + x.support if e not in c.evidence]
        errors += [f"{x.id}: unknown evidence {e}" for e in unknown]
        errors += [f"{x.id}: unknown account {e.account}" for e in x.effects
                   if e.account != ANY_ACCOUNT and e.account not in c.accounts]
        errors += [f"{x.id}: unknown similar cause {k}" for k in x.similar if k not in keys or k == x.key]
        if not unknown and not ({cfg.system_of(e) for e in x.support} - {cfg.system_of(e) for e in x.proof}):
            errors.append(f"{x.id}: the supporting evidence must come from another system than the proof")
        if any(e.account == ANY_ACCOUNT for e in x.effects) and not x.correction:
            errors.append(f"{x.id}: only a correction may concern every account")
    return errors + _check_data(cfg)


def _check_data(cfg: Config) -> list[str]:
    c, w, m, errors = cfg.company, cfg.world, cfg.mapping, []
    stores = sum(u.count for u in c.units.values() if u.kind == "store")
    if len(set(w.store_names)) != stores:
        errors.append(f"{stores} different store names are needed")
    if set(w.units) != set(c.units):
        errors.append("world.yaml and company.yaml must have the same kinds of unit")
    elif sum(w.units[k].net_sales * u.count for k, u in c.units.items()) != c.company.target_net_sales:
        errors.append("the net sales of the units must add up to target_net_sales")
    if abs(sum(g.share for g in w.groups.values()) - 1) > 1e-9:
        errors.append("the shares of the product groups must add up to 1")
    errors += [f"group {k}: unknown supplier {g.supplier}" for k, g in w.groups.items()
               if g.supplier not in w.suppliers]
    if [m.units[k].documents for k in m.units][:stores] != w.store_names:
        errors.append("mapping.yaml must list the stores in the order of world.yaml")
    for system in ("ledger", "till", "warehouse", "roster", "documents", "budget"):
        codes = [v for u in m.units.values() if (v := getattr(u, system)) is not None]
        if len(set(codes)) != len(codes):
            errors.append(f"mapping.yaml: a {system} code is used twice")
    for name, targets in (("ledger_accounts", {a.account for a in m.ledger_accounts.values()}),
                          ("budget_lines", set(m.budget_lines.values()))):
        if targets != set(c.accounts):
            errors.append(f"mapping.yaml: {name} must cover exactly the accounts of company.yaml")
    return errors


def _read(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_config(root: Path | None = None) -> Config:
    folder = (root or ROOT) / "config"
    return Config(
        company=CompanyFile(**_read(folder / "company.yaml")),
        causes=CausesFile(**_read(folder / "causes.yaml")).causes,
        policy=Policy(**_read(folder / "policy.yaml")),
        agent=Agent(**_read(folder / "agent.yaml")),
        world=World(**_read(folder / "world.yaml")),
        mapping=Mapping(**_read(folder / "mapping.yaml")),
        evaluation=Evaluation(**_read(folder / "evaluation.yaml")),
    )
