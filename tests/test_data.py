"""The synthetic company: repeatable, plausible, and every hidden cause does what the map allows."""

import re

import numpy as np
import pandas as pd
import pytest

from bva.calc.variance import load_monthly, select
from bva.data.generate import generate
from bva.data.inject import OUTSIDE, Injector
from bva.data.world import World
from bva.db.build import build
from bva.db.connect import fingerprint, read_only, tables

from .conftest import SEED

FILES = ("sources", "analysis", "answers")


def test_same_seed_same_content(cfg, folder, tmp_path):
    for name, seed in (("same", SEED), ("other", SEED + 1)):
        generate(cfg, seed, tmp_path / name)
        build(cfg, tmp_path / name)
    for f in FILES:
        first, same, other = (fingerprint(p / f"{f}.duckdb") for p in (folder, tmp_path / "same", tmp_path / "other"))
        assert first == same
        assert first.keys() == other.keys() and first != other


def test_the_shares_lie_within_public_statistics(db):
    """Ranges of nine countries, Eurostat sbs_ovw_act, NACE 47.59, 2024; see docs/data.md."""
    b = db.analysis("SELECT account, sum(budget)::DOUBLE AS eur FROM monthly GROUP BY account").set_index("account").eur
    share = b / b.net_sales
    assert b.net_sales == pytest.approx(50e6, rel=0.005)          # the budget may have used the wrong holidays
    assert 0.345 < 1 - share.cost_of_goods - share.shrinkage < 0.487
    assert 0.107 < share.staff < 0.206
    assert 0.0276 < 1 - share.drop("net_sales").sum() < 0.2014
    web = db.analysis("SELECT sum(budget) FILTER (unit_id = 'WEB')::DOUBLE / sum(budget)::DOUBLE AS s FROM monthly WHERE account = 'net_sales'").s[0]
    assert 0.071 < web < 0.216                                  # HDE Online-Monitor 2026, p. 23
    kwh = db.analysis("SELECT sum(quantity)::DOUBLE AS n FROM invoice WHERE unit_of_measure = 'kWh' AND description ILIKE '%electricity%' AND service_from < '2026-01-01'").n[0]
    area = db.analysis("SELECT sum(area_m2)::DOUBLE AS n FROM unit").n[0]
    assert kwh / area == pytest.approx(74, rel=0.05)            # EHI 2025, p. 16


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_without_causes_almost_nothing_is_examined(cfg, seed):
    x = World(cfg, seed)
    actual, kinds = x.ledger_amounts(), [u.kind for u in x.units] + ["head_office"]
    rows = [(x.unit_ids[u], kinds[u], a, k, f"2026-{m + 1:02d}", actual[u, k, 12 + m] / 100, x.budget[u, k, m] / 100, actual[u, k, m] / 100)
            for u in range(26) for k, a in enumerate(x.accounts) for m in range(12) if (kinds[u] == "head_office") == (a == "head_office_cost" or a == "head_office")]
    df = pd.DataFrame(rows, columns=["unit_id", "kind", "account", "sort_order", "month", "actual", "budget", "prior_year"])
    df["variance"] = (df.actual - df.budget).round(2)
    assert select(df, cfg.policy.selection).case_id.nunique() <= 5


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_effects_add_up_and_follow_the_map(cfg, seed):
    x = World(cfg, seed)
    injector = Injector(x)
    events = injector.year()
    assert (x.ledger_amounts()[:, :, 12:] - x.budget == injector.normal + sum(e.impact for e in events)).all()
    kinds = [u.kind for u in x.units] + ["head_office"]
    for e in events:
        assert e.impact.any(), f"{e.cause} did nothing"
        for u, a, _ in np.argwhere(e.impact != 0) if e.in_map else []:
            up = e.impact[u, a].sum() > 0 if cfg.cause[e.cause].correction is False else True
            assert cfg.cause[e.cause].correction or cfg.cause[e.cause].allows(x.accounts[a], "up" if up else "down", kinds[u]), (e.cause, x.accounts[a])
    assert len({e.cause for e in events if e.in_map}) >= 20
    assert any(e.cause in OUTSIDE for e in events)


