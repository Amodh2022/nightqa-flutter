"""The `nightqa` command."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

from . import __version__
from .codegen import OUT_DIR, material_library, render_test, write_tests
from .domain import Catalog, Plan
from .flows import load_flows
from .indexing.catalog import build_catalog, load_catalog, save_catalog
from .planning import PlanningError, plan_with_rules
from .project import Project
from .providers import NAMES, ProviderError, get_provider
from .repair import RepairResult, drifted_steps, repair_plans
from .report import render
from .runner import FlowResult, run_flow


def _say(msg: str = "") -> None:
    print(msg, flush=True)


def _write_report(text: str, path: Optional[str]) -> None:
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
        _say(f"Report written to {path}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def _catalog(project: Project, live: bool = False, package: Optional[str] = None,
             serial: Optional[str] = None) -> Catalog:
    catalog = build_catalog(project.app)
    if live:
        from .indexing.live import live_rows, merge_runtime
        rows = live_rows(package, serial)
        n = merge_runtime(catalog, rows)
        _say(f"Live tree: {len(rows)} widgets, {n} matched to source.")
    return catalog


def cmd_index(args) -> int:
    project = Project.at(args.app, args.flows)
    catalog = _catalog(project, args.live, args.package, args.serial)
    save_catalog(catalog, project.catalog_path)
    interactive = sum(1 for e in catalog.elements if e.interactive)
    keyed = sum(1 for e in catalog.elements if e.key)
    _say(f"Indexed {len(catalog.elements)} elements ({interactive} interactive, {keyed} with keys) "
         f"into {project.catalog_path.relative_to(project.app)}")
    if args.verbose:
        for e in catalog.elements:
            _say(f"  {e.id}: {e.describe()}")
    return 0


def _plan(flow, catalog: Catalog, provider) -> Plan:
    if provider is None:
        plan = plan_with_rules(flow, catalog)
    else:
        from .planning.llm import plan_with_llm
        plan = plan_with_llm(flow, catalog, provider)
    plan.flow_hash = flow.digest()
    return plan


def _still_valid(plan: Plan, catalog: Catalog) -> bool:
    return not drifted_steps(plan, catalog)


def cmd_generate(args) -> int:
    project = Project.at(args.app, args.flows)
    package = project.package_name()
    catalog = _catalog(project)
    provider = get_provider(args.provider, args.model)
    existing = {p.slug: p for p in project.load_plans()}
    plans: list[Plan] = []
    failed = 0
    for flow in load_flows(project.flows, project.app):
        old = existing.get(flow.slug)
        if old and not args.force and old.flow_hash == flow.digest() and _still_valid(old, catalog):
            plans.append(old)
            _say(f"  = {flow.name}: unchanged")
            continue
        try:
            plan = _plan(flow, catalog, provider)
        except PlanningError as e:
            failed += 1
            _say(f"  ✗ {flow.name}")
            for p in e.problems:
                _say(f"      {p}")
            if old:
                plans.append(old)  # keep the last good test rather than deleting it
            continue
        except ProviderError as e:
            _say(f"  ✗ {flow.name}: {e}")
            return 2
        plans.append(plan)
        _say(f"  ✓ {flow.name}: {len(plan.steps)} steps ({plan.planner})")
    for plan in plans:
        project.save_plan(plan)
    project.prune_plans({p.slug for p in plans})
    save_catalog(catalog, project.catalog_path)
    write_tests(project.app, plans, package, args.entrypoint)
    _say(f"Wrote {len(plans)} test file(s) to {OUT_DIR.as_posix()}/")
    return 1 if failed else 0


def cmd_check(args) -> int:
    project = Project.at(args.app, args.flows)
    catalog = build_catalog(project.app)
    plans = project.load_plans()
    if not plans:
        _say("No plans yet. Run `nightqa generate` first.")
        return 1
    package = project.package_name()
    material = material_library(project.app)
    flows = {f.slug: f for f in load_flows(project.flows, project.app)}
    problems = 0
    for plan in plans:
        flow = flows.get(plan.slug)
        if flow is None:
            _say(f"  ✗ {plan.flow}: its flow file is gone; run `nightqa generate`")
            problems += 1
            continue
        if flow.digest() != plan.flow_hash:
            _say(f"  ✗ {plan.flow}: the flow changed since its test was generated; run `nightqa generate`")
            problems += 1
        test = project.app / OUT_DIR / f"{plan.slug}_test.dart"
        if not test.exists() or test.read_text(encoding="utf-8") != render_test(plan, package, args.entrypoint, material):
            _say(f"  ✗ {plan.flow}: {test.relative_to(project.app)} is missing or edited by hand")
            problems += 1
        for step in drifted_steps(plan, catalog):
            _say(f'  ✗ {plan.flow}, step {step.index} ("{step.text}"): '
                 f"nothing in the app matches `{step.finder.describe()}` any more")
            problems += 1
    for slug, flow in flows.items():
        if slug not in {p.slug for p in plans}:
            _say(f"  ✗ {flow.name}: no test yet; run `nightqa generate`")
            problems += 1
    if problems:
        _say(f"{problems} problem(s). `nightqa repair` fixes renamed widgets.")
        return 1
    _say(f"All {len(plans)} tests match the app and their flows.")
    return 0


def _old_catalog(project: Project) -> Catalog | None:
    return load_catalog(project.catalog_path) if project.catalog_path.exists() else None


def _apply_repair(project: Project, plans: list[Plan], catalog: Catalog, provider,
                  old_catalog: Catalog | None, extra=None,
                  entrypoint: str = "main.dart") -> RepairResult:
    """Repair `plans` in place, save the changed ones and rewrite only their tests.

    `plans` may be a subset of the project's flows, so other tests are never pruned here.
    The caller saves the new catalog once every repair is done, because later repairs
    still need the old one to diff against.
    """
    result = repair_plans(plans, catalog, old_catalog, provider, extra)
    changed = [p for p in plans if p.slug in result.changed_plans]
    for plan in changed:
        project.save_plan(plan)
    if changed:
        write_tests(project.app, changed, project.package_name(), entrypoint, prune=False)
    return result


def cmd_repair(args) -> int:
    project = Project.at(args.app, args.flows)
    plans = project.load_plans()
    catalog = build_catalog(project.app)
    provider = get_provider(args.provider, args.model)
    result = _apply_repair(project, plans, catalog, provider, _old_catalog(project),
                           entrypoint=args.entrypoint)
    save_catalog(catalog, project.catalog_path)
    for r in result.repairs:
        _say(f'  ✓ {r.flow}, step {r.step} ("{r.text}"): {r.before} → {r.after} ({r.how})')
    for u in result.unrepaired:
        _say(f'  ✗ {u.flow}, step {u.step} ("{u.text}"): {u.reason}')
    if not result.repairs and not result.unrepaired:
        _say("Nothing needed repair.")
    _write_report(render(plans, repair=result, title="NightQA repair"), args.report)
    return 1 if result.unrepaired else 0


def cmd_run(args) -> int:
    project = Project.at(args.app, args.flows)
    plans = project.load_plans()
    if args.flow:
        plans = [p for p in plans if p.slug in set(args.flow)]
    if not plans:
        _say("No tests to run. Run `nightqa generate` first.")
        return 1
    provider = get_provider(args.provider, args.model) if args.repair else None
    results: dict[str, FlowResult] = {}
    combined = RepairResult()
    old_catalog = _old_catalog(project) if args.repair else None
    catalog = None
    for plan in plans:
        attempts = 0
        while True:
            _say(f"▶ {plan.flow}")
            r = run_flow(project.app, plan.slug, args.device, args.timeout)
            results[plan.slug] = r
            _say(f"  {'passed' if r.passed else 'failed'}"
                 + (f" at step {r.failed_step}: {(r.error or '').splitlines()[0][:160]}"
                    if r.failed_step else "") + f" ({r.seconds:.0f}s)")
            if r.passed or not args.repair or attempts >= args.max_attempts or r.crashed:
                break
            attempts += 1
            catalog = catalog or build_catalog(project.app)
            res = _apply_repair(project, [plan], catalog, provider, old_catalog,
                                {plan.slug: {r.failed_step}} if r.failed_step else None,
                                args.entrypoint)
            combined.repairs += res.repairs
            combined.unrepaired += [u for u in res.unrepaired
                                    if (u.flow, u.step) not in {(x.flow, x.step) for x in combined.unrepaired}]
            if not res.changed_plans:
                break
            _say(f"  repaired {len(res.repairs)} step(s); running again")
    if catalog is not None:
        save_catalog(catalog, project.catalog_path)
    text = render(plans, results, combined if args.repair else None)
    _say()
    _say(text)
    _write_report(text, args.report)
    return 0 if all(r.passed for r in results.values()) else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="nightqa",
        description="Write Flutter integration tests from plain-English flows, and repair them "
                    "when the UI changes.")
    p.add_argument("--version", action="version", version=f"nightqa {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp, provider: bool = False):
        sp.add_argument("--app", default=".", help="Flutter project directory (default: .)")
        sp.add_argument("--flows", help="flows directory (default: <app>/flows)")
        sp.add_argument("--entrypoint", default="main.dart",
                        help="file under lib/ whose main() starts the app (default: main.dart)")
        if provider:
            sp.add_argument("--provider", choices=NAMES,
                            help="planner: rules (offline, default), anthropic or openai. "
                                 "Also NIGHTQA_PROVIDER.")
            sp.add_argument("--model", help="model name. Also NIGHTQA_MODEL.")

    sp = sub.add_parser("index", help="build the UI catalog from lib/ (and optionally a running app)")
    common(sp)
    sp.add_argument("--live", action="store_true", help="also read the live widget tree via flutter-bridge-mcp")
    sp.add_argument("--package", help="Android application id, for --live")
    sp.add_argument("--serial", help="device serial, for --live")
    sp.add_argument("-v", "--verbose", action="store_true", help="list every element")
    sp.set_defaults(func=cmd_index)

    sp = sub.add_parser("generate", help="plan flows and write integration tests")
    common(sp, provider=True)
    sp.add_argument("--force", action="store_true", help="re-plan every flow, even unchanged ones")
    sp.set_defaults(func=cmd_generate)

    sp = sub.add_parser("check", help="fail if tests are stale or point at widgets that no longer exist")
    common(sp)
    sp.set_defaults(func=cmd_check)

    sp = sub.add_parser("repair", help="re-point tests at renamed or reworded widgets")
    common(sp, provider=True)
    sp.add_argument("--report", help="write a markdown report here")
    sp.set_defaults(func=cmd_repair)

    sp = sub.add_parser("run", help="run the tests with flutter test, repairing on failure")
    common(sp, provider=True)
    sp.add_argument("-d", "--device", help="flutter device id, e.g. linux, macos, emulator-5554")
    sp.add_argument("--flow", action="append", help="only this flow (slug); repeatable")
    sp.add_argument("--repair", action="store_true", help="repair and rerun a flow that fails")
    sp.add_argument("--max-attempts", type=int, default=2, help="repair attempts per flow (default 2)")
    sp.add_argument("--timeout", type=int, default=900, help="seconds per flow (default 900)")
    sp.add_argument("--report", help="write a markdown report here")
    sp.set_defaults(func=cmd_run)
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, ProviderError) as e:
        _say(f"nightqa: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
