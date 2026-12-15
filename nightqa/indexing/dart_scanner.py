"""A small, forgiving scanner for the parts of Dart that describe a UI.

This is not a Dart parser. It tokenizes well enough to skip comments and strings
(including nested interpolation), matches brackets, and turns every
`UpperCaseName(...)` into a call node with its named arguments. That is enough to
answer "which widgets does this file build, with which keys and labels, and on
which line", which is all the planner and the repairer need.

Anything it cannot read is skipped rather than guessed. A widget whose label is
built at runtime is reported as dynamic, so nobody writes a finder against it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Tok:
    kind: str  # ident | str | punct
    value: str
    line: int
    dynamic: bool = False  # str only: contains interpolation


@dataclass
class Call:
    name: str
    line: int
    open_idx: int
    close_idx: int = -1
    parent: Optional["Call"] = None
    children: list["Call"] = field(default_factory=list)
    named: dict[str, tuple[int, int]] = field(default_factory=dict)  # arg -> token span
    positional: list[tuple[int, int]] = field(default_factory=list)


class ScanError(ValueError):
    pass


def _read_string(src: str, i: int, line: int) -> tuple[int, str, bool, int]:
    """Read a string literal starting at src[i]. Returns (end, value, dynamic, line)."""
    raw = False
    if src[i] in "rR":
        raw = True
        i += 1
    q = src[i]
    triple = src.startswith(q * 3, i)
    delim = q * 3 if triple else q
    i += len(delim)
    out: list[str] = []
    dynamic = False
    n = len(src)
    while i < n:
        if src.startswith(delim, i):
            return i + len(delim), "".join(out), dynamic, line
        c = src[i]
        if c == "\n":
            if not triple:
                raise ScanError(f"unterminated string on line {line}")
            line += 1
            out.append(c)
            i += 1
        elif c == "\\" and not raw:
            nxt = src[i + 1] if i + 1 < n else ""
            out.append({"n": "\n", "t": "\t", "'": "'", '"': '"', "\\": "\\", "$": "$"}.get(nxt, nxt))
            i += 2
        elif c == "$" and not raw:
            dynamic = True
            if i + 1 < n and src[i + 1] == "{":
                i, line = _skip_interpolation(src, i + 2, line)
            else:
                i += 1
                while i < n and (src[i].isalnum() or src[i] == "_"):
                    i += 1
            out.append("\u0000")  # placeholder: a hole the source fills at runtime
        else:
            out.append(c)
            i += 1
    raise ScanError(f"unterminated string starting on line {line}")


def _skip_interpolation(src: str, i: int, line: int) -> tuple[int, int]:
    depth = 1
    n = len(src)
    while i < n:
        c = src[i]
        if c in "'\"" or (c in "rR" and i + 1 < n and src[i + 1] in "'\""):
            i, _, _, line = _read_string(src, i, line)
            continue
        if c == "\n":
            line += 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1, line
        i += 1
    raise ScanError("unterminated interpolation")


def tokenize(src: str) -> list[Tok]:
    toks: list[Tok] = []
    i, line, n = 0, 1, len(src)
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
        elif c.isspace():
            i += 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src.startswith("/*", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if src.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif src.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    line += src[i] == "\n"
                    i += 1
        elif c in "'\"" or (c in "rR" and i + 1 < n and src[i + 1] in "'\""
                            and (i == 0 or not (src[i - 1].isalnum() or src[i - 1] == "_"))):
            start_line = line
            i, value, dynamic, line = _read_string(src, i, line)
            # Adjacent literals concatenate: 'a' 'b' is 'ab'.
            if toks and toks[-1].kind == "str":
                toks[-1].value += value
                toks[-1].dynamic = toks[-1].dynamic or dynamic
            else:
                toks.append(Tok("str", value, start_line, dynamic))
        elif c.isalpha() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            toks.append(Tok("ident", src[i:j], line))
            i = j
        else:
            toks.append(Tok("punct", c, line))
            i += 1
    return toks


_OPEN = {"(": ")", "[": "]", "{": "}"}


def calls(toks: list[Tok]) -> list[Call]:
    """Every `Name(...)` / `Name.named(...)` / `Name<T>(...)` whose name is capitalised."""
    out: list[Call] = []
    stack: list[tuple[str, Optional[Call]]] = []  # (open bracket, call if this paren opened one)
    for idx, t in enumerate(toks):
        if t.kind != "punct":
            continue
        if t.value in _OPEN:
            call = _call_at(toks, idx) if t.value == "(" else None
            if call is not None:
                parent = next((c for _, c in reversed(stack) if c is not None), None)
                call.parent = parent
                if parent:
                    parent.children.append(call)
                out.append(call)
            stack.append((t.value, call))
        elif t.value in ")]}":
            # Tolerate stray closers rather than give up on the file.
            while stack:
                opener, call = stack.pop()
                if call is not None:
                    call.close_idx = idx
                    _split_args(toks, call)
                if _OPEN[opener] == t.value:
                    break
    return [c for c in out if c.close_idx > 0]


def _call_at(toks: list[Tok], paren: int) -> Optional[Call]:
    j = paren - 1
    if j >= 0 and toks[j].kind == "punct" and toks[j].value == ">":
        # Skip a type argument list: ValueKey<String>(
        depth = 0
        while j >= 0:
            if toks[j].value == ">":
                depth += 1
            elif toks[j].value == "<":
                depth -= 1
                if depth == 0:
                    break
            j -= 1
        j -= 1
    if j < 0 or toks[j].kind != "ident":
        return None
    name = toks[j].value
    line = toks[j].line
    if j >= 2 and toks[j - 1].value == "." and toks[j - 2].kind == "ident":
        prefix = toks[j - 2].value
        if prefix[:1].isupper():
            return Call(f"{prefix}.{name}", toks[j - 2].line, paren)
        return None  # a method call on an instance, e.g. find.text(
    if not name[:1].isupper():
        return None
    if j >= 1 and toks[j - 1].value == ".":
        return None  # `.Something(` on an expression
    return Call(name, line, paren)


def _split_args(toks: list[Tok], call: Call) -> None:
    depth = 0
    start = call.open_idx + 1
    for k in range(call.open_idx + 1, call.close_idx + 1):
        t = toks[k]
        if t.kind == "punct" and t.value in _OPEN:
            depth += 1
            continue
        if t.kind == "punct" and t.value in ")]}" and k != call.close_idx:
            depth -= 1
            continue
        if (t.kind == "punct" and t.value == "," and depth == 0) or k == call.close_idx:
            if start < k:
                if (toks[start].kind == "ident" and start + 1 < k
                        and toks[start + 1].value == ":"):
                    call.named[toks[start].value] = (start + 2, k)
                else:
                    call.positional.append((start, k))
            start = k + 1


def string_arg(toks: list[Tok], span: tuple[int, int]) -> Optional[Tok]:
    """The value of an argument that is exactly one string literal."""
    a, b = span
    if b - a == 1 and toks[a].kind == "str":
        return toks[a]
    return None


def key_value(toks: list[Tok], span: tuple[int, int]) -> Optional[str]:
    """`const Key('x')`, `ValueKey('x')`, `ValueKey<String>('x')` -> 'x'."""
    a, b = span
    names = {t.value for t in toks[a:b] if t.kind == "ident"}
    if not names & {"Key", "ValueKey"}:
        return None
    strs = [t for t in toks[a:b] if t.kind == "str"]
    if len(strs) == 1 and not strs[0].dynamic:
        return strs[0].value
    return None
