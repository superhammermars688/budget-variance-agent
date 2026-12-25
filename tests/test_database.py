"""The build stops at any difference, and the agent's connection can only read."""

import re
import shutil

import duckdb
import pytest

from bva.config import ROOT
from bva.db.build import BuildError, build
from bva.db.connect import read_only


def test_all_checks_passed_and_every_row_arrived(db):
    log = db.analysis("SELECT * FROM check_log")
    assert len(log) >= 45 and log.passed.all()
    assert (db.analysis("SELECT rows_in_source = rows_loaded AS ok FROM load_log").ok).all()


def test_the_calendar_has_every_day_once(db):
    c = db.analysis("SELECT * FROM calendar")
    assert c.day.is_unique and len(c) == (c.day.max() - c.day.min()).days + 1 == 730
    for table, day in (("sales_day", "sale_date"), ("return_day", "return_date"), ("hours_day", "work_date"), ("parcel_day", "ship_date"),
                       ("ledger_entry", "posting_date"), ("holiday", "holiday_date")):
        assert db.analysis(f"SELECT count(*) AS n FROM {table} WHERE {day} NOT IN (SELECT day FROM calendar)").n[0] == 0, table
    assert c.holiday.notna().sum() == len(db.analysis("SELECT * FROM holiday"))


def test_the_design_document_names_every_table(db):
    text = (ROOT / "docs" / "database_design.md").read_text(encoding="utf-8")
    listed = dict(re.findall(r"^\| `(\w+)` \|.*\| (.+) \|$", text, flags=re.M))
    technical = set(re.findall(r"`(\w+)`", re.search(r"^Technical tables:.*$", text, flags=re.M)[0]))
    assert set(listed) | technical == set(db.analysis("SELECT table_name FROM information_schema.tables").table_name)
    with_source = [t for t, origin in listed.items() if not origin.startswith("own: ")]
    assert f"{len(with_source)} of its {len(listed)} business tables ({len(with_source) / len(listed):.0%})" in text


FIRST_SALE = "(SELECT min(rowid) FROM ledger.entries WHERE gl_account = '3000')"


@pytest.mark.parametrize(("change", "message"), [
    ("UPDATE till.sales SET shop = 'SHR-99' WHERE shop = 'SHR-03'", "units in till.sales"),
    ("UPDATE ledger.entries SET gl_account = '9999' WHERE rowid = 0", "accounts in the ledger"),
    ("UPDATE warehouse.deliveries SET article = 'X' WHERE rowid = 0", "articles in warehouse.deliveries"),
    ("INSERT INTO till.sales SELECT * FROM till.sales LIMIT 1", "duplicates: till.sales"),
    ("INSERT INTO documents.invoices SELECT * REPLACE ('D99999' AS doc_no) FROM documents.invoices LIMIT 1", "duplicates: documents.invoices"),
    ("DELETE FROM ledger.entries WHERE period = '2026/03' AND gl_account = '3000' AND cost_centre = '3101'", "sales in the ledger for every unit and month"),
    ("DELETE FROM budget.lines WHERE month = 'May 26' AND unit LIKE '03%'", "budget for every unit, account and month"),
    (f"UPDATE ledger.entries SET amount = amount + 0.01 WHERE rowid = {FIRST_SALE}", "ledger and till, by unit and month"),
    (f"UPDATE ledger.entries SET amount = amount + 0.01 WHERE rowid = {FIRST_SALE}", "ledger's own control totals"),
    ("UPDATE documents.invoices SET amount = amount + 0.01 WHERE rowid = 0", "every invoice is booked once"),
    ("DELETE FROM ledger.entries WHERE reference = (SELECT min(doc_no) FROM documents.invoices)", "every invoice is booked once"),
    ("UPDATE documents.invoices SET quantity = quantity * 2 WHERE rowid = (SELECT min(rowid) FROM documents.invoices WHERE quantity > 1)", "quantity times price"),
    ("UPDATE warehouse.purchase_prices SET purchase_price = purchase_price + 0.01 WHERE rowid = 0", "pieces times purchase price"),
    ("UPDATE warehouse.stock_counts SET counted_pieces = counted_pieces - 1 WHERE rowid = 0", "stock counts"),
    ("UPDATE till.refunds SET pieces = pieces + 1 WHERE rowid = 0", "refunds of the till and returns of the warehouse"),
    ("UPDATE budget.lines SET amount = amount + 10 WHERE rowid = 0", "budget lines and the total"),
])
def test_a_difference_stops_the_build(cfg, folder, tmp_path, change, message):
    for f in ("sources", "analysis"):                          # an older result is there as well
        shutil.copy(folder / f"{f}.duckdb", tmp_path)
    with duckdb.connect(str(tmp_path / "sources.duckdb")) as con:
        con.execute(change)
    with pytest.raises(BuildError, match="no database was built") as e:
        build(cfg, tmp_path)
    assert message in str(e.value)
    assert [p.name for p in tmp_path.iterdir()] == ["sources.duckdb"]


