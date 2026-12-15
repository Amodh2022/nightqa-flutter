"""The whole loop on a copy of the demo app, with `flutter test` faked."""
import subprocess
import sys

from nightqa import runner
from nightqa.cli import main
from tests.conftest import ROOT


def _redesign(app):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "simulate_redesign.py"), str(app)],
                   check=True, capture_output=True)


def test_generate_check_repair(demo, capsys):
    app = str(demo)
    assert main(["generate", "--app", app]) == 0
    assert (demo / "integration_test" / "nightqa" / "sign_in_test.dart").exists()
    assert main(["check", "--app", app]) == 0

    # Generating again changes nothing and re-plans nothing.
    before = {p: p.read_text() for p in (demo / "integration_test").rglob("*.dart")}
    assert main(["generate", "--app", app]) == 0
    assert {p: p.read_text() for p in (demo / "integration_test").rglob("*.dart")} == before
    assert "unchanged" in capsys.readouterr().out

    _redesign(demo)
    assert main(["check", "--app", app]) == 1
    report = demo / "report.md"
    assert main(["repair", "--app", app, "--report", str(report)]) == 0
    assert "sign_in_button" in report.read_text()
    assert main(["check", "--app", app]) == 0
    # The flows still say "Log in"; generate keeps the repaired plans instead of failing.
    assert main(["generate", "--app", app]) == 0


def test_check_notices_hand_edits_and_new_flows(demo, capsys):
    app = str(demo)
    main(["generate", "--app", app])
    test = demo / "integration_test" / "nightqa" / "sign_in_test.dart"
    test.write_text(test.read_text() + "// tweak\n")
    (demo / "flows" / "sign_out.md").write_text("# Sign out\n1. Tap the sign out button\n")
    assert main(["check", "--app", app]) == 1
    out = capsys.readouterr().out
    assert "edited by hand" in out and "no test yet" in out


def test_run_repairs_and_reruns(demo, monkeypatch):
    app = str(demo)
    main(["generate", "--app", app])
    _redesign(demo)
    calls = []

    def fake_exec(cmd, cwd, timeout):
        test = (cwd / cmd[2]).read_text()
        calls.append(cmd[2])
        if "login_button" in test:
            return 1, ('NIGHTQA {"flow":"sign_in","event":"step","index":1,"status":"pass"}\n'
                       'NIGHTQA {"flow":"sign_in","event":"step","index":3,"status":"fail",'
                       '"error":"nothing on screen matches"}\n')
        return 0, 'NIGHTQA {"flow":"sign_in","event":"done"}\n'

    monkeypatch.setattr(runner, "_exec", fake_exec)
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/flutter")
    report = demo / "run.md"
    code = main(["run", "--app", app, "--flow", "sign_in", "--repair", "--report", str(report)])
    assert code == 0
    assert len(calls) == 2  # failed, repaired, passed
    text = report.read_text()
    assert "1 of 1 flows passed" in text and "sign_in_button" in text


def test_run_repairs_every_flow_and_keeps_other_tests(demo, monkeypatch):
    # Regression: repairing the first flow used to prune the other tests and
    # overwrite the old catalog that later repairs diff against.
    app = str(demo)
    main(["generate", "--app", app])
    _redesign(demo)
    out = demo / "integration_test" / "nightqa"
    calls = []

    def fake_exec(cmd, cwd, timeout):
        path = cwd / cmd[2]
        slug = path.name.removesuffix("_test.dart")
        calls.append(cmd[2])
        if not path.exists():
            return 1, "Failed to load: Does not exist.\n"
        if "email_field" in path.read_text():
            return 1, ('NIGHTQA {"flow":"%s","event":"step","index":1,"status":"fail",'
                       '"error":"nothing on screen matches"}\n' % slug)
        return 0, 'NIGHTQA {"flow":"%s","event":"done"}\n' % slug

    monkeypatch.setattr(runner, "_exec", fake_exec)
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/flutter")
    before = sorted(p.name for p in out.glob("*_test.dart"))
    code = main(["run", "--app", app, "--repair", "--report", str(demo / "run.md")])
    assert code == 0, (demo / "run.md").read_text()
    assert sorted(p.name for p in out.glob("*_test.dart")) == before
    assert len(calls) == 2 * len(before)  # each flow fails once, then passes
    assert main(["check", "--app", app]) == 0
