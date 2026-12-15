"""The vocabulary every other module speaks.

Nothing in here does I/O. A catalog is what the app's UI offers, a flow is what a
person wrote, and a plan is the flow pinned to concrete finders in the catalog.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from typing import Optional

# Widgets a user can act on. Anything else is only ever asserted on.
TAPPABLE = {
    "ElevatedButton", "FilledButton", "OutlinedButton", "TextButton", "IconButton",
    "FloatingActionButton", "Checkbox", "CheckboxListTile", "Switch", "SwitchListTile",
    "Radio", "RadioListTile", "ListTile", "InkWell", "GestureDetector", "PopupMenuButton",
    "PopupMenuItem", "MenuItemButton", "DropdownButton", "DropdownMenuItem", "Tab",
    "NavigationDestination", "BottomNavigationBarItem", "Chip", "ChoiceChip",
    "FilterChip", "ActionChip", "InputChip", "BackButton", "CloseButton", "Slider",
    "SegmentedButton", "ToggleButtons",
}
FIELDS = {"TextField", "TextFormField", "CupertinoTextField", "DropdownButtonFormField"}
TOGGLES = {"Checkbox", "CheckboxListTile", "Switch", "SwitchListTile", "Radio", "RadioListTile"}

ACTIONS = ("tap", "long_press", "enter_text", "expect_visible", "expect_absent", "go_back", "wait")


def base_type(widget: str) -> str:
    """`ElevatedButton.icon` and `ElevatedButton` are the same thing to a user."""
    return widget.split(".", 1)[0]


def role_of(widget: str) -> str:
    w = base_type(widget)
    if w in FIELDS:
        return "field"
    if w in TOGGLES:
        return "toggle"
    if w in TAPPABLE:
        return "button"
    if w == "Text":
        return "text"
    return "container"


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def words(text: Optional[str]) -> list[str]:
    """Lower-case word tokens, splitting snake_case, kebab-case and camelCase."""
    if not text:
        return []
    text = _CAMEL.sub(" ", text)
    return [w for w in re.split(r"[^A-Za-z0-9]+", text.lower()) if w]


@dataclass
class Element:
    """One thing on screen the tests can find, as the source code declares it."""

    id: str
    widget: str
    file: str
    line: int
    key: Optional[str] = None
    text: Optional[str] = None
    hint: Optional[str] = None
    label: Optional[str] = None
    tooltip: Optional[str] = None
    semantics: Optional[str] = None
    parent: Optional[str] = None
    dynamic: bool = False
    source: str = "static"  # "static" from lib/, "runtime" from a live widget tree
    seen_at_runtime: bool = False

    @property
    def role(self) -> str:
        return role_of(self.widget)

    @property
    def interactive(self) -> bool:
        return self.role in ("button", "field", "toggle")

    def labels(self) -> list[str]:
        return [v for v in (self.text, self.hint, self.label, self.tooltip, self.semantics) if v]

    def tokens(self) -> set[str]:
        out = set(words(self.key))
        for v in self.labels():
            out.update(words(v))
        return out

    def signature(self) -> str:
        """Identity used to tell 'the same element' across two versions of the app."""
        if self.key:
            return f"key:{self.key}"
        return f"{base_type(self.widget)}|{'|'.join(self.labels())}|{self.file}"

    def describe(self) -> str:
        bits = [self.widget]
        if self.key:
            bits.append(f"key={self.key}")
        for name in ("text", "hint", "label", "tooltip", "semantics"):
            v = getattr(self, name)
            if v:
                bits.append(f'{name}="{v}"')
        if self.dynamic:
            bits.append("(dynamic)")
        return " ".join(bits) + f"  ({self.file}:{self.line})"

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, False, "static")}

    @classmethod
    def from_dict(cls, d: dict) -> "Element":
        return cls(**d)


@dataclass
class Catalog:
    elements: list[Element] = field(default_factory=list)

    def get(self, element_id: str) -> Optional[Element]:
        return next((e for e in self.elements if e.id == element_id), None)

    def by_key(self, key: str) -> list[Element]:
        return [e for e in self.elements if e.key == key]

    def with_label(self, value: str) -> list[Element]:
        v = value.strip().lower()
        return [e for e in self.elements if any(x.strip().lower() == v for x in e.labels())]

    def to_dict(self) -> dict:
        return {"elements": [e.to_dict() for e in self.elements]}

    @classmethod
    def from_dict(cls, d: dict) -> "Catalog":
        return cls([Element.from_dict(e) for e in d.get("elements", [])])


@dataclass
class Finder:
    """How a generated test locates a widget. Rendered to Dart by codegen."""

    kind: str  # key | text | tooltip | semantics | field
    value: str
    widget: Optional[str] = None  # for kind == "field": the field's widget type
    first: bool = False  # several widgets match; act on the first

    def describe(self) -> str:
        s = f"{self.kind}:{self.value}"
        if self.widget:
            s = f"{self.kind}({self.widget}):{self.value}"
        return s + (" [first]" if self.first else "")

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, False)}

    @classmethod
    def from_dict(cls, d: dict) -> "Finder":
        return cls(**d)


@dataclass
class Step:
    index: int
    text: str  # the sentence the person wrote
    action: str
    finder: Optional[Finder] = None
    value: Optional[str] = None  # text to type, or milliseconds to wait
    element: Optional[Element] = None  # snapshot of what the finder pointed at, for repair
    note: Optional[str] = None

    def to_dict(self) -> dict:
        d: dict = {"index": self.index, "text": self.text, "action": self.action}
        if self.finder:
            d["finder"] = self.finder.to_dict()
        if self.value is not None:
            d["value"] = self.value
        if self.element:
            d["element"] = self.element.to_dict()
        if self.note:
            d["note"] = self.note
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Step":
        return cls(
            index=d["index"], text=d["text"], action=d["action"],
            finder=Finder.from_dict(d["finder"]) if d.get("finder") else None,
            value=d.get("value"),
            element=Element.from_dict(d["element"]) if d.get("element") else None,
            note=d.get("note"),
        )


@dataclass
class Flow:
    name: str
    slug: str
    steps: list[str]
    path: str = ""

    def digest(self) -> str:
        """Changes when the sentences change, not when notes around them do."""
        h = hashlib.sha256("\n".join([self.name, *self.steps]).encode("utf-8"))
        return h.hexdigest()[:16]


@dataclass
class Plan:
    flow: str
    slug: str
    source: str
    planner: str
    steps: list[Step]
    flow_hash: str = ""  # hash of the flow's sentences, so unchanged flows are not re-planned

    def to_dict(self) -> dict:
        return {"flow": self.flow, "slug": self.slug, "source": self.source,
                "planner": self.planner, "flow_hash": self.flow_hash,
                "steps": [s.to_dict() for s in self.steps]}

    @classmethod
    def from_dict(cls, d: dict) -> "Plan":
        return cls(d["flow"], d["slug"], d.get("source", ""), d.get("planner", ""),
                   [Step.from_dict(s) for s in d["steps"]], d.get("flow_hash", ""))


def finder_for(el: Element, catalog: Catalog) -> Finder:
    """Pick the most change-resistant finder for an element.

    Keys survive copy edits and translations, so they win. Tooltips and semantics
    labels come next because they are written for people and rarely change by
    accident. Visible text is the last resort.
    """
    if el.key:
        return Finder("key", el.key)
    if el.tooltip:
        return Finder("tooltip", el.tooltip, first=_ambiguous(catalog, el, el.tooltip))
    if el.semantics:
        return Finder("semantics", el.semantics, first=_ambiguous(catalog, el, el.semantics))
    if el.role == "field" and (el.hint or el.label):
        value = el.hint or el.label or ""
        return Finder("field", value, widget=base_type(el.widget),
                      first=_ambiguous(catalog, el, value))
    text = el.text or el.label or el.hint or ""
    return Finder("text", text, first=_ambiguous(catalog, el, text))


def _ambiguous(catalog: Catalog, el: Element, value: str) -> bool:
    """True when another, unrelated element shows the same string."""
    family = {el.id, el.parent}
    family.update(e.id for e in catalog.elements if e.parent == el.id)
    others = [e for e in catalog.with_label(value) if e.id not in family and e.parent not in family]
    return bool(others)


def finder_resolves(finder: Finder, catalog: Catalog) -> bool:
    """Can this finder still find something, judging by the source alone?"""
    if finder.kind == "key":
        return bool(catalog.by_key(finder.value))
    v = finder.value.strip().lower()
    for e in catalog.elements:
        if finder.kind == "tooltip" and (e.tooltip or "").strip().lower() == v:
            return True
        if finder.kind == "semantics" and (e.semantics or "").strip().lower() == v:
            return True
        if finder.kind == "field" and e.role == "field" and v in (
                (e.hint or "").strip().lower(), (e.label or "").strip().lower()):
            return True
        if finder.kind == "text" and v in [x.strip().lower() for x in e.labels()]:
            return True
    return False


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return s or "flow"
