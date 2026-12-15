from nightqa.codegen import HARNESS_SOURCE, dart_str, finder_code, render_test, write_tests
from nightqa.domain import Finder, Plan, Step


def test_dart_strings_are_escaped():
    assert dart_str("it's $5 \\ ok\n") == "'it\\'s \\$5 \\\\ ok\\n'"


def test_finders():
    assert finder_code(Finder("key", "save")) == "find.byKey(const ValueKey('save'))"
    assert finder_code(Finder("tooltip", "Add", first=True)) == "find.byTooltip('Add').first"
    assert finder_code(Finder("field", "Email", widget="TextFormField")) == \
        "find.widgetWithText(TextFormField, 'Email')"
    assert finder_code(Finder("semantics", "Photo")) == "find.bySemanticsLabel('Photo')"


def _plan():
    return Plan("Sign in", "sign_in", "flows/sign_in.md", "rules", [
        Step(1, 'Enter "a@b.co" in email', "enter_text", Finder("key", "email"), "a@b.co"),
        Step(2, "Tap Log in", "tap", Finder("text", "Log in")),
        Step(3, "Wait 1 second", "wait", value="1000"),
        Step(4, 'I should see "Hi"', "expect_visible", Finder("text", "Hi")),
    ])


def test_render_is_deterministic_and_complete():
    a = render_test(_plan(), "my_app")
    assert a == render_test(_plan(), "my_app")
    assert "import 'package:my_app/main.dart' as app;" in a
    assert "qa.enterText(find.byKey(const ValueKey('email')), 'a@b.co')" in a
    assert "qa.wait(1000)" in a
    assert "flows/sign_in.md" in a
    assert "material.dart" in a  # needed for ValueKey


def test_material_import_only_when_used():
    plan = Plan("T", "t", "", "rules", [Step(1, "Tap Go", "tap", Finder("text", "Go"))])
    assert "material.dart" not in render_test(plan, "app")


def test_write_tests_prunes_old_files(tmp_path):
    out = tmp_path / "integration_test" / "nightqa"
    out.mkdir(parents=True)
    (out / "stale_test.dart").write_text("// old")
    write_tests(tmp_path, [_plan()], "my_app")
    names = sorted(p.name for p in out.iterdir())
    assert names == ["nightqa_harness.dart", "sign_in_test.dart"]
    assert (out / "nightqa_harness.dart").read_text() == HARNESS_SOURCE


def test_material_import_follows_the_app(tmp_path):
    from nightqa.codegen import MATERIAL_UI, material_library

    (tmp_path / "pubspec.yaml").write_text("name: my_app\ndependencies:\n  flutter:\n    sdk: flutter\n")
    assert material_library(tmp_path) == "package:flutter/material.dart"
    (tmp_path / "pubspec.yaml").write_text(
        "name: my_app\ndependencies:\n  flutter:\n    sdk: flutter\n  material_ui: ^1.0.0\n")
    assert material_library(tmp_path) == MATERIAL_UI
    write_tests(tmp_path, [_plan()], "my_app")
    out = tmp_path / "integration_test" / "nightqa"
    for f in out.glob("*.dart"):
        assert "package:flutter/material.dart" not in f.read_text()
    assert MATERIAL_UI in (out / "nightqa_harness.dart").read_text()
