"""C-FLOW v1.0.1: read a pack's items whatever shape the caller holds.

The engine works on a :class:`~onvizit_protocols.compiler.CompiledPack` (``pack.items`` is a mapping,
``pack.item_order`` a sequence); a service may hold a plain mapping pack (``pack["items"]`` as a dict keyed
by id, or a list of item mappings with ``id``). The v1.0.1 readers (the harm words at the booth, the
handover's staff lines) read a pack only through these helpers, so a pack of either shape never raises on
their path.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["field", "item_ids", "item_order", "items"]


def items(pack: Any) -> dict[str, Any]:
    """item id → item (an item object or a mapping), in the pack's order."""
    raw = pack.get("items") if isinstance(pack, Mapping) else getattr(pack, "items", None)
    if callable(raw):  # a mapping-like object whose ``items`` is the dict method, not item data
        raw = None
    if isinstance(raw, Mapping):
        return {str(k): v for k, v in raw.items()}
    if isinstance(raw, (list, tuple)):
        out: dict[str, Any] = {}
        for entry in raw:
            ident = field(entry, "id")
            if ident is not None:
                out[str(ident)] = entry
        return out
    return {}


def item_ids(pack: Any) -> frozenset[str]:
    """The pack's item ids (empty for a pack of no known shape)."""
    return frozenset(items(pack))


def item_order(pack: Any) -> list[str]:
    """The pack's item order: ``item_order`` where the pack has one, else the order of its items."""
    order = pack.get("item_order") if isinstance(pack, Mapping) else getattr(pack, "item_order", None)
    if isinstance(order, (list, tuple)):
        return [str(i) for i in order]
    return list(items(pack))


def field(item: Any, name: str, default: Any = None) -> Any:
    """An item's attribute (``item.name``) or key (``item["name"]``)."""
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)
