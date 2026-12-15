import pytest

from nightqa.flows import load_flows, parse_flow
from nightqa.planning.rules import UnsupportedStep, parse


def test_parse_flow_ignores_prose_and_code():
    f = parse_flow("""# Checkout
Some notes about why this matters.

1. Tap "Buy"
- I should see "Thanks"

```
3. not a step
```
""", path="flows/checkout.md")
    assert f.name == "Checkout"
    assert f.slug == "checkout"
    assert f.steps == ['Tap "Buy"', 'I should see "Thanks"']


def test_digest_tracks_sentences_only():
    a = parse_flow("# X\nnotes\n1. Tap Go")
    b = parse_flow("# X\nother notes\n1. Tap Go")
    c = parse_flow("# X\n1. Tap Stop")
    assert a.digest() == b.digest() != c.digest()


def test_demo_flows_load(demo):
    flows = load_flows(demo / "flows", demo)
    assert {f.slug for f in flows} == {"sign_in", "add_task", "complete_task", "invalid_email"}


@pytest.mark.parametrize("text,action,target,value", [
    ('Enter "a@b.co" in the email field', "enter_text", "the email field", "a@b.co"),
    ("Fill the name field with 'Ada'", "enter_text", "the name field", "Ada"),
    ("Tap the Log in button", "tap", "the Log in button", None),
    ('Click on "Save"', "tap", '"Save"', None),
    ('Mark "Call mum" as done', "tap", '"Call mum"', None),
    ("Long press the photo", "long_press", "the photo", None),
    ('I should see "Welcome"', "expect_visible", '"Welcome"', None),
    ('"Welcome" is visible', "expect_visible", '"Welcome"', None),
    ("I should not see the error", "expect_absent", "the error", None),
    ("Go back", "go_back", None, None),
    ("Wait 2 seconds", "wait", None, "2000"),
    ("Wait for 300ms", "wait", None, "300"),
])
def test_rules(text, action, target, value):
    i = parse(text)
    assert (i.action, i.target, i.value) == (action, target, value)


def test_launch_and_quotes():
    assert parse("Open the app").action == "launch"
    assert parse("Tap “Save”").quoted == "Save"


def test_unsupported_is_loud():
    with pytest.raises(UnsupportedStep):
        parse("Make sure everything feels snappy")
