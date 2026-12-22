"""Structured output checked on our side, whatever the endpoint claims to enforce."""

from __future__ import annotations

import json
import re
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, best_match

_THINK = re.compile(r"<think>.*?(</think>|\Z)", re.DOTALL | re.IGNORECASE)
_DECODER = json.JSONDecoder()


def strip_reasoning(text: str) -> str:
    """The answer without ``<think>…</think>`` blocks (an unclosed block runs to the end)."""
    return _THINK.sub("", text).strip()


def first_object(text: str) -> dict[str, Any] | None:
    """The first complete JSON object in ``text`` (prose and code fences around it are ignored)."""
    start = text.find("{")
    while start != -1:
        try:
            value, _ = _DECODER.raw_decode(text, start)
        except ValueError:
            value = None
        if isinstance(value, dict):
            return value
        start = text.find("{", start + 1)
    return None


def check(data: dict[str, Any] | None, schema: dict[str, Any] | None) -> str | None:
    """None when ``data`` satisfies ``schema``; else a reject code (never the offending value)."""
    if schema is None:
        return None
    if data is None:
        return "not_json"
    try:
        valid = Draft202012Validator(schema).is_valid(data)
    except SchemaError:
        return "schema_mismatch"
    return None if valid else "schema_mismatch"


def failure(data: Any, schema: dict[str, Any] | None) -> tuple[str, str] | None:
    """Where ``data`` breaks ``schema``: a JSON pointer into the answer and the schema keyword, such as
    ``("/sentences/0/text", "maxLength")``. Never the offending value. ``("", "not_json")`` when there is
    no object at all, ``("", "schema")`` when the schema itself is broken; None when it fits."""
    if schema is None:
        return None
    if data is None:
        return "", "not_json"
    try:
        error = best_match(Draft202012Validator(schema).iter_errors(data))
    except SchemaError:
        return "", "schema"
    if error is None:
        return None
    pointer = "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in error.absolute_path)
    return pointer, str(error.validator)


#: Keywords guided decoding commonly refuses (an HTTP 400 for the whole request; vLLM's xgrammar backend
#: refuses ``uniqueItems`` for one) or ignores. They are left out of the schema sent to the endpoint and
#: still checked here, on our side.
WIRE_DROPPED = frozenset(
    {
        "$schema",
        "$id",
        "uniqueItems",
        "contains",
        "minContains",
        "maxContains",
        "format",
        "minProperties",
        "maxProperties",
        "propertyNames",
        "patternProperties",
        "multipleOf",
        "dependentRequired",
        "dependentSchemas",
        "unevaluatedProperties",
        "unevaluatedItems",
    }
)
#: Keys whose value is a map of names to schemas (the names are data, not keywords).
_SCHEMA_MAPS = frozenset({"properties", "$defs", "definitions"})


def wire_schema(schema: Any) -> Any:
    """``schema`` as it is sent to an endpoint: :data:`WIRE_DROPPED` keywords removed at every level."""
    if isinstance(schema, list):
        return [wire_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in WIRE_DROPPED:
            continue
        if key in _SCHEMA_MAPS and isinstance(value, dict):
            out[key] = {name: wire_schema(sub) for name, sub in value.items()}
        elif key in {"enum", "const", "required", "default", "examples"}:
            out[key] = value
        else:
            out[key] = wire_schema(value)
    return out


#: The one property of the object a closed-choice answer is wrapped in on the wire (``{"answer": ...}``).
CHOICE_KEY = "answer"


def choice_schema(choices: tuple[str, ...] | list[str]) -> dict[str, Any]:
    """A closed choice as a JSON schema: an object with one property that is one of ``choices``."""
    return {
        "type": "object",
        "properties": {CHOICE_KEY: {"type": "string", "enum": list(choices)}},
        "required": [CHOICE_KEY],
        "additionalProperties": False,
    }


_FENCE = re.compile(r"^\s*```[A-Za-z0-9_-]*\s*|\s*```\s*$")


def unwrap_choice(text: str, choices: tuple[str, ...] | list[str]) -> str:
    """The choice an answer names: ``{"answer": "x"}``, ``"x"``, a fenced ``x`` or ``X.`` all give ``x``.
    Text that names none of ``choices`` comes back stripped and unchanged otherwise."""
    obj = first_object(text)
    if obj is not None and isinstance(obj.get(CHOICE_KEY), str):
        text = obj[CHOICE_KEY]
    bare = _FENCE.sub("", text).strip().strip("`").strip().strip('"').strip("'").strip().rstrip(".").strip()
    if bare in choices:
        return bare
    folded = {c.casefold(): c for c in choices}
    return folded.get(bare.casefold(), bare)


def schema_hint(schema: dict[str, Any]) -> str:
    """Instruction suffix that states the schema, for endpoints without server-side constraints."""
    compact = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    return (
        "\n\nReply with exactly one JSON object and nothing else: no prose, no code fence. "
        "It must satisfy this JSON Schema:\n" + compact
    )


def choices_hint(choices: tuple[str, ...]) -> str:
    listed = json.dumps(list(choices), ensure_ascii=False, separators=(",", ":"))
    return "\n\nReply with exactly one of these values and nothing else:\n" + listed


def repair_hint(reject: str) -> str:
    """Fixed text plus a reject code. The rejected answer is never echoed back."""
    return (
        f"\n\nYour previous reply was rejected ({reject}). "
        "Reply again and follow the output format above exactly."
    )
