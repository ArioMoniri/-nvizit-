"""Revision 14 ("full lists + codes", content/packs/SIGNOFF.md): the TİTCK licensed products list beside the
hand medicine lexicon, ATC codes on every medicine, ICD-10 categories on every condition, and a follow-up for
vague answers ("kalp ilacı", "tiroit"). Tests are named after the finding they cover."""

from __future__ import annotations

import importlib.util
import shutil
import sys
import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
import yaml

from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols.icd10 import ICD_RANGES
from onvizit_protocols.medicines import (
    ATC_FORM,
    _load,
    atc_class,
    default_lexicon_dir,
    load_lexicons,
    parse_conditions,
    parse_medicines,
)

ROOT = Path(__file__).resolve().parents[3]
LEX = load_lexicons()
CHECKS = mc.load_checks(LEX)
TITCK = default_lexicon_dir() / "medicines_titck_tr.yaml"


def _titck_doc() -> dict:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # a safe loader, the C one when built
    return yaml.load(TITCK.read_bytes(), Loader=loader)  # noqa: S506 - always a SafeLoader


# --------------------------------------------------------------------------- the TİTCK list: loader, size


def test_rev14_titck_list_is_loaded_signed_and_sourced() -> None:
    med = LEX.medicines
    doc = _titck_doc()
    assert med.titck_version == "2026-12-11" == doc["version"]
    assert med.titck_signoff == {
        "role": "pharmacist and clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-13",
        "revision": 14,
    }
    src = doc["source"]
    assert src["url"].startswith("https://titck.gov.tr/") and src["published"] == "2026-12-11"
    assert len(src["sha256"]) == 64 and src["rows"] >= src["active_rows"] > 20000
    assert doc["generator"]["script"] == "scripts/gen_titck_medicines.py"
    assert "+medicines_titck_tr@2026-12-11+" in LEX.version


def test_rev14_titck_list_size() -> None:
    med = LEX.medicines
    hand = [i for i in med.ingredients if not med.is_titck(i)]
    titck = [i for i in med.ingredients if med.is_titck(i)]
    assert 150 <= len(hand) <= 250
    assert 1200 <= len(titck) <= 2500
    assert 5000 <= len(med.names) <= 12000
    assert sum(1 for n in med.names if n.titck) >= 4000
    assert TITCK.stat().st_size < 400_000  # a lexicon, not the source list


def test_rev14_hand_entries_stay_authoritative() -> None:
    """A TİTCK brand of a hand ingredient adds a name; it never changes the hand entry's class or names."""
    hand = yaml.safe_load((default_lexicon_dir() / "medicines_tr.yaml").read_text("utf-8"))
    med = LEX.medicines
    for ing in hand["ingredients"]:
        assert med.class_of(ing["name"]) == ing["class"]
        assert med.atc_of(ing["name"]) == ing["atc"]
        hand_names = {ing["name"], *ing.get("aliases", []), *ing.get("brands", [])}
        assert hand_names <= {n.display for n in med.names_of(ing["name"])}
        assert all(not n.titck for n in med.names_of(ing["name"]) if n.display in hand_names)
    # a TİTCK brand of a hand ingredient reads as that ingredient
    [e] = parse_medicines("Dutapros")
    assert (e.ingredient, e.status) == ("dutasterid", "ok")


# --------------------------------------------------------------------------- ATC codes


def test_rev14_every_medicine_has_a_well_formed_atc_code() -> None:
    med = LEX.medicines
    for ing in med.ingredients:
        code = med.atc_of(ing)
        assert code and ATC_FORM.match(code), (ing, code)
    # the hand entries: a full 7-character code wherever one ingredient has one
    assert med.atc_of("metformin") == "A10BA02"
    assert med.atc_of("amlodipin") == "C08CA01"


def test_rev14_titck_classes_follow_their_atc_code() -> None:
    med = LEX.medicines
    for ing in med.ingredients:
        if med.is_titck(ing):
            assert atc_class(med.atc_of(ing) or "", med.class_atc) == med.class_of(ing), ing
    # every class prefix is a well-formed ATC group, each class's own
    seen: dict[str, str] = {}
    for cls, prefixes in med.class_atc.items():
        assert cls in med.classes
        for p in prefixes:
            assert ATC_FORM.match(p) and p not in seen, (cls, p)
            seen[p] = cls


