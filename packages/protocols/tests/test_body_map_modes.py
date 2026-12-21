"""RB-59b: Kramer's rule and the burned body surface area (draft overlay, off until signed)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from onvizit_protocols.body_map_modes import (
    MODES_FILE,
    Switch,
    active,
    approved_sha256,
    burns_record,
    kramer_record,
    kramer_zone,
    load_modes,
    story_modes,
    tbsa,
)
from onvizit_protocols.localisation import LOCALISATION_FILE, load_localisation
from onvizit_protocols.open_prompts import RoleSignOff

OVERLAYS = Path(__file__).resolve().parents[3] / "content" / "overlays"
S = lambda b: [f"{b}_sag", f"{b}_sol"]  # noqa: E731


@pytest.fixture(scope="module")
def draft():
    doc = load_modes(OVERLAYS / MODES_FILE)
    assert doc is not None
    return doc


def test_the_signed_file_is_active_and_only_over_its_words(draft) -> None:
    # Signed by the clinical owner (clinician role), decision 124 (docs/review/signoff-r26b-kramer-burns.md).
    assert draft.approved is True and draft.signoff is not None and draft.signoff.decision == 124
    assert active(draft) is draft
    unsigned = draft.model_copy(update={"approved": False, "signoff": None, "approved_sha256": None})
    assert active(unsigned) is None
    assert active(draft.model_copy(update={"modes": Switch(enabled=False)})) is None
    on = draft.model_copy(
        update={"signoff": RoleSignOff(role="clinician", at=dt.date(2026, 12, 21), decision=124)}
    )
    assert active(on) is on
    changed = on.model_copy(update={"burns": on.burns.model_copy(update={"adult_from_age": 16})})
    assert active(changed) is None


def test_every_region_code_is_one_of_the_signed_regions(draft) -> None:
    regions = {r.code for r in load_localisation(OVERLAYS / LOCALISATION_FILE).regions}
    kramer = {c for z in draft.kramer.zones.values() for c in z.regions}
    burns = {c for shares in draft.burns.parts.values() for c in shares}
    assert kramer <= regions and burns <= regions
    # Every drawn region counts in the burned area (only the whole-part keys are extra).
    assert regions - burns <= {"bas_tum", "karin_tum", "tum_vucut"}


def test_kramer_zone_is_the_lowest_place_the_yellow_reaches(draft) -> None:
    assert kramer_zone(draft, ["bas_alin"]) == 1
    assert kramer_zone(draft, ["bas_alin", "gogus_orta"]) == 2
    assert kramer_zone(draft, ["uyluk_sag"]) == 3
    assert kramer_zone(draft, ["baldir_sol", "bas_alin"]) == 4
    assert kramer_zone(draft, ["taban_sag"]) == 5
    assert kramer_zone(draft, []) is None
    assert kramer_record(draft, 3).startswith(
        "Kramer zon 3: göbeğin altı ve uyluklar (yaklaşık serum bilirubini 8–16 mg/dL"
    )


def test_the_tables_add_up(draft) -> None:
    for band in draft.burns.lund_browder.values():
        assert sum(band.percent.values()) == pytest.approx(100)
    assert sum(g.percent for g in draft.burns.rule_of_nines.groups) == 100


@pytest.mark.parametrize(
    ("codes", "age", "want", "method"),
    [
        (
            ["omuz_sag", "kol_ust_sag", "dirsek_sag", "onkol_sag", "el_bilegi_sag", "el_sag"],
            40,
            9.0,
            "rule_of_nines",
        ),
        (
            [
                "gogus_orta",
                *S("gogus"),
                "karin_mide_ustu",
                "karin_gobek",
                "karin_kasik_ortasi",
                *S("karin_ust"),
                *S("karin_yan"),
                *S("karin_alt"),
                *S("kasik"),
            ],
            40,
            18.0,
            "rule_of_nines",
        ),
        (["uyluk_sag", "diz_sag", "baldir_sag", "ayak_bilegi_sag", "ayak_sag"], 40, 18.0, "rule_of_nines"),
        (["cinsel_bolge"], 40, 1.0, "rule_of_nines"),
        (["el_sag", "el_avuc_sag"], 30, 2.5, "rule_of_nines"),
        (["tum_vucut"], 30, 100.0, "rule_of_nines"),
        (["uyluk_sol"], 0.5, 5.5, "lund_browder"),
        (["uyluk_sol"], 12, 8.5, "lund_browder"),
        (["omuz_sag", "kol_ust_sag", "dirsek_sag"], 3, 4.0, "lund_browder"),
    ],
)
def test_burned_surface_area(draft, codes, age, want, method) -> None:
    pct, how, _band = tbsa(draft, codes, age)
    assert (pct, how) == (want, method)


def test_a_childs_whole_head_follows_the_age_band(draft) -> None:
    head = [
        "bas_alin",
        "burun",
        "agiz",
        "bas_ense",
        "bas_tepe",
        *S("bas_sakak"),
        *S("goz"),
        *S("yanak"),
        *S("cene"),
        *S("bas_yan"),
        *S("kulak"),
    ]
    assert tbsa(draft, head, 0)[0] == 19.0
    assert tbsa(draft, head, 7)[0] == 13.0
    pct, how, band = tbsa(draft, head, 7)
    assert burns_record(draft, pct, how, band).startswith(
        "Yanık yüzey alanı: yaklaşık %13 TVYA (Lund–Browder, 5–9 yaş grubu"
    )


def test_the_story_asks_for_a_mode(draft) -> None:
    assert story_modes(draft, "Bebeğimin yüzü sarardı", "pediatri") == {"kramer": True, "burns": False}
    assert story_modes(draft, "Bebeğimin yüzü sarardı", "dahiliye")["kramer"] is False
    assert story_modes(draft, "Elime kaynar su döküldü, yandı", "genel_cerrahi")["burns"] is True
