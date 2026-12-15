"""Build the UI catalog for a Flutter app from its `lib/` sources."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from ..domain import FIELDS, TAPPABLE, Catalog, Element, base_type
from .dart_scanner import Call, ScanError, Tok, calls, key_value, string_arg, tokenize

# Named arguments that carry a human-readable label.
_LABEL_ARGS = {
    "hintText": "hint", "labelText": "label", "tooltip": "tooltip",
    "semanticsLabel": "semantics", "semanticLabel": "semantics", "label": "label",
    "message": "tooltip",
}
_TEXT_WIDGETS = {"Text", "SelectableText", "Text.rich"}


def build_catalog(app_dir: Path) -> Catalog:
    lib = app_dir / "lib"
    if not lib.is_dir():
        raise FileNotFoundError(f"{lib} does not exist; point --app at a Flutter project")
    elements: list[Element] = []
    for path in sorted(lib.rglob("*.dart")):
        if path.name.endswith((".g.dart", ".freezed.dart")):
            continue
        rel = path.relative_to(app_dir).as_posix()
        try:
            elements.extend(scan_source(path.read_text(encoding="utf-8"), rel, start=len(elements)))
        except ScanError:
            continue  # one unreadable file should not hide the rest of the app
    return Catalog(elements)


def scan_source(src: str, rel: str, start: int = 0) -> list[Element]:
    toks = tokenize(src)
    found = calls(toks)
    out: list[Element] = []
    made: dict[int, Element] = {}  # id(Call) -> Element

    for call in found:
        el = _element_for(call, toks, rel)
        if el is None:
            continue
        el.id = f"e{start + len(out) + 1}"
        parent = _nearest_made(call, made)
        if parent is not None:
            el.parent = parent.id
        made[id(call)] = el
        out.append(el)

    # Interactive widgets borrow the label of the text drawn inside them, so
    # "tap the Save button" can find a button that only says Save in a child Text.
    for call in found:
        el = made.get(id(call))
        if el is None or not el.interactive:
            continue
        if el.text is None:
            el.text = _first_child_text(call, toks, made)
        if el.role == "field":
            for sub in _descendants(call):
                if sub.name == "InputDecoration":
                    _apply_labels(el, sub, toks)
    return out


def _element_for(call: Call, toks: list[Tok], rel: str) -> Optional[Element]:
    widget = call.name
    bt = base_type(widget)
    el = Element(id="", widget=widget, file=rel, line=call.line)
    if "key" in call.named:
        el.key = key_value(toks, call.named["key"])
        el.dynamic = el.key is None  # e.g. ValueKey('task_${task.id}')
    if widget in _TEXT_WIDGETS and call.positional:
        tok = string_arg(toks, call.positional[0])
        if tok is None:
            return el if el.key else None  # Text(variable): only findable by key
        if tok.dynamic:
            el.dynamic = True
            el.text = tok.value.replace("\u0000", "…")
        else:
            el.text = tok.value
        return el
    _apply_labels(el, call, toks)
    interesting = el.key or bt in TAPPABLE or bt in FIELDS or el.tooltip or el.semantics
    if bt in ("InputDecoration", "Semantics") and not el.key:
        return None  # labels for the field around them, not elements of their own
    return el if interesting else None


def _apply_labels(el: Element, call: Call, toks: list[Tok]) -> None:
    for arg, attr in _LABEL_ARGS.items():
        if attr is None or arg not in call.named:
            continue
        tok = string_arg(toks, call.named[arg])
        if tok is not None and not tok.dynamic and getattr(el, attr) is None:
            setattr(el, attr, tok.value)


def _descendants(call: Call):
    for c in call.children:
        yield c
        yield from _descendants(c)


def _nearest_made(call: Call, made: dict[int, Element]) -> Optional[Element]:
    p = call.parent
    while p is not None:
        if id(p) in made:
            return made[id(p)]
        p = p.parent
    return None


def _first_child_text(call: Call, toks: list[Tok], made: dict[int, Element]) -> Optional[str]:
    for sub in _descendants(call):
        el = made.get(id(sub))
        if el is not None and el.interactive:
            continue  # a nested button's label belongs to that button
        if sub.name in _TEXT_WIDGETS and el is not None and el.text and not el.dynamic:
            return el.text
    return None


def save_catalog(catalog: Catalog, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(catalog.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_catalog(path: Path) -> Catalog:
    return Catalog.from_dict(json.loads(path.read_text(encoding="utf-8")))
