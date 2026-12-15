from nightqa.indexing.catalog import build_catalog, load_catalog, save_catalog, scan_source


def test_demo_catalog(demo):
    cat = build_catalog(demo)
    by_key = {e.key: e for e in cat.elements if e.key}
    assert by_key["email_field"].hint == "Email"
    assert by_key["email_field"].role == "field"
    assert by_key["login_button"].text == "Log in"  # borrowed from the child Text
    assert by_key["add_task_button"].tooltip == "Add task"
    assert by_key["clear_completed_button"].tooltip == "Clear completed"
    assert by_key["empty_state"].text == "Nothing to do. Add a task with +"
    tiles = [e for e in cat.elements if e.widget == "CheckboxListTile"]
    assert tiles and tiles[0].dynamic and tiles[0].key is None
    signed_in = [e for e in cat.elements if e.text and e.text.startswith("Signed in as")]
    assert signed_in and signed_in[0].dynamic


def test_round_trip(demo, tmp_path):
    cat = build_catalog(demo)
    save_catalog(cat, tmp_path / "c.json")
    again = load_catalog(tmp_path / "c.json")
    assert [e.describe() for e in again.elements] == [e.describe() for e in cat.elements]


def test_text_from_a_variable_is_skipped_unless_keyed():
    els = scan_source("Column(children: [Text(title), Text(error, key: ValueKey('err'))])", "lib/a.dart")
    assert [e.key for e in els] == ["err"]


def test_field_labels_and_semantics():
    els = scan_source("""
    TextFormField(decoration: InputDecoration(labelText: 'Full name'))
    Semantics(label: 'Profile photo', child: Image.asset('a.png'))
    IconButton(tooltip: 'Search', icon: Icon(Icons.search), onPressed: f)
    """, "lib/a.dart")
    field = next(e for e in els if e.widget == "TextFormField")
    assert field.label == "Full name"
    assert next(e for e in els if e.widget == "IconButton").tooltip == "Search"
    assert not any(e.widget == "InputDecoration" for e in els)
