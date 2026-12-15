"""Read flows: Markdown files a person writes in plain English.

    # Sign in and add a task

    1. Enter "demo@nightqa.dev" in the email field
    2. Tap the Log in button
    3. I should see "Your tasks"

The first `# ` heading names the flow. Every numbered or bulleted line is a step.
Anything else (notes, blank lines, prose) is ignored, so a flow can explain itself.
"""
from __future__ import annotations

import re
from pathlib import Path

from .domain import Flow, slugify

_STEP = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+(?P<text>.+?)\s*$")
_TITLE = re.compile(r"^\s*#\s+(?P<title>.+?)\s*$")


def parse_flow(text: str, fallback_name: str = "flow", path: str = "") -> Flow:
    name = None
    steps: list[str] = []
    in_code = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if name is None and (m := _TITLE.match(line)):
            name = m.group("title")
            continue
        if m := _STEP.match(line):
            steps.append(m.group("text"))
    name = name or fallback_name.replace("_", " ").replace("-", " ").capitalize()
    slug = slugify(Path(path).stem if path else name)
    return Flow(name=name, slug=slug, steps=steps, path=path)


def load_flows(flows_dir: Path, base: Path | None = None) -> list[Flow]:
    if not flows_dir.is_dir():
        raise FileNotFoundError(f"no flows directory at {flows_dir}")
    out = []
    for path in sorted(flows_dir.glob("*.md")):
        rel = path.relative_to(base).as_posix() if base else path.as_posix()
        flow = parse_flow(path.read_text(encoding="utf-8"), path.stem, rel)
        if flow.steps:
            out.append(flow)
    return out