def test_the_answers_explain_the_checked_database(db):
    """Budget + normal variation + every cause = actual, to the cent, after all systems and translations."""
    parts = pd.concat([db.answers(f"SELECT unit_id, account, month, amount::DECIMAL(14,2) AS amount FROM {t}") for t in ("impact", "normal_variation")])
    explained = parts.groupby(["unit_id", "account", "month"]).amount.sum()
    found = db.analysis("SELECT unit_id, account, month, (actual - budget)::DECIMAL(14,2) AS v FROM monthly").set_index(["unit_id", "account", "month"]).v
    assert ((explained.reindex(found.index) - found).abs() < 0.005).all()
    assert (explained.drop(found.index) == 0).all()


def test_enough_cases_a_month(cfg, folder):
    with read_only(folder / "analysis.duckdb") as con:
        items = select(load_monthly(con), cfg.policy.selection)
    a_month = items[items.unit_id != "ALL"].groupby("month").case_id.nunique()
    assert len(a_month) == 12 and a_month.between(4, 15).all()


# ---------------------------------------------------------------------- the evidence is there, or missing on purpose

def one(db, sql, *p):
    return db.analysis(sql, *p).iloc[0, 0]


MONTH = "strftime({0}, '%Y-%m')"


def in_records(db, e, cfg):
    """Does the checked database show the cause, without any document?"""
    unit, m = e.units.split(",")[0], f"{e.first_day:%Y-%m}"
    first, last = e.first_day.date(), e.last_day.date()

    def month_against_others(table, day, column):
        d = db.analysis(f"SELECT {MONTH.format(day)} AS m, sum({column})::DOUBLE AS n FROM {table} WHERE unit_id = ? GROUP BY ALL", unit).set_index("m").n
        return d[m] / d.drop(m).median()
    match e.cause:
        case "store_closure":
            d = db.analysis("SELECT unit_id, sum(open_minutes)::DOUBLE AS n FROM opening_day WHERE unit_id <> 'WEB' AND sale_date BETWEEN ? AND ? GROUP BY ALL", first, last).set_index("unit_id").n
            return d.get(unit, 0) < d.max()
        case "stock_out":
            return one(db, "SELECT count(*) FROM stock_out WHERE unit_id = ? AND first_day = ? AND last_day = ?", unit, first, last) >= 6
        case "calendar_shift":
            return one(db, "SELECT count(*) FROM holiday JOIN budget_holiday USING (holiday) WHERE year(holiday_date) = 2026 AND holiday_date <> planned_date") >= 3
        case "returns_rise":
            return month_against_others("return_day", "return_date", "pieces") > 1.3
        case "stock_loss":
            d = db.analysis("SELECT month, sum(loss_amount)::DOUBLE AS n FROM stock_count WHERE unit_id = ? GROUP BY ALL", unit).set_index("month").n
            return d[m] > 1.5 * d.median()
        case "overtime":
            return month_against_others("hours_day", "work_date", "overtime_hours") > 1.5
        case "agency_staff":
            return one(db, "SELECT sum(agency_hours) > 0 AND count(*) FILTER (absence_hours > agency_hours) > 5 FROM hours_day WHERE unit_id = ? AND work_date BETWEEN ? AND ?", unit, first, last)
        case "wrong_month":
            return one(db, f"SELECT count(*) FROM invoice i JOIN ledger_entry l USING (doc_id) WHERE i.unit_id = ? AND {MONTH.format('service_from')} = ? AND l.month > ?", unit, m, m) == 1
        case "wrong_account":
            return one(db, """SELECT count(*) FROM invoice i JOIN ledger_entry l USING (doc_id)
                              JOIN (SELECT i.description, mode(gl_account) AS usual FROM invoice i JOIN ledger_entry USING (doc_id) GROUP BY ALL) USING (description)
                              WHERE i.unit_id = ? AND l.month = ? AND gl_account <> usual""", unit, m) == 1
        case "budget_error":
            gap = db.analysis("SELECT b.account, (b.amount - w.n)::DOUBLE AS gap FROM budget_line b JOIN (SELECT unit_id, account, month, sum(quantity * rate_eur) AS n "
                              "FROM budget_workpaper GROUP BY ALL) w USING (unit_id, account, month) WHERE b.unit_id = ? AND b.month = ?", unit, m).set_index("account").gap
            return (gap.abs() > 0.05 * 2000).any()
        case "web_share":
            d = db.analysis(f"SELECT {MONTH.format('sale_date')} AS m, sum(paid_amount) FILTER (unit_id = 'WEB')::DOUBLE / sum(paid_amount)::DOUBLE AS s FROM sales_day GROUP BY ALL").set_index("m").s
            return d[m] > 1.15 * d.drop(m).median()
        case "product_mix":
            d = db.analysis(f"SELECT {MONTH.format('sale_date')} AS m, unit_id = ? AS me, sum(list_amount)::DOUBLE / sum(pieces)::DOUBLE AS p FROM sales_day WHERE unit_id <> 'WEB' GROUP BY ALL", unit)
            t = d.pivot(index="m", columns="me", values="p")
            return abs(t[True][m] / t[False][m] - 1) > 0.05
    return False


