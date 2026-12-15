"""Pin each sentence of a flow to an action and a finder.

Two planners share everything after the language step. The rules planner reads
sentences with patterns; the LLM planner asks a model to pick element ids from
the catalog. Either way the result is checked against the catalog and turned into
finders by the same code, and the model never writes Dart.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..domain import Catalog, Element, Finder, Flow, Plan, Step, finder_for
from . import rules
from .grounding import GroundingError, ground


class PlanningError(ValueError):
    def __init__(self, flow: str, problems: list[str]):
        super().__init__(f"{flow}: " + "; ".join(problems))
        self.flow = flow
        self.problems = problems


@dataclass
class Choice:
    """A planner's decision for one sentence, before finders are attached."""

    action: str
    element_id: Optional[str] = None
    text: Optional[str] = None  # literal on-screen text when no element applies
    value: Optional[str] = None


def build_step(index: int, sentence: str, choice: Choice, catalog: Catalog) -> Step:
    step = Step(index=index, text=sentence, action=choice.action, value=choice.value)
    if choice.action in ("go_back", "wait"):
        return step
    el: Optional[Element] = catalog.get(choice.element_id) if choice.element_id else None
    if choice.element_id and el is None:
        raise GroundingError(f"unknown element id {choice.element_id}")
    if choice.action == "enter_text":
        if el is None or el.role != "field":
            raise GroundingError("text can only be entered into a text field")
        if choice.value is None:
            raise GroundingError("nothing to type")
    if choice.action.startswith("expect_") and choice.text:
        # The person quoted what they want to see: assert exactly that text.
        step.finder = Finder("text", choice.text)
        step.element = el
        return step
    if el is not None:
        if el.dynamic and not el.key:
            raise GroundingError(f"{el.describe()} is built at runtime; give it a Key")
        step.finder = finder_for(el, catalog)
        step.element = el
        return step
    if choice.text:
        step.finder = Finder("text", choice.text)
        step.note = "not in the catalog; matched by visible text at runtime"
        return step
    raise GroundingError("no target")


def plan_with_rules(flow: Flow, catalog: Catalog) -> Plan:
    steps: list[Step] = []
    problems: list[str] = []
    for i, sentence in enumerate(flow.steps, start=1):
        try:
            intent = rules.parse(sentence)
            if intent.action == "launch":
                continue  # every generated test starts by launching the app
            choice = _choose(intent, catalog)
            steps.append(build_step(len(steps) + 1, sentence, choice, catalog))
        except (rules.UnsupportedStep, GroundingError) as e:
            problems.append(f"step {i} ({sentence!r}): {e}")
    if problems:
        raise PlanningError(flow.name, problems)
    return Plan(flow.name, flow.slug, flow.path, "rules", steps)


def _choose(intent: rules.Intent, catalog: Catalog) -> Choice:
    if intent.action in ("go_back", "wait"):
        return Choice(intent.action, value=intent.value)
    if intent.action == "enter_text":
        m = ground(intent.target or "", catalog, want="field")
        return Choice("enter_text", m.element.id, value=intent.value)
    want = "see" if intent.action.startswith("expect_") else "tap"
    if intent.quoted:
        exact = [e for e in catalog.with_label(intent.quoted) if not e.dynamic]
        if want == "tap":
            # Prefer the button over the Text inside it.
            outer = [e for e in exact if not (e.parent and any(x.id == e.parent for x in exact))]
            exact = outer or exact
        el = exact[0] if len(exact) == 1 else None
        if want == "see":
            return Choice(intent.action, el.id if el else None, text=intent.quoted)
        if el is not None:
            return Choice(intent.action, el.id)
        # Data the user typed earlier ("Buy milk") is not in the source. Find it by text.
        return Choice(intent.action, text=intent.quoted)
    m = ground(intent.target or "", catalog, want=want)
    return Choice(intent.action, m.element.id)
