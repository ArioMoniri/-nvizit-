"""Offline ICD-10 and ICD-11 code tables: one directory, a hash-checked manifest, lookup and search.

The tables are reference data, not authored clinical content: they live outside ``content/**`` and
come from the owner (edition and the right to ship it). One directory holds::

    MANIFEST.json   format, the synthetic mark, and per file: name, edition, source, sha256, rows
    icd11.tsv       code, title_tr, title_en, parent, is_leaf, chapter, needs_side; stem codes only
    icd10.tsv       the same columns (optional file: without it the directory is ICD-11 only)
    map_10_11.tsv   icd10, icd11 (optional file; one row per link; needs icd10.tsv)
    icd11_uri.tsv   code, uri (an attachment of the manifest: the WHO URI of every ICD-11 code)

:func:`load` refuses a file whose sha256 differs from the manifest, a malformed row, a duplicate
code, a parent that is not in the table and a map row to an unknown code. Tables that are not marked
as test data must give a URI for every ICD-11 code: the WHO licence asks for code, title and URI
together wherever a code is stored or sent. Everything is then held in memory. There is no network
and no model here; nothing in this module logs.

What the suggestion lane uses: :meth:`IcdTables.lookup` (a code exists, with the table's title),
:func:`title_matches` (the model named the thing it coded), :meth:`IcdTables.search` (a deterministic
shortlist), :meth:`IcdTables.mapped` (the ICD-10 to ICD-11 link) and :meth:`IcdTables.is_symptom`
(the sign and symptom chapters named in the manifest).

An :class:`IcdTableError` carries a closed ``code``, the file name and a line number: never a title.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "COLUMNS",
    "ERROR_CODES",
    "MANIFEST",
    "MAP_COLUMNS",
    "SYSTEMS",
    "URI_COLUMNS",
    "URI_FILE",
    "Entry",
    "IcdTableError",
    "IcdTables",
    "load",
    "normalise",
    "sha256_file",
    "title_matches",
    "tokens",
]

SYSTEMS = ("icd10", "icd11")
MANIFEST = "MANIFEST.json"
FORMAT = 1
MAP_KEY = "map_10_11"
COLUMNS = ("code", "title_tr", "title_en", "parent", "is_leaf", "chapter", "needs_side")
MAP_COLUMNS = ("icd10", "icd11")
URI_FILE = "icd11_uri.tsv"
URI_COLUMNS = ("code", "uri")
MAX_TITLE = 300
ERROR_CODES = frozenset(
    {
        "missing",
        "manifest_invalid",
        "hash_mismatch",
        "row_invalid",
        "duplicate_code",
        "unknown_parent",
        "map_unknown_code",
        "uri_invalid",
    }
)

# ICD-10: a letter, two digits, optionally a dot and one or two characters.
_ICD10 = re.compile(r"^[A-Z][0-9]{2}(?:\.[0-9A-Z]{1,2})?$")
_ICD10_NO_DOT = re.compile(r"^([A-Z][0-9]{2})([0-9A-Z]{1,2})$")
# ICD-11 stem code: four characters whose second is a letter (which is what tells it from ICD-10),
# optionally a dot and one or two characters. The letters I and O are not used.
_C11 = "0-9A-HJ-NP-Z"
_ICD11 = re.compile(rf"^[{_C11}][A-HJ-NP-Z][0-9][{_C11}](?:\.[{_C11}]{{1,2}})?$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_CHAPTER = re.compile(r"^[0-9A-Z]{1,4}$")
_URI = re.compile(r"^https?://id\.who\.int/icd/[A-Za-z0-9/._-]{1,200}$")
_WORD = re.compile(r"[a-z0-9]+")
_FOLD = str.maketrans(
    {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"}
)
# Words of a title that say nothing about what the code is: a title match on these alone is no match.
_GENERIC = frozenset(
    """
    agri agrisi agrilari pain ache hastalik hastaligi hastaliklari disease diseases disorder disorders
    bozukluk bozuklugu bozukluklari diger other baska yer yerde tanimlanmamis unspecified
    siniflanmamis siniflandirilmamis classified elsewhere not and or with without ile veya olan
    olmayan icin due nedeniyle bagli tip type akut acute kronik chronic primer primary sekonder
    secondary belirti belirtiler bulgu bulgular symptom symptoms sign signs var yok the
    """.split()
)


class IcdTableError(ValueError):
    """The tables cannot be used. ``code`` is one of :data:`ERROR_CODES`."""

    def __init__(self, code: str, where: str = "") -> None:
        self.code = code
        super().__init__(f"{code}: {where}" if where else code)


@dataclass(frozen=True)
class Entry:
    system: str
    code: str
    title_tr: str
    title_en: str
    parent: str  # "" at the top of what the table holds
    is_leaf: bool
    chapter: str
    needs_side: bool  # the examination form wants Sağ / Sol / Bilateral with this code
    uri: str = ""  # ICD-11 only: the WHO URI that travels with code and title

    @property
    def title(self) -> str:
        """The title that is stored and shown: Turkish, or English where the edition has no Turkish."""
        return self.title_tr or self.title_en


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def normalise(system: str, code: object) -> str | None:
    """The code in table form (``r074`` → ``R07.4``, ``md30.z`` → ``MD30.Z``), or None when it is
    not a code of that system by form. Whether the table holds it is :meth:`IcdTables.lookup`."""
    if not isinstance(code, str) or len(code) > 16:
        return None
    c = code.strip().replace("ı", "I").replace("İ", "I").replace(",", ".").replace(" ", "").upper()
    if system == "icd10":
        if (m := _ICD10_NO_DOT.match(c)) is not None:
            c = f"{m.group(1)}.{m.group(2)}"
        return c if _ICD10.match(c) else None
    if system == "icd11":
        return c if _ICD11.match(c) else None
    return None


def _fold(text: str) -> str:
    low = text.replace("I", "ı").replace("İ", "i").lower().translate(_FOLD)
    return "".join(ch for ch in unicodedata.normalize("NFKD", low) if not unicodedata.combining(ch))


def tokens(text: str) -> tuple[str, ...]:
    """Folded words of ``text`` (Turkish letters to their base letters), in order, without repeats."""
    return tuple(dict.fromkeys(_WORD.findall(_fold(text))))


def _same_word(a: str, b: str) -> bool:
    """The same word allowing for a Turkish suffix: equal, or a shared start of four letters that
    leaves at most two letters of the shorter word over (``agrim`` / ``agrisi``)."""
    if a == b:
        return True
    common = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        common += 1
    return common >= 4 and common >= min(len(a), len(b)) - 2


def _near_word(query: str, title: str) -> bool:
    """For search only: also a short title word that the patient's word starts with (``basim`` / ``bas``)."""
    return _same_word(query, title) or (
        len(title) >= 3 and query.startswith(title) and len(query) - len(title) <= 3
    )