def test_every_cause_can_be_found_and_missing_proof_is_missing(cfg, db):
    events = db.answers("SELECT * FROM event ORDER BY event_id")
    named = db.answers("SELECT event_id, list(doc_id) AS docs FROM event_document GROUP BY ALL").set_index("event_id").docs
    types = db.analysis("SELECT doc_id, doc_type FROM document").set_index("doc_id").doc_type
    document_kinds = {k for k, v in cfg.company.evidence.items() if v.system == "documents"}
    assert {"missing", "conflict"} <= set(events.evidence)
    for e in events[events.in_map].itertuples():
        proof, docs = set(cfg.cause[e.cause].proof), set(types[list(named.get(e.event_id, []))])
        if e.evidence == "missing":
            assert not docs and proof <= document_kinds, e
        elif proof & document_kinds and not cfg.cause[e.cause].correction:
            assert docs & proof, e
        else:
            assert in_records(db, e, cfg), e
    for e in events[~events.in_map].itertuples():              # a document may exist, but the cause is not on the map
        assert e.cause in OUTSIDE and e.cause not in cfg.cause


# ---------------------------------------------------------------------- nothing gives the answers away

def test_no_answers_in_what_the_agent_can_reach(cfg, folder):
    keys = {c.key for c in cfg.causes if "_" in c.key} | set(OUTSIDE)
    allowed = {"stock_out"}                                    # a table of the warehouse system
    for f in ("sources", "analysis"):
        with read_only(folder / f"{f}.duckdb") as con:
            names = {t.split(".")[1].rstrip("s") for t in tables(con)}
            columns = con.execute("SELECT table_schema || '.' || table_name AS t, column_name AS c, data_type AS d FROM information_schema.columns").df()
            assert not names & (keys - allowed) and not set(columns.c) & {"event", "event_id", "cause", "cause_id", "impact", "evidence", "scope"}
            for r in columns[(columns.d == "VARCHAR") & (columns.t != "main.load_log")].itertuples():      # that one lists the tables
                text = " \n".join(v for (v,) in con.execute(f'SELECT DISTINCT "{r.c}" FROM {r.t} WHERE "{r.c}" IS NOT NULL').fetchall())
                assert not re.search(r"\bE\d{3}\b", text), r
                assert not any(re.search(rf"\b{k}\b", text) for k in keys), r


def test_senders_are_functions_and_invented_firms(cfg, db):
    w = cfg.world
    firms = {*w.suppliers.values(), w.carrier, w.energy_supplier, w.agency}
    functions = {"Store manager", "Marketing", "Human resources", "Landlord"}
    vendors = set(db.analysis("SELECT DISTINCT vendor FROM invoice").vendor)
    assert set(db.analysis("SELECT DISTINCT sender FROM document").sender) <= functions | firms | vendors
    bodies = " ".join(db.analysis("SELECT body FROM document").body)
    assert not re.search(r"\b(Mr|Mrs|Ms|Dr)\b\.? [A-Z]|@|\+\d{2}", bodies)
