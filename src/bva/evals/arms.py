"""Three ways to explain the same cases.

rules        fixed rules alone, no language model
model_alone  the model with the same tools and the names of the causes, but without the rest of the
             cause map, without the rules for evidence and without the program's check
both         this project: the model, the cause map and the check

In all three the program computes the figures, and the same rules decide the route.
"""

from __future__ import annotations

from collections.abc import Callable

from ..agent.case import Case, make_case
from ..agent.loop import Run, run_case
from ..agent.model import Model
from ..agent.prompt import system_prompt
from ..agent.tools import Desk, definitions
from ..config import Config
from ..control.route import route
from ..db.queries import Queries
from .cases import Truth, World
from .grade import Grade, grade
from .rules import run_rules

ARMS = ("rules", "model_alone", "both")


def open_case(cfg: Config, world: World, case_id: str) -> tuple[Case, Desk]:
    case = make_case(cfg, world.bridge, world.selected, case_id)
    return case, Desk(cfg, Queries(world.con.cursor()), case)


def run_arm(cfg: Config, world: World, truth: Truth, arm: str, model: Callable[[Desk], Model] | None = None, n: int = 1) -> tuple[Grade, Run]:
    """One case, one way. `model` makes the model for a desk; the rules need none."""
    case, desk = open_case(cfg, world, truth.case_id)
    if arm == "rules":
        run = run_rules(desk)
    else:
        with_map = arm == "both"
        run = run_case(desk, model(desk), system_prompt(cfg, with_map), definitions(cfg, sorted(desk.q.kind)), with_map)
    return grade(cfg, case, truth, run, route(cfg.policy, case, run), arm, n), run
