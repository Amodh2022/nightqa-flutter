from nightqa.runner import flutter_command, parse_events, result_from_output, run_flow

PASSING = """\
00:01 +0: loading integration_test/nightqa/sign_in_test.dart
flutter: NIGHTQA {"flow":"sign_in","event":"start"}
flutter: NIGHTQA {"flow":"sign_in","event":"step","index":1,"status":"start"}
flutter: NIGHTQA {"flow":"sign_in","event":"step","index":1,"status":"pass"}
NIGHTQA {"flow":"sign_in","event":"step","index":2,"status":"pass"}
NIGHTQA {"flow":"sign_in","event":"done"}
00:09 +1: All tests passed!
"""

FAILING = """\
NIGHTQA {"flow":"sign_in","event":"step","index":1,"status":"pass"}
NIGHTQA {"flow":"sign_in","event":"step","index":2,"status":"fail","target":"key:login_button","error":"nothing on screen matches Found 0 widgets with key [<'login_button'>]"}
NIGHTQA {"flow":"sign_in","event":"screen","index":2,"keys":["sign_in_button"],"texts":["Sign in"],"tooltips":[]}
NIGHTQA {"flow":"sign_in","event":"step","index":2,"stat
00:12 +0 -1: Some tests failed.
"""


def test_parse_events_skips_noise_and_cut_lines():
    assert len(parse_events(FAILING)) == 3


def test_passing_result():
    r = result_from_output("sign_in", PASSING, 0)
    assert r.passed and r.finished and r.steps_passed == [1, 2]


def test_failing_result_keeps_the_screen():
    r = result_from_output("sign_in", FAILING, 1)
    assert not r.passed and r.failed_step == 2
    assert "login_button" in r.error
    assert r.screen["keys"] == ["sign_in_button"]
    assert not r.crashed


def test_build_failure_is_a_crash():
    out = "lib/main.dart:3:1: Error: Expected ';' after this.\nFailed to build"
    r = result_from_output("sign_in", out, 1)
    assert r.crashed and "Expected" in r.error


def test_run_flow_uses_the_device(tmp_path):
    seen = {}

    def fake(cmd, cwd, timeout):
        seen["cmd"] = cmd
        return 0, PASSING

    r = run_flow(tmp_path, "sign_in", device="linux", exec_fn=fake)
    assert r.passed
    assert seen["cmd"] == flutter_command("sign_in", "linux")
    assert seen["cmd"][-2:] == ["-d", "linux"]
