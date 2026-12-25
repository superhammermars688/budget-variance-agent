"""The normal world: two years of a home-goods chain in which nothing special happens.

The state of the world is a set of arrays (pieces sold, purchase prices, hours, kWh, parcels,
invoices). Every amount in the ledger follows from them, in whole cents. The budget is what a
careful planner would expect for 2026; the actual figures add a small random variation. Causes are
added later, in `inject.py`, by changing the same arrays.

Array axes: U units, P products, G product groups, D days, M months (0-23, 12 = January 2026).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams

ELECTRICITY, HEAT = 0, 1


@dataclass(frozen=True)
class Unit:
    id: str
    name: str
    size: str
    kind: str          # store, webshop or head_office
    net_sales: int
    area: int


@dataclass
class Invoice:
    """A supplier invoice, or the head-office payroll run (`document` False)."""

    unit: int
    gl: str
    vendor: str
    service: int       # month of the service
    amount: int        # cents
    text: str
    tag: str           # what it is for, used to find it again
    booked: int = -1   # month of the booking, normally the service month
    booked_gl: str = ""
    document: bool = True
    planned: bool = True

    def __post_init__(self) -> None:
        self.booked = self.service if self.booked < 0 else self.booked
        self.booked_gl = self.booked_gl or self.gl


@dataclass
class Plan:
    """What the budget expects for 2026, by month."""

    pieces: np.ndarray      # U, G, 12
    sales: np.ndarray       # U, G, 12, cents, before returns
    returned: np.ndarray    # U, G, 12, cents
    goods: np.ndarray       # U, G, 12, cents, after returns
    hours: np.ndarray       # U, 12
    amounts: np.ndarray     # units and head office, accounts, 12, cents


def cents(x: np.ndarray | float) -> np.ndarray:
    return np.rint(np.asarray(x, dtype=float)).astype(np.int64)


class World:
    def __init__(self, cfg: Config, seed: int) -> None:
        self.cfg, self.w, self.streams = cfg, cfg.world, Streams(seed)
        self.accounts = list(cfg.company.accounts)
        self.a = {k: i for i, k in enumerate(self.accounts)}
        self.gl_account = {k: v.account for k, v in cfg.mapping.ledger_accounts.items()}
        self._calendar()
        self._units()
        self._products()
        self._demand()
        self._staff()
        self._stock_counts()
        self._energy_and_freight()
        self._invoices()
        self.plan = self.make_plan()
        self.budget = self.plan.amounts.copy()        # as entered in the budget file

    # ------------------------------------------------------------------ frame

    def _calendar(self) -> None:
        self.days = pd.date_range("2025-01-01", "2026-12-31")
        self.month = ((self.days.year - 2025) * 12 + self.days.month - 1).to_numpy()
        self.starts = np.searchsorted(self.month, np.arange(24))
        self.year = (self.month // 12).astype(int)
        self.weekday = self.days.day_of_week.to_numpy()

    def month_name(self, m: int) -> str:
        return f"{2025 + m // 12}-{m % 12 + 1:02d}"

    def by_month(self, x: np.ndarray) -> np.ndarray:
        """Sum over the last axis (days) into months."""
        return np.add.reduceat(x, self.starts, axis=-1)

    def day(self, date: str) -> int:
        return int(self.days.get_loc(pd.Timestamp(date)))

    def holidays(self, year: int, copied: bool = False) -> dict[str, pd.Timestamp]:
        """Movable holidays. `copied`: the dates of last year written into this year."""
        source = year - 1 if copied else year
        easter = pd.Timestamp(self.w.special_days["easter_sunday"][source])
        dates = {"Easter Sunday": easter, "Good Friday": easter - pd.Timedelta(days=2),
                 "Easter Monday": easter + pd.Timedelta(days=1),
                 "Ascension Day": easter + pd.Timedelta(days=39),
                 "Whit Monday": easter + pd.Timedelta(days=50)}
        return {k: d.replace(year=year) for k, d in dates.items()}

    def day_weights(self, copied: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Relative sales of every day for stores and webshop, and whether the stores are open."""
        w, sp = self.w, self.w.special_days
        length = np.bincount(self.month)[self.month]
        base = np.array(w.month_index)[self.month % 12] / length
        store = base * np.array(w.weekday_store)[self.weekday]
        web = base * np.array(w.weekday_webshop)[self.weekday]
        is_open = self.weekday != 6
        for md in sp["closed"]:
            is_open &= self.days.strftime("%m-%d") != md
        for year in (2025, 2026):
            h = self.holidays(year, copied and year == 2026)
            for name in ("Good Friday", "Easter Monday", "Ascension Day", "Whit Monday"):
                is_open &= self.days != h[name]
            before = (h["Easter Sunday"] - self.days).days
            store = np.where((before > 0) & (before <= sp["easter_season"]["days"]),
                             store * sp["easter_season"]["factor"], store)
        return store * is_open, web, np.asarray(is_open)

    def _units(self) -> None:
        self.units: list[Unit] = []
        names = iter(self.w.store_names)
        for size, u in self.cfg.company.units.items():
            for _ in range(u.count):
                store = u.kind == "store"
                uid = f"S{len(self.units) + 1:02d}" if store else "WEB"
                self.units.append(Unit(uid, next(names) if store else u.label, size, u.kind,
                                       self.w.units[size].net_sales, self.w.units[size].area_m2))
        self.nu = len(self.units)
        self.web = self.nu - 1
        self.hq = self.nu                       # index of head office in tables with 26 units
        self.unit_ids = [u.id for u in self.units] + ["HQ"]
        self.unit_names = [u.name for u in self.units] + ["Head office"]
        self.target = np.array([u.net_sales * 100 for u in self.units], dtype=float)

    def share(self, name: str) -> np.ndarray:
        return np.array([getattr(self.w.units[u.size], name) for u in self.units])

    def _products(self) -> None:
        w, rng = self.w, self.streams.get("products")
        n = w.products_per_group
        self.groups = list(w.groups)
        self.ng, self.np = len(self.groups), len(self.groups) * n
        self.group_of = np.repeat(np.arange(self.ng), n)
        self.articles = [f"{g[:3].upper()}-{k + 1:02d}" for g in self.groups for k in range(n)]
        self.article_names = [f"{w.groups[g].label} {k + 1}" for g in self.groups for k in range(n)]
        self.supplier_of = [w.groups[g].supplier for g in self.groups]
        price = np.concatenate([np.geomspace(*w.groups[g].prices, n) for g in self.groups])
        price25 = np.rint(price * 10) * 10                               # whole ten cents
        price26 = np.rint(price25 * w.change_2026["price"] / 10) * 10
        self.list_price = np.stack([price25, price26], axis=1).astype(np.int64)      # P, year
        rel = np.repeat([w.groups[g].cost for g in self.groups], n)
        self._cost = price25 * rel * rng.uniform(0.95, 1.05, self.np)
        self.value_share = rng.dirichlet(np.full(n, 12.0), size=self.ng).ravel()
        self.tilt = np.exp(rng.normal(0, 0.06, (self.nu, self.ng)))      # stores differ a little

    # ------------------------------------------------------------------ demand

    def promo_days(self, start: str, days: int, year: int) -> slice:
        d = self.day(f"{year}-{start}")
        return slice(d, d + days)

    def _demand(self) -> None:
        w, nd = self.w, len(self.days)
        self.discount = np.zeros((self.nu, self.ng, nd))
        for year in (2025, 2026):
            for p in w.promotions["plan"]:
                for g in p["groups"]:
                    self.discount[:, self.groups.index(g), self.promo_days(p["start"], p["days"], year)] = p["discount"]
        self.uplift = w.promotions["uplift_per_point"]
        self.return_rate = np.array([w.returns[u.kind] for u in self.units])
        self.demand = self._expected_pieces(copied=False)                # U, P, D, expected pieces
        # purchase prices so that the stores reach the planned cost of goods
        cost = np.stack([self._cost, self._cost * w.change_2026["purchase_price"]], axis=1)
        net = self._value(self.demand, self.unit_price()) * (1 - self.return_rate[:, None])
        goods = np.einsum("upd,pd->ud", self.demand, cost[:, self.year]) * (1 - self.return_rate[:, None])
        y26 = self.year == 1
        k = w.cost_of_goods * net[:self.web, y26].sum() / goods[:self.web, y26].sum()
        self.purchase = cents(cost * k)[:, self.year]                    # P, D, cents
        self.purchase_plan = self.purchase.copy()

        rng, n = self.streams.get("sales"), w.noise
        def unit_mean(sd: float, size: tuple[int, ...]) -> np.ndarray:
            return np.exp(rng.normal(-sd * sd / 2, sd, size))
        actual = self.demand * unit_mean(n["store_month"], (self.nu, 24))[:, self.month][:, None, :]
        actual *= unit_mean(n["day"], (self.nu, nd))[:, None, :]
        actual *= unit_mean(n["product_day"], self.demand.shape)
        self.qty = np.floor(actual + rng.random(actual.shape)).astype(np.int64)
        rate = self.return_rate[:, None, None] * unit_mean(0.1, (self.nu, 1, nd))
        self.ret = np.minimum(np.floor(self.qty * rate + rng.random(self.qty.shape)).astype(np.int64), self.qty)
        self.stock_outs: list[tuple[int, int, int, int]] = []           # unit, product, first and last day
        for m in range(24):                                              # single products, a few days
            for _ in range(8):
                u, p, d = int(rng.integers(0, self.nu)), int(rng.integers(0, self.np)), int(self.starts[m] + rng.integers(0, 25))
                if not any(s[:2] == (u, p) and s[2] <= d + 2 and s[3] >= d for s in self.stock_outs):
                    self.stock_outs.append((u, p, d, d + int(rng.integers(0, 3))))
        for u, p, a, b in self.stock_outs:
            self.qty[u, p, a:b + 1] = self.ret[u, p, a:b + 1] = 0
        self.defects: list[tuple[int, np.ndarray, int, int]] = []        # returns for a defect: unit, products, days
        self.receipt_noise = unit_mean(0.03, (self.nu, nd))
        self.bulk = np.zeros((self.nu, nd), dtype=np.int64)              # pieces in one large order
        store_open = self.day_weights()[2]
        minutes = np.where(self.weekday == 5, 540, 600)
        self.open_minutes = np.tile(np.where(store_open, minutes, 0), (self.nu, 1))
        self.open_minutes[self.web] = 1440

    def _expected_pieces(self, copied: bool) -> np.ndarray:
        w = self.w
        store, web, _ = self.day_weights(copied)
        weights = np.stack([web if u.kind == "webshop" else store for u in self.units])     # U, D
        season = np.ones((self.ng, len(self.days)))
        late = self.month % 12 >= 10
        season[:, late] = np.array([w.groups[g].christmas for g in self.groups])[:, None]
        share = np.array([w.groups[g].share for g in self.groups])[:, None] * season
        share = share / share.sum(axis=0)                                                   # G, D
        value = weights[:, None, :] * (self.tilt[:, :, None] * share[None])                 # U, G, D
        value = value[:, self.group_of, :] * self.value_share[None, :, None]
        pieces = value / self.list_price[:, self.year][None] * (1 + self.uplift * self.discount[:, self.group_of, :])
        if not hasattr(self, "scale"):
            # With the right calendar, 2026 reaches the planned net sales and follows the month index.
            # The index already contains the promotions, so each month is scaled as a whole.
            net = self.by_month(self._value(pieces, self.unit_price()))[:, 12:] * (1 - self.return_rate[:, None])
            index = np.array(w.month_index)
            self.scale = self.target[:, None] * (index / index.sum())[None] / net               # U, 12
        growth = np.where(self.year == 1, 1.0, 1 / (w.change_2026["volume"] * w.change_2026["price"]))
        return pieces * self.scale[:, self.month % 12][:, None, :] * growth[None, None, :]

    def unit_price(self) -> np.ndarray:
        """Price paid per piece after the promotion, whole cents: U, P, D."""
        return np.rint(self.list_price[:, self.year][None] * (1 - self.discount[:, self.group_of, :]))

    @staticmethod
    def _value(pieces: np.ndarray, price: np.ndarray) -> np.ndarray:
        return np.einsum("upd,upd->ud", pieces, price)

    def receipts(self) -> np.ndarray:
        """Number of receipts per unit and day. One large order counts as one receipt."""
        pieces = self.qty.sum(axis=1) - self.bulk
        return cents(pieces / self.w.pieces_per_receipt * self.receipt_noise) + (self.bulk > 0)

    # ------------------------------------------------------------------ staff, stock counts

    def _day_hours(self, copied: bool) -> np.ndarray:
        """Planned hours per unit and day of both years."""
        s, (store, web, is_open) = self.w.staff, self.day_weights(copied)
        out = np.zeros((self.nu, len(self.days)))
        per_hour = s["hourly_cost"][2026] * (1 + s["overtime_share"] * (s["overtime_premium"] - 1))
        for i, u in enumerate(self.units):
            weight, mask = (web, np.ones_like(is_open)) if u.kind == "webshop" else (store, is_open)
            hours = self.target[i] / 100 * self.w.units[u.size].staff / per_hour
            for y in (0, 1):
                d = self.year == y
                shape = mask[d] * (s["fixed_share"] + (1 - s["fixed_share"]) * weight[d] / weight[d & mask].mean())
                out[i, d] = hours * shape / shape.sum()
        return out

    def _staff(self) -> None:
        s, rng, n = self.w.staff, self.streams.get("staff"), self.w.noise
        plan = self._day_hours(copied=False)
        month = np.exp(rng.normal(0, n["hours_month"], (self.nu, 24)))[:, self.month]
        plan = plan * month * np.exp(rng.normal(0, 0.03, plan.shape))
        self.regular = np.rint(plan * (1 - s["overtime_share"]) * 10) / 10          # paid hours
        self.overtime = np.rint(plan * s["overtime_share"] * rng.uniform(0.5, 1.5, plan.shape) * 10) / 10
        self.absence = np.rint(self.regular * s["absence_share"] * rng.uniform(0.2, 1.8, plan.shape) * 10) / 10
        self.agency = np.zeros_like(plan)
        self.not_worked = np.zeros_like(plan)                                       # paid while closed
        self.hourly = np.array([s["hourly_cost"][2025 + m // 12] * 100 for m in range(24)])

    def wages(self) -> tuple[np.ndarray, np.ndarray]:
        premium = self.w.staff["overtime_premium"]
        return (cents(self.by_month(self.regular) * self.hourly),
                cents(self.by_month(self.overtime) * self.hourly * premium))

    def _stock_counts(self) -> None:
        w, rng = self.w, self.streams.get("stock counts")
        share = np.array([w.groups[g].share for g in self.groups])
        first = [0, 365]
        cost = np.stack([np.rint(np.bincount(self.group_of, self.purchase[:, d]) / w.products_per_group)
                         for d in first], axis=1)                                   # G, year
        self.count_cost = cost.astype(np.int64)
        growth = np.array([1 / (w.change_2026["volume"] * w.change_2026["price"]), 1.0])
        index = np.array(w.month_index)
        value = (self.target * self.share("shrinkage"))[:, None, None] * share[None, :, None] / 12
        plan = value * np.concatenate([index * growth[0], index * growth[1]])[None, None, :]
        self.count_plan = plan / self.count_cost[:, [0] * 12 + [1] * 12][None]      # pieces
        noise = np.exp(rng.normal(0, w.noise["stock_count"], (self.nu, 1, 24)))
        self.missing = np.floor(self.count_plan * noise + rng.random(self.count_plan.shape)).astype(np.int64)
        self.book_stock = np.rint(self.count_plan * rng.uniform(28, 45, self.count_plan.shape)).astype(np.int64) + 40

    def stock_losses(self) -> np.ndarray:
        return self.missing * self.count_cost[:, [0] * 12 + [1] * 12][None]         # U, G, M

    # ------------------------------------------------------------------ energy, freight, invoices

    def _energy_and_freight(self) -> None:
        w, rng = self.w, self.streams.get("energy and freight")
        area = np.array([u.area for u in self.units])
        kwh, price = [], []
        for name in ("electricity", "heat"):
            e = w.energy[name]
            month = np.tile(np.array(w.energy[f"{name}_by_month"]), 2)
            kwh.append(area[:, None] * e["kwh_per_m2"] / 12 * month[None])
            price.append([e["price"][2025 + m // 12] * 100 for m in range(24)])
        self.kwh_plan = np.stack(kwh, axis=1)                                       # U, 2, M
        self.energy_price = np.array(price)                                         # 2, M, cents per kWh
        self.energy_price_plan = self.energy_price.copy()
        self.kwh = np.rint(self.kwh_plan * np.exp(rng.normal(0, w.noise["kwh"], self.kwh_plan.shape)))

        self.parcel_price = np.array([[w.freight[k][2025 + m // 12] * 100 for m in range(24)]
                                      for k in ("parcel", "return_parcel")])        # 2, M, cents
        self.parcel_price_plan = self.parcel_price.copy()
        i, y26 = self.web, self.year == 1
        pieces = self.demand[i][:, y26].sum()
        cost = pieces * self.parcel_price[0, 12] + pieces * self.return_rate[i] * self.parcel_price[1, 12]
        self.pieces_per_parcel = cost / (self.target[i] * self.share("freight")[i])
        noise = np.exp(rng.normal(0, w.noise["parcels"], (self.nu, 24)))[:, self.month]
        spread = np.stack([self.day_weights()[0]] * self.nu)
        per_month = spread / self.by_month(spread)[:, self.month]
        plan = (self.target * self.share("freight"))[:, None] / 12 / self.parcel_price[0][self.month][None] * per_month
        self.parcels = np.floor(plan * noise + rng.random(plan.shape)).astype(np.int64)
        self.return_parcels = np.zeros_like(self.parcels)
        self._parcel_draw = rng.random((2, len(self.days)))
        self._parcel_noise = np.exp(rng.normal(0, 0.02, len(self.days)))
        self.ship_web_orders()

    def ship_web_orders(self) -> None:
        """The webshop sends its pieces in parcels, so parcels follow orders and returns."""
        i = self.web
        out = self.qty[i].sum(axis=0) / self.pieces_per_parcel * self._parcel_noise
        back = self.ret[i].sum(axis=0) / self.pieces_per_parcel
        self.parcels[i] = np.floor(out + self._parcel_draw[0]).astype(np.int64)
        self.return_parcels[i] = np.floor(back + self._parcel_draw[1]).astype(np.int64)

    def _planned_invoices(self) -> list[Invoice]:
        """Rent, advertising, other costs and head office as planned, without variation."""
        w, out = self.w, []
        growth = 1 / (w.change_2026["volume"] * w.change_2026["price"])
        mk, oc, hc = w.marketing, w.other_costs, w.head_office_costs
        for m in range(24):
            factor, month = (1.0 if m >= 12 else growth), m % 12 + 1
            for i, u in enumerate(self.units):
                year = self.target[i]
                s = w.units[u.size]
                if s.rent:
                    step = 1.0 if m >= 12 else 1 / w.rent_step_2026
                    out.append(Invoice(i, "6000", "Landlord", m, int(round(year * s.rent / 12 * step, -3)),
                                       "Rent", "rent"))
                ads = year * s.marketing * factor
                what = "Online advertising" if u.kind == "webshop" else "Local leaflets"
                out.append(Invoice(i, "6200", "Brightline Media", m, int(ads * mk["base_share"] / 12), what, "leaflets"))
                if month in mk["campaign_months"]:
                    out.append(Invoice(i, "6200", "Brightline Media", m,
                                       int(ads * (1 - mk["base_share"]) / len(mk["campaign_months"])),
                                       "Campaign share", "campaign"))
                other = year * s.other * factor
                for key, gl, vendor, what in (("cleaning", "6400", "Clearview Cleaning", "Cleaning"),
                                              ("maintenance", "6410", "Allround Maintenance", "Small repairs"),
                                              ("waste", "6420", "City Waste Service", "Waste collection"),
                                              ("it", "6430", "Linkwell Telecom", "Telephone, tills and network")):
                    out.append(Invoice(i, gl, vendor, m, int(other * oc[key] / 12), what, key))
                if month in oc["service_months"]:
                    out.append(Invoice(i, "6410", "Allround Maintenance", m,
                                       int(other * oc["service_share"] / len(oc["service_months"])),
                                       "Half-yearly service of lifts, doors and air conditioning", "service"))
            hq = w.head_office * 100 * factor
            out.append(Invoice(self.hq, "7000", "Payroll", m, int(hq * hc["salaries"] / 12), "Head-office payroll run",
                               "salaries", document=False))
            out.append(Invoice(self.hq, "7010", "Linkwell Telecom", m, int(hq * hc["it"] / 12), "Head-office IT", "hq_it"))
            if month in hc["quarter_months"]:
                n = len(hc["quarter_months"])
                out.append(Invoice(self.hq, "7020", "Stonebridge Audit", m, int(hq * hc["audit_and_legal"] / n),
                                   "Audit and legal advice, quarterly", "audit"))
                out.append(Invoice(self.hq, "7030", "Safe Harbour Insurance", m, int(hq * hc["insurance"] / n),
                                   "Insurance premium, quarterly", "insurance"))
        return out

    def _invoices(self) -> None:
        rng, sd = self.streams.get("invoices"), self.w.noise["invoice"]
        self.invoice_plan = self._planned_invoices()
        self.invoices = self._planned_invoices()
        for inv in self.invoices:
            if inv.tag not in ("rent", "salaries", "insurance"):
                inv.amount = int(round(inv.amount * float(np.exp(rng.normal(0, sd)))))
        self.rebooked: dict[tuple[int, str, int], tuple[int, str]] = {}

    def metered_invoices(self) -> list[Invoice]:
        """Energy, parcels and agency staff: the amount follows from kWh, parcels and hours."""
        out: list[Invoice] = []
        w = self.w
        energy = cents(self.kwh * self.energy_price[None])
        parcels = np.stack([self.by_month(self.parcels), self.by_month(self.return_parcels)], axis=1)
        freight = cents(parcels * self.parcel_price[None])
        agency = cents(self.by_month(self.agency) * w.staff["agency_hourly_price"] * 100)
        kinds = [("6100", w.energy_supplier, "Electricity", "electricity"), ("6110", w.energy_supplier, "Heating", "heat")]
        ship = [("6300", w.carrier, "Parcels sent", "parcels"), ("6310", w.carrier, "Parcels returned", "return_parcels")]
        for i in range(self.nu):
            for m in range(24):
                for k in (0, 1):
                    for table, rows in ((energy, kinds), (freight, ship)):
                        if table[i, k, m]:
                            gl, vendor, text, tag = rows[k]
                            out.append(Invoice(i, gl, vendor, m, int(table[i, k, m]), text, tag))
                if agency[i, m]:
                    out.append(Invoice(i, "5020", w.agency, m, int(agency[i, m]), "Agency staff", "agency"))
        for inv in out:
            if (key := (inv.unit, inv.gl, inv.service)) in self.rebooked:
                inv.booked, inv.booked_gl = self.rebooked[key]
        return out

    # ------------------------------------------------------------------ results

    def all_invoices(self) -> list[Invoice]:
        return self.invoices + self.metered_invoices()

    def ledger_amounts(self) -> np.ndarray:
        """Actual amounts as booked: units and head office, accounts, months. Costs and sales positive."""
        out = np.zeros((self.nu + 1, len(self.accounts), 24), dtype=np.int64)
        sold = self.qty - self.ret
        out[:self.nu, self.a["net_sales"]] = self.by_month(cents(self._value(sold, self.unit_price())))
        out[:self.nu, self.a["cost_of_goods"]] = self.by_month(np.einsum("upd,pd->ud", sold, self.purchase))
        out[:self.nu, self.a["shrinkage"]] = self.stock_losses().sum(axis=1)
        out[:self.nu, self.a["staff"]] = sum(self.wages())
        for inv in self.all_invoices():
            out[inv.unit, self.a[self.gl_account[inv.booked_gl]], inv.booked] += inv.amount
        return out

    def make_plan(self, copied: bool = False) -> Plan:
        """The budget of 2026. `copied`: the holiday dates of 2025 were left in the calendar."""
        w, y26 = self.w, self.year == 1
        pieces = self.demand if not copied else self._expected_pieces(copied=True)
        starts = self.starts[12:] - self.starts[12]

        def months(x: np.ndarray) -> np.ndarray:
            grouped = np.stack([x[:, self.group_of == g].sum(axis=1) for g in range(self.ng)], axis=1)
            return np.add.reduceat(grouped, starts, axis=-1)

        p26 = pieces[:, :, y26]
        price = self.unit_price()[:, :, y26] if not hasattr(self, "_planned_price") else self._planned_price
        self._planned_price = price
        back = self.return_rate[:, None, None]
        sales = months(p26 * price)
        goods = months(p26 * self.purchase_plan[None, :, y26]) * (1 - back)
        hours = np.add.reduceat(self._day_hours(copied)[:, y26], starts, axis=-1)
        amounts = np.zeros((self.nu + 1, len(self.accounts), 12))
        a = self.a
        amounts[:self.nu, a["net_sales"]] = (sales * (1 - back)).sum(axis=1)
        amounts[:self.nu, a["cost_of_goods"]] = goods.sum(axis=1)
        amounts[:self.nu, a["shrinkage"]] = (self.count_plan * self.count_cost[:, [0] * 12 + [1] * 12][None])[:, :, 12:].sum(axis=1)
        s = w.staff
        amounts[:self.nu, a["staff"]] = hours * s["hourly_cost"][2026] * 100 * (1 + s["overtime_share"] * (s["overtime_premium"] - 1))
        amounts[:self.nu, a["energy"]] = (self.kwh_plan * self.energy_price_plan[None])[:, :, 12:].sum(axis=1)
        store = (self.target * self.share("freight"))[:, None] / 12 * np.ones(12)
        amounts[:self.nu, a["freight"]] = store
        web = months(p26)[self.web].sum(axis=0) / self.pieces_per_parcel
        amounts[self.web, a["freight"]] = web * (self.parcel_price_plan[0, 12] + self.return_rate[self.web] * self.parcel_price_plan[1, 12])
        for inv in self.invoice_plan:
            if inv.service >= 12:
                amounts[inv.unit, a[self.gl_account[inv.gl]], inv.service - 12] += inv.amount
        return Plan(months(p26), sales, sales * back, goods, hours, cents(amounts / 1000) * 1000)
