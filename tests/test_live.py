import sys
import textwrap

from nightqa.domain import Catalog, Element
from nightqa.indexing.live import MCPClient, live_rows, merge_runtime, parse_tree

TREE = """[4 widgets, showing 4]
MaterialApp  →  lib/src/app.dart:34
  LoginScreen  →  lib/src/app.dart:39
    FilledButton  →  lib/src/auth/login_screen.dart:80
      Text "Log in"  →  lib/src/auth/login_screen.dart:83
    Text "Signed in as demo@nightqa.dev"  →  lib/src/tasks/tasks_screen.dart:65
    Text "Version 1.2.3"  →  lib/src/about.dart:12
"""


def test_parse_tree():
    rows = parse_tree(TREE)
    assert rows[0] == {"widget": "MaterialApp", "text": None, "file": "lib/src/app.dart", "line": 34, "depth": 0}
    assert rows[3]["text"] == "Log in" and rows[3]["depth"] == 3


def test_merge_marks_seen_and_fills_runtime_text():
    cat = Catalog([
        Element("e1", "FilledButton", "lib/src/auth/login_screen.dart", 80, key="login_button"),
        Element("e2", "Text", "lib/src/tasks/tasks_screen.dart", 65, text="Signed in as …", dynamic=True),
    ])
    n = merge_runtime(cat, parse_tree(TREE))
    assert n == 2
    assert cat.elements[0].seen_at_runtime
    assert cat.elements[1].text == "Signed in as demo@nightqa.dev"
    extra = cat.elements[-1]
    assert extra.source == "runtime" and extra.text == "Version 1.2.3"


FAKE_SERVER = textwrap.dedent('''
    import json, sys
    TREE = %r
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        m = msg["method"]
        if m == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "fake"}}
        elif m == "tools/call" and msg["params"]["name"] == "flutter_connect":
            print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {}}), flush=True)
            result = {"content": [{"type": "text", "text": "Connected"}]}
        elif m == "tools/call" and msg["params"]["name"] == "flutter_widget_tree":
            result = {"content": [{"type": "text", "text": TREE}]}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "nope"}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
''')


def test_mcp_client_against_a_fake_bridge(tmp_path):
    server = tmp_path / "fake_bridge.py"
    server.write_text(FAKE_SERVER % TREE)
    rows = live_rows(package="dev.nightqa.demo", command=[sys.executable, str(server)])
    assert len(rows) == 6


def test_mcp_errors_are_raised(tmp_path):
    import pytest

    from nightqa.indexing.live import MCPError
    server = tmp_path / "fake_bridge.py"
    server.write_text(FAKE_SERVER % TREE)
    with MCPClient([sys.executable, str(server)]) as client:
        with pytest.raises(MCPError):
            client.request("resources/list", {})
