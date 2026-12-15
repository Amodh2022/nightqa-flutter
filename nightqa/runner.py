"""Run generated tests with `flutter test` and read what each step did."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .codegen import OUT_DIR

MARKER = "NIGHTQA "


@dataclass
class FlowResult:
    slug: str
    passed: bool
    steps_passed: list[int] = field(default_factory=list)
    failed_step: Optional[int] = None
    error: Optional[str] = None
    screen: Optional[dict] = None  # keys, texts and tooltips on screen at the failure
    seconds: float = 0.0
    log_tail: str = ""
    finished: bool = False  # the harness reached qa.done()

    @property
    def crashed(self) -> bool:
        """Failed before or outside any step: a build error, a crash, a timeout."""
        return not self.passed and self.failed_step is None


def parse_events(output: str) -> list[dict]:
    events = []
    for line in output.splitlines():
        i = line.find(MARKER + "{")
        if i < 0:
            continue
        try:
            events.append(json.loads(line[i + len(MARKER):].strip()))
        except json.JSONDecodeError:
            continue  # a line cut short by the device log
    return events


def result_from_output(slug: str, output: str, exit_code: int, seconds: float = 0.0) -> FlowResult:
    r = FlowResult(slug=slug, passed=False, seconds=seconds,
                   log_tail="\n".join(output.splitlines()[-40:]))
    for ev in parse_events(output):
        if ev.get("flow") not in (None, slug):
            continue
        kind = ev.get("event")
        if kind == "step" and ev.get("status") == "pass":
            r.steps_passed.append(int(ev["index"]))
        elif kind == "step" and ev.get("status") == "fail" and r.failed_step is None:
            r.failed_step = int(ev["index"])
            r.error = ev.get("error")
        elif kind == "screen" and r.screen is None:
            r.screen = {k: ev.get(k, []) for k in ("keys", "texts", "tooltips")}
        elif kind == "done":
            r.finished = True
    r.passed = exit_code == 0 and r.failed_step is None
    if not r.passed and r.failed_step is None and r.error is None:
        r.error = _last_error(output) or f"flutter test exited with code {exit_code}"
    return r


def _last_error(output: str) -> Optional[str]:
    lines = output.splitlines()
    for i, line in enumerate(lines):
        if "EXCEPTION CAUGHT" in line or " Error: " in f" {line}" or "Could not build" in line:
            return " ".join(x.strip() for x in lines[i:i + 4] if x.strip())[:600]
    return None


Exec = Callable[[list[str], Path, int], tuple[int, str]]


def _exec(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"") if isinstance(e.stdout, bytes) else (e.stdout or "")
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return 124, out + f"\nTimed out after {timeout}s"


def flutter_command(slug: str, device: Optional[str], flutter: str = "flutter") -> list[str]:
    test = (OUT_DIR / f"{slug}_test.dart").as_posix()
    cmd = [flutter, "test", test, "--reporter", "expanded"]
    if device:
        cmd += ["-d", device]
    return cmd


def run_flow(app_dir: Path, slug: str, device: Optional[str] = None, timeout: int = 900,
             exec_fn: Optional[Exec] = None, flutter: Optional[str] = None) -> FlowResult:
    exec_fn = exec_fn or _exec
    if exec_fn is _exec and shutil.which(flutter or "flutter") is None:
        raise FileNotFoundError("flutter is not on PATH; install Flutter to run tests")
    started = time.monotonic()
    code, output = exec_fn(flutter_command(slug, device, flutter or "flutter"), app_dir, timeout)
    return result_from_output(slug, output, code, time.monotonic() - started)
