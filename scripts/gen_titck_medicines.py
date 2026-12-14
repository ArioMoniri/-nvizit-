"""Generate ``content/lexicon/medicines_titck_tr.yaml`` from the public TİTCK licensed products list.

The source is the Ruhsatlı Beşeri Tıbbi Ürünler Listesi of the Turkish Medicines and Medical Devices
Agency (TİTCK, https://www.titck.gov.tr/dinamikmodul/85), an Excel file published weekly. Revision 14 ("full
lists + codes"): the brands of the licensed, not suspended products are added to the medicine lexicon as
further names:

- a product whose active ingredient (salts and hydrates left out) or whose ATC code is that of an ingredient
  of ``medicines_tr.yaml`` adds its brand to that ingredient (``extends``): the hand-written entry stays
  authoritative (its class, aliases and brands are never changed);
- any other product adds its brand to a TİTCK ingredient (``ingredients``), classed by its ATC code with the
  ``class_atc`` table of ``medicines_tr.yaml``; groups no class names (infusions, contrast media, vaccines,
  anaesthetics, ...) are left out.

A brand is the first word of the product name. It is left out when it is short (fewer than
:data:`MIN_BRAND` letters), an ordinary Turkish word (the booth's own word list, the lexicons' words and, when
given, a Turkish word-frequency list), already a name of the hand lexicon, or the first word of products of
different ingredients.

The downloaded file is untrusted data: it is only read (stdlib zip and XML, no macros, no formulas), never
executed, and never committed. Run::

    uv run python -I scripts/gen_titck_medicines.py <titck.xlsx> --published 2026-12-11 \\
        --url <the file's URL> [--words <word counts.txt>] [--out content/lexicon/medicines_titck_tr.yaml] \\
        [--signoff-at 2026-12-13 --signoff-revision 14]

The output is a draft unless ``--signoff-at`` and ``--signoff-revision`` name a sign-off recorded in
content/packs/SIGNOFF.md for exactly this list.

Deterministic: the same file, word list and hand lexicon give the same output (sorted, no timestamps).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import yaml
from onvizit_protocols.answer_support import TR_NEG_VERB
from onvizit_protocols.medicines import (
    _FUZZY_STOP,
    _NOT_NAME,
    _SHORT_STOP,
    _SUFFIXES,
    _common_words,
    _unit,
    _words,
    default_lexicon_dir,
    fold,
)
from onvizit_protocols.understand import KIN

GENERATOR_VERSION = 1
#: A brand of the TİTCK list has at least this many letters.
MIN_BRAND = 5
#: Of the products a first word names, at least this share must be of one ingredient to keep it.
MIN_SHARE = 0.75
#: A word of a Turkish word-frequency list seen at least this many times is an ordinary word (never a
#: brand), and so is a brand that is such a word without a Turkish ending ("Derman", "dermanı").
MIN_COUNT = 20
#: Turkish words a frequency list of film subtitles misses: never a brand.
EXTRA_ORDINARY = frozenset(
    "derman gripal astma bronko pedia dermo nefro influ spasmo cyclo gastro"
    # revision 14: the words of where a medicine comes from are never a brand, word list or not
    " eczane hastane recete reçete doktor".split()
)
#: ATC groups never in the lexicon: hospital-only or not a medicine a patient keeps (infusions and
#: irrigation, anaesthetics, neuromuscular blockers, immune sera, vaccines, the "various" group V).
EXCLUDED_ATC = ("B05", "N01", "M03A", "J06", "J07", "V")
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_ATC_FULL = re.compile(r"^[A-Z]\d{2}[A-Z]{2}\d{2}$")
_ATC_ANY = re.compile(r"^[A-Z](?:\d{2}(?:[A-Z](?:[A-Z](?:\d{2})?)?)?)?$")
#: Salt, ester and hydrate words dropped from an active ingredient ("rosuvastatin kalsiyum" → rosuvastatin).
_SALTS = frozenset(
    (
        "hidroklorur hidroklorid hcl hidrobromur bromur klorur besilat besilate maleat fumarat tartarat "
        "tartrat suksinat mesilat mezilat sitrat fosfat asetat sulfat monohidrat dihidrat trihidrat "
        "tetrahidrat pentahidrat hemihidrat seskihidrat oktahidrat hidrat anhidr anhidrat anhidroz "
        "sodyum potasyum kalsiyum magnezyum dietilamin trometamol lizin arjinin oksalat tosilat kamsilat "
        "laktat glukonat karbonat dipropiyonat propiyonat hidrojen disodyum dipotasyum bitartarat "
        "hiklat hyclate hydrochloride sodium potassium calcium besylate maleate fumarate mesylate "
        "succinate tartrate citrate phosphate acetate sulfate monohydrate dihydrate trihydrate"
    ).split()
)
_SEPARATORS = re.compile(r"\s*(?:/|,|\+|;|\bve\b|\band\b)\s*")


# --------------------------------------------------------------------------- the Excel file (stdlib only)


def _xml(data: bytes) -> ET.Element:
    """Parse one XML part of the untrusted file. A document type declaration (the only way to declare
    entities, internal or external) is refused, so no entity is ever expanded or fetched; ElementTree never
    resolves external entities and runs no code."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("XML with a document type declaration")
    return ET.fromstring(data)  # noqa: S314 - no DTD (checked above), stdlib only, data is never executed


