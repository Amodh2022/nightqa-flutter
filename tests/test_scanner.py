from nightqa.indexing.dart_scanner import calls, key_value, string_arg, tokenize


def test_strings_comments_and_interpolation():
    toks = tokenize("""
    // Text('not real')
    /* nested /* block */ Text('also not') */
    Text('a' 'b');
    Text("Hi $name");
    Text('cost: \\$5');
    Text(r'raw $x');
    """)
    strings = [(t.value, t.dynamic) for t in toks if t.kind == "str"]
    assert ("ab", False) in strings  # adjacent literals are one string
    assert any(d for v, d in strings if v.startswith("Hi "))
    assert ("cost: $5", False) in strings
    assert ("raw $x", False) in strings
    assert not any("not real" in v or "also not" in v for v, _ in strings)


def test_calls_named_args_and_nesting():
    src = """
    FilledButton(
      key: const ValueKey('save'),
      onPressed: () => save(),
      child: const Text('Save'),
    )
    """
    toks = tokenize(src)
    found = calls(toks)
    names = [c.name for c in found]
    assert names[:3] == ["FilledButton", "ValueKey", "Text"]
    button = found[0]
    assert set(button.named) >= {"key", "onPressed", "child"}
    assert key_value(toks, button.named["key"]) == "save"
    text = next(c for c in found if c.name == "Text")
    assert text.parent is button
    assert string_arg(toks, text.positional[0]).value == "Save"


def test_lowercase_and_method_calls_are_not_widgets():
    toks = tokenize("final x = build(context); foo.Bar(1); setState(() {});")
    assert [c.name for c in calls(toks)] == []


def test_named_constructors_and_generics():
    toks = tokenize("ElevatedButton.icon(onPressed: f, label: Text('Go')); ValueListenableBuilder<int>(builder: b)")
    names = [c.name for c in calls(toks)]
    assert "ElevatedButton.icon" in names
    assert "ValueListenableBuilder" in names


def test_dynamic_key_is_not_a_static_key():
    toks = tokenize("CheckboxListTile(key: ValueKey('task_${t.id}'))")
    c = calls(toks)[0]
    assert key_value(toks, c.named["key"]) is None
