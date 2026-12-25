"""The configuration is valid, and mistakes in it are found."""

import shutil

import pytest
import yaml
from pydantic import ValidationError

from bva.cause_map import to_markdown
from bva.config import ROOT, load_config


def broken(tmp_path, file, change):
    """A copy of config/ with one change in one file."""
    shutil.copytree(ROOT / "config", tmp_path / "config")
    path = tmp_path / "config" / file
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return tmp_path


def test_the_company(cfg):
    units = cfg.company.units.values()
    assert sum(u.count for u in units if u.kind == "store") == 24
    assert sum(u.count for u in units if u.kind == "webshop") == 1
    assert len(cfg.company.accounts) == 10


def test_the_automatic_route_starts_closed(cfg):
    assert cfg.policy.routes.automatic.enabled is False


def test_every_account_can_be_explained(cfg):
    for account in cfg.company.accounts:
        for direction in ("up", "down"):
            assert any(c.allows(account, direction, "store") for c in cfg.causes)


def test_a_cause_is_limited_to_its_effects(cfg):
    pay = cfg.cause["pay_rise"]
    assert pay.allows("staff", "up", "store")
    assert not pay.allows("staff", "down", "store")
    assert not pay.allows("rent", "up", "store")
    web = cfg.cause["web_share"]
    assert web.allows("net_sales", "down", "store") and not web.allows("net_sales", "up", "store")
    assert web.allows("net_sales", "up", "webshop") and not web.allows("net_sales", "down", "webshop")


def test_every_cause_can_be_proven_from_two_systems(cfg):
    for c in cfg.causes:
        proof, support = ({cfg.system_of(e) for e in kinds} for kinds in (c.proof, c.support))
        assert support - proof, c.key


def test_corrections_are_the_three_that_change_the_books_or_the_budget(cfg):
    assert {c.key for c in cfg.causes if c.correction} == {"wrong_month", "wrong_account", "budget_error"}


def test_the_written_cause_map_is_up_to_date(cfg):
    assert (ROOT / "docs" / "cause_map.md").read_text(encoding="utf-8") == to_markdown(cfg)


@pytest.mark.parametrize(("file", "change", "message"), [
    ("causes.yaml", lambda d: d["causes"][0]["effects"][0].update(account="sales"), "unknown account sales"),
    ("causes.yaml", lambda d: d["causes"][0].update(proof=["rumour"]), "unknown evidence rumour"),
    ("causes.yaml", lambda d: d["causes"][0].update(support=["sales_detail"]), "another system"),
    ("causes.yaml", lambda d: d["causes"][1].update(key="store_closure"), "unique"),
    ("causes.yaml", lambda d: d["causes"][19].update(correction=False), "only a correction"),
    ("company.yaml", lambda d: d["evidence"]["lease"].update(system="archive"), "unknown system archive"),
    ("policy.yaml", lambda d: d["roles"]["approver"]["may"].append("change_policy"), "must not share a right"),
    ("policy.yaml", lambda d: d["routes"]["automatic"].update(max_times_amount=3), "must end below"),
    ("policy.yaml", lambda d: d["routes"]["automatic"].update(min_explained_share=0.8), "higher explained share"),
    ("policy.yaml", lambda d: d["approval"].update(bulk_approval=True), "bulk_approval"),
    ("policy.yaml", lambda d: d["opening"].update(wrong_among_eligible=1), "wrong_among_eligible"),
    ("agent.yaml", lambda d: d.update(temperature=0.3), "temperature"),
])
def test_mistakes_are_found(tmp_path, file, change, message):
    with pytest.raises(ValidationError, match=message):
        load_config(broken(tmp_path, file, change))
