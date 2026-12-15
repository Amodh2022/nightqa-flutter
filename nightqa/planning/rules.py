"""An offline planner: plain-English patterns, no model, no key, no cost.

It understands the handful of sentence shapes that cover most UI flows. Anything
else is reported as unsupported so a person can rephrase it or switch to an LLM
planner, rather than being silently skipped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

Q = r"[\"“”'‘’]"
QUOTED = re.compile(r"[\"“](.+?)[\"”]|[‘'](.+?)[’']")


@dataclass
class Intent:
    action: str
    target: Optional[str] = None  # phrase to ground, or None
    quoted: Optional[str] = None  # exact on-screen text the person quoted
    value: Optional[str] = None  # text to type, milliseconds to wait


class UnsupportedStep(ValueError):
    pass


def _quoted(s: str) -> Optional[str]:
    m = QUOTED.search(s)
    return (m.group(1) or m.group(2)) if m else None


_ENTER = re.compile(
    rf"^(?:enter|type|input|write|fill in)\s+{Q}(?P<value>.*?){Q}\s+(?:in|into|in to|on)\s+(?P<target>.+)$", re.I)
_FILL = re.compile(rf"^(?:fill|fill in|fill out|set)\s+(?P<target>.+?)\s+(?:with|to)\s+{Q}(?P<value>.*?){Q}$", re.I)
_LONG = re.compile(r"^(?:long[- ]press|press and hold|hold)\s+(?:on\s+)?(?P<target>.+)$", re.I)
_TAP = re.compile(r"^(?:tap|click|press|select|choose|hit|open|toggle|check|tick|untick|uncheck|mark)"
                  r"\s+(?:on\s+)?(?P<target>.+?)(?:\s+as\s+(?:done|complete|completed))?$", re.I)
_SEE_NOT = re.compile(r"^(?:i\s+)?(?:should\s+not|shouldn't|must\s+not|do\s+not|don't|no\s+longer)\s+"
                      r"(?:see|find)\s+(?P<target>.+)$|^(?P<t2>.+?)\s+(?:is|should be)\s+(?:gone|hidden|not visible)$",
                      re.I)
_SEE = re.compile(r"^(?:i\s+)?(?:should\s+)?(?:see|expect|verify|confirm|assert|check that i see)\s+(?:that\s+)?"
                  r"(?P<target>.+)$|^(?P<t2>.+?)\s+(?:is|should be)\s+(?:visible|shown|on screen)$", re.I)
_BACK = re.compile(r"^(?:go|navigate|press)\s+back$|^back$", re.I)
_WAIT = re.compile(r"^wait(?:\s+for)?\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<unit>ms|milliseconds?|s|secs?|seconds?)$", re.I)
_LAUNCH = re.compile(r"^(?:open|launch|start)\s+(?:the\s+)?app$", re.I)


def parse(step: str) -> Intent:
    s = step.strip().rstrip(".!")
    if _LAUNCH.match(s):
        return Intent("launch")
    if _BACK.match(s):
        return Intent("go_back")
    if m := _WAIT.match(s):
        n = float(m.group("n"))
        ms = n if m.group("unit").lower().startswith("m") else n * 1000
        return Intent("wait", value=str(int(ms)))
    if m := _ENTER.match(s) or _FILL.match(s):
        return Intent("enter_text", target=m.group("target"), value=m.group("value"))
    if m := _SEE_NOT.match(s):
        t = m.group("target") or m.group("t2")
        return Intent("expect_absent", target=t, quoted=_quoted(t))
    if m := _SEE.match(s):
        t = m.group("target") or m.group("t2")
        return Intent("expect_visible", target=t, quoted=_quoted(t))
    if m := _LONG.match(s):
        t = m.group("target")
        return Intent("long_press", target=t, quoted=_quoted(t))
    if m := _TAP.match(s):
        t = m.group("target")
        return Intent("tap", target=t, quoted=_quoted(t))
    raise UnsupportedStep(
        f'the offline planner does not understand "{step}". Start the step with tap, enter, '
        'type, should see, should not see, go back or wait, or use an LLM provider.')
