"""Turn a phrase like "the add task button" into one element of the catalog.

Grounding is deliberately conservative. A guess that picks the wrong widget makes
a test that passes for the wrong reason, which is worse than no test, so a
phrase that matches two things equally well is an error that names both.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..domain import Catalog, Element, words

STOP = {
    "the", "a", "an", "on", "in", "into", "to", "of", "my", "your", "our", "this", "that",
    "called", "named", "labelled", "labeled", "with", "button", "field", "box", "input",
    "icon", "tab", "link", "checkbox", "switch", "toggle", "item", "text", "screen", "page",
    "option", "menu",
}
ROLE_WORDS = {
    "button": "button", "icon": "button", "link": "button", "tab": "button", "fab": "button",
    "field": "field", "input": "field", "box": "field", "textbox": "field",
    "checkbox": "toggle", "switch": "toggle", "toggle": "toggle",
}
MIN_SCORE = 3.0
MARGIN = 0.75


class GroundingError(ValueError):
    def __init__(self, message: str, candidates: Optional[list[Element]] = None):
        super().__init__(message)
        self.candidates = candidates or []


@dataclass
class Match:
    element: Element
    score: float


def role_hint(phrase: str) -> Optional[str]:
    for w in reversed(words(phrase)):
        if w in ROLE_WORDS:
            return ROLE_WORDS[w]
    return None


def score(phrase: str, el: Element, want: Optional[str], catalog: Catalog) -> float:
    toks = [w for w in words(phrase) if w not in STOP] or words(phrase)
    if not toks:
        return 0.0
    mine = el.tokens()
    overlap = len(set(toks) & mine)
    exact = any(phrase.strip().lower() == v.strip().lower() for v in el.labels())
    if overlap == 0 and not exact:
        return 0.0  # a role word alone ("the button") never picks a widget
    s = 6.0 * overlap / len(set(toks)) + (2.0 * overlap / len(mine) if mine else 0.0)
    if exact:
        s += 4.0
    hint = role_hint(phrase)
    if hint and el.role == hint:
        s += 2.0
    if want == "field":
        s += 1.5 if el.role == "field" else -4.0
    elif want == "tap":
        if el.interactive:
            s += 1.0
        elif el.parent and (p := catalog.get(el.parent)) and p.interactive:
            s -= 2.0  # the label inside a button: prefer the button itself
    elif want == "see" and el.role == "text":
        s += 0.5
    if el.dynamic:
        s -= 3.0
    return s


def ground(phrase: str, catalog: Catalog, want: Optional[str] = None) -> Match:
    ranked = sorted(
        (Match(e, score(phrase, e, want, catalog)) for e in catalog.elements),
        key=lambda m: m.score, reverse=True,
    )
    if not ranked or ranked[0].score < MIN_SCORE:
        near = [m.element for m in ranked[:3] if m.score > 0]
        hint = "; closest: " + ", ".join(e.describe() for e in near) if near else ""
        raise GroundingError(f'nothing on screen matches "{phrase}"{hint}', near)
    best = ranked[0]
    rivals = [m for m in ranked[1:] if best.score - m.score < MARGIN
              and not _same_thing(best.element, m.element)]
    if rivals:
        both = [best.element] + [m.element for m in rivals]
        raise GroundingError(
            f'"{phrase}" could mean ' + " or ".join(e.describe() for e in both)
            + "; quote the exact label or name the widget's key", both)
    return best


def _same_thing(a: Element, b: Element) -> bool:
    return a.parent == b.id or b.parent == a.id