def _content(words: Iterable[str]) -> tuple[str, ...]:
    return tuple(w for w in words if len(w) >= 3 and w not in _GENERIC and not w.isdigit())


def title_matches(entry: Entry, title: object) -> bool:
    """True when ``title`` shares a content word with the entry's Turkish or English title. A model
    that names one thing and codes another fails this; the stored title is the table's either way."""
    if not isinstance(title, str) or not title.strip():
        return False
    given = _content(tokens(title[:MAX_TITLE]))
    own = _content(tokens(f"{entry.title_tr} {entry.title_en}"))
    return any(_same_word(g, o) for g in given for o in own)


class IcdTables:
    """Both tables and the map, in memory. Built by :func:`load` only."""

    def __init__(
        self,
        *,
        entries: dict[str, dict[str, Entry]],
        links: dict[str, tuple[str, ...]],
        editions: dict[str, str],
        symptom_chapters: dict[str, frozenset[str]],
        synthetic: bool,
        digest: str,
    ) -> None:
        self._entries = entries
        self._links = links
        self._symptom = symptom_chapters
        # Search index per system: the entries in table order, each title word → the entries that
        # hold it, and the words by their first three letters (two words that match share those).
        self._listed = {system: tuple(entries[system].values()) for system in SYSTEMS}
        self._lengths: dict[str, tuple[int, ...]] = {}
        self._postings: dict[str, dict[str, list[int]]] = {}
        self._buckets: dict[str, dict[str, list[str]]] = {}
        for system in SYSTEMS:
            postings: dict[str, list[int]] = {}
            lengths = []
            for number, entry in enumerate(self._listed[system]):
                words = tokens(f"{entry.title_tr} {entry.title_en}")
                lengths.append(len(words))
                for word in words:
                    postings.setdefault(word, []).append(number)
            buckets: dict[str, list[str]] = {}
            for word in postings:
                buckets.setdefault(word[:3], []).append(word)
            self._lengths[system] = tuple(lengths)
            self._postings[system] = postings
            self._buckets[system] = buckets
        self.editions = dict(editions)  # of the systems this directory holds
        self.systems = tuple(system for system in SYSTEMS if system in editions)
        self.synthetic = synthetic
        self.digest = digest  # sha256 of the manifest: which tables these are

    def lookup(self, system: str, code: object) -> Entry | None:
        """The table's entry of a code, or None: malformed, another system's, or not in the table."""
        normal = normalise(system, code)
        return None if normal is None else self._entries[system].get(normal)

    def entries(self, system: str) -> Iterator[Entry]:
        return iter(self._entries[system].values())

    def rows(self, system: str) -> int:
        return len(self._entries[system])

    def symptom_chapters(self, system: str) -> frozenset[str]:
        return self._symptom[system]

    def is_symptom(self, entry: Entry) -> bool:
        """True for a code of the sign and symptom chapters (named per table in the manifest)."""
        return entry.chapter in self._symptom[entry.system]

    def mapped(self, code10: object) -> tuple[str, ...]:
        """The ICD-11 codes the shipped map links to an ICD-10 code (none when the map is silent)."""
        normal = normalise("icd10", code10)
        return () if normal is None else self._links.get(normal, ())

    def map_items(self) -> Iterator[tuple[str, tuple[str, ...]]]:
        return iter(self._links.items())

    def search(
        self, system: str, text: str, k: int = 10, *, chapters: Iterable[str] | None = None
    ) -> list[Entry]:
        """Up to ``k`` entries whose title shares words with ``text``: most shared content words
        first, then the shorter title, then the code. Deterministic; no model, no network."""
        if system not in SYSTEMS or k <= 0:
            return []
        query = tokens(text[:2000])
        strong = _content(query)
        weak = tuple(w for w in query if w in _GENERIC and len(w) >= 3)
        if not strong and not weak:
            return []
        allowed = None if chapters is None else frozenset(chapters)
        listed, postings, buckets = self._listed[system], self._postings[system], self._buckets[system]
        scores: dict[int, float] = {}
        for words, weight, same in ((strong, 1.0, _near_word), (weak, 0.25, _same_word)):
            for q in words:
                hit: set[int] = set()
                for word in buckets.get(q[:3], ()):
                    if same(q, word):
                        hit.update(postings[word])
                for number in hit:
                    scores[number] = scores.get(number, 0.0) + weight
        ranked = heapq.nsmallest(
            k,
            (
                (-score, self._lengths[system][number], listed[number].code, number)
                for number, score in scores.items()
                if allowed is None or listed[number].chapter in allowed
            ),
        )
        return [listed[number] for *_, number in ranked]


