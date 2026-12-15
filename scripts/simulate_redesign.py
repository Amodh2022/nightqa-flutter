"""Apply a small redesign to the demo app, the kind that breaks UI tests.

    python scripts/simulate_redesign.py example

- The sign-in button is renamed: key `login_button` -> `sign_in_button`, label
  "Log in" -> "Sign in".
- The email field's key changes: `email_field` -> `email_input`.
- The add-task button's tooltip changes: "Add task" -> "Create task".
- The dialog's Save button now says "Add".

The first two break the generated tests. The last two do not, because those tests
find the widgets by key. CI runs this, checks that `nightqa check` notices, then
runs `nightqa repair` and the tests again.
"""
from __future__ import annotations

import sys
from pathlib import Path

EDITS = {
    "lib/src/auth/login_screen.dart": [
        ("ValueKey('login_button')", "ValueKey('sign_in_button')"),
        ("const Text('Log in')", "const Text('Sign in')"),
        ("ValueKey('email_field')", "ValueKey('email_input')"),
    ],
    "lib/src/tasks/tasks_screen.dart": [
        ("tooltip: 'Add task'", "tooltip: 'Create task'"),
    ],
    "lib/src/tasks/add_task_dialog.dart": [
        ("const Text('Save')", "const Text('Add')"),
    ],
}


def main(app: str) -> int:
    root = Path(app)
    for rel, edits in EDITS.items():
        path = root / rel
        src = path.read_text(encoding="utf-8")
        for old, new in edits:
            if old not in src:
                print(f"{rel}: expected to find {old!r}; was the redesign already applied?")
                return 1
            src = src.replace(old, new)
        path.write_text(src, encoding="utf-8")
        print(f"redesigned {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "example"))
