"""Short business documents, written from templates.

Three kinds: the standing documents of a year (leases, contracts, plans, invoices), the documents
that belong to an event, and everyday notes that explain nothing. Senders are functions, never
people. Document numbers are given at the end, in order of date, so that they reveal nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .inject import FIRST, Event
from .world import HEAT, Invoice, World


@dataclass
class Document:
    type: str
    unit: int | None            # None: concerns the whole company
    date: pd.Timestamp
    sender: str
    title: str
    body: str
    event: str | None = None    # only for the hidden answers
    invoice: Invoice | None = None
    id: str = ""


EVERYDAY = [
    ("Shop window", "The shop window was changed to the new season today. The old display material went back to the warehouse."),
    ("Lift", "The goods lift stood still this morning. It was repaired before noon. Sales were not affected."),
    ("Training", "Two colleagues took part in the till training. The shifts were covered by the team."),
    ("Fire drill", "The yearly fire drill took place before opening time. No remarks."),
    ("Shelf labels", "New shelf labels arrived and were put up after closing time."),
    ("Customer survey", "The customer survey forms were sent to head office. Most comments were about the opening hours."),
    ("Bicycle stands", "The town wants to put up new bicycle stands near the entrance next year. There is no date yet."),
    ("Neighbour", "The shop next door is looking for a new tenant. So far there is no news about who will move in."),
    ("Lamp", "Three lamps in the stock room were replaced."),
    ("Delivery time", "The morning delivery now comes thirty minutes later. This works well for the team."),
    ("Local paper", "The local paper wrote a friendly article about our gift wrapping service."),
    ("Parking", "The car park behind the store will be repainted on a Sunday. The store is closed on that day."),
]


def long_date(d: pd.Timestamp) -> str:
    return f"{d.day} {d:%B %Y}"


def pct(x: float) -> str:
    return f"{abs(x) * 100:.1f}%".replace(".0%", "%")


def euro(c: int) -> str:
    return f"EUR {c / 100:,.2f}"


class Writer:
    def __init__(self, world: World, events: list[Event]) -> None:
        self.x, self.events = world, events
        self.rng = world.streams.get("documents")
        self.docs: list[Document] = []

    def d(self, day: int, shift: int = 0) -> pd.Timestamp:
        return self.x.days[min(max(day + shift, 0), len(self.x.days) - 1)]

    def one(self, *options: str) -> str:
        return str(self.rng.choice(options))

    def add(self, type_: str, unit: int | None, date: pd.Timestamp, sender: str, title: str, body: str, event: str | None = None,
            invoice: Invoice | None = None) -> None:
        self.docs.append(Document(type_, unit, date, sender, title, body, event, invoice))

    def labels(self, groups: list[int]) -> str:
        names = [self.x.w.groups[self.x.groups[g]].label.lower() for g in groups]
        return names[0] if len(names) == 1 else "all product groups" if len(names) == self.x.ng else ", ".join(names[:-1]) + " and " + names[-1]

    # ------------------------------------------------------------------ standing documents

    def standing(self) -> None:
        x, w, ts = self.x, self.x.w, pd.Timestamp
        for i, u in enumerate(x.units):
            if u.kind != "store":
                continue
            rent = next(v for v in x.invoice_plan if (v.unit, v.tag, v.service) == (i, "rent", FIRST))
            self.add("lease", i, ts("2024-12-10"), "Landlord", f"Lease contract, {u.name}, extract",
                     f"Sales area {u.area:,} m2. The rent is paid monthly. Agreed rent from 1 January 2026: {euro(rent.amount)} a month. "
                     "Index clause: the landlord may adjust the rent to the consumer price index. The notice is given in writing and names the date from which the new rent is due.")
        for year in (2025, 2026):
            el, heat = (w.energy[k]["price"][year] for k in ("electricity", "heat"))
            self.add("energy_contract", None, ts(f"{year - 1}-11-28"), w.energy_supplier, f"Energy contract {year}",
                     f"Prices from 1 January {year} for all stores: electricity EUR {el:.3f} per kWh, heating EUR {heat:.3f} per kWh. "
                     "The electricity price can be adjusted during the year with one month's notice.")
            out, back = (w.freight[k][year] for k in ("parcel", "return_parcel"))
            self.add("carrier_notice", None, ts(f"{year - 1}-12-02"), w.carrier, f"Price list {year}",
                     f"Prices from 1 January {year}: EUR {out:.2f} for a parcel sent, EUR {back:.2f} for a parcel returned.")
            self.add("pay_notice", None, ts(f"{year - 1}-12-05"), "Human resources", f"Pay rates {year}",
                     f"The average cost per paid hour is EUR {w.staff['hourly_cost'][year]:.2f} from 1 January {year}, including social contributions. "
                     f"Overtime is paid at {w.staff['overtime_premium']:.0%} of the normal rate.")
            lines = []
            for p in w.promotions["plan"]:
                s = x.promo_days(p["start"], p["days"], year)
                lines.append(f"- {p['name']}: {long_date(self.d(s.start))} to {long_date(self.d(s.stop - 1))}, {pct(p['discount'])} off, "
                             f"{self.labels([x.groups.index(g) for g in p['groups']])}")
            self.add("promotion_plan", None, ts(f"{year - 1}-11-20"), "Marketing", f"Promotion plan {year}", "Planned for all stores and the webshop:\n" + "\n".join(lines))
            months = ", ".join(ts(year, m, 1).strftime("%B") for m in w.marketing["campaign_months"])
            self.add("campaign_plan", None, ts(f"{year - 1}-11-21"), "Marketing", f"Campaign plan {year}",
                     f"Every store has leaflets each month, and the webshop has online advertising. Shared campaigns run in these months: {months}.")
        for s, name in w.suppliers.items():
            groups = [g for g in range(x.ng) if x.supplier_of[g] == s]
            self.add("supplier_letter", None, ts("2025-11-14"), name, "Prices 2026",
                     f"As agreed in our yearly talks, our prices for {self.labels(groups)} rise by {pct(w.change_2026['purchase_price'] - 1)} from 1 January 2026.")
        self.add("supplier_letter", None, ts("2026-05-19"), w.suppliers["B"], "New order portal", "From June you can place orders in our new portal. Prices and delivery times stay the same.")
        self.add("carrier_notice", None, ts("2026-03-10"), w.carrier, "Collection times", "The driver will collect your parcels at 17:00 instead of 16:30. Nothing else changes.")
        self.add("pay_notice", None, ts("2026-04-22"), "Human resources", "Holiday allowance", "The holiday allowance is paid in May. It is part of the average cost per hour.")

    def everyday(self) -> None:
        stores = [i for i, u in enumerate(self.x.units) if u.kind == "store"]
        for m in range(24):
            for _ in range(int(self.rng.integers(5, 9))):
                title, body = EVERYDAY[int(self.rng.integers(0, len(EVERYDAY)))]
                day = int(self.x.starts[m] + self.rng.integers(0, 28))
                self.add("store_note", int(self.rng.choice(stores)), self.d(day), "Store manager", title, body)

    def invoice_documents(self) -> None:
        x = self.x
        for inv in x.all_invoices():
            if not inv.document:
                continue
            start = pd.Timestamp(2025 + inv.service // 12, inv.service % 12 + 1, 1)
            end = start + pd.offsets.MonthEnd(0)
            sent = end - pd.Timedelta(days=3) if inv.booked <= inv.service else end + pd.Timedelta(days=int(9 + inv.unit % 8))
            kind = {"electricity": "energy_invoice", "heat": "energy_invoice", "agency": "agency_invoice"}.get(inv.tag, "supplier_invoice")
            i, m, detail = inv.unit, inv.service, ""
            if inv.tag in ("electricity", "heat"):
                k = int(inv.tag == "heat")
                detail = f" Consumption: {int(x.kwh[i, k, m]):,} kWh at EUR {x.energy_price[k, m] / 100:.3f}."
            elif inv.tag in ("parcels", "return_parcels"):
                k = int(inv.tag == "return_parcels")
                n = x.by_month(x.return_parcels if k else x.parcels)[i, m]
                detail = f" {int(n):,} parcels at EUR {x.parcel_price[k, m] / 100:.2f}."
            elif inv.tag == "agency":
                detail = f" {x.by_month(x.agency)[i, m]:,.1f} hours at EUR {x.w.staff['agency_hourly_price']:.2f}."
            self.add(kind, inv.unit, sent, inv.vendor, f"Invoice: {inv.text}",
                     f"{inv.text} for {x.unit_names[inv.unit]}. Service period: {long_date(start)} to {long_date(end)}.{detail} Amount without VAT: {euro(inv.amount)}.", invoice=inv)

    # ------------------------------------------------------------------ documents of an event

    def of_event(self, e: Event) -> None:
        if e.evidence == "missing":
            return
        write = getattr(self, f"_{e.cause}", None)
        if write:
            write(e)

    def note(self, e: Event, day: int, title: str, body: str) -> None:
        self.add("store_note", e.units[0], self.d(day), "Store manager", title, body, e.id)

    def _dates(self, e: Event) -> tuple[pd.Timestamp, pd.Timestamp, int]:
        """The dates in the document. In a conflict they lie well before the change in the figures."""
        shift = -int(self.rng.integers(38, 50)) if e.evidence == "conflict" else 0
        return self.d(e.start, shift), self.d(e.end, shift), e.start + shift

    def _store_closure(self, e: Event) -> None:
        why, a, b = e.facts["why"], long_date(self.d(e.start)), long_date(self.d(e.end))
        if e.facts["shorter"]:
            text = f"Because of {why} we open later and close earlier from {a} to {b}. The team is paid as usual."
        elif e.start == e.end:
            text = f"The store stayed closed on {a} because of {why}. The team was paid as usual."
        else:
            text = f"The store stays closed from {a} to {b} because of {why}. The team is paid as usual."
        self.note(e, e.start, self.one("Opening hours", "Closed", "Message to head office"), text)

    def _street_works(self, e: Event) -> None:
        a, b, day = self._dates(e)
        self.note(e, day + 2, self.one("Works", "Street in front of the store", "Access to the store"), self.one(
            f"The town is renewing the pipes in our street. The road and half of the pavement are closed from {long_date(a)} to {long_date(b)}. Fewer people walk past.",
            f"Since {long_date(a)} there is a building site right in front of our entrance. According to the town it will be gone after {long_date(b)}.",
            f"The square outside is being paved again, {long_date(a)} to {long_date(b)}. Customers have to walk around the fence to reach us."))

    def _competitor_opening(self, e: Event) -> None:
        a, _, day = self._dates(e)
        self.note(e, day + 3, self.one("New shop nearby", "Neighbourhood", "Market news"), self.one(
            f"A large home store opened two streets away on {long_date(a)}. It advertises heavily.",
            f"The new furniture and decoration market at the ring road opened on {long_date(a)}. Several regular customers told us that they went there.",
            f"Since {long_date(a)} there is another home-goods shop in the same shopping street, with opening offers."))

    def _transport_strike(self, e: Event) -> None:
        self.note(e, e.start + 1, "Trams", f"The tram drivers are on strike from {long_date(self.d(e.start))} to {long_date(self.d(e.end))}. Many customers come to us by tram.")

    def _street_festival(self, e: Event) -> None:
        self.note(e, e.start + 1, "Festival", f"The anniversary festival of the town takes place around our store from {long_date(self.d(e.start))} to {long_date(self.d(e.end))}. It is much busier than usual.")

    def _large_order(self, e: Event) -> None:
        self.note(e, e.start + 1, "Order from a hotel", f"On {long_date(self.d(e.start))} a hotel bought towels, tableware and kitchen goods for all its rooms. This was a single order.")

    def _new_levy(self, e: Event) -> None:
        self.note(e, e.start + 4, "Town levy", "The town now charges shops a levy for packaging waste and street cleaning. The first invoice has arrived.")

    def _stock_loss(self, e: Event) -> None:
        g = self.labels([e.facts["group"]])
        text = f"Water came through the ceiling of the stock room. Part of the stock ({g}) can no longer be sold and was written off." if e.facts["water"] \
            else f"At the stock count many pieces were missing compared with the system ({g}). We have counted twice."
        self.note(e, e.start + 1, self.one("Stock room", "Stock count"), text)

    def _promotion_change(self, e: Event) -> None:
        f, what = e.facts, self.labels(e.facts["groups"])
        if e.scope == "one_unit":
            a, b, day = self._dates(e)
            name = self.x.unit_names[e.units[0]]
            self.add("promotion_plan", e.units[0], self.d(day, -9), "Marketing", f"Store promotion, {name}",
                     f"In addition to the yearly plan: {pct(f['discount'])} off {what} at {name} from {long_date(a)} to {long_date(b)}. This promotion was not in the budget.", e.id)
            return
        span = {k: f"{long_date(self.d(f[k][0]))} to {long_date(self.d(f[k][1]))}" for k in ("old", "new") if f[k]}
        text = {"moved": f"The promotion \"{f['name']}\" ({pct(f['discount'])} off {what}) moves in all stores. Old dates: {span.get('old')}. New dates: {span.get('new')}.",
                "cancelled": f"The promotion \"{f['name']}\" planned for {span.get('old')} ({what}) is cancelled in all stores.",
                "added": f"New promotion \"{f['name']}\" in all stores: {pct(f['discount'])} off {what}, {span.get('new')}. It is not in the yearly plan."}[f["kind"]]
        self.add("promotion_plan", None, self.d((f["old"] or f["new"])[0], -12), "Marketing", "Change of the promotion plan", text + " The webshop is not affected.", e.id)

    def _campaign_change(self, e: Event) -> None:
        f = e.facts
        if e.scope == "one_unit":
            amount = f["amount"] // (3 if e.evidence == "conflict" else 1) // 100 * 100
            name, month = self.x.unit_names[e.units[0]], f"{self.d(e.start):%B %Y}"
            text = f"The online advertising of the webshop is cut by {euro(amount)} in {month}." if f["kind"] == "reduced" \
                else f"Extra advertising for {name} in {month}, budget {euro(amount)}. It is not in the campaign plan of the year."
            self.add("campaign_plan", e.units[0], self.d(e.start, -8), "Marketing", "Change of the campaign plan", text, e.id)
            return
        month = [f"{pd.Timestamp(2026, k + 1, 1):%B}" if k is not None else "" for k in (f["from"], f["to"])]
        text = f"The shared campaign of the stores moves from {month[0]} to {month[1]}." if f["kind"] == "moved" else f"The shared campaign of the stores in {month[0]} is cancelled."
        self.add("campaign_plan", None, self.d(e.start, -15), "Marketing", "Change of the campaign plan", text + " The monthly leaflets stay as planned.", e.id)

    def _energy_use(self, e: Event) -> None:
        f = e.facts
        if e.scope == "all_stores":
            word = ("unusually cold", "ran longer than in a normal year") if f["kind"] == "cold" else ("unusually mild", "was off on many days")
            for u in sorted(int(k) for k in self.rng.choice(e.units, size=4, replace=False)):
                self.add("store_note", u, self.d(e.end, -int(self.rng.integers(1, 6))), "Store manager", self.one("Heating", "Weather"),
                         f"{self.d(e.start):%B} was {word[0]} here. The heating {word[1]}.", e.id)
            return
        a, _, day = self._dates(e)
        text = f"The control of the heating is broken. It has been running day and night since {long_date(a)}. The technician waits for a part." if f["carrier"] == HEAT \
            else f"The air conditioning cannot be switched off. It has been running day and night since {long_date(a)}. The technician waits for a part."
        self.note(e, day + 5, self.one("Technical fault", "Building"), text)

    def _supplier_price(self, e: Event) -> None:
        f = e.facts
        groups = [g for g in range(self.x.ng) if self.x.supplier_of[g] == f["supplier"]]
        self.add("supplier_letter", None, self.d(e.start, -int(self.rng.integers(24, 40))), self.x.w.suppliers[f["supplier"]], "Price adjustment",
                 f"Raw materials and energy have become much more expensive. We therefore raise our prices for {self.labels(groups)} by {pct(f['rate'])} for all deliveries from {long_date(self.d(e.start))}.", e.id)

    def _pay_rise(self, e: Event) -> None:
        self.add("pay_notice", None, self.d(e.start, -20), "Human resources", "New collective agreement",
                 f"Under the new collective agreement, pay in all stores and in the webshop rises by {pct(e.facts['rate'])} from {long_date(self.d(e.start))}.", e.id)

    def _carrier_price(self, e: Event) -> None:
        self.add("carrier_notice", None, self.d(e.start, -28), self.x.w.carrier, "Price adjustment",
                 f"From {long_date(self.d(e.start))} our prices for parcels sent and returned rise by {pct(e.facts['rate'])}.", e.id)

    def _rent_indexation(self, e: Event) -> None:
        for u in e.units:
            self.add("lease", u, self.d(e.start, -35), "Landlord", f"Index adjustment, {self.x.unit_names[u]}",
                     f"Under the index clause of the lease, the monthly rent rises by {pct(e.facts['rate'])} from {long_date(self.d(e.start))}.", e.id)

    def _energy_price(self, e: Event) -> None:
        m = int(self.x.month[e.start])
        self.add("energy_contract", None, self.d(e.start, -31), self.x.w.energy_supplier, "New electricity price",
                 f"The electricity price for all stores changes from {long_date(self.d(e.start))} to EUR {self.x.energy_price[0, m] / 100:.3f} per kWh. The price of heating does not change.", e.id)

    # ------------------------------------------------------------------ all together

    def write(self) -> list[Document]:
        self.standing()
        self.everyday()
        self.invoice_documents()
        for e in self.events:
            self.of_event(e)
        shuffle = self.rng.random(len(self.docs))
        order = sorted(range(len(self.docs)), key=lambda k: (self.docs[k].date, shuffle[k]))
        self.docs = [self.docs[k] for k in order]
        for n, doc in enumerate(self.docs, 1):
            doc.id = f"D{n:05d}"
        return self.docs


def write_documents(world: World, events: list[Event]) -> list[Document]:
    return Writer(world, events).write()


def invoice_number(doc: Document) -> str:
    return f"INV-{doc.id[1:]}"


def text_quality(docs: list[Document]) -> list[str]:
    """Placeholders that were not filled."""
    return [d.id for d in docs if "None" in d.body or "{" in d.body or not d.body.strip() or "nan" in d.body.split()]


__all__ = ["Document", "invoice_number", "text_quality", "write_documents"]
