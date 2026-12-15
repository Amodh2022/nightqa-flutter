"""Markdown reports, for a terminal, a PR comment or a GitHub job summary."""
from __future__ import annotations

from typing import Optional

from .domain import Plan
from .repair import RepairResult
from .runner import FlowResult


def _cell(s: object) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def render(plans: list[Plan], results: Optional[dict[str, FlowResult]] = None,
           repair: Optional[RepairResult] = None, title: str = "NightQA report") -> str:
    out = [f"## {title}", ""]
    if results is not None:
        passed = sum(1 for r in results.values() if r.passed)
        out += [f"**{passed} of {len(results)} flows passed.**", "",
                "| Flow | Result | Steps | Time |", "|---|---|---|---|"]
        for plan in plans:
            r = results.get(plan.slug)
            if r is None:
                continue
            if r.passed:
                state = "✅ passed"
            elif r.failed_step:
                state = f"❌ failed at step {r.failed_step}"
            else:
                state = "❌ did not run"
            out.append(f"| {_cell(plan.flow)} | {state} | {len(r.steps_passed)}/{len(plan.steps)} "
                       f"| {r.seconds:.0f}s |")
        out.append("")
        for plan in plans:
            r = results.get(plan.slug)
            if r is None or r.passed:
                continue
            out.append(f"### {plan.flow}")
            if r.failed_step:
                step = next((s for s in plan.steps if s.index == r.failed_step), None)
                if step:
                    out.append(f'Step {step.index}: "{step.text}"')
                    if step.finder:
                        out.append(f"Looked for `{step.finder.describe()}`.")
            if r.error:
                out += ["", "```", r.error.strip()[:800], "```"]
            if r.screen and (r.screen.get("keys") or r.screen.get("texts")):
                keys = ", ".join(f"`{k}`" for k in r.screen.get("keys", [])[:15])
                texts = ", ".join(f'"{t}"' for t in r.screen.get("texts", [])[:15])
                out.append("")
                if keys:
                    out.append(f"On screen, keys: {keys}")
                if texts:
                    out.append(f"On screen, text: {texts}")
            elif not r.failed_step and r.log_tail:
                out += ["", "<details><summary>Last lines of output</summary>", "", "```",
                        r.log_tail[-2000:], "```", "</details>"]
            out.append("")
    if repair is not None:
        if repair.repairs:
            out += ["### Repaired", "",
                    "| Flow | Step | Was | Now | How |", "|---|---|---|---|---|"]
            for rp in repair.repairs:
                out.append(f"| {_cell(rp.flow)} | {rp.step}. {_cell(rp.text)} | `{_cell(rp.before)}` "
                           f"| `{_cell(rp.after)}` | {_cell(rp.how)}: {_cell(rp.reason)} |")
            out += ["", "The flows' wording was left as written. If a label changed on purpose, "
                        "consider updating the sentence too.", ""]
        if repair.unrepaired:
            out += ["### Needs a person", ""]
            for u in repair.unrepaired:
                out.append(f'- **{u.flow}**, step {u.step} ("{u.text}"), `{u.finder}`: {u.reason}.')
            out.append("")
        if not repair.repairs and not repair.unrepaired:
            out += ["Nothing needed repair.", ""]
    return "\n".join(out).rstrip() + "\n"
