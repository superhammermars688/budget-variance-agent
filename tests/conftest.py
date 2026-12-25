import copy
from types import SimpleNamespace

import pytest

from bva.agent.verify import Verifier
from bva.config import load_config
from bva.data.generate import generate
from bva.db.build import build
from bva.db.connect import read_only
from bva.evals.arms import open_case
from bva.evals.cases import World
from bva.evals.trial import Knowing

SEED = 5                       # not the seed of the demonstration


@pytest.fixture(autouse=True)
def no_paid_calls(monkeypatch):
    """No test can reach the provider: a wrong key and an address where nothing answers, whatever the limit and the sign-in."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def folder(cfg, tmp_path_factory):
    """One complete company with hidden causes: sources, answers and the checked database."""
    path = tmp_path_factory.mktemp("company")
    generate(cfg, SEED, path)
    build(cfg, path)
    return path


@pytest.fixture(scope="session")
def db(folder):
    """Ask one of the databases: db.analysis("SELECT ...") returns a data frame."""
    cons = {n: read_only(folder / f"{n}.duckdb") for n in ("sources", "analysis", "answers")}
    yield SimpleNamespace(**{n: (lambda q, *p, c=c: c.execute(q, list(p)).df()) for n, c in cons.items()})
    for c in cons.values():
        c.close()


@pytest.fixture(scope="session")
def world(cfg, folder):
    """The same company, open for the test: variances, components and hidden answers."""
    return World(cfg, "trial", folder)


@pytest.fixture(scope="session")
def truths(world):
    return world.truths()


@pytest.fixture
def solved(cfg, world, truths):
    """A case with one proven cause: the desk with its evidence opened, and a submission that is right."""
    def make(kind="one_cause", cause=None):
        for t in truths:
            if t.kind != kind or t.case_id.endswith("ALL") or (cause and [h.cause for h in t.main] != [cause]):
                continue
            case, desk = open_case(cfg, world, t.case_id)
            k = Knowing(desk, t)
            for c in k.calls():
                desk.call(c.name, c.input)
            answer = k.submit(None).calls[0].input
            if not Verifier(desk).check(answer).problems:
                return SimpleNamespace(case=case, desk=desk, truth=t, answer=copy.deepcopy(answer), knowing=k)
        raise LookupError(f"no such case in the test company: {kind}, {cause}")
    return make
