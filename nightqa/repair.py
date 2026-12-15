"""Repair tests after the UI changes, and say plainly what was changed and why.

A step needs repair when its finder no longer finds anything: a key was renamed,
a label reworded, a widget swapped. NightQA tries three things, in order of how
much it trusts them:

1. **Catalog diff.** Compare the element the step was written against with the
   elements that appeared in the new source. A button that kept its type, file,
   position and most of its name is the same button. Only a clear winner counts.
2. **Re-grounding.** Read the person's sentence again against the new catalog,
   exactly as the planner would. If the words still point at one element, use it.
3. **The model** (only with an LLM provider). Show it the old element and the
   best candidates and accept its pick only if it is one of them.

Assertions on text the person quoted are never rewritten. If the flow says
"I should see 'Welcome'" and the app now says "Hello", that may be a bug, and
only a person can decide. NightQA reports it instead.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .domain import Catalog, Element, Plan, Step, base_type, finder_for, finder_resolves, words
from .planning import rules
from .planning.grounding import GroundingError, ground
from .providers.base import Provider, ProviderError

ACCEPT = 7.0
MARGIN = 2.0


@dataclass
class Repair:
    flow: str
    step: int
    text: str
    before: str
    after: str
    how: str  # "diff", "reground" or "llm:<provider>"
    reason: str


@dataclass
class Unrepaired:
    flow: str
    step: int
    text: str
    finder: str
    reason: str


@dataclass
class RepairResult:
    repairs: list[Repair] = field(default_factory=list)
    unrepaired: list[Unrepaired] = field(default_factory=list)
    changed_plans: set[str] = field(default_factory=set)


def drifted_steps(plan: Plan, catalog: Catalog) -> list[Step]:
    """Steps whose finder no longer finds anything in the source.

    Steps that match text only known at runtime (something typed earlier, a list
    item) have no element snapshot and cannot be checked statically.
    """
    return [s for s in plan.steps
            if s.finder is not None and s.element is not None
            and not finder_resolves(s.finder, catalog)]


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def candidate_score(old: Element, new: Element, old_catalog_sigs: set[str]) -> Optional[float]:
    if old.interactive and new.role != old.role:
        return None  # a button can only be replaced by a button, a field by a field
    if new.dynamic and not new.key:
        return None
    s = 0.0
    if {x.lower() for x in old.labels()} & {x.lower() for x in new.labels()}:
        s += 4.0
    if base_type(old.widget) == base_type(new.widget):
        s += 3.0
    elif old.role == new.role:
        s += 1.0
    if old.file == new.file:
        s += 2.0
        gap = abs(old.line - new.line)
        s += 2.0 if gap <= 3 else 1.0 if gap <= 15 else 0.0
    s += 3.0 * _jaccard(set(words(old.key)), set(words(new.key)))
    s += 2.0 * _jaccard({w for v in old.labels() for w in words(v)},
                        {w for v in new.labels() for w in words(v)})
    if new.signature() not in old_catalog_sigs:
        s += 2.0  # it appeared in this version, like the old one disappeared
    return s


def rank_candidates(old: Element, catalog: Catalog,
                    old_catalog: Optional[Catalog] = None) -> list[tuple[Element, float]]:
    sigs = {e.signature() for e in old_catalog.elements} if old_catalog else set()
    scored = []
    for e in catalog.elements:
        sc = candidate_score(old, e, sigs)
        if sc is not None:
            scored.append((e, sc))
    return sorted(scored, key=lambda x: x[1], reverse=True)


def _by_diff(old: Element, catalog: Catalog,
             old_catalog: Optional[Catalog]) -> tuple[Optional[Element], str, list[Element]]:
    ranked = rank_candidates(old, catalog, old_catalog)
    if not ranked:
        return None, "no widget of the same kind is left", []
    best, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    shortlist = [e for e, _ in ranked[:8]]
    if top >= ACCEPT and top - second >= MARGIN:
        return best, f"same {base_type(best.widget)} in {best.file}, score {top:.1f} vs {second:.1f}", shortlist
    return None, f"no clear match (best {top:.1f}, next {second:.1f})", shortlist


def _by_regrounding(step: Step, catalog: Catalog) -> Optional[Element]:
    try:
        intent = rules.parse(step.text)
    except rules.UnsupportedStep:
        return None
    if intent.action != step.action or not intent.target:
        return None
    want = "field" if step.action == "enter_text" else "tap" if step.action in ("tap", "long_press") else "see"
    if intent.quoted and want != "see":
        exact = [e for e in catalog.with_label(intent.quoted) if not e.dynamic]
        outer = [e for e in exact if not any(x.id == e.parent for x in exact)]
        return outer[0] if len(outer) == 1 else None
    try:
        return ground(intent.target, catalog, want=want).element
    except GroundingError:
        return None


def _by_llm(step: Step, old: Element, shortlist: list[Element],
            provider: Provider) -> tuple[Optional[Element], str]:
    from .planning.llm import REPAIR_SYSTEM, parse_json  # avoid a cycle at import time

    lines = "\n".join(f"{e.id}: {e.describe()}" for e in shortlist)
    user = (f'Test step: "{step.text}" (action: {step.action})\n'
            f"It used to find: {old.describe()}\n\nCandidates now in the app:\n{lines}")
    try:
        data = parse_json(provider.complete(REPAIR_SYSTEM, user))
    except (ProviderError, ValueError) as e:
        return None, f"model answer unusable: {e}"
    pick = data.get("element")
    conf = float(data.get("confidence") or 0)
    chosen = next((e for e in shortlist if e.id == pick), None)
    if chosen is None or conf < 0.6:
        return None, f"model was not confident ({data.get('reason') or 'no reason given'})"
    return chosen, str(data.get("reason") or "picked by the model")


def repair_step(step: Step, catalog: Catalog, old_catalog: Optional[Catalog] = None,
                provider: Optional[Provider] = None) -> tuple[Optional[Element], str, str]:
    """Returns (new element or None, how, reason)."""
    old = step.element
    if old is None:
        return None, "", "this step matches text known only at runtime; nothing to compare"
    if step.action.startswith("expect_") and step.finder and step.finder.kind == "text":
        return None, "", ("the flow asserts this exact text; if the app's wording changed on "
                          "purpose, update the flow")
    el, why, shortlist = _by_diff(old, catalog, old_catalog)
    if el is not None:
        return el, "diff", why
    el = _by_regrounding(step, catalog)
    if el is not None:
        return el, "reground", "the step's own words now point at this element"
    if provider is not None and shortlist:
        el, reason = _by_llm(step, old, shortlist, provider)
        if el is not None:
            return el, f"llm:{provider.name}", reason
        why = f"{why}; {reason}"
    return None, "", why


def repair_plans(plans: list[Plan], catalog: Catalog, old_catalog: Optional[Catalog] = None,
                 provider: Optional[Provider] = None,
                 extra: Optional[dict[str, set[int]]] = None) -> RepairResult:
    """Repair every drifted step, plus any step a test run reported failing.

    `extra` maps a plan slug to step indexes that failed at runtime. Those are
    attempted even when their finder still resolves statically, but they are only
    changed if a better, different element is found.
    """
    result = RepairResult()
    for plan in plans:
        targets = {s.index for s in drifted_steps(plan, catalog)}
        runtime = (extra or {}).get(plan.slug, set())
        for step in plan.steps:
            if step.index not in targets and step.index not in runtime:
                continue
            before = step.finder.describe() if step.finder else "-"
            if step.index not in targets:
                # It still resolves. The UI it needs exists, so the failure is more
                # likely behaviour than a renamed widget. Leave it to a person.
                result.unrepaired.append(Unrepaired(
                    plan.flow, step.index, step.text, before,
                    "the widget still exists in the source, so this looks like a behaviour "
                    "change or a timing problem, not a renamed widget"))
                continue
            el, how, reason = repair_step(step, catalog, old_catalog, provider)
            if el is None:
                result.unrepaired.append(Unrepaired(plan.flow, step.index, step.text, before, reason))
                continue
            step.finder = finder_for(el, catalog)
            step.element = el
            step.note = f"repaired ({how}): was {before}"
            result.repairs.append(Repair(plan.flow, step.index, step.text, before,
                                         step.finder.describe(), how, reason))
            result.changed_plans.add(plan.slug)
    return result