def _shared(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = _xml(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")) for si in root.findall("m:si", _NS)]


def _first_sheet(z: zipfile.ZipFile) -> str:
    book = _xml(z.read("xl/workbook.xml"))
    sheet = book.find("m:sheets/m:sheet", _NS)
    if sheet is None:
        raise ValueError("no sheet")
    rid = sheet.get(_REL)
    rels = _xml(z.read("xl/_rels/workbook.xml.rels"))
    for rel in rels:
        if rel.get("Id") == rid:
            target = str(rel.get("Target") or "").lstrip("/")
            return target if target.startswith("xl/") else f"xl/{target}"
    raise ValueError("no sheet target")


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():  # type: ignore[union-attr]
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_rows(path: Path) -> Iterator[list[str]]:
    """The rows of the first sheet of an .xlsx file, every cell as text (shared and inline strings,
    numbers as written)."""
    with zipfile.ZipFile(path) as z:
        strings = _shared(z)
        root = _xml(z.read(_first_sheet(z)))
    for row in root.iter(f"{{{_NS['m']}}}row"):
        cells: dict[int, str] = {}
        for c in row.findall("m:c", _NS):
            kind, v = c.get("t"), c.find("m:v", _NS)
            if kind == "s" and v is not None and v.text is not None:
                text = strings[int(v.text)]
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(f"{{{_NS['m']}}}t"))
            else:
                text = v.text if v is not None and v.text is not None else ""
            cells[_col(str(c.get("r")))] = text
        if cells:
            yield [cells.get(i, "") for i in range(max(cells) + 1)]


@dataclass(frozen=True)
class Product:
    name: str
    ingredient: str
    atc: str


def products(rows: Iterable[Sequence[str]]) -> tuple[list[Product], int]:
    """The licensed, not suspended products (name, active ingredient, ATC code) and the number of data
    rows. The header row is found by its column names."""
    it = iter(rows)
    cols: dict[str, int] = {}
    for row in it:
        heads = [fold(str(c)).strip() for c in row]
        if "urun adi" in heads and "atc kodu" in heads:
            cols = {
                "name": heads.index("urun adi"),
                "ingredient": heads.index("etkin madde"),
                "atc": heads.index("atc kodu"),
                "suspended": next(i for i, h in enumerate(heads) if h.startswith("ruhsati askida")),
            }
            break
    if not cols:
        raise ValueError("header row not found")
    out: list[Product] = []
    total = 0
    for row in it:
        get = {k: (row[i] if i < len(row) else "").strip() for k, i in cols.items()}
        if not get["name"]:
            continue
        total += 1
        if get["suspended"] not in ("0", "0.0"):
            continue
        atc = get["atc"].replace("\xa0", " ").upper().split(",")[0].replace(" ", "")
        out.append(Product(get["name"], get["ingredient"], atc))
    return out, total


# --------------------------------------------------------------------------- words


def clean_ingredient(text: str) -> str:
    """The active ingredient without salts and hydrates, the parts of a combination joined with " + "
    ("amlodipin besilat ve rosuvastatin kalsiyum" → "amlodipin + rosuvastatin")."""
    parts = []
    for part in _SEPARATORS.split(text.replace("\xa0", " ")):
        words = [w for w in re.split(r"[\s()\[\]]+", part.strip()) if w]
        kept = [w for w in words if fold(w).strip(".-") not in _SALTS]
        low = " ".join(kept or words).translate(str.maketrans({"I": "ı", "İ": "i"})).lower().strip(" .-")
        if low and low not in parts:
            parts.append(low)
    return " + ".join(parts)


def brand_of(product_name: str) -> str | None:
    """The brand of a product name: its first word ("DUTAPROS 0,5 MG …" → Dutapros; "CROXILEX-BID …" →
    Croxilex), or None when the name starts with a number or a percentage."""
    first = product_name.strip().split()[0] if product_name.strip() else ""
    first = first.strip(",.;:()[]'\"®™")
    if "-" in first:
        head = first.split("-")[0]
        first = head if len(head) >= MIN_BRAND else first
    if not first or not first[0].isalpha() or not re.fullmatch(r"[^\W\d_]+(?:-[^\W\d_]+)*", first):
        return None
    low = first.replace("İ", "i").replace("I", "i").lower()
    return low[:1].upper() + low[1:]


def atc_class(atc: str, class_atc: Mapping[str, Sequence[str]]) -> str | None:
    """The lexicon class of an ATC code: the class of the longest group it starts with; None for an
    excluded or unclassed group."""
    if atc.startswith(EXCLUDED_ATC):
        return None
    best: tuple[int, str] | None = None
    for cls, groups in class_atc.items():
        for g in groups:
            if atc.startswith(g) and (best is None or len(g) > best[0]):
                best = (len(g), cls)
    return best[1] if best else None


def frequent_words(word_lists: Sequence[Path]) -> list[str]:
    """The folded words of the word-frequency lists seen at least :data:`MIN_COUNT` times, once each."""
    out: dict[str, None] = {}
    for word_list in word_lists:
        with word_list.open(encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2 and parts[1].isdigit() and int(parts[1]) >= MIN_COUNT:
                    out[fold(parts[0])] = None
    return list(out)


def stop_words(text: str, lexicon_dir: Path, frequent: Iterable[str]) -> list[str]:
    """The frequent words the generated names would read as a TİTCK name: a brand with a Turkish ending
    ("Dyspne" in "dyspnea") or heard a little differently ("Benseri" for "benzeri"). They go into the file
    (``not_names``) and are never read as a TİTCK name."""
    import shutil
    import tempfile

    from onvizit_protocols.medicines import _starting_at, _titck_fits, _titck_fuzzy, load_lexicons

    with tempfile.TemporaryDirectory() as tmp:
        for name in ("medicines_tr.yaml", "conditions_tr.yaml"):
            shutil.copy(lexicon_dir / name, Path(tmp) / name)
        (Path(tmp) / "medicines_titck_tr.yaml").write_text(text, "utf-8")
        lex = load_lexicons(tmp).medicines
    out = set()
    for w in frequent:
        if len(w) < MIN_BRAND or not w.isalpha():
            continue
        exact = any(
            n.titck and len(n.words) == 1 and n.words[0] != w and _titck_fits(w, n.words[0])
            for n in _starting_at(lex, w)
        )
        if exact or _titck_fuzzy(w, lex)[1]:
            out.add(w)
    return sorted(out)


def ordinary_words(word_lists: Sequence[Path], lexicon_dir: Path) -> frozenset[str]:
    """Folded words that are never a TİTCK brand: the booth's own word list, the words of the condition,
    allergen and body-site lexicons and of the class phrases, :data:`EXTRA_ORDINARY`, and every word of
    the given word-frequency lists ("word count" per line) seen at least :data:`MIN_COUNT` times, with
    each such word without a Turkish ending ("dermanı" → derman)."""
    out = set(_common_words()) | set(_FUZZY_STOP) | set(_SHORT_STOP) | set(EXTRA_ORDINARY)
    for name in ("conditions_tr.yaml", "allergens_tr.yaml", "body_sites_tr.yaml", "medicines_tr.yaml"):
        path = lexicon_dir / name
        if path.is_file():
            out |= {w for w in _words(re.sub(r"[^\w\s]", " ", path.read_text("utf-8"))) if w.isalpha()}
    for word_list in word_lists:
        with word_list.open(encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) != 2 or not parts[1].isdigit() or int(parts[1]) < MIN_COUNT:
                    continue
                w = fold(parts[0])
                out.add(w)
                out.update(w[: -len(s)] for s in _SUFFIXES if w.endswith(s) and len(w) - len(s) >= MIN_BRAND)
    return frozenset(out)


def usable_brand(word: str, ordinary: frozenset[str]) -> bool:
    key = fold(word)
    parts = _words(word)
    if len(parts) != 1 and not all(len(p) >= 2 for p in parts):
        return False
    if len(key.replace("-", "")) < MIN_BRAND or key in ordinary or any(p in ordinary for p in parts):
        return False
    if key.startswith(_NOT_NAME) or KIN.match(key) or _unit(key) is not None or TR_NEG_VERB.match(key):
        return False
    return True


# --------------------------------------------------------------------------- building the lexicon


@dataclass
class _Group:
    names: Counter[str] = field(default_factory=Counter)
    atcs: Counter[str] = field(default_factory=Counter)
    brands: Counter[str] = field(default_factory=Counter)
    products: int = 0


def _hand(lexicon_dir: Path) -> dict:
    return yaml.safe_load((lexicon_dir / "medicines_tr.yaml").read_text("utf-8"))


def build(prods: Sequence[Product], lexicon_dir: Path, ordinary: frozenset[str]) -> dict:
    """The ``extends`` and ``ingredients`` of the generated file, and counts for its header."""
    hand = _hand(lexicon_dir)
    class_atc = hand["class_atc"]
    hand_ings = hand["ingredients"]
    by_name: dict[str, str] = {}  # folded name or alias → hand ingredient
    by_atc: dict[str, str] = {}  # full ATC code → hand ingredient
    hand_words: dict[tuple[str, ...], str] = {}
    for ing in hand_ings:
        for n in [ing["name"], *ing.get("aliases", [])]:
            by_name[" + ".join(fold(p) for p in ing_parts(n))] = ing["name"]
        if _ATC_FULL.match(ing["atc"]):
            by_atc.setdefault(ing["atc"], ing["name"])
        for n in [ing["name"], *ing.get("aliases", []), *ing.get("brands", [])]:
            hand_words[_words(n)] = ing["name"]
        for spoken in (ing.get("brand_aliases") or {}).values():
            for s in spoken:
                hand_words[_words(s)] = ing["name"]
    for h in hand.get("class_hints") or []:
        hand_words[_words(h["phrase"])] = "(class word)"
    skipped = Counter()
    # 1. Every product to its hand ingredient, or to a TİTCK group (by ingredient, joined by full ATC code).
    parent: dict[str, str] = {}

    def find(k: str) -> str:
        while parent.setdefault(k, k) != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    rows: list[tuple[Product, str, str]] = []  # product, cleaned ingredient, key
    for p in prods:
        if not _ATC_ANY.match(p.atc) or not p.atc:
            skipped["no_atc"] += 1
            continue
        if p.atc.startswith(EXCLUDED_ATC):
            skipped["excluded_group"] += 1
            continue
        cleaned = clean_ingredient(p.ingredient)
        folded = " + ".join(fold(x) for x in cleaned.split(" + "))
        hand_ing = by_name.get(folded) or by_atc.get(p.atc)
        if hand_ing is not None:
            rows.append((p, cleaned, f"hand:{hand_ing}"))
            continue
        if atc_class(p.atc, class_atc) is None:
            skipped["unclassed_group"] += 1
            continue
        key = f"ing:{folded}"
        # Spellings of one single ingredient ("capecitabine", "kapesitabin") share its full ATC code;
        # combination codes (…5x, …7x) hold different mixtures and never join.
        if _ATC_FULL.match(p.atc) and int(p.atc[-2:]) < 50 and " + " not in folded:
            parent[find(key)] = find(f"atc:{p.atc}")
        rows.append((p, cleaned, key))
    groups: dict[str, _Group] = defaultdict(_Group)
    word_groups: dict[str, Counter[str]] = defaultdict(Counter)
    for p, cleaned, key in rows:
        gkey = key if key.startswith("hand:") else find(key)
        g = groups[gkey]
        g.products += 1
        g.names[cleaned] += 1
        g.atcs[p.atc] += 1
        brand = brand_of(p.name)
        if brand is not None:
            word_groups[brand][gkey] += 1
    # 2. Each brand word to the one group most of its products are (else left out).
    for brand, counts in sorted(word_groups.items()):
        gkey, n = counts.most_common(1)[0]
        if n / sum(counts.values()) < MIN_SHARE:
            skipped["brand_several_ingredients"] += 1
            continue
        words = _words(brand)
        if words in hand_words:
            skipped["brand_in_hand_lexicon"] += 1
            continue
        if not usable_brand(brand, ordinary):
            skipped["brand_ordinary_or_short"] += 1
            continue
        groups[gkey].brands[brand] += n
    # 3. The entries.
    extends, ingredients = [], []
    taken: set[tuple[str, ...]] = set(hand_words)
    hand_names = {i["name"] for i in hand_ings}
    for gkey in sorted(groups):
        g = groups[gkey]
        brands = sorted(b for b in g.brands if _words(b) not in taken)
        taken |= {_words(b) for b in brands}
        if gkey.startswith("hand:"):
            extends.append({"ingredient": gkey[5:], "products": g.products, "brands": brands})
            continue
        atc = sorted(g.atcs.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        cls = atc_class(atc, class_atc)
        if cls is None:
            continue
        names = Counter()
        for n, k in g.names.items():
            names[tidy(n)] += k
        names.pop("", None)
        if not names:
            continue
        name = sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        if name in hand_names:
            continue
        # Another spelling of the same single ingredient ("capecitabine" beside "kapesitabin"), written so
        # on at least two products (a one-off typo of the list is never a name).
        aliases = sorted(
            n
            for n, k in names.items()
            if n != name
            and k >= 2
            and " + " not in n
            and re.fullmatch(r"[^\W\d_]{6,}", n)
            and _words(n) not in taken
            and all(w not in ordinary for w in _words(n))
        )
        taken |= {_words(a) for a in aliases}
        # Without a brand, only a one-word ingredient name is worth reading ("eritromisin").
        if not brands and not re.fullmatch(r"[^\W\d_]{6,}", name):
            skipped["ingredient_without_name"] += 1
            continue
        hand_names.add(name)
        entry: dict = {"name": name, "atc": atc, "class": cls, "products": g.products}
        if aliases:
            entry["aliases"] = aliases
        entry["brands"] = brands
        ingredients.append(entry)
    # An ingredient name must not read like another one's name (the loader refuses that).
    seen: dict[tuple[str, ...], str] = dict(hand_words)
    unique = []
    for e in ingredients:
        w = _words(e["name"])
        if w in seen:
            skipped["ingredient_name_taken"] += 1
            continue
        seen[w] = e["name"]
        unique.append(e)
    return {"extends": extends, "ingredients": unique, "skipped": dict(sorted(skipped.items()))}


_UNIT_TOKEN = re.compile(r"^(?:\d.*|.*\d.*|ıu|iu|mg|ml|mcg|µg|g|ünite|unit|units)$")


def tidy(name: str) -> str:
    """An ingredient name without doses and units ("vitamin d3 20.000 ıu" → "vitamin d3")."""
    parts = []
    for part in name.split(" + "):
        words = [w for w in part.split() if not _UNIT_TOKEN.match(w) or re.fullmatch(r"[a-zçğıöşü]+\d", w)]
        if words:
            parts.append(" ".join(words))
    return " + ".join(dict.fromkeys(parts))


def ing_parts(name: str) -> list[str]:
    return [p.strip() for p in name.split("+") if p.strip()]


# --------------------------------------------------------------------------- the file


def _flow(d: Mapping) -> str:
    return yaml.safe_dump(
        dict(d), allow_unicode=True, default_flow_style=True, width=10**9, sort_keys=False
    ).strip()


def render(built: dict, meta: Mapping[str, object]) -> str:
    # Revision 14: a generated list is a draft until signed; the sign-off record is written only when
    # --signoff-at and --signoff-revision name a recorded sign-off (content/packs/SIGNOFF.md), never by
    # default.
    at, revision = meta.get("signoff_at"), meta.get("signoff_revision")
    if at and revision:
        sign_comment = (
            "# Signed off by the pharmacist and the clinician (roles only; recorded by Vivax Teknoloji on "
            "the clinical\n"
            f"# owner's instruction, {at}, content/packs/SIGNOFF.md revision {revision})."
        )
        status = [
            "status: signed",
            'signoff: {role: "pharmacist and clinician", recorded_by: "Vivax Teknoloji", '
            f'on_instruction_of: "clinical owner", at: "{at}", revision: {revision}}}',
        ]
    else:
        sign_comment = (
            "# Draft: awaiting the pharmacist's and the clinician's sign-off (content/packs/SIGNOFF.md)."
        )
        status = ["status: draft"]
    n_ext = sum(len(e["brands"]) for e in built["extends"])
    n_new = sum(len(e["brands"]) for e in built["ingredients"])
    title = "# TİTCK licensed medicines, generated (data, not a pack): brands patients may say, beside"
    head = f"""{title} medicines_tr.yaml.
# GENERATED by scripts/gen_titck_medicines.py (version {GENERATOR_VERSION}); do not edit by hand, run the
# generator again. Source: TİTCK "Ruhsatlı Beşeri Tıbbi Ürünler Listesi" (public), {meta["url"]}
# published {meta["published"]}, sha256 {meta["sha256"]}; {meta["active"]} licensed, not suspended products of
# {meta["total"]}. The raw file is not committed. A brand is the first word of a product name; short names,
# ordinary Turkish words, names of the hand lexicon and words of several ingredients are left out (counts
# under `skipped`). `extends`: brands of an ingredient of medicines_tr.yaml (that entry stays authoritative);
# `ingredients`: TİTCK ingredients, classed by their ATC code with `class_atc` of medicines_tr.yaml.
# `products`: the number of licensed products (ranking only). Used only to recognise and spell what the
# patient said and to offer spellings to choose from; never a suggestion, a dose or advice.
{sign_comment}
"""
    lines = [
        head.rstrip("\n"),
        "schema: onvizit.lexicon.medicines_titck/1",
        "lexicon: medicines_titck_tr",
        f'version: "{meta["published"]}"',
        *status,
        "language: tr",
        "source: "
        + _flow(
            {
                "title": "Ruhsatlı Beşeri Tıbbi Ürünler Listesi",
                "publisher": "TİTCK",
                "url": meta["url"],
                "published": meta["published"],
                "sha256": meta["sha256"],
                "rows": meta["total"],
                "active_rows": meta["active"],
            }
        ),
        "generator: "
        + _flow(
            {
                "script": "scripts/gen_titck_medicines.py",
                "version": GENERATOR_VERSION,
                "base": f"medicines_tr@{meta['base']}",
                "word_list": meta["word_list"],
                "min_brand_letters": MIN_BRAND,
                "min_word_count": MIN_COUNT,
                "excluded_atc": list(EXCLUDED_ATC),
            }
        ),
        "counts: "
        + _flow(
            {
                "extends": len(built["extends"]),
                "extends_brands": n_ext,
                "ingredients": len(built["ingredients"]),
                "ingredients_brands": n_new,
            }
        ),
        "skipped: " + _flow(built["skipped"] or {"none": 0}),
        "# Frequent words a TİTCK name would read (a brand with an ending, or heard a little differently):",
        "# never read as a TİTCK name.",
        "not_names: "
        + yaml.safe_dump(
            built.get("not_names", []), allow_unicode=True, default_flow_style=True, width=100
        ).strip(),
        "extends:",
        *(f"  - {_flow(e)}" for e in built["extends"]),
        "ingredients:",
        *(f"  - {_flow(e)}" for e in built["ingredients"]),
    ]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("--published", required=True, help="the list's date, YYYY-MM-DD")
    ap.add_argument("--url", required=True)
    ap.add_argument(
        "--words",
        type=Path,
        action="append",
        default=[],
        help="a word-frequency list (word count); repeatable",
    )
    ap.add_argument("--words-name", default=None, help="how the header names the word lists")
    ap.add_argument("--lexicon-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument(
        "--signoff-at", default=None, help="the recorded sign-off's date (SIGNOFF.md), YYYY-MM-DD"
    )
    ap.add_argument(
        "--signoff-revision", type=int, default=None, help="the recorded sign-off's pack revision"
    )
    args = ap.parse_args(argv)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.published):
        ap.error("--published: YYYY-MM-DD")
    lexicon_dir = args.lexicon_dir or default_lexicon_dir()
    raw = args.xlsx.read_bytes()
    prods, total = products(read_rows(args.xlsx))
    ordinary = ordinary_words(args.words, lexicon_dir)
    built = build(prods, lexicon_dir, ordinary)
    meta = {
        "url": args.url,
        "published": args.published,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "total": total,
        "active": len(prods),
        "base": _hand(lexicon_dir)["version"],
        "word_list": args.words_name or ", ".join(w.name for w in args.words) or None,
        "signoff_at": args.signoff_at,
        "signoff_revision": args.signoff_revision,
    }
    text = render(built, meta)
    built["not_names"] = stop_words(text, lexicon_dir, frequent_words(args.words))
    text = render(built, meta)
    out = args.out or lexicon_dir / "medicines_titck_tr.yaml"
    out.write_text(text, "utf-8")
    print(
        f"{out}: {len(built['extends'])} hand ingredients extended, {len(built['ingredients'])} TİTCK "
        f"ingredients, {len(built['not_names'])} words not names, skipped {built['skipped']}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
