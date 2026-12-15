import copy
import json
import subprocess
import sys

from nightqa.domain import Catalog, Element, Finder, Plan, Step, finder_for
from nightqa.flows import load_flows
from nightqa.indexing.catalog import build_catalog
from nightqa.planning import plan_with_rules
from nightqa.providers import ScriptedProvider
from nightqa.repair import drifted_steps, repair_plans, repair_step
from tests.conftest import ROOT


def _redesign(app):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "simulate_redesign.py"), str(app)],
                   check=True, capture_output=True)


def test_redesign_is_detected_and_repaired(demo):
    before = build_catalog(demo)
    plans = [plan_with_rules(f, before) for f in load_flows(demo / "flows", demo)]
    assert all(not drifted_steps(p, before) for p in plans)

    _redesign(demo)
    after = build_catalog(demo)
    drifted = {(p.slug, s.index) for p in plans for s in drifted_steps(p, after)}
    # Only the renamed keys break; the tooltip and label edits don't, because those
    # steps find their widgets by key.
    assert drifted == {(slug, i) for slug in ("sign_in", "add_task", "complete_task", "invalid_email")
                       for i in (1, 3)}

    result = repair_plans(plans, after, before)
    assert not result.unrepaired
    assert {r.after for r in result.repairs} == {"key:email_input", "key:sign_in_button"}
    assert all(r.how == "diff" for r in result.repairs)
    assert all(not drifted_steps(p, after) for p in plans)


def _el(**kw):
    base = dict(id="e1", widget="IconButton", file="lib/a.dart", line=10)
    base.update(kw)
    return Element(**base)


def test_reworded_tooltip_without_a_key_is_repaired_by_diff():
    old = _el(tooltip="Add task")
    new = Catalog([_el(tooltip="Create task", line=11), _el(id="e2", tooltip="Sign out", line=30)])
    step = Step(1, "Tap the add task button", "tap", Finder("tooltip", "Add task"), element=old)
    el, how, _ = repair_step(step, new, Catalog([old, _el(id="e2", tooltip="Sign out", line=30)]))
    assert el.tooltip == "Create task" and how == "diff"


def test_regrounding_when_the_diff_is_unsure():
    # The button moved to another file and changed type, so the diff is unsure,
    # but the sentence names it exactly.
    old = _el(widget="TextButton", key="export", text="Export")
    new = Catalog([
        Element("e1", "FilledButton", "lib/b.dart", 80, key="export_csv", text="Export CSV"),
        Element("e2", "FilledButton", "lib/b.dart", 90, key="export_pdf", text="Share"),
    ])
    step = Step(1, "Tap the export csv button", "tap", Finder("key", "export"), element=old)
    el, how, _ = repair_step(step, new, Catalog([old]))
    assert el.key == "export_csv" and how == "reground"


def test_llm_breaks_ties_but_only_among_candidates():
    old = _el(widget="TextButton", key="go", text="Go")
    new = Catalog([Element("e7", "TextButton", "lib/z.dart", 1, key="start", text="Start"),
                   Element("e8", "TextButton", "lib/z.dart", 40, key="begin", text="Begin")])
    step = Step(1, "Tap go", "tap", Finder("key", "go"), element=old)
    made_up = ScriptedProvider([json.dumps({"element": "e99", "confidence": 0.9})])
    assert repair_step(step, new, Catalog([old]), made_up)[0] is None
    real = ScriptedProvider([json.dumps({"element": "e8", "confidence": 0.8, "reason": "same job"})])
    el, how, _ = repair_step(step, new, Catalog([old]), real)
    assert el.id == "e8" and how == "llm:scripted"


def test_quoted_assertions_are_never_rewritten():
    old = Element("e1", "Text", "lib/a.dart", 5, key="greeting", text="Welcome")
    new = Catalog([Element("e1", "Text", "lib/a.dart", 5, key="greeting", text="Hello")])
    step = Step(1, 'I should see "Welcome"', "expect_visible", Finder("text", "Welcome"), element=old)
    el, _, reason = repair_step(step, new, Catalog([old]))
    assert el is None and "update the flow" in reason


def test_runtime_failure_with_intact_widget_is_left_to_a_person():
    el = _el(key="save", widget="FilledButton", text="Save")
    cat = Catalog([el])
    plan = Plan("F", "f", "", "rules", [Step(1, "Tap Save", "tap", finder_for(el, cat), element=copy.copy(el))])
    result = repair_plans([plan], cat, cat, extra={"f": {1}})
    assert not result.repairs
    assert "behaviour change" in result.unrepaired[0].reason
