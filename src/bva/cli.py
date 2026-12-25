"""Command line.

Data:    check, cause-map, data, build, cases
Work:    adopt-rules, explain (paid), review (page in the browser), queue, show, decide, report, log, compare
Test:    eval trial, eval run (paid for the two ways with a model), eval report
"""

from __future__ import annotations

from pathlib import Path

import typer

from .cause_map import to_markdown
from .config import ROOT, load_config
from .db.connect import database, fingerprint, read_only
from .io import write_json

app = typer.Typer(add_completion=False, pretty_exceptions_enable=False, help="Budget Variance Agent: explains monthly budget variances.")


@app.command()
def check() -> None:
    """Check the configuration: the company, the cause map, the approval rules, the agent."""
    cfg = load_config()
    c = cfg.company
    stores = sum(u.count for u in c.units.values() if u.kind == "store")
    typer.echo(f"company   {c.company.name}: {stores} stores, "
               f"{sum(u.count for u in c.units.values()) - stores} webshop, {len(c.accounts)} accounts")
    typer.echo(f"evidence  {len(c.evidence)} kinds in {len(c.systems)} systems")
    typer.echo(f"causes    {len(cfg.causes)}, of which {sum(x.correction for x in cfg.causes)} always need a person")
    auto = "open" if cfg.policy.routes.automatic.enabled else "closed"
    typer.echo(f"policy    automatic route {auto}")
    typer.echo(f"agent     {cfg.agent.model}, effort {cfg.agent.effort}")
    typer.echo("configuration is valid")


@app.command("cause-map")
def cause_map() -> None:
    """Write docs/cause_map.md from config/causes.yaml."""
    path = ROOT / "docs" / "cause_map.md"
    path.write_text(to_markdown(load_config()), encoding="utf-8")
    typer.echo(f"written: {path.relative_to(ROOT)}")


World = typer.Option("demo", help="Which set of data; the names and seeds are in config/world.yaml.")


def _folder(world: str) -> Path:
    if world not in load_config().world.worlds:
        raise typer.BadParameter(f"unknown world: {world}")
    return ROOT / "data" / world


@app.command()
def data(world: str = World) -> None:
    """Generate the synthetic source systems and the hidden answers."""
    from .data.generate import generate

    cfg, folder = load_config(), _folder(world)
    for name, path in generate(cfg, cfg.world.worlds[world], folder).items():
        typer.echo(f"{name:9} {path.relative_to(ROOT)}, {path.stat().st_size / 1e6:.1f} MB")
    typer.echo("The answers are for the grading program. Do not open them before the review.")


