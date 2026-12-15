"""The LLM planner: the model reads the flow and picks element ids; code does the rest.

The model sees a numbered catalog and must answer with JSON naming catalog ids.
Every answer is validated, and a rejected answer is sent back once with the
reasons, which fixes most slips without a human. The model never writes Dart and
never invents finders, so a hallucinated widget fails loudly here instead of
quietly in CI.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from ..domain import ACTIONS, Catalog, Flow, Plan, Step
from ..providers.base import Provider
from . import Choice, PlanningError, build_step
from .grounding import GroundingError

SYSTEM = """You turn plain-English UI test steps into actions on a Flutter app.

You get a catalog of the app's widgets, one per line: an id, the widget type, its key, \
labels, and where it is declared. Answer with JSON only, no prose and no code fences:

{"steps": [{"step": 1, "action": "...", "element": "e3", "text": null, "value": null}]}

Rules:
- One object per input step, same order, same numbering. Skip nothing.
- action is one of: tap, long_press, enter_text, expect_visible, expect_absent, go_back, wait, launch.
- element is a catalog id. Use only ids from the catalog. Never invent one.
- For enter_text, element must be a text field and value is the exact text to type.
- For expect_visible / expect_absent of words the step quotes, put those exact words in text. \
Set element too if a catalog entry shows that text.
- For text that only exists at runtime (something typed earlier, list items), set text and leave element null.
- For wait, value is milliseconds as a string. For launch and go_back, leave element null.
- Prefer the interactive widget (button, field) over the Text inside it.
- If a step cannot be done with this catalog, set action to "unsupported" and explain in "reason"."""

REPAIR_SYSTEM = """A Flutter UI changed and a test step no longer finds its widget. \
Pick the catalog element that now does what the old one did.

Answer with JSON only: {"element": "e12", "confidence": 0.0-1.0, "reason": "..."}
Use {"element": null, ...} if nothing in the catalog does the same job. Never invent an id."""


def catalog_lines(catalog: Catalog, limit: int = 400) -> str:
    rows = []
    for e in catalog.elements[:limit]:
        parent = f" in {e.parent}" if e.parent else ""
        rows.append(f"{e.id}: {e.describe()}{parent}")
    return "\n".join(rows)


def parse_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("the model did not return JSON")
    return json.loads(text[start:end + 1])


def plan_with_llm(flow: Flow, catalog: Catalog, provider: Provider) -> Plan:
    user = (f"Catalog:\n{catalog_lines(catalog)}\n\nFlow: {flow.name}\n"
            + "\n".join(f"{i}. {s}" for i, s in enumerate(flow.steps, start=1)))
    problems: list[str] = []
    for _attempt in range(2):
        prompt = user if not problems else (
            user + "\n\nYour previous answer was rejected:\n- " + "\n- ".join(problems)
            + "\nAnswer again, fixing these.")
        try:
            data = parse_json(provider.complete(SYSTEM, prompt))
            return Plan(flow.name, flow.slug, flow.path, f"llm:{provider.name}",
                        _steps_from(flow, data, catalog))
        except PlanningError as e:
            problems = e.problems
        except (ValueError, KeyError, TypeError) as e:
            problems = [f"unreadable answer: {e}"]
    raise PlanningError(flow.name, problems)


def _steps_from(flow: Flow, data: dict, catalog: Catalog) -> list[Step]:
    raw = data.get("steps")
    if not isinstance(raw, list):
        raise PlanningError(flow.name, ['the answer has no "steps" list'])
    if len(raw) != len(flow.steps):
        raise PlanningError(flow.name, [f"expected {len(flow.steps)} steps, got {len(raw)}"])
    steps: list[Step] = []
    problems: list[str] = []
    for i, (sentence, item) in enumerate(zip(flow.steps, raw, strict=True), start=1):
        action = item.get("action")
        if action == "launch":
            continue
        if action not in ACTIONS:
            problems.append(f"step {i}: {item.get('reason') or f'unknown action {action!r}'}")
            continue
        value = item.get("value")
        choice = Choice(action, _opt(item.get("element")), _opt(item.get("text")),
                        None if value is None else str(value))
        try:
            steps.append(build_step(len(steps) + 1, sentence, choice, catalog))
        except GroundingError as e:
            problems.append(f"step {i} ({sentence!r}): {e}")
    if problems:
        raise PlanningError(flow.name, problems)
    return steps


def _opt(v) -> Optional[str]:
    return None if v in (None, "", "null") else str(v)
