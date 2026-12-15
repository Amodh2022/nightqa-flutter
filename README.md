# NightQA for Flutter

**Write what a user does in plain English. Get Flutter integration tests. When the UI changes, NightQA repairs the tests and tells you exactly what it changed.**

[![CI](https://github.com/Amodh2022/nightqa-flutter/actions/workflows/ci.yml/badge.svg)](https://github.com/Amodh2022/nightqa-flutter/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%E2%80%933.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)

```markdown
# Add a task

1. Enter "demo@nightqa.dev" in the email field
2. Enter "hunter22" in the password field
3. Tap the Log in button
4. Tap the add task button
5. Type "Buy oat milk" into the what needs doing field
6. Tap "Save"
7. I should see "Buy oat milk"
```

```console
$ nightqa generate --app example
  ✓ Add a task: 7 steps (rules)
Wrote 1 test file(s) to integration_test/nightqa/

$ nightqa run --app example --device linux
▶ Add a task
  passed (24s)
```

## The problem

UI tests are the tests teams most want and least keep. They are slow to write, they
need someone who knows the widget tree, and they break whenever a designer renames a
button. A test suite that fails every sprint for reasons that are not bugs teaches
everyone to ignore it.

NightQA attacks both ends:

- **Writing.** Product people, QA and developers describe a flow the way they would
  explain it to a colleague. NightQA finds the widgets in your source and writes a
  normal `integration_test` file you can read, commit and run anywhere Flutter runs.
- **Keeping.** When the UI changes, `nightqa check` fails in CI before anything
  runs, and `nightqa repair` re-points each broken step at the widget that replaced
  it, with a report that says what changed and why it believes the match. Steps it
  is not sure about are left for a person, never guessed.

## How it works

```mermaid
flowchart LR
    subgraph inputs[" "]
        flows["flows/*.md<br/>plain English"]
        lib["lib/**/*.dart"]
        live["running app<br/>(optional)"]
    end
    lib --> indexer["Indexer<br/>Dart scanner"]
    live -. flutter-bridge-mcp .-> indexer
    indexer --> catalog[("UI catalog<br/>keys, labels,<br/>file:line")]
    flows --> planner["Planner<br/>rules or LLM"]
    catalog --> planner
    planner --> plans[(".nightqa/plans<br/>step → finder")]
    plans --> codegen["Code generator"]
    codegen --> tests["integration_test/<br/>nightqa/*_test.dart"]
    tests --> runner["Runner<br/>flutter test"]
    runner -->|step events| report["Report"]
    runner -->|failed step| repair["Repairer"]
    catalog --> repair
    repair --> plans
```

1. **Index.** A small, forgiving Dart scanner reads `lib/` and records every widget a
   test could touch: buttons, fields, toggles, anything with a key, tooltip or
   semantics label, with the file and line that builds it. Labels built at runtime
   (`'Hi $name'`) are marked dynamic so nothing is ever matched against them.
   With `--live`, NightQA also asks
   [flutter-bridge-mcp](https://github.com/Amodh2022/flutter-bridge-mcp) for the
   live widget tree of the app running on a device, and merges what it sees.
2. **Plan.** Each sentence becomes an action and a target in the catalog. The
   offline planner understands the common sentence shapes with no model and no key.
   With `--provider anthropic` (or any OpenAI-compatible endpoint), a model reads
   freer wording, but it can only answer with catalog ids, its answer is validated,
   and a rejected answer is sent back once with the reasons. **The model never
   writes Dart**, so it cannot invent a widget or a finder.
3. **Generate.** Plans become ordinary Dart, byte-for-byte the same for the same
   plan. Finders prefer what survives redesigns: a key, then a tooltip or semantics
   label, then a field's hint, and visible text last.
4. **Run.** A tiny harness wraps each step and prints a `NIGHTQA {json}` line as it
   starts, passes or fails, plus the keys and texts on screen when it fails. The
   runner reads those lines, so a failure is reported as a sentence, not a stack
   trace.
5. **Repair.** For each step whose target disappeared, NightQA compares the old
   element with what appeared in the new source (same widget type, same file, nearby
   line, overlapping key and label), then re-reads the person's sentence, then, if a
   model is configured, asks it to pick among the shortlisted candidates. It only
   accepts a clear winner.

## Quickstart

Python 3.10+ and Flutter on your path. No API key needed.

```bash
pip install git+https://github.com/Amodh2022/nightqa-flutter
cd your_flutter_app
flutter pub add 'dev:integration_test:{"sdk":"flutter"}'
mkdir flows && $EDITOR flows/sign_in.md     # write a flow
nightqa generate                            # writes integration_test/nightqa/
nightqa run --device <device id>            # flutter devices lists them
```

Or try the demo app in this repo:

```bash
git clone https://github.com/Amodh2022/nightqa-flutter && cd nightqa-flutter
pip install -e .
cd example && flutter create --platforms=linux . && cd ..   # or android, macos, ...
nightqa run --app example --device linux
```

### Writing flows

A flow is a Markdown file. The first `#` heading names it, every numbered or bulleted
line is a step, and everything else is ignored, so a flow can explain itself.

| You write | NightQA does |
|---|---|
| `Enter "a@b.co" in the email field`, `Type "x" into Notes`, `Fill Name with "Ada"` | types into the field |
| `Tap the Save button`, `Tap "Save"`, `Tick "Call the bank"`, `Open settings` | taps it |
| `Long press the photo` | long-presses it |
| `I should see "Welcome"`, `"Welcome" is visible` | waits for it, then asserts |
| `I should not see "Error"`, `the spinner is gone` | waits for it to go, then asserts |
| `Go back`, `Wait 2 seconds` | navigates back, waits |

Quote exact on-screen text when you can. Text that only exists at runtime, like a
task you typed two steps earlier, is matched by its text when the test runs.
If a phrase could mean two widgets, planning fails and names both, rather than
picking one and producing a test that passes for the wrong reason.

### Commands

| Command | What it does |
|---|---|
| `nightqa index [--live --package id]` | Build the UI catalog (`-v` lists every element) |
| `nightqa generate [--provider anthropic] [--force]` | Plan flows and write tests. Unchanged flows are not re-planned. |
| `nightqa check` | Exit 1 if a test points at a widget that is gone, a flow changed, or a generated file was edited |
| `nightqa repair [--report r.md]` | Re-point broken steps; report what changed and what needs a person |
| `nightqa run --device d [--repair] [--flow slug]` | Run with `flutter test`; with `--repair`, repair a failing flow and rerun it |

### Models

| Provider | Setup |
|---|---|
| `rules` (default) | Nothing. Offline and free. |
| `anthropic` | `pip install "nightqa[anthropic]"`, then `ANTHROPIC_API_KEY` or `ant auth login`. Defaults to `claude-sonnet-5-5`; set `NIGHTQA_MODEL` to change it. |
| `openai` | Any OpenAI-compatible endpoint, including Ollama and LM Studio: `NIGHTQA_MODEL`, `NIGHTQA_BASE_URL`, and `NIGHTQA_API_KEY` or `OPENAI_API_KEY`. |

Keys are read from the environment only. Nothing is written to disk.

## GitHub Action

```yaml
- uses: Amodh2022/nightqa-flutter@main
  with:
    command: check          # fail the PR when a UI change breaks a test
    app-path: .
```

```yaml
- uses: subosito/flutter-action@v2
- uses: Amodh2022/nightqa-flutter@main
  with:
    command: run
    device: linux           # runs under xvfb on Linux runners
    repair: true
    provider: anthropic     # optional
    api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

The report goes to the job summary and to `nightqa-report.md`.

## Demo: a redesign, caught and repaired

The [CI workflow](.github/workflows/ci.yml) proves the whole loop on every push, on
a real Linux build of the [demo app](example):

1. The four generated tests pass against the app as written.
2. [`scripts/simulate_redesign.py`](scripts/simulate_redesign.py) renames the sign-in
   button (`login_button` → `sign_in_button`, "Log in" → "Sign in"), renames the email
   field's key, rewords a tooltip and relabels Save as "Add".
3. `nightqa check` fails, naming the 8 broken steps across 4 flows.
4. `nightqa run --repair` runs each flow, sees it fail at the first renamed widget,
   repairs it and runs it again until it passes.

The tooltip and label changes break nothing, because those steps find their widgets
by key. The repair report reads like this (from the run on this repo's demo app):

| Flow | Step | Was | Now | How |
|---|---|---|---|---|
| Sign in | 1. Enter "demo@nightqa.dev" in the email field | `key:email_field` | `key:email_input` | diff: same TextField in lib/src/auth/login_screen.dart, score 16.0 vs 7.0 |
| Sign in | 3. Tap the Log in button | `key:login_button` | `key:sign_in_button` | diff: same FilledButton in lib/src/auth/login_screen.dart, score 10.4 vs 3.8 |

Download the `nightqa-reports` artifact from any CI run to see the full reports and
the repaired tests.

## What NightQA will not do

- **Rewrite an assertion on text you quoted.** If the flow says
  `I should see "Welcome"` and the app now says "Hello", that may be the bug. The
  report says so and leaves it to you.
- **Paper over a behaviour change.** If a step fails but its widget still exists in
  the source, the report calls it a likely behaviour or timing problem, not a
  renamed widget, and nothing is changed.
- **Guess.** Ambiguous phrases fail planning with both candidates named. Repair
  accepts a match only with a clear margin over the next best.

## Layout

```
nightqa/
  indexing/     Dart scanner, catalog builder, live tree via MCP
  planning/     rules planner, grounding, LLM planner
  codegen.py    Dart test and harness generation
  runner.py     flutter test + step events
  repair.py     catalog diff, re-grounding, model tie-break
  report.py     markdown reports
  providers/    anthropic, openai-compatible
example/        demo Flutter app, flows, generated tests and plans
scripts/        simulate_redesign.py
tests/          65 unit tests, no Flutter needed
```

More detail on the design decisions is in [design.md](design.md).

## Development

```bash
pip install -e ".[dev]"
pytest -q && ruff check .
nightqa check --app example
```

## Licence

MIT. See [LICENSE](LICENSE).
