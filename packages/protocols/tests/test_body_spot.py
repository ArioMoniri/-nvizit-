"""v1.0.1 body-map spot → the owner-signed clinical words (C-MED table, 2026-12-26, TR-clinical form)."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import body_spot as bs
from onvizit_protocols import previsit_html

REPO = Path(__file__).resolve().parents[3]

#: A leaf box and a dot in each third of it, as drawn (x left → right, y top → bottom).
BOX = [0.4, 0.4, 0.7, 0.7]
COL = {0: 0.45, 1: 0.55, 2: 0.65}  # horizontal third as drawn
ROW = {0: 0.45, 1: 0.55, 2: 0.65}  # vertical third (0 top)


def tap(leaf: str, face: str, col: int = 1, row: int = 1, code: str = "x") -> dict[str, Any]:
    return {"code": code, "leaf": leaf, "face": face, "x": COL[col], "y": ROW[row], "box": BOX}


# ---------------------------------------------------------------- golden rows


@pytest.mark.parametrize(
    ("leaf", "term"),
    [
        ("karin_ust_sag", "sağ hipokondriyak bölge (sağ üst kadran)"),
        ("karin_mide_ustu", "epigastrik bölge"),
        ("karin_ust_sol", "sol hipokondriyak bölge (sol üst kadran)"),
        ("karin_yan_sag", "sağ lomber bölge (sağ lateral karın)"),
        ("karin_gobek", "periumbilikal bölge"),
        ("karin_yan_sol", "sol lomber bölge (sol lateral karın)"),
        ("karin_alt_sag", "sağ iliak bölge (sağ alt kadran)"),
        ("karin_kasik_ortasi", "suprapubik bölge"),
        ("karin_alt_sol", "sol iliak bölge (sol alt kadran)"),
    ],
)
def test_the_abdomen_reads_the_nine_regions(leaf: str, term: str) -> None:
    for col in range(3):
        for row in range(3):  # the region is the leaf's, wherever inside it the dot falls
            assert bs.text_tr(tap(leaf, "front", col, row)) == term


@pytest.mark.parametrize(
    ("leaf", "row", "term"),
    [
        ("bel_orta", 1, "lomber bölge, orta hat"),
        ("bel_sag", 0, "lomber bölge, sağ paravertebral, superior"),
        ("bel_sol", 2, "lomber bölge, sol paravertebral, inferior"),
        ("sirt_orta", 2, "torakal bölge, orta hat, inferior"),
        ("sirt_sag", 1, "sağ skapular bölge"),
        ("sirt_sol", 0, "sol skapular bölge, superior"),
    ],
)
def test_the_back_reads_its_column_and_the_vertical_third(leaf: str, row: int, term: str) -> None:
    assert bs.text_tr(tap(leaf, "back", 1, row)) == term


def test_the_back_column_is_the_patients_side_on_the_back_view() -> None:
    # On the back view the patient's left is drawn on the viewer's left: the atlas leaf names the patient's
    # side, so a tap drawn on the left of the back is «sol» (never mirrored into «sağ»).
    assert bs.text_tr(tap("bel_sol", "back", 0, 1)).startswith("lomber bölge, sol")
    assert bs.text_tr(tap("sirt_sol", "back", 0, 1)) == "sol skapular bölge"


@pytest.mark.parametrize(
    ("leaf", "row", "term"),
    [
        ("yan_sag", 0, "sağ flank, superior kısım"),
        ("yan_sag", 1, "sağ flank"),
        ("yan_sol", 2, "sol flank, inferior kısım"),
        ("kalca_sag", 0, "sağ kalça lateral yüzü (trokanterik bölge)"),
        ("kalca_sol", 2, "sol kalça lateral yüzü (trokanterik bölge)"),
    ],
)
def test_one_sided_areas_read_height_only(leaf: str, row: int, term: str) -> None:
    assert bs.text_tr(tap(leaf, "front", 1, row)) == term


def test_the_buttock_is_gluteal_on_the_back_face() -> None:
    assert bs.text_tr(tap("kalca_sag", "back", 0, 0)) == "sağ gluteal bölge"
    assert bs.text_tr(tap("kalca_sol", "back", 2, 2)) == "sol gluteal bölge"


@pytest.mark.parametrize(
    ("leaf", "face", "col", "term"),
    [
        ("omuz_sag", "front", 1, "sağ omuz, anterior"),
        ("omuz_sag", "back", 1, "sağ omuz, posterior"),
        # outer third: front, the patient's right is drawn on the viewer's left
        ("omuz_sag", "front", 0, "sağ omuz, lateral (deltoid bölge)"),
        ("omuz_sag", "front", 2, "sağ omuz, anterior"),
        ("omuz_sol", "front", 2, "sol omuz, lateral (deltoid bölge)"),
        ("omuz_sol", "back", 0, "sol omuz, lateral (deltoid bölge)"),
        ("omuz_sol", "back", 2, "sol omuz, posterior"),
    ],
)
def test_the_shoulder(leaf: str, face: str, col: int, term: str) -> None:
    assert bs.text_tr(tap(leaf, face, col, 1)) == term


@pytest.mark.parametrize(
    ("leaf", "face", "col", "row", "term"),
    [
        # along (vertical third, proximal at the top) + face/across; middles add nothing
        ("uyluk_sag", "front", 1, 1, "anterior"),
        ("uyluk_sag", "front", 2, 2, "distal, anteromedial"),  # right limb, front: medial is drawn right
        ("uyluk_sag", "front", 0, 0, "proksimal, anterolateral"),
        ("uyluk_sol", "front", 0, 2, "distal, anteromedial"),  # left limb, front: medial is drawn left
        ("uyluk_sol", "front", 2, 1, "anterolateral"),
        ("baldir_sag", "back", 0, 0, "proksimal, posteromedial"),  # back: medial of the right is drawn left
        ("baldir_sol", "back", 0, 2, "distal, posterolateral"),
        ("baldir_sol", "back", 1, 1, "posterior"),
        ("kol_ust_sag", "front", 2, 0, "proksimal, anteromedial"),
        ("kol_ust_sol", "back", 1, 2, "distal, posterior"),
        ("dirsek_sag", "back", 2, 1, "posterolateral"),
        ("diz_sag", "front", 1, 0, "proksimal, anterior"),
        ("diz_sag", "back", 1, 1, "popliteal"),
        ("diz_sag", "back", 0, 1, "popliteal, medial"),
        ("diz_sol", "back", 0, 2, "distal, popliteal, lateral"),
        ("onkol_sag", "front", 1, 2, "distal, volar"),
        ("onkol_sag", "front", 2, 1, "volar, medial"),
        ("onkol_sol", "back", 2, 0, "proksimal, dorsal, medial"),
    ],
)
def test_limbs_in_the_anatomical_position(leaf: str, face: str, col: int, row: int, term: str) -> None:
    assert bs.text_tr(tap(leaf, face, col, row)) == term


def test_limb_terms_never_join_along_and_across() -> None:
    for leaf in ("uyluk_sag", "baldir_sol", "kol_ust_sag", "onkol_sol", "diz_sag"):
        for face in ("front", "back"):
            for col in range(3):
                for row in range(3):
                    t = bs.text_tr(tap(leaf, face, col, row)) or ""
                    assert not re.search(r"(disto|proksimo)(medial|lateral)", t), t
                    assert "santral" not in t and "/" not in t


@pytest.mark.parametrize(
    ("leaf", "face", "term"),
    [
        ("el_avuc_sag", "hpalm", "palmar"),
        ("el_ustu_sol", "hback", "dorsal"),
        ("el_bilegi_sag", "front", "palmar"),
        ("el_hipotenar", "hpalm", "palmar"),
        ("parmaklar_sag", "hpalm", "sağ el parmakları, palmar"),
        ("el_parmak3_sol", "hback", "sol el parmakları, dorsal"),
        ("basparmak_sag", "hback", "sağ el parmakları, dorsal"),
        ("taban_sag", "fsole", "plantar"),
        ("taban_kemer_sol", "fsole", "plantar"),
        ("ayak_ustu_sag", "ftop", "dorsal"),
        ("ayak_bilegi_ic_sag", "fmed", "medial"),
        ("ayak_dis_kenar_sol", "flat", "lateral"),
        ("ayak_parmak_sag", "fsole", "sağ ayak parmakları, plantar"),
        ("ayak_parmak1_sol", "ftop", "sol ayak parmakları, dorsal"),
        ("topuk_sag", "fsole", "sağ topuk (kalkaneal bölge)"),
        ("asil_sol", "fmed", "sol topuk (kalkaneal bölge)"),
    ],
)
def test_hands_and_feet_read_the_face_only(leaf: str, face: str, term: str) -> None:
    # Detail faces are region-only until C-UI's orientation table: every third gives the same term.
    for col in range(3):
        for row in range(3):
            assert bs.text_tr(tap(leaf, face, col, row)) == term


@pytest.mark.parametrize(
    ("leaf", "term"),
    [
        ("bas_alin", "frontal"),
        ("bas_sakak_sag", "sağ temporal"),
        ("bas_sakak_sol", "sol temporal"),
        ("bas_yan_sag", "parietal"),
        ("bas_tepe", "verteks"),
        ("bas_ense", "oksipital"),
        ("goz_sag", "sağ periorbital"),
        ("goz_sol", "sol periorbital"),
        ("yanak_sag", "sağ bukkal bölge"),
        ("kulak_sol", "sol aurikular bölge"),
        ("cene_sag", "mandibular bölge"),
        ("burun", "nazal bölge"),
        ("agiz", "perioral bölge"),
        ("boyun_on", "anterior"),
        ("boyun_arka", "posterior"),
        ("boyun_yan_sag", "sağ lateral"),
        ("boyun_yan_sol", "sol lateral"),
        ("kasik_sag", "sağ inguinal bölge"),
        ("kasik_sol", "sol inguinal bölge"),
    ],
)
def test_head_face_neck_and_groin(leaf: str, term: str) -> None:
    face = "back" if leaf in ("bas_ense", "boyun_arka") else "front"
    for col in range(3):
        assert bs.text_tr(tap(leaf, face, col, 1)) == term


def test_sift_drops_only_the_entries_that_do_not_fit() -> None:
    good = tap("karin_alt_sag", "front", code="alt_karin")
    bad = tap("karin_alt_sag", "front", code="karin")  # rolls up to «Alt karın», not «Karın»
    kept, dropped = bs.sift(
        "pain_sites", ["karin", "alt_karin"], [bad, good, good, {"code": "x", "skipped": 1}]
    )
    assert [k["code"] for k in kept] == ["alt_karin"]
    assert dropped == [
        {"code": "karin", "reason": "spot_mismatch"},
        {"code": "alt_karin", "reason": "spot_mismatch"},  # named twice
        {"code": "", "reason": "spot_mismatch"},  # not picked: no free text in the audit
    ]
    assert bs.sift("chief_complaint", "x", [good]) == (
        [],
        [{"code": "", "reason": "spot_not_allowed"}],
    )


@pytest.mark.parametrize(
    "junk",
    [
        None,
        "karin",
        42,
        [],
        {},
        {"code": None},
        {"code": ["alt_karin"]},
        {"code": "alt_karin"},  # a tap with no leaf, face or dot
        {"code": "alt_karin", "leaf": None, "face": None, "x": None, "y": None, "box": None},
        {"code": "alt_karin", "leaf": "karin_alt_sag", "face": "front", "x": "0.5", "y": 0.5, "box": BOX},
        {"code": "alt_karin", "leaf": "karin_alt_sag", "face": "front", "x": 0.5, "y": 0.5, "box": "x"},
        {"code": "alt_karin", "leaf": "karin_alt_sag", "face": "front", "x": 0.5, "y": 0.5, "box": [1, 2]},
        {"code": "alt_karin", "leaf": "karin_alt_sag", "face": "front", "x": 2, "y": -1, "box": BOX},
        {"code": "alt_karin", "leaf": {"a": 1}, "face": ["front"], "x": True, "y": 0.5, "box": BOX},
        {"code": "alt_karin", "skipped": "no"},  # only a real true skips
        {"code": "Ahmet Yılmaz 12345678901 çok ağrıyor"},
    ],
)
def test_sift_never_raises_on_junk_it_drops_it(junk: Any) -> None:
    kept, dropped = bs.sift("pain_sites", ["alt_karin"], [junk])
    assert kept == [] and len(dropped) == 1
    assert dropped[0]["reason"] == "spot_mismatch"
    assert dropped[0]["code"] in ("", "alt_karin")  # a picked card's code or nothing, never free text
    for junk_value in (None, "x", 3, {"a": 1}):  # a junk value or no picked cards either
        bs.sift("pain_sites", junk_value, [junk])


def test_the_genital_area_never_has_a_spot() -> None:
    assert bs.text_tr(tap("cinsel_bolge", "front")) is None
    for item in ("pain_sites", "skin_sites"):
        with pytest.raises(bs.SpotError):
            bs.check(item, ["cinsel_bolge"], [tap("cinsel_bolge", "front", code="cinsel_bolge")])


def test_a_leaf_or_face_the_table_has_no_row_for_says_nothing() -> None:
    assert bs.text_tr(tap("gogus_sag", "front")) is None  # chest: no spot step
    assert bs.text_tr(tap("karin_gobek", "back")) is None
    assert bs.text_tr({"leaf": "karin_gobek", "face": "front"}) is None  # no dot


# ---------------------------------------------------------------- lines: indicated, skipped, not offered


def test_lines_tell_skipped_from_not_offered() -> None:
    labels = {"karin": "Karın", "sag_diz": "Sağ diz", "bel": "Bel"}
    entries = [tap("karin_alt_sag", "front", code="karin"), {"code": "bel", "skipped": True}]
    out = bs.lines("pain_sites", entries, labels)
    assert out == [
        {
            "item_id": "pain_sites",
            "code": "karin",
            "status": "indicated",
            "text_tr": "sağ iliak bölge (sağ alt kadran)",
            "line_tr": "Karın · işaretlenen yer (yaklaşık): sağ iliak bölge (sağ alt kadran)",
        },
        {
            "item_id": "pain_sites",
            "code": "bel",
            "status": "not_indicated",
            "text_tr": None,
            "line_tr": "Bel · tam yer belirtilmedi",
        },
    ]
    # «Sağ diz» had no spot step (no entry): no line at all.
    assert not any(x["code"] == "sag_diz" for x in out)


def test_lines_never_carry_the_raw_dot() -> None:
    out = bs.lines("pain_sites", [tap("karin_gobek", "front", code="karin")], {"karin": "Karın"})
    flat = repr(out)
    for key in ("'x'", "'y'", "'box'", "'leaf'", "'face'", "0.55", "0.4"):
        assert key not in flat


# ---------------------------------------------------------------- what the booth sends


def test_check_keeps_the_dot_for_audit_and_refuses_a_spot_outside_the_card() -> None:
    entry = {"code": "karin", "leaf": "karin_gobek", "face": "front", "x": 0.5, "y": 0.5, "box": BOX}
    assert bs.check("pain_sites", ["karin"], [entry]) == [{**entry, "box": BOX}]
    assert bs.check("pain_sites", ["bel"], [{"code": "bel", "skipped": True}]) == [
        {"code": "bel", "skipped": True}
    ]
    bad = [
        {**entry, "code": "bel"},  # a card not picked
        {**entry, "leaf": "karin_alt_sag"},  # rolls up to «Alt karın», not «Karın»
        {**entry, "face": "side"},
        {**entry, "x": 1.2},
        {**entry, "box": [0.7, 0.4, 0.4, 0.7]},
        {**entry, "box": [0.4, 0.4, 0.7]},
    ]
    for b in bad:
        with pytest.raises(bs.SpotError) as exc:
            bs.check("pain_sites", ["karin"], [b])
        assert exc.value.code == "spot_mismatch"
    with pytest.raises(bs.SpotError):
        bs.check("pain_sites", ["karin"], [entry, entry])  # one entry per card
    with pytest.raises(bs.SpotError) as exc:
        bs.check("onset", "3", [entry])
    assert exc.value.code == "spot_not_allowed"


@pytest.mark.parametrize(
    ("item", "leaf", "code"),
    [
        ("pain_sites", "karin_alt_sol", "alt_karin"),
        ("pain_sites", "yan_sag", "sag_yan"),
        ("pain_sites", "onkol_sol", "sol_kol"),
        ("pain_sites", "el_tenar_sag", "sag_el"),
        ("pain_sites", "asil_sol", "sol_ayak"),
        ("pain_sites", "bas_ense_sag", "bas"),
        ("skin_sites", "bas_tepe", "sacli_deri"),
        ("skin_sites", "karin_gobek", "govde"),
        ("skin_sites", "parmaklar_sag", "parmak_arasi"),
    ],
)
def test_rollup_is_the_booths(item: str, leaf: str, code: str) -> None:
    assert bs.rollup(item, leaf) == code


# ---------------------------------------------------------------- the card


def test_the_card_shows_the_lines_as_text_only() -> None:
    lines = bs.lines(
        "pain_sites",
        [tap("karin_mide_ustu", "front", code="karin"), {"code": "bel", "skipped": True}],
        {"karin": "Karın", "bel": "Bel"},
    )
    html = previsit_html._spots({"spots": lines})
    assert 'data-block="spot"' in html
    assert "Karın · işaretlenen yer (yaklaşık): epigastrik bölge" in html
    assert 'data-status="not_indicated">Bel · tam yer belirtilmedi<' in html
    assert "<img" not in html and "<svg" not in html and "0.5" not in html
    assert previsit_html._spots({}) == ""


# ---------------------------------------------------------------- lint: nothing clinical reads a spot

#: The only modules that may read a spot: the words, the record's JSON and card, and the API's storage and
#: staff output. A rule, a route, a question or the engine never does.
_ALLOWED = {
    "packages/protocols/src/onvizit_protocols/body_spot.py",
    "packages/protocols/src/onvizit_protocols/previsit.py",
    "packages/protocols/src/onvizit_protocols/previsit_html.py",
    "packages/protocols/src/onvizit_protocols/form_schema.py",
    "services/api/src/onvizit_api/booth_service.py",
    "services/api/src/onvizit_api/localise_booth.py",  # offers the step's signed words; reads no spot
    "services/api/src/onvizit_api/staff_view.py",
    "services/api/src/onvizit_api/previsit_flow.py",
    "services/api/src/onvizit_api/previsit_output.py",
    "services/api/src/onvizit_api/routes_booth.py",
    "services/api/src/onvizit_api/schemas.py",
}
_SPOT_KEY = re.compile(r"""["'](spot|spots|spot_tr)["']|\bbody_spot\b|\.spot\b""")


def test_no_rule_route_or_question_reads_a_spot() -> None:
    readers = set()
    for root in ("packages/protocols/src", "services/api/src", "services/inference/src"):
        for path in (REPO / root).rglob("*.py"):
            if path.name.startswith("._"):
                continue  # a filesystem's metadata file, no source
            rel = path.relative_to(REPO).as_posix()
            if _SPOT_KEY.search(path.read_text(encoding="utf-8")):
                readers.add(rel)
    assert readers <= _ALLOWED, sorted(readers - _ALLOWED)
    # The pack content (rules, routes, questions) never names a spot as a key or an item either.
    for path in (REPO / "content").rglob("*.yaml"):
        if path.name.startswith("._"):
            continue
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?m)^\s*-?\s*(spot|spots|spot_tr)\s*:|item(_id)?:\s*\"?spot", text), path


def test_the_engine_and_triage_never_import_the_spot_words() -> None:
    for name in ("engine.py", "triage.py", "frontier.py", "red_core.py", "decision_model.py"):
        src = REPO / "packages/protocols/src/onvizit_protocols" / name
        tree = ast.parse(src.read_text(encoding="utf-8"))
        imports = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom | ast.Import)]
        names = {a.name for n in imports for a in n.names}
        assert "body_spot" not in names, name
