"""Thin, tolerant access to ``onvizit_protocols`` facade objects (EngineState and friends)."""

from __future__ import annotations

import dataclasses
import enum
from collections.abc import Mapping
from typing import Any, Protocol


class EngineFacade(Protocol):
    def replay(self, events: list[dict[str, Any]]) -> Any: ...

    def static_next(self, state: Any) -> Any: ...

    def choose_next(self, state: Any, ranked: Any) -> Any: ...

    def merge_plan(self, state: Any, add_items: list[str]) -> Any: ...

    def patient_summary(self, state: Any) -> dict[str, Any]: ...

    def clinician_note(self, state: Any) -> Any: ...


class RegistryFacade(Protocol):
    def departments(self) -> Any: ...

    def pack_hash(self, dept: str) -> str: ...


def get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def to_plain(obj: Any) -> Any:
    """Convert pydantic models, dataclasses, enums, sets and tuples into JSON-ready values."""
    if obj is None or isinstance(obj, str | int | float | bool):
        return obj
    if isinstance(obj, enum.Enum):
        return to_plain(obj.value)
    if hasattr(obj, "model_dump"):
        return to_plain(obj.model_dump(mode="json"))
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_plain(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, Mapping):
        return {str(k): to_plain(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [to_plain(v) for v in obj]
    if isinstance(obj, set | frozenset):
        return sorted(to_plain(v) for v in obj)
    return str(obj)


def item_id_of(choice: Any) -> str | None:
    """``static_next``/``choose_next`` may return an id, a question object or None."""
    if choice is None or isinstance(choice, str):
        return choice
    value = get(choice, "item_id")
    return str(value) if value is not None else None


def department_code(state: Any) -> str | None:
    dept = get(state, "department")
    if dept is None or isinstance(dept, str):
        return dept
    return get(dept, "code")


def eligible_ids(state: Any) -> list[str]:
    return [i for i in (item_id_of(x) for x in (get(state, "eligible") or [])) if i]


def triage_of(state: Any) -> dict[str, Any]:
    t = to_plain(get(state, "triage")) or {}
    return {
        "level": t.get("level", "GREEN"),
        "rules_fired": list(t.get("rules_fired") or []),
        "yellow_review": t.get("yellow_review", False),
    }


def departments_list(registry: RegistryFacade) -> list[dict[str, str]]:
    out = []
    for d in registry.departments() or []:
        if isinstance(d, str):
            out.append({"code": d, "name_tr": d})
        else:
            code = get(d, "code")
            out.append({"code": code, "name_tr": get(d, "name_tr", code)})
    return out


def catalogue(registry: RegistryFacade, department: str, fallback_ids: list[str]) -> list[dict[str, Any]]:
    """Item specs (ids, labels, kinds, option codes) of a department pack, for the AI lanes.

    Uses ``registry.pack(dept).items`` when the registry exposes compiled packs; otherwise ids only.
    """
    pack_fn = getattr(registry, "pack", None)
    if not callable(pack_fn):
        return [{"item_id": i} for i in fallback_ids]
    items = get(pack_fn(department), "items") or {}
    out = []
    for item_id, item in items.items():
        unit = get(item, "unit")
        out.append(
            {
                "item_id": item_id,
                "label_tr": get(item, "label_tr") or "",
                "kind": get(item, "kind"),
                "options": [
                    {"code": get(o, "code"), "text_tr": get(o, "text_tr") or ""}
                    for o in get(item, "options") or []
                ],
                "unit": None
                if unit is None
                else {"code": get(unit, "code"), "text_tr": get(unit, "text_tr") or ""},
                "red_flag": bool(get(item, "red_flag", False)),
                "tier": get(item, "tier"),
            }
        )
    return out