@pytest.mark.parametrize("statement", [
    "INSERT INTO unit VALUES ('S99', 'x', 'store', 'small', 1)",
    "UPDATE monthly SET actual = budget",
    "DELETE FROM document",
    "CREATE TABLE note (a INT)",
    "SELECT * FROM read_csv('{folder}/x.csv')",
    "SELECT * FROM read_text('{folder}/x.csv')",
    "COPY unit TO '{folder}/out.csv'",
    "ATTACH '{folder}/answers.duckdb' AS a (READ_ONLY)",
    "SET enable_external_access = true",
    "RESET enable_external_access",
    "INSTALL httpfs",
])
def test_the_agent_can_only_read(folder, statement):
    (folder / "x.csv").write_text("a\n1\n", encoding="utf-8")
    with read_only(folder / "analysis.duckdb") as con:
        assert con.execute("SELECT count(*) FROM unit").fetchall() == [(26,)]
        with pytest.raises(duckdb.Error):
            con.execute(statement.format(folder=folder))
    assert not (folder / "out.csv").exists()


# ---------------------------------------------------------------------- the ten queries in sql/

QUERIES = sorted((ROOT / "sql").glob("*.sql"))


@pytest.mark.parametrize("path", QUERIES, ids=lambda p: p.stem)
def test_the_queries_run_on_the_locked_connection(folder, path):
    with read_only(folder / "analysis.duckdb") as con:
        assert not con.execute(path.read_text(encoding="utf-8")).df().empty


def test_the_queries_agree_with_python(cfg, db, folder):
    from bva.calc.variance import load_monthly, with_shared_part

    assert len(QUERIES) == 10
    q = {p.name[:2]: db.analysis(p.read_text(encoding="utf-8")) for p in QUERIES}
    with read_only(folder / "analysis.duckdb") as con:
        m = with_shared_part(load_monthly(con))
    unit = m[m.kind != "head_office"]
    sign = unit.account.map(lambda a: 1 if a == "net_sales" else -1)
    contribution = (unit.actual * sign).groupby(unit.unit_id).sum()
    assert q["01"].set_index("unit_id").actual.astype(float).to_dict() == pytest.approx(contribution.to_dict())
    assert (q["02"].difference == 0).all() and len(q["02"]) == 24
    may = m[m.month == "2026-05"]
    largest = may.variance.abs().sort_values(ascending=False).head(10)
    assert q["03"].variance.abs().astype(float).tolist() == pytest.approx(largest.tolist())
    entries = m[(m.unit_id == "S07") & (m.month == "2026-05") & (m.account == "other_unit_costs")].actual.sum()
    assert float(q["04"].amount.sum()) == pytest.approx(entries)
    label = {a.label: k for k, a in cfg.company.accounts.items()}
    stores = may[may.kind == "store"]
    median = (stores.variance / stores.budget * 100).groupby(stores.account).median().round(2)
    assert {label[k]: v for k, v in zip(q["10"].account, q["10"].median_pct, strict=True)} == pytest.approx(median.to_dict(), abs=0.0051)