@app.command()
def build(world: str = World) -> None:
    """Build the checked analysis database from the source systems."""
    from .db.build import BuildError
    from .db.build import build as run

    cfg, folder = load_config(), _folder(world)
    try:
        log = run(cfg, folder)
    except (BuildError, FileNotFoundError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from None
    for step, g in log.groupby("step", sort=True):
        typer.echo(f"{step:18} {len(g):3} checks passed")
    marks = {n: {t: {"rows": r, "hash": h} for t, (r, h) in fingerprint(database(folder, n)).items()} for n in ("sources", "analysis", "answers")}
    write_json({"world": world, "seed": cfg.world.worlds[world].seed, "tables": marks}, folder / "manifest.json")
    typer.echo(f"built: {database(folder, 'analysis').relative_to(ROOT)}")


@app.command()
def cases(world: str = World) -> None:
    """Count the variances that pass the limits, by month."""
    from .calc.variance import ALL_STORES, load_monthly, select

    cfg = load_config()
    with read_only(database(_folder(world), "analysis")) as con:
        items = select(load_monthly(con), cfg.policy.selection)
    typer.echo("month     all stores   one unit   variances")
    for month, g in items.groupby("month"):
        n = g.case_id.nunique()
        shared = int((g.unit_id == ALL_STORES).any())
        typer.echo(f"{month}   {shared:10} {n - shared:10} {len(g):11}")
    typer.echo(f"year      {items[items.unit_id == ALL_STORES].case_id.nunique():10} {items[items.unit_id != ALL_STORES].case_id.nunique():10} {len(items):11}")


# --------------------------------------------------------------------------- the monthly work


def _office(world: str):
    from .control.approve import Office
    from .control.audit import open_control

    cfg = load_config()
    return Office(cfg, open_control(_folder(world)))


def _claude(purpose: str):
    """The paid model. Without a limit above 0 in config/agent.yaml it makes no call."""
    from .agent.model import Claude, Spending

    cfg = load_config().agent
    spending = Spending(ROOT / "data" / "spending.jsonl", cfg.spending_limit_usd)
    if spending.limit <= spending.total:
        typer.echo(f"No paid call is possible: spent USD {spending.total:.2f}, limit USD {spending.limit:.2f} (config/agent.yaml).", err=True)
        raise typer.Exit(1)
    return Claude(cfg, spending, purpose)


Person = typer.Option(..., help="Function of the person, not a name, for example 'head of finance'.")


@app.command("adopt-rules")
def adopt_rules(person: str = Person, reason: str = typer.Option(...), world: str = World) -> None:
    """Put the present limits, cause map, prompt and model in force, with a reason. Role: configurer."""
    _office(world).adopt_rules(person, reason)
    typer.echo("logged: rules in force")


@app.command()
def explain(month: str, case: str = typer.Option("", help="One case only"), parallel: int = 1, world: str = World) -> None:
    """Let the agent explain the cases of a month. This makes paid calls.

    A case that has an explanation is left alone, unless the approver returned it: then the agent
    looks again and gets the approver's note.
    """
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing

    from .agent.case import make_case
    from .agent.loop import run_case
    from .agent.prompt import system_prompt
    from .agent.tools import Desk, definitions
    from .calc.bridge import Bridge
    from .calc.variance import load_monthly, select
    from .control.approve import RETURNED, returned_note
    from .db.queries import Queries

    cfg, model = load_config(), _claude(f"explain {month}")
    with closing((office := _office(world)).con):                 # closed while the model works, so that the approver can go on
        known = {r["case_id"]: r for r in office.latest(month)}
    with read_only(database(_folder(world), "analysis")) as con:
        bridge, items = Bridge(con), select(load_monthly(con), cfg.policy.selection)
        ids = [c for c in dict.fromkeys(items[items.month == month].case_id) if case in ("", c) and known.get(c, {}).get("status", RETURNED) == RETURNED]

        def one(c: str):
            this = make_case(cfg, bridge, items, c)
            desk = Desk(cfg, Queries(con.cursor()), this)
            return this, desk, run_case(desk, model, system_prompt(cfg), definitions(cfg, sorted(desk.q.kind)), note=returned_note(known.get(c)))
        for batch in (ids[:1], ids[1:]):                          # the first case fills the cache of the provider
            with ThreadPoolExecutor(max(1, parallel)) as pool:
                for this, desk, run in pool.map(one, batch):
                    if run.outcome.startswith("model not available"):
                        typer.echo(f"{this.id}: {run.outcome}", err=True)
                        raise typer.Exit(1)
                    with closing((office := _office(world)).con):
                        way = office.receive(this, desk, run)
                    typer.echo(f"{this.id:12} {way.way:16} {run.outcome}, {run.seconds:.0f} s, USD {run.cost_usd:.2f}")


@app.command()
def queue(world: str = World) -> None:
    """Cases that wait for a person: close reviews first, then by size."""
    office = _office(world)
    for c in office.waiting():
        r = office._row(c)
        typer.echo(f"{c:12} {r['way']:16} {r['times_limit']:.1f} x limit   {r['reasons']}")


@app.command()
def show(case: str, world: str = World) -> None:
    """One explanation with the evidence it cites."""
    import json

    r = _office(world)._row(case)
    e, opened = json.loads(r["content"]), {x["id"]: x for x in json.loads(r["evidence"])}
    typer.echo(f"{case}: {r['status']}, {r['way']} ({r['reasons']})\n")
    if e is None:
        typer.echo("The agent gave no explanation.")
        return
    typer.echo(e["summary"])
    for c in e["causes"]:
        amounts = ", ".join(f"{a} {v:,.0f}" for a, v in c["effects"].items())
        typer.echo(f"\n{c['label']}: {amounts}\n  {c['text']}")
        for i in c["proof"] + c["support"]:
            x = opened[i]
            typer.echo(f"  [{i}] {x['title']}" + (f": {x['text']}" if x["text"] else ""))
    for a, t in e["unexplained"].items():
        typer.echo(f"\nNot explained, {a}: {t}")
    if e["conflict"]:
        typer.echo(f"\nConflict: {e['conflict_text']}")


@app.command()
def decide(case: str, decision: str, person: str = Person, reason: str = "", text: str = "", role: str = "approver", world: str = World) -> None:
    """Approve, amend or return one case."""
    from .control.approve import NotAllowed

    try:
        _office(world).decide(role, person, case, decision, reason, text)
    except (NotAllowed, KeyError) as e:
        typer.echo(f"not done: {e}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"logged: {case} {decision}")


def _private_address() -> str:
    """The address of this computer in the local network. Nothing is sent."""
    import ipaddress
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            address = s.getsockname()[0]
        except OSError:
            address = ""
    if not address or not ipaddress.ip_address(address).is_private or ipaddress.ip_address(address).is_loopback:
        typer.echo("This computer has no address in a private network.", err=True)
        raise typer.Exit(1)
    return address


@app.command()
def review(person: str = typer.Option("head of finance", help="Function of the approver, not a name"), port: int = 8765,
           phone: bool = typer.Option(False, help="Also for a phone in the same private network; the link holds a key"), world: str = World) -> None:
    """Open the approver's desk as a page on this computer. Stop it with Ctrl+C."""
    import secrets

    from .control.review import HOST, server

    folder = _folder(world)
    with read_only(database(folder, "analysis")) as con:
        names = dict(con.execute("SELECT unit_id, unit_name FROM unit").fetchall())
    host, key = (_private_address(), secrets.token_urlsafe(18)) if phone else (HOST, "")
    desk = server(load_config(), lambda: _office(world), names, person, port, host, key)
    typer.echo(f"http://{host}:{desk.server_port}{'/?key=' + key if key else ''}   (Ctrl+C stops it)")
    if phone:
        typer.echo("Whoever has this link can approve. The connection is not encrypted, so use it at home, not in a public network.")
    try:
        desk.serve_forever()
    except KeyboardInterrupt:
        typer.echo("closed")


@app.command()
def report(world: str = World) -> None:
    """Write the report database and one page for each month, from approved explanations only."""
    from .export.monthly import month_page
    from .export.report_db import ReportError, build_report

    cfg, folder = load_config(), _folder(world)
    try:
        t = build_report(cfg, folder, _office(world))
    except ReportError as e:
        typer.echo(f"no report: {e}", err=True)
        raise typer.Exit(1) from None
    r = t["reason_month"]
    for month, g in r.groupby("month"):
        path = folder / "report" / f"{month}.html"
        path.parent.mkdir(exist_ok=True)
        path.write_text(month_page(cfg, t, month), encoding="utf-8")
        waiting = g[g.kind == "waiting"].case_id.nunique()
        approved = g[g.kind.isin(["cause", "open"])].case_id.nunique()
        typer.echo(f"{month}: {approved} approved, {waiting} waiting   {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")


@app.command("export-tableau")
def export_tableau(world: str = World) -> None:
    """Write the two files behind the Tableau dashboard to bi/data. Run `bva report` first."""
    from .export.tableau import export_csv

    for name, (rows, amount) in export_csv(_folder(world), ROOT / "bi" / "data").items():
        typer.echo(f"bi/data/{name}.csv: {rows} rows, EUR {amount:,.2f}")


@app.command("export-web")
def export_web(world: str = World) -> None:
    """After every case is decided: the quarter with its answers as one file, and the monthly reports, for results/ and the website. Run `bva report` first."""
    import json
    import shutil

    from .control.approve import NotAllowed
    from .evals.runner import found
    from .export.replay import replay
    from .export.report_db import build_report

    cfg, folder, office = load_config(), _folder(world), _office(world)
    try:
        out = replay(cfg, folder, office, build_report(cfg, folder, office), found(cfg, "test"))
    except NotAllowed as e:
        typer.echo(f"not done: {e}", err=True)
        raise typer.Exit(1) from None
    # on the website every report is a folder with an index.html: some hosts take ".html" off the address of a file
    for data, reports, name in ((ROOT / "results", ROOT / "results" / "reports", "{}.html"), (ROOT / "web" / "data", ROOT / "web" / "public" / "reports", "{}/index.html")):
        data.mkdir(parents=True, exist_ok=True)
        (data / "demonstration.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for month in sorted({c["month"] for c in out["cases"]}):
            (reports / name.format(month)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / "report" / f"{month}.html", reports / name.format(month))
    typer.echo(f"results/ and web/: {out['quarter']['cases']} cases, {out['quarter']['right']} right")


@app.command()
def compare(world: str = World) -> None:
    """After every case is decided: open the hidden answers and compare."""
    from .control.approve import NotAllowed
    from .evals.after import compare as run

    try:
        rows = run(load_config(), _folder(world), _office(world))
    except NotAllowed as e:
        typer.echo(f"not done: {e}", err=True)
        raise typer.Exit(1) from None
    for r in rows:
        typer.echo(f"{r['case_id']:12} agent {r['agent']:10} {r['status']:9} final {r['final']:10} {r['final_why'] or r['why']}")
    n = len(rows)
    typer.echo(f"agent right {sum(r['agent'] == 'right' for r in rows)} of {n}, final right {sum(r['final'] == 'right' for r in rows)} of {n}")


@app.command()
def log(known_head: str = typer.Option("", help="A last hash noted earlier"), world: str = World) -> None:
    """Check that no entry of the log was changed, and print the last hash."""
    office = _office(world)
    broken = office.log.broken(known_head or None)
    n, head = office.log.head
    typer.echo(f"{n} entries, last hash {head}\n{broken or 'the chain is complete'}")
    if broken:
        raise typer.Exit(1)


# --------------------------------------------------------------------------- the test

evals = typer.Typer(help="The test on cases with a known answer.")
app.add_typer(evals, name="eval")
Which = typer.Option("development", "--set", help="development or test")


@evals.command()
def trial(which: str = Which) -> None:
    """Send two scripted models through the whole process, without cost: one knows the answers, one gives up."""
    from .evals.runner import trial as run

    results = run(load_config(), which)
    for name, s in results.items():
        typer.echo(f"{name:20} {s['cases']:3} cases   right {s['right']:3}   incomplete {s['incomplete']:3}   wrong {s['wrong']:3}   money at the right cause {s['amounts_right']:.0%}")


@evals.command("run")
def eval_run(arm: str, which: str = Which, pilot: bool = typer.Option(False, help="Only the few cases of the first paid run"), parallel: int = 1,
             only: str = typer.Option("", help="Only these cases, separated by commas")) -> None:
    """Run one way (rules, model_alone or both) on a set. Finished cases are kept, so a stopped run can go on."""
    from .evals.runner import run_set

    cfg = load_config()
    model = None if arm == "rules" else _claude(f"{which} {arm}")
    for line in run_set(cfg, which, arm, model, pilot, parallel, tuple(x for x in only.split(",") if x)):
        typer.echo(line)


@evals.command("regrade")
def eval_regrade(which: str = Which) -> None:
    """Grade the stored answers again after a change of the grading. No model is asked."""
    from .evals.runner import regrade

    changed = list(regrade(load_config(), which))
    typer.echo("\n".join(changed) or "no verdict changed")


@evals.command("report")
def eval_report(which: str = Which) -> None:
    """The results of the three ways side by side."""
    from .evals.runner import results

    typer.echo(results(load_config(), which))


if __name__ == "__main__":
    app()