# ---- loading


def _read(path: Path, name: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise IcdTableError("missing", name) from None


def _manifest(directory: Path) -> tuple[dict[str, Any], str]:
    raw = _read(directory / MANIFEST, MANIFEST)
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise IcdTableError("manifest_invalid", MANIFEST) from None
    ok = (
        isinstance(data, dict)
        and data.get("format") == FORMAT
        and isinstance(data.get("synthetic"), bool)
        and isinstance(data.get("tables"), dict)
    )
    if not ok:
        raise IcdTableError("manifest_invalid", MANIFEST)
    tables = data["tables"]
    if tables.get(MAP_KEY) is not None and tables.get("icd10") is None:
        raise IcdTableError("manifest_invalid", f"{MANIFEST} tables.{MAP_KEY}")
    for key in (*SYSTEMS, MAP_KEY):
        spec = tables.get(key)
        if spec is None and key != "icd11":
            continue  # ICD-11 is always there; ICD-10 and the map are optional
        good = (
            isinstance(spec, dict)
            and isinstance(spec.get("file"), str)
            and _FILE_NAME.match(spec["file"]) is not None
            and spec["file"] != MANIFEST
            and isinstance(spec.get("sha256"), str)
            and _SHA256.match(spec["sha256"]) is not None
            and (spec.get("rows") is None or (isinstance(spec["rows"], int) and spec["rows"] >= 0))
        )
        if good and key != MAP_KEY:
            chapters = spec.get("symptom_chapters")
            good = (
                isinstance(spec.get("edition"), str)
                and bool(spec["edition"].strip())
                and isinstance(chapters, list)
                and bool(chapters)
                and all(isinstance(c, str) and _CHAPTER.match(c) for c in chapters)
            )
        if not good:
            raise IcdTableError("manifest_invalid", f"{MANIFEST} tables.{key}")
    attached = data.get("attachments", [])
    if not isinstance(attached, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("file"), str)
        and _FILE_NAME.match(item["file"]) is not None
        and isinstance(item.get("sha256"), str)
        and _SHA256.match(item["sha256"]) is not None
        for item in attached
    ):
        raise IcdTableError("manifest_invalid", f"{MANIFEST} attachments")
    return data, hashlib.sha256(raw).hexdigest()


def _lines(directory: Path, spec: dict[str, Any], header: tuple[str, ...]) -> list[tuple[int, list[str]]]:
    """The data rows of a file after the hash check: (line number, cells)."""
    name = spec["file"]
    raw = _read(directory / name, name)
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise IcdTableError("hash_mismatch", name)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise IcdTableError("row_invalid", name) from None
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines or tuple(lines[0].split("\t")) != header:
        raise IcdTableError("row_invalid", f"{name}:1")
    rows = [(number, line.split("\t")) for number, line in enumerate(lines[1:], start=2)]
    if spec.get("rows") is not None and spec["rows"] != len(rows):
        raise IcdTableError("manifest_invalid", f"{MANIFEST} rows of {name}")
    return rows