# --------------------------------------------------------------------------- ICD-10 codes


def test_rev14_every_condition_has_icd10_codes() -> None:
    for c in LEX.conditions.conditions:
        assert c.icd10, c.code
        assert LEX.conditions.icd10_of(c.code)
    assert LEX.conditions.icd10_of("diabetes") == "E10–E14"
    assert LEX.conditions.icd10_of("asthma") == "J45–J46"


def test_rev14_every_icd_range_names_a_condition() -> None:
    codes = {c.code for c in LEX.conditions.conditions}
    for row in ICD_RANGES:
        assert row[-1] in codes, row
    [e] = parse_conditions("N18")
    assert e.code == "ckd"


def test_rev14_new_chronic_conditions() -> None:
    for said, code in (
        ("bronşektazi", "bronchiectasis"),
        ("böbrek yetmezliği", "ckd"),
        ("karaciğer yağlanması", "fatty_liver"),
        ("siroz", "cirrhosis"),
        ("ankilozan spondilit", "ankylosing_spondylitis"),
    ):
        [e] = parse_conditions(said)
        assert e.code == code, said


# --------------------------------------------------------------------------- vague answers: conditions


@pytest.mark.parametrize(
    ("said", "code", "specific"),
    [
        ("kalp", "heart", {"coronary", "heart_failure", "arrhythmia", "valve"}),
        ("tiroit", "thyroid", {"hypothyroidism", "hyperthyroidism", "goitre"}),
        ("böbrek", "kidney", {"ckd", "kidney_stone"}),
        ("karaciğer", "liver", {"fatty_liver", "cirrhosis", "hepatitis"}),
        ("romatizma", "rheumatic", None),
        ("akciğer", "lung", {"asthma", "copd", "bronchiectasis", "tuberculosis"}),
    ],
)
def test_rev14_vague_condition_words_ask_which_one(said: str, code: str, specific: set[str] | None) -> None:
    [e] = parse_conditions(said)
    assert (e.code, e.status, e.reason) == (code, "check", "vague")
    by_name = {c.display: c.code for c in LEX.conditions.conditions}
    offered = {by_name[s] for s in e.suggestions}
    assert offered == set(LEX.conditions.by_code(code).specific)
    if specific is not None:
        assert offered == specific
    assert len(e.suggestions) >= 2


def test_rev14_a_specific_condition_said_drops_the_vague_word() -> None:
    assert [e.code for e in parse_conditions("kalp ritim bozukluğu")] == ["arrhythmia"]
    assert [e.code for e in parse_conditions("akciğer kanseri")] == ["cancer"]
    [e] = parse_conditions("guatr")
    assert e.reason != "vague"


# --------------------------------------------------------------------------- vague answers: medicines


@pytest.mark.parametrize(
    ("said", "indication"),
    [
        ("kalp ilacı", "heart"),
        ("şeker ilacı", "diabetes"),
        ("tiroit ilacı", "thyroid"),
        ("kan sulandırıcı", "blood_thinner"),
        ("mide ilacı", "stomach"),
        ("romatizma ilacı", "pain"),
    ],
)
def test_rev14_class_words_reach_the_dig_flow_with_titck_ranked_options(said: str, indication: str) -> None:
    [e] = parse_medicines(said)
    d = e.as_dict()
    assert mc.eligible(d)
    assert mc.known_answers(d, CHECKS)["indication"] == indication
    step = mc.next_step(d, [], LEX, CHECKS, mc.eligible(d))
    assert step.kind == "options" and len(step.options) >= 3
    classes = CHECKS.indications[indication]
    assert {o.drug_class for o in step.options} <= set(classes)
    # an option shows a brand, never an alias of the ingredient
    med = LEX.medicines
    for o in step.options:
        assert any(n.brand and n.display == o.name for n in med.names_of(o.ingredient)), o


