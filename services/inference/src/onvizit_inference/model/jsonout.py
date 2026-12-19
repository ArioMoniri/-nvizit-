"""Structured output checked on our side, whatever the endpoint claims to enforce."""

from __future__ import annotations

import json
import re
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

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
