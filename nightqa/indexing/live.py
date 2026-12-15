"""Enrich the catalog from a running app through flutter-bridge-mcp.

flutter-bridge-mcp (https://github.com/Amodh2022/flutter-bridge-mcp) reads the
live widget tree of a debug build on an Android device or emulator, with the
source file and line that built each widget. NightQA speaks just enough MCP over
stdio to call two of its tools, then marks which catalog elements were actually
on screen and picks up text the source does not show (strings built at runtime).
"""
from __future__ import annotations

import json
import re
import subprocess
from typing import Optional

from ..domain import Catalog, Element


class MCPError(RuntimeError):
    pass


class MCPClient:
    """A minimal MCP client: JSON-RPC 2.0, one message per line, over a child's stdio."""

    def __init__(self, command: list[str], timeout: float = 120.0):
        self.command = command
        self.timeout = timeout
        self.proc: Optional[subprocess.Popen] = None
        self._id = 0

    def __enter__(self) -> "MCPClient":
        try:
            self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except FileNotFoundError as e:
            raise MCPError(f"could not start {self.command[0]}; pip install flutter-bridge-mcp") from e
        self.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "nightqa", "version": "0.1.0"},
        })
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def __exit__(self, *exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def _send(self, msg: dict) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict) -> dict:
        assert self.proc and self.proc.stdout
        self._id += 1
        my_id = self._id
        self._send({"jsonrpc": "2.0", "id": my_id, "method": method, "params": params})
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise MCPError(f"the MCP server closed while waiting for {method}")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") != my_id:
                continue  # a notification or a reply to something else
            if "error" in msg:
                raise MCPError(f"{method}: {msg['error'].get('message', msg['error'])}")
            return msg.get("result") or {}

    def call_tool(self, name: str, arguments: dict) -> str:
        res = self.request("tools/call", {"name": name, "arguments": arguments})
        text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        if res.get("isError"):
            raise MCPError(f"{name}: {text.strip()[:300]}")
        return text


_ROW = re.compile(r"^(?P<indent>\s*)(?P<label>.+?)  →  (?P<file>.+?):(?P<line>\d+)\s*$")
_LABEL = re.compile(r'^(?P<widget>[A-Za-z_][\w.<>]*)(?:.*?"(?P<preview>.*?)"?)?$')


def parse_tree(text: str) -> list[dict]:
    """Rows of flutter_widget_tree output: widget type, preview text, file, line, depth."""
    rows = []
    for line in text.splitlines():
        m = _ROW.match(line)
        if not m:
            continue
        lm = _LABEL.match(m.group("label").strip())
        widget = lm.group("widget") if lm else m.group("label").split()[0]
        preview = (lm.group("preview") if lm else None) or None
        if preview and preview.endswith("…"):
            preview = None  # cut short by the bridge; not safe to match on
        rows.append({"widget": widget, "text": preview, "file": m.group("file"),
                     "line": int(m.group("line")), "depth": len(m.group("indent")) // 2})
    return rows


def merge_runtime(catalog: Catalog, rows: list[dict]) -> int:
    """Mark static elements seen on screen and add runtime-only text. Returns rows matched."""
    by_loc = {(e.file, e.line): e for e in catalog.elements}
    matched = 0
    next_id = len(catalog.elements) + 1
    for row in rows:
        el = by_loc.get((row["file"], row["line"]))
        if el is not None:
            el.seen_at_runtime = True
            matched += 1
            if row["text"] and el.dynamic and el.role == "text":
                el.text = row["text"]  # what the template rendered to on this run
            continue
        if row["text"] and row["widget"] in ("Text", "RichText", "SelectableText"):
            catalog.elements.append(Element(
                id=f"e{next_id}", widget=row["widget"], file=row["file"], line=row["line"],
                text=row["text"], source="runtime", seen_at_runtime=True))
            next_id += 1
    return matched


def live_rows(package: Optional[str] = None, serial: Optional[str] = None,
              command: Optional[list[str]] = None) -> list[dict]:
    args = {k: v for k, v in (("package", package), ("serial", serial)) if v}
    with MCPClient(command or ["flutter-bridge-mcp"]) as client:
        client.call_tool("flutter_connect", args)
        text = client.call_tool("flutter_widget_tree", {**args, "limit": 2000})
    return parse_tree(text)
