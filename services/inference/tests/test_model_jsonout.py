from __future__ import annotations

from onvizit_inference.model.jsonout import check, first_object, schema_hint, strip_reasoning

SCHEMA = {
    "type": "object",
    "properties": {"pick": {"type": "string", "enum": ["a", "b"]}},
    "required": ["pick"],
    "additionalProperties": False,
}


def test_first_object_plain_fenced_and_with_prose():
    assert first_object('{"pick": "a"}') == {"pick": "a"}
    assert first_object('```json\n{"pick": "a"}\n```') == {"pick": "a"}
    assert first_object('Here it is: {"pick": "b", "n": {"x": "}"}} and more {"z": 1}') == {
        "pick": "b",
        "n": {"x": "}"},
    }


def test_first_object_skips_unbalanced_and_non_objects():
    assert first_object("no json here") is None
    assert first_object("[1, 2]") is None
    assert first_object('{"open": ') is None
    assert first_object('{bad} then {"ok": true}') == {"ok": True}


def test_strip_reasoning_removes_think_blocks():
    assert strip_reasoning('<think>plan\nmore</think>\n{"pick": "a"}') == '{"pick": "a"}'
    assert strip_reasoning("<think>never closed") == ""
    assert strip_reasoning(" plain ") == "plain"


def test_check_returns_closed_codes():
    assert check({"pick": "a"}, SCHEMA) is None
    assert check(None, SCHEMA) == "not_json"
    assert check({"pick": "c"}, SCHEMA) == "schema_mismatch"
    assert check({"pick": "a", "extra": 1}, SCHEMA) == "schema_mismatch"
    assert check({"anything": 1}, None) is None


def test_schema_hint_is_compact_and_carries_the_schema():
    hint = schema_hint(SCHEMA)
    assert '"enum":["a","b"]' in hint
    assert "JSON" in hint