def test_rev14_kalp_ilaci_options_span_the_classes_of_its_use() -> None:
    d = parse_medicines("kalp ilacı")[0].as_dict()
    step = mc.next_step(d, [], LEX, CHECKS, mc.eligible(d))
    assert len({o.drug_class for o in step.options}) >= 2


# --------------------------------------------------------------------------- false positives


@pytest.mark.parametrize(
    "said",
    [
        "eczane",
        "eczaneden aldım",
        "diğerinin adını bilmiyorum",
        "benzeri bir şey",
        "sabah kahvaltıdan sonra",
        "doktorum verdi",
        "hatırlamıyorum",
        "evde unuttum kutusu beyaz",
        "annem biliyor",
        "hiçbir ilaç kullanmıyorum",
    ],
)
def test_rev14_everyday_words_are_not_titck_brands(said: str) -> None:
    assert [e.ingredient for e in parse_medicines(said) if LEX.medicines.is_titck(e.ingredient or "")] == []
    assert all(e.match != "exact" or not e.ingredient for e in parse_medicines(said) if e.name == said)


def test_rev14_titck_names_are_matched_carefully() -> None:
    [ok] = parse_medicines("Xeltabin")
    assert (ok.ingredient, ok.status) == ("kapesitabin", "ok")
    [near] = parse_medicines("Granitrom")  # one sound off a TİTCK brand: asked, never taken as said
    assert near.status == "check"
    assert parse_medicines("adrenalin")  # a stop word that is the name itself still reads


# --------------------------------------------------------------------------- performance


def test_rev14_lexicons_load_fast() -> None:
    t = time.perf_counter()
    _load.__wrapped__(str(default_lexicon_dir()))
    assert time.perf_counter() - t < 3.0


def test_rev14_parsing_stays_fast_with_the_titck_list() -> None:
    texts = [
        "her gün aspirin bi de ağrı kesici içiyorum, metformin 1000 günde 2",
        "Glifor'u sabah akşam, Coumadin 5 mg, tansiyon hapı",
        "eczaneden aldığım kalp ilacı var adını hatırlamıyorum",
        "beyaz küçük bir hap sabahları içiyorum doktorum yazdı",
        "Xeltabin, Granitrom ve metformil",
    ] * 10
    parse_medicines(texts[0])
    t = time.perf_counter()
    for text in texts:
        parse_medicines(text)
    assert (time.perf_counter() - t) / len(texts) < 0.05


# --------------------------------------------------------------------------- the generator


def _xlsx(path: Path, rows: list[list[str]]) -> None:
    def cell(ref: str, text: str) -> str:
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(text)}</t></is></c>'

    body = "".join(
        f'<row r="{r + 1}">' + "".join(cell(f"{chr(65 + c)}{r + 1}", v) for c, v in enumerate(row)) + "</row>"
        for r, row in enumerate(rows)
    )
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{ns}" xmlns:r="{rel}">'
            '<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>',
        )
        z.writestr(
            "xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ns}"><sheetData>{body}</sheetData></worksheet>'
        )


