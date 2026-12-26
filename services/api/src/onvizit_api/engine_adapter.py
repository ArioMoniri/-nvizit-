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
        # The cloud's default when a state carries no triage (GREEN, as before); the pod's flow 2 gives
        # ``level: None`` itself and keeps it (owner decision 145: red or non-red, never a level).
        "level": t.get("level", "GREEN"),
        "rules_fired": list(t.get("rules_fired") or []),
        "yellow_review": t.get("yellow_review", False),
    }


_TR_ALPHABET = "abcçdefgğhıijklmnoöprsştuüvyz"


def turkish_sort_key(name: str) -> tuple[int, ...]:
    """Turkish alphabetical order (ç after c, ı before i, ...); other characters sort after letters."""
    folded = name.replace("I", "ı").replace("İ", "i").lower()
    return tuple(_TR_ALPHABET.index(c) if c in _TR_ALPHABET else len(_TR_ALPHABET) + ord(c) for c in folded)


def departments_list(registry: RegistryFacade) -> list[dict[str, Any]]:
    """Every department, by Turkish name in Turkish alphabetical order, the general fallback last."""
    from onvizit_api.languages import department_names

    out: list[dict[str, Any]] = []
    for d in registry.departments() or []:
        if isinstance(d, str):
            code, name = d, d
        else:
            code = get(d, "code")
            name = get(d, "name_tr", code)
        out.append({"code": code, "name_tr": name, "names": department_names(registry, code)})
    return sorted(out, key=lambda d: (d["code"] == "genel", turkish_sort_key(str(d["name_tr"]))))


def _localized_packs(registry: RegistryFacade, department: str) -> list[Any]:
    """Complete translations of a department pack (evidence words in every language). The signed texts:
    wording changed in the admin panel is shown and spoken, it never changes how an answer is read."""
    localized = getattr(registry, "signed_localized", None) or getattr(registry, "localized", None)
    status = getattr(registry, "language_status", None)
    if not callable(localized) or not callable(status):
        return []
    out = []
    for lang in ("en", "ar", "ru"):
        if status(lang).complete:
            out.append(localized(department, lang))
    return out


def catalogue(registry: RegistryFacade, department: str, fallback_ids: list[str]) -> list[dict[str, Any]]:
    """Item specs (ids, labels, kinds, option codes) of a department pack, for the AI lanes.

    Uses ``registry.pack(dept).items`` when the registry exposes compiled packs; otherwise ids only.
    """
    pack_fn = getattr(registry, "pack", None)
    if not callable(pack_fn):
        return [{"item_id": i} for i in fallback_ids]
    items = get(pack_fn(department), "items") or {}
    locs = _localized_packs(registry, department)
    out = []
    for item_id, item in items.items():
        unit = get(item, "unit")
        spec = {
            "item_id": item_id,
            "label_tr": get(item, "label_tr") or "",
            "label_texts": [t for t in (loc.labels.get(item_id) for loc in locs) if t],
            "kind": get(item, "kind"),
            "options": [
                {
                    "code": get(o, "code"),
                    "text_tr": get(o, "text_tr") or "",
                    "texts": [
                        t for t in ((loc.options.get(item_id) or {}).get(get(o, "code")) for loc in locs) if t
                    ],
                    # C3 (pack revision 9): signed reader synonyms; never shown or spoken.
                    "aliases": list(get(o, "aliases_tr") or []),
                }
                for o in get(item, "options") or []
            ],
            "unit": None
            if unit is None
            else {"code": get(unit, "code"), "text_tr": get(unit, "text_tr") or ""},
            "red_flag": bool(get(item, "red_flag", False)),
            "tier": get(item, "tier"),
            # Never asked: filled only from the words of an answer to this source item.
            "derived_from": get(item, "derived_from"),
            # Pack revision 15: a derived item filled from a second answer too (``allergy_group_clash``).
            "derived_also_from": list(get(item, "derived_also_from") or ()) or None,
            "staff_only": True if get(item, "staff_only") else None,
        }
        out.append({k: v for k, v in spec.items() if v is not None})
    return out
