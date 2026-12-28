"""C-FLOW v1.0.1: the signed self-harm and harm-to-others word tables (owner, 2026-12-29, "Sign as drafted").

Two tables in ``content/decision/harm_words``, each signed as a whole (its file's sha256 in
``content/packs/SIGNOFF.md``):

* ``proxy_selfharm.yaml``: a relative's third-person words in a proxy visit (signed C-FLOW draft 2);
* ``firstperson_selfharm.yaml``: the patient's own first-person words (signed C-FLOW first-person draft).

One function reads both (:func:`match`): the table, the words, the pack and who wrote them in, and out the
items the words state with the clause that states each. Matching is the signed cue mechanism: text folded
(lower case, ı→i, ş→s, ğ→g, ü→u, ö→o, ç→c), a cue is consecutive word prefixes. A cue does not fire only when
a denial comes AFTER it in the same denial clause (ends at «.», «?», «!», «;», «,», «ama», «fakat», «ancak»):
«yok», «değil…», or a negated speech, thought or completion verb (the table's stems, and «söz et-»). A cue
right after one of its row's ``not_after`` words does not fire. No kin guard and no fear skip: the words are
the risk statement. Text only: the engine latches RED from the logged event (``harm_words_told``), never by
reading a table (P15).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

__all__ = [
    "RED_OF",
    "TABLES",
    "HarmMatch",
    "HarmRow",
    "HarmTable",
    "fold",
    "items_of",
    "load_table",
    "load_tables",
    "match",
    "tables_dir",
]

_FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇâÂîÎûÛ", "iissgguuoocCaaiiuu")
#: The clauses a cue is read in: sentence ends, «,» and the contrast words (the signed denial clause).
_CLAUSE = re.compile(r"[.?!;,]")
_CONTRAST = re.compile(r"\b(?:ama|fakat|ancak)\b")
_WORD = re.compile(r"[a-z]+")

Informant = Literal["patient", "proxy"]

#: The signed red rule, script and the pack that carries them, of each item a table names: the RED a match
#: latches is the item's own (common_genel's self-harm, psikiyatri's harm to others), with its staff text
#: and label, in every department (the pack of the visit need not carry the item).
RED_OF: dict[str, tuple[str, str, str]] = {
    "self_harm_thoughts": ("r_self_harm_thoughts", "s_red_self_harm", "genel"),
    "harm_to_others": ("r_harm_to_others", "s_red_harm_others", "psikiyatri"),
}

#: The table files (``content/decision/harm_words/<id>.yaml``), by table id.
TABLES: tuple[str, ...] = ("proxy_selfharm", "firstperson_selfharm")


def fold(text: str) -> str:
    """The signed folding: Turkish letters to their plain forms, lower case, accents dropped."""
    lowered = text.translate(_FOLD).lower()
    return unicodedata.normalize("NFKD", lowered).encode("ascii", "ignore").decode()


@dataclass(frozen=True)
class HarmRow:
    """One item's cues. ``scope``: ``pack`` fires only in a pack that carries the item (the signed scope (a)
    of the relative's self-harm statement); ``visit`` fires in every department (owner, 2026-12-29: the
    patient's own words, and a relative's harm to others, everywhere)."""

    item_id: str
    cues: tuple[tuple[str, ...], ...]
    scope: Literal["pack", "visit"]
    not_after: tuple[str, ...] = ()


@dataclass(frozen=True)
class HarmTable:
    table_id: str
    informant: Informant
    rows: tuple[HarmRow, ...]
    denial_words: frozenset[str]
    denial_prefix: tuple[str, ...]
    denial_stems: tuple[str, ...]
    negative: re.Pattern[str]
    sha256: str


@dataclass(frozen=True)
class HarmMatch:
    item_id: str
    #: The folded words of the clause that states it (the staff line shows the patient's or relative's
    #: words as written, from the vault, never these).
    clause: tuple[str, ...]


def load_table(path: str | Path) -> HarmTable:
    raw_bytes = Path(path).read_bytes()
    raw: dict[str, Any] = yaml.safe_load(raw_bytes)
    denial = raw["denial"]
    rows = tuple(
        HarmRow(
            item_id=str(item_id),
            cues=tuple(tuple(str(c).rstrip("*").split()) for c in row["cues"]),
            scope=row["scope"],
            not_after=tuple(str(w) for w in row.get("not_after") or ()),
        )
        for item_id, row in raw["items"].items()
    )
    for row in rows:
        if row.scope not in ("pack", "visit"):
            raise ValueError(f"{path}: {row.item_id}: unknown scope {row.scope!r}")
    return HarmTable(
        table_id=str(raw["table_id"]),
        informant=raw["informant"],
        rows=rows,
        denial_words=frozenset(str(w) for w in denial["words"]),
        denial_prefix=tuple(str(w) for w in denial.get("prefixes") or ()),
        denial_stems=tuple(str(s) for s in denial["stems"]),
        negative=re.compile(str(denial["negative"])),
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
    )


def tables_dir(content_root: str | Path) -> Path:
    """``content/decision/harm_words`` under ``content_root`` (the repository's ``content``)."""
    return Path(content_root) / "decision" / "harm_words"


def load_tables(directory: str | Path) -> dict[str, HarmTable]:
    """The tables of :data:`TABLES` found in ``directory``, by id (a missing file is left out)."""
    out: dict[str, HarmTable] = {}
    for table_id in TABLES:
        path = Path(directory) / f"{table_id}.yaml"
        if path.is_file():
            table = load_table(path)
            if table.table_id != table_id:
                raise ValueError(f"{path}: table_id {table.table_id!r} is not the file's name")
            out[table_id] = table
    return out


def _clauses(text: str) -> list[list[str]]:
    out: list[list[str]] = []
    for part in _CLAUSE.split(fold(text)):
        out += [_WORD.findall(p) for p in _CONTRAST.split(part)]
    return out


def _denial(table: HarmTable, words: list[str], k: int) -> bool:
    w = words[k]
    if w in table.denial_words or w.startswith(table.denial_prefix):
        return True
    if w.startswith("et") and k > 0 and words[k - 1] == "soz" and table.negative.match(w[2:]):
        return True  # «söz etmedi»
    return any(w.startswith(s) and table.negative.match(w[len(s) :]) for s in table.denial_stems)


def _fires(table: HarmTable, row: HarmRow, words: list[str]) -> bool:
    for cue in row.cues:
        n = len(cue)
        for i in range(len(words) - n + 1):
            if not all(words[i + j].startswith(c) for j, c in enumerate(cue)):
                continue
            if row.not_after and i > 0 and words[i - 1].startswith(row.not_after):
                continue
            if not any(_denial(table, words, k) for k in range(i + n, len(words))):
                return True
    return False


def match(table: HarmTable, words: str, pack_items: Collection[str], informant: Informant) -> list[HarmMatch]:
    """The items ``words`` state by ``table``, each with the first clause that states it, in the table's
    row order. Nothing when the table is not for this informant (a patient visit never reads the relative's
    table, and the reverse). A ``pack`` row fires only when ``pack_items`` carries the item."""
    if informant != table.informant or not words:
        return []
    clauses = _clauses(words)
    found: list[HarmMatch] = []
    for row in table.rows:
        if row.scope == "pack" and row.item_id not in pack_items:
            continue
        clause = next((c for c in clauses if _fires(table, row, c)), None)
        if clause is not None:
            found.append(HarmMatch(row.item_id, tuple(clause)))
    return found


def items_of(matches: Iterable[HarmMatch]) -> list[str]:
    return [m.item_id for m in matches]