def _generator():
    spec = importlib.util.spec_from_file_location(
        "gen_titck_medicines", ROOT / "scripts" / "gen_titck_medicines.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_rev14_generator_reads_the_list_and_writes_a_loadable_lexicon(tmp_path: Path) -> None:
    rows = [
        ["Ruhsatlı Beşeri Tıbbi Ürünler Listesi"],
        ["Barkod", "Ürün Adı", "Etkin Madde", "ATC Kodu", "Ruhsat Tarihi", "Ruhsatı Askıda mı?"],
        ["1", "KAPEXOL 500 MG FILM TABLET", "KAPESİTABİN", "L01BC06", "x", "0"],
        ["2", "KAPEXOL 150 MG FILM TABLET", "KAPESİTABİN", "L01BC06", "x", "0"],
        ["3", "GLIFORMAX 1000 MG TABLET", "METFORMİN HİDROKLORÜR", "A10BA02", "x", "0"],
        ["4", "SUSPENDO 10 MG TABLET", "ROSUVASTATIN KALSIYUM", "C10AA07", "x", "1"],
        ["5", "INFUZYONEX %0.9 IV", "SODYUM KLORUR", "B05XA03", "x", "0"],
        ["6", "ECZANE 5 MG TABLET", "TRIMETAZIDIN", "C01EB15", "x", "0"],
    ]
    src = tmp_path / "src"
    src.mkdir()
    _xlsx(src / "list.xlsx", rows)
    gen = _generator()
    prods, total = gen.products(gen.read_rows(src / "list.xlsx"))
    assert total == 6 and len(prods) == 5  # the suspended product is left out
    assert prods[0].atc == "L01BC06" and gen.clean_ingredient("METFORMİN HİDROKLORÜR") == "metformin"

    lexdir = tmp_path / "lex"
    shutil.copytree(default_lexicon_dir(), lexdir, ignore=shutil.ignore_patterns("medicines_titck_tr.yaml"))
    out = lexdir / "medicines_titck_tr.yaml"
    args = [str(src / "list.xlsx"), "--published", "2026-12-11", "--url", "https://titck.gov.tr/x.xlsx"]
    assert gen.main([*args, "--lexicon-dir", str(lexdir), "--out", str(out)]) == 0
    doc = yaml.safe_load(out.read_text("utf-8"))
    assert doc["source"]["active_rows"] == 5 and doc["status"] == "draft"
    lex = load_lexicons(lexdir)
    assert lex.medicines.ingredient_of("Kapexol") is not None
    assert lex.medicines.ingredient_of("Gliformax") == "metformin"  # a hand ingredient, extended
    assert lex.medicines.ingredient_of("Infuzyonex") is None  # an excluded ATC group
    assert lex.medicines.ingredient_of("Eczane") is None  # an ordinary word is never a brand
    assert lex.medicines.ingredient_of("Suspendo") is None


# --------------------------------------------------------------------------- the sign-off record


def _r14_section() -> str:
    text = (ROOT / "content" / "packs" / "SIGNOFF.md").read_text(encoding="utf-8")
    start = text.index("## Lexicons, staff codes and UI strings — revision 14")
    rest = text[start + 3 :]
    return rest[: rest.index("\n## ")]


def test_rev14_signoff_is_recorded_by_role_only() -> None:
    import hashlib
    import re

    text = (ROOT / "content" / "packs" / "SIGNOFF.md").read_text(encoding="utf-8")
    # 15: the 2026-12-14 list, 16: the 2026-12-15 list
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (
            14,
            15,
            16,
            17,
            18,
            19,
            20,
            21,
            22,
            23,
            24,
            25,
            28,
            29,
            30,
            31,
            32,
            33,
            34,
            35,
            36,
            37,
            38,
            39,
            40,
            41,
        )
    )
    assert re.search(
        r"^\| 14 \| .*`Vivax Teknoloji`, 2026-12-13, on the clinical owner's instruction", text, re.M
    )
    section = _r14_section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)  # the only person named in the record
    assert owner and owner.group(1) not in section and "No person's name is recorded" in section
    for name in (
        "medicines_tr.yaml",
        "medicines_titck_tr.yaml",
    ):  # conditions_tr.yaml 1.1.1 is recorded in revision 15 (test_signoff_r15), medicine_checks_tr.yaml
        # 1.2.0 in revision 16 (test_signoff_r16)
        digest = hashlib.sha256((default_lexicon_dir() / name).read_bytes()).hexdigest()
        assert digest in section, name
    assert "Hangisi? Bilmiyorsanız da olur." in section
    for path in ("medicines_tr.yaml", "medicine_checks_tr.yaml"):
        doc = yaml.safe_load((default_lexicon_dir() / path).read_text("utf-8"))
        # medicine_checks_tr.yaml: re-signed in revision 16 (symptom_checks, test_signoff_r16) and in
        # revision 20 (the diuretic check, test_signoff_r20)
        later = {(16, "2026-12-15"), (20, "2026-12-19")} if path == "medicine_checks_tr.yaml" else set()
        signed = {(14, "2026-12-13")} | later
        assert (doc["signoff"]["revision"], doc["signoff"]["at"]) in signed, path
    assert LEX.conditions.signoff["role"] == "clinician"
