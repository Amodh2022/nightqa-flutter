import json

import pytest

from nightqa.domain import Catalog, Element, Flow
from nightqa.flows import load_flows
from nightqa.indexing.catalog import build_catalog
from nightqa.planning import PlanningError, plan_with_rules
from nightqa.planning.grounding import GroundingError, ground
from nightqa.planning.llm import parse_json, plan_with_llm
from nightqa.providers import ScriptedProvider


def _cat(*els):
    return Catalog([Element(id=f"e{i}", file="lib/a.dart", line=i, **kw) for i, kw in enumerate(els, 1)])


def test_grounding_prefers_the_button_over_its_label(demo):
    cat = build_catalog(demo)
    m = ground("the Log in button", cat, want="tap")
    assert m.element.key == "login_button"


def test_grounding_fields_need_fields(demo):
    cat = build_catalog(demo)
    assert ground("the email field", cat, want="field").element.key == "email_field"
    assert ground("what needs doing", cat, want="field").element.key == "task_title_field"


def test_ambiguity_is_an_error_naming_both():
    cat = _cat(dict(widget="TextButton", key="save_draft", text="Save"),
               dict(widget="TextButton", key="save_final", text="Save"))
    with pytest.raises(GroundingError) as e:
        ground("Save", cat, want="tap")
    assert "save_draft" in str(e.value) and "save_final" in str(e.value)


def test_nothing_matches_is_an_error():
    cat = _cat(dict(widget="TextButton", key="ok", text="OK"))
    with pytest.raises(GroundingError):
        ground("the delete account button", cat, want="tap")


def test_plan_demo_flows(demo):
    cat = build_catalog(demo)
    plans = {f.slug: plan_with_rules(f, cat) for f in load_flows(demo / "flows", demo)}
    sign_in = plans["sign_in"]
    assert [s.action for s in sign_in.steps] == [
        "enter_text", "enter_text", "tap", "expect_visible", "expect_visible"]  # "Open the app" is implicit
    assert sign_in.steps[0].finder.value == "email_field"
    assert sign_in.steps[0].value == "demo@nightqa.dev"
    add = plans["add_task"]
    assert add.steps[6].finder.value == "save_task_button"  # Tap "Save" -> the button's key
    typed = add.steps[7]
    assert typed.finder.kind == "text" and typed.element is None  # only exists at runtime


def test_planning_errors_list_every_bad_step():
    cat = _cat(dict(widget="TextField", key="email", hint="Email"))
    flow = Flow("F", "f", ["Tap the rocket", "Do a barrel roll", 'Enter "x" in the email field'])
    with pytest.raises(PlanningError) as e:
        plan_with_rules(flow, cat)
    assert len(e.value.problems) == 2


def test_typing_into_a_button_is_refused():
    cat = _cat(dict(widget="FilledButton", key="go", text="Go"))
    with pytest.raises(PlanningError):
        plan_with_rules(Flow("F", "f", ['Type "x" into Go']), cat)


def test_parse_json_strips_fences():
    assert parse_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}


def test_llm_plan_is_validated_and_retried(demo):
    cat = build_catalog(demo)
    email = next(e for e in cat.elements if e.key == "email_field")
    login = next(e for e in cat.elements if e.key == "login_button")
    flow = Flow("Sign in", "sign_in", ["Put my address in", "Hit the sign in thing", "Expect a greeting"])
    bad = {"steps": [
        {"step": 1, "action": "enter_text", "element": "e999", "value": "a@b.co"},
        {"step": 2, "action": "tap", "element": login.id},
        {"step": 3, "action": "expect_visible", "text": "Your tasks"},
    ]}
    good = json.loads(json.dumps(bad))
    good["steps"][0]["element"] = email.id
    provider = ScriptedProvider([json.dumps(bad), json.dumps(good)])
    plan = plan_with_llm(flow, cat, provider)
    assert plan.steps[0].finder.value == "email_field"
    assert plan.steps[2].finder.kind == "text"
    assert len(provider.calls) == 2
    assert "e999" in provider.calls[1][1]  # the retry says what was wrong


def test_llm_cannot_invent_widgets(demo):
    cat = build_catalog(demo)
    reply = json.dumps({"steps": [{"step": 1, "action": "tap", "element": "e404"}]})
    with pytest.raises(PlanningError):
        plan_with_llm(Flow("F", "f", ["Tap the thing"]), cat, ScriptedProvider([reply, reply]))