def _clean(title: str) -> bool:
    return len(title) <= MAX_TITLE and title == title.strip() and all(ch.isprintable() for ch in title)


def _uris(directory: Path, manifest: dict[str, Any]) -> dict[str, str]:
    """Code → URI from the attached URI list; empty when the manifest names none."""
    spec = next((a for a in manifest.get("attachments", []) if a["file"] == URI_FILE), None)
    if spec is None:
        return {}
    out: dict[str, str] = {}
    for number, cells in _lines(directory, spec, URI_COLUMNS):
        if len(cells) != 2 or cells[0] in out or _URI.match(cells[1]) is None:
            raise IcdTableError("uri_invalid", f"{URI_FILE}:{number}")
        out[cells[0]] = cells[1]
    return out


def _table(
    directory: Path, system: str, spec: dict[str, Any], uris: dict[str, str] | None = None
) -> dict[str, Entry]:
    name = spec["file"]
    uris = uris or {}
    out: dict[str, Entry] = {}
    for number, cells in _lines(directory, spec, COLUMNS):
        where = f"{name}:{number}"
        if len(cells) != len(COLUMNS):
            raise IcdTableError("row_invalid", where)
        code, title_tr, title_en, parent, is_leaf, chapter, needs_side = cells
        good = (
            normalise(system, code) == code
            and (title_tr or title_en)
            and _clean(title_tr)
            and _clean(title_en)
            and (parent == "" or (normalise(system, parent) == parent and parent != code))
            and is_leaf in {"0", "1"}
            and needs_side in {"0", "1"}
            and _CHAPTER.match(chapter) is not None
        )
        if not good:
            raise IcdTableError("row_invalid", where)
        if code in out:
            raise IcdTableError("duplicate_code", where)
        out[code] = Entry(
            system, code, title_tr, title_en, parent, is_leaf == "1", chapter, needs_side == "1",
            uris.get(code, ""),
        )  # fmt: skip
    for entry in out.values():
        if entry.parent:
            parent_entry = out.get(entry.parent)
            if parent_entry is None:
                raise IcdTableError("unknown_parent", f"{name} {entry.code}")
            if parent_entry.is_leaf:
                raise IcdTableError("row_invalid", f"{name} {entry.parent}")
    return out


def _links(
    directory: Path, spec: dict[str, Any] | None, entries: dict[str, dict[str, Entry]]
) -> dict[str, tuple[str, ...]]:
    if spec is None:
        return {}
    name = spec["file"]
    out: dict[str, list[str]] = {}
    for number, cells in _lines(directory, spec, MAP_COLUMNS):
        where = f"{name}:{number}"
        if len(cells) != len(MAP_COLUMNS):
            raise IcdTableError("row_invalid", where)
        code10, code11 = cells
        if code10 not in entries["icd10"] or code11 not in entries["icd11"]:
            raise IcdTableError("map_unknown_code", where)
        targets = out.setdefault(code10, [])
        if code11 in targets:
            raise IcdTableError("duplicate_code", where)
        targets.append(code11)
    return {code: tuple(targets) for code, targets in out.items()}


def load(directory: str | Path) -> IcdTables:
    """Read and check the tables of ``directory``. Raises :class:`IcdTableError`; never half loads."""
    root = Path(directory)
    if not root.is_dir():
        raise IcdTableError("missing", "directory")
    manifest, digest = _manifest(root)
    specs = manifest["tables"]
    held = [system for system in SYSTEMS if specs.get(system) is not None]
    uris = _uris(root, manifest)
    entries = {
        system: _table(root, system, specs[system], uris if system == "icd11" else None)
        if system in held
        else {}
        for system in SYSTEMS
    }
    if not uris.keys() <= entries["icd11"].keys():
        raise IcdTableError("uri_invalid", URI_FILE)
    if not manifest["synthetic"] and any(not entry.uri for entry in entries["icd11"].values()):
        raise IcdTableError("uri_invalid", f"{URI_FILE}: a code has no URI")
    return IcdTables(
        entries=entries,
        links=_links(root, specs.get(MAP_KEY), entries),
        editions={system: specs[system]["edition"].strip() for system in held},
        symptom_chapters={
            system: frozenset(specs[system]["symptom_chapters"]) if system in held else frozenset()
            for system in SYSTEMS
        },
        synthetic=manifest["synthetic"],
        digest=digest,
    )
