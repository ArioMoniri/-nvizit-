"""C-FLOW v1.0.1: the signed harm-words tables at the booth (``onvizit_protocols.harm_words``).

Each story turn and each typed or spoken reply is read with the table of whoever holds the device: the
relative's (``proxy_selfharm``) in a proxy visit, except while the device is handed to the patient; the
patient's own otherwise. A match is logged once per item as ``harm_words_told`` (the item, the vaulted
words, the table); the engine latches the item's signed RED from that event (P15) and never reads a table.
The words go to the staff «Dikkat» verbatim (:func:`said_lines`), never to the relative or the patient.
"""

from __future__ import annotations

import logging
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from onvizit_protocols import harm_words, pack_access
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.engine_adapter import department_code, get, to_plain
from onvizit_api.vault import parse_text_ref

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded

logger = logging.getLogger("onvizit.harm_words")

EVENT = "harm_words_told"
#: The ``rule_id`` prefix of the «Dikkat» line of each table's words.
SAID_PREFIX: dict[str, str] = {"proxy_selfharm": "proxy_said_", "firstperson_selfharm": "patient_said_"}


@cache
def _tables(directory: str) -> dict[str, harm_words.HarmTable]:
    return harm_words.load_tables(directory)


def tables(packs_dir: str) -> dict[str, harm_words.HarmTable]:
    """The signed tables of ``content/decision/harm_words`` beside ``packs_dir``, loaded once."""
    return _tables(str(harm_words.tables_dir(Path(packs_dir).parent)))


def informant_of(state: Any) -> harm_words.Informant:
    """Who holds the device now: the relative in a proxy visit, unless it is handed to the patient, and
    the parent answering in a child pack (the engine's own rule for ``harm_words_told``)."""
    proxy = get(state, "informant") == "proxy"
    open_ = (to_plain(get(state, "handover")) or {}).get("state") == "open"
    return "proxy" if (proxy and not open_) or get(state, "answerer") == "parent" else "patient"


def pack_items(
    svc: BoothService, dept: str, loaded_tables: dict[str, harm_words.HarmTable]
) -> frozenset[str]:
    """The item ids of ``dept``'s pack, read through ``onvizit_protocols.pack_access`` (a compiled pack or a
    mapping pack). Addendum 8: no failure here may drop a matched harm RED, so when the pack cannot be read
    every row is read as if the pack carried its item (the stricter reading): a match is logged and the engine
    latches the item's signed RED and label (``harm_words.RED_OF``) whether or not the pack has the item."""
    try:
        return pack_access.item_ids(svc.s.registry.pack(dept))
    except Exception as exc:  # noqa: BLE001 - a RED is never lost to a pack lookup
        logger.warning("harm_words_pack_unreadable dept=%s error=%s", dept, type(exc).__name__)
        return frozenset(row.item_id for table in loaded_tables.values() for row in table.rows)


async def check(
    svc: BoothService, db: AsyncSession, loaded: Loaded, text: str, ref: str | None, informant: str
) -> list[str]:
    """Read ``text`` (already vaulted as ``ref``, or vaulted here as a reply) with the table of
    ``informant``; log one ``harm_words_told`` per item not logged before. Returns the items logged."""
    dept = department_code(loaded.state)
    if not dept or not isinstance(text, str) or not text.strip():
        return []
    told = {str(x.get("item_id")) for x in to_plain(get(loaded.state, "harm_words")) or []}
    loaded_tables = tables(svc.s.settings.packs_dir)
    items = pack_items(svc, dept, loaded_tables)
    logged: list[str] = []
    for table in loaded_tables.values():
        for found in harm_words.match(table, text, items, informant):  # type: ignore[arg-type]
            if found.item_id in told:
                continue
            if ref is None:
                ref = await svc.s.vault.put_text(db, loaded.session_id, "reply", text)
            payload = {"item_id": found.item_id, "text_ref": ref, "table": table.table_id}
            await svc.append(db, loaded, EVENT, payload)
            told.add(found.item_id)
            logged.append(found.item_id)
            logger.info("harm_words_told session_id=%s item=%s", loaded.session_id, found.item_id)
    return logged


async def said_lines(svc: BoothService, db: AsyncSession, state: Any) -> list[dict[str, Any]]:
    """The staff «Dikkat» line of each logged ``harm_words_told``: the words as written, verbatim, no
    label (``proxy_said_<item>`` for a relative's, ``patient_said_<item>`` for the patient's own)."""
    out: list[dict[str, Any]] = []
    for x in to_plain(get(state, "harm_words")) or []:
        ref = parse_text_ref(x.get("text_ref"))
        words = await svc.s.vault.get(db, ref) if ref is not None else None
        prefix = SAID_PREFIX.get(str(x.get("table")))
        if prefix is None or not isinstance(words, str) or not words.strip():
            continue
        out.append(
            {"rule_id": f"{prefix}{x['item_id']}", "item_ids": [x["item_id"]], "text_tr": words.strip()}
        )
    return out
