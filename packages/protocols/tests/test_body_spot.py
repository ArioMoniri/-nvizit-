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
        ("karin_gobek", "umbilikal / periumbilikal bölge"),
        ("karin_yan_sol", "sol lomber bölge (sol lateral karın)"),
        ("karin_alt_sag", "sağ iliak (inguinal) bölge (sağ alt kadran)"),
        ("karin_kasik_ortasi", "hipogastrik / suprapubik bölge"),
        ("karin_alt_sol", "sol iliak (inguinal) bölge (sol alt kadran)"),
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
        ("sirt_orta", 2, "torakal bölge, orta hat / interskapular, inferior"),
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
            "text_tr": "sağ iliak (inguinal) bölge (sağ alt kadran)",
            "line_tr": "Karın · işaretlenen yer (yaklaşık): sağ iliak (inguinal) bölge (sağ alt kadran)",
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
