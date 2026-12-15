# Design notes

## Why the model never writes Dart

LLM-written test code fails in quiet ways: a finder for a widget that does not
exist, a `pump` in the wrong place, an assertion that always passes. NightQA keeps
the model on the one job it is good at, reading loose English, and makes it answer
in catalog ids. Everything after that is deterministic code that can be unit
tested: grounding, finder choice, escaping, code generation. A bad model answer is a
validation error with a reason, sent back once, never a broken test.

The same split lets the default planner run with no model at all. Most flows use a
handful of sentence shapes, and an offline planner that handles them is free, fast
and works in CI without secrets.

## Why scan source instead of only the running app

The source tells NightQA things a running app cannot: every screen at once, the file
and line of each widget, which labels are templates, and which keys exist. That makes
`nightqa check` possible as a static, seconds-long CI step that runs before any
emulator boots. The live tree from flutter-bridge-mcp is an optional enrichment: it
fills in runtime text and records which widgets were actually on screen.

The scanner is not a Dart parser. It tokenizes strings (with interpolation),
comments and brackets, and treats `UpperCaseName(...)` as a widget call with named
arguments. Anything it cannot read is skipped, not guessed.

## Finder choice

Keys survive copy edits, translations and restyling, so a key always wins. Tooltips
and semantics labels come next, because they are written for people and change less
often than visible text. Field hints are matched with `find.widgetWithText` so typing
goes into the field, not its label. Visible text is the last resort. When a string is
shared by unrelated widgets, the finder takes `.first` and the plan records it.

## Repair, and when not to

A step is repairable when the widget it pointed at is gone from the source. NightQA
scores every element that could replace it: same widget type, same file, nearby line,
overlapping key words and label words, and whether it is new in this version. It
accepts the best only above a threshold and with a margin over the runner-up. Then it
tries the person's own sentence against the new catalog. Then, if configured, a model
picks among the shortlist; an id outside the shortlist is rejected.

Two cases are deliberately not repaired:

- An assertion on text the person quoted. Changing the expected text would hide the
  exact regression the test exists to catch.
- A runtime failure whose widget still exists in the source. That is a behaviour or
  timing problem, and the report says so.

## Determinism

Generated files contain no timestamps, plans are stored as sorted JSON, and writing
an unchanged file is skipped. `nightqa generate` does not re-plan a flow whose
sentences have not changed and whose finders still resolve, so it never costs model
calls for nothing, and it keeps repaired plans even though the flow's wording still
names the old label. CI checks that committed tests match their plans.

## Limits

- The offline planner covers common phrasings, not all English. Unsupported sentences
  fail with a message that says how to rephrase them or to use a model.
- Live indexing goes through flutter-bridge-mcp, which talks to Android devices and
  emulators over adb.
- Widgets built entirely from variables (`Text(title)`) are only findable by key or
  by text quoted in the flow.
