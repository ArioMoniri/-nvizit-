"""RB-59, owner decision 135: the body map's finer hand names and its own words, signed on their own.

The block lives in the localisation overlay but is not part of its signed hash; the code shows the words
only once the block is signed over exactly them (and the overlay itself is active); until then the map shows
the signed broader names. The words are listed for sign-off in docs/review/signoff-r33-bodymap.md.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from onvizit_protocols.localisation import (
    FINE_PARENTS,
    LOCALISATION_FILE,
    LocalisationError,
    active_body_map_words,
    active_localisation,
    approved_sha256,
    body_map_fine,
    body_map_ui,
    body_map_words_sha256,
    load_localisation,
)
from onvizit_protocols.open_prompts import RoleSignOff

ROOT = Path(__file__).resolve().parents[3]
FILE = ROOT / "content" / "overlays" / LOCALISATION_FILE
DOC = ROOT / "docs" / "review" / "signoff-r33-bodymap.md"


@pytest.fixture(scope="module")
def doc():
    d = load_localisation(FILE)
    assert d is not None and d.body_map_words is not None
    return d


def signed(doc):
    """The same file with the block signed in memory (for the test only; never on someone's behalf)."""
    words = doc.body_map_words
    sig = words.model_copy(
        update={
            "approved": True,
            "signoff": RoleSignOff(role="clinician", at=dt.date(2026, 12, 22), decision=135),
            "approved_sha256": body_map_words_sha256(words),
        }
    )
    return doc.model_copy(update={"body_map_words": sig})


def test_the_block_leaves_the_signed_overlay_as_it_was(doc) -> None:
    assert approved_sha256(doc) == doc.approved_sha256
    assert active_localisation(doc) is doc


def test_the_shipped_words_are_signed_under_decision_142_and_shown(doc) -> None:
    """Owner decision 142 (2026-12-22, clinician role) signed these words; the block's own hash pins them."""
    words = doc.body_map_words
    assert words.approved is True and words.signoff is not None and words.signoff.decision == 142
    assert active_body_map_words(doc) is not None
    fine = body_map_fine(doc, ["parmaklar_sag"], "tr")
    assert {"code": "el_parmak2_sag", "label": "İşaret parmağı"} in fine
    assert body_map_ui(doc, "tr")["bm_your_right_hand"] == "Sağ eliniz"


def test_unsigned_words_are_not_shown(doc) -> None:
    unsigned = {"approved": False, "signoff": None, "approved_sha256": None}
    draft = doc.model_copy(update={"body_map_words": doc.body_map_words.model_copy(update=unsigned)})
    assert active_body_map_words(draft) is None
    assert body_map_fine(draft, ["parmaklar_sag"], "tr") == []
    assert body_map_ui(draft, "tr") == {}


def test_once_signed_the_finer_names_come_for_the_offered_regions_only(doc) -> None:
    s = signed(doc)
    assert active_body_map_words(s) is not None
    fine = body_map_fine(s, ["parmaklar_sag", "basparmak_sol"], "tr")
    assert {"code": "el_parmak2_sag", "label": "İşaret parmağı"} in fine
    assert {"code": "el_tenar_sol", "label": "Başparmak kökü"} in fine
    assert not any(f["code"].endswith("_sol") and f["code"].startswith("el_parmak") for f in fine)
    assert not any(f["code"].startswith("el_hipotenar") for f in fine)  # el_avuc not offered
    assert body_map_fine(s, ["parmaklar_sag"], "ar")[0]["label"] == "السبابة"
    assert body_map_fine(s, ["parmaklar_sag"], "en") == []  # English falls back to the signed broader names
    assert body_map_ui(s, "tr")["bm_your_right_hand"] == "Sağ eliniz"
    assert body_map_ui(s, "ar")["bm_child_left_hand"] == "يد طفلكم اليسرى"


def test_a_changed_word_needs_a_new_signature(doc) -> None:
    s = signed(doc)
    words = s.body_map_words
    fine = dict(words.fine)
    fine["el_parmak3"] = fine["el_parmak3"].model_copy(
        update={"label": {"tr": "Orta parmağınız", "ar": "الإصبع الوسطى"}}
    )
    changed = s.model_copy(update={"body_map_words": words.model_copy(update={"fine": fine})})
    assert active_body_map_words(changed) is None
    off = s.model_copy(update={"localisation": s.localisation.model_copy(update={"enabled": False})})
    assert active_body_map_words(off) is None


def test_the_finer_parts_roll_up_as_the_map_does() -> None:
    assert FINE_PARENTS == {
        "el_parmak2": "parmaklar",
        "el_parmak3": "parmaklar",
        "el_parmak4": "parmaklar",
        "el_parmak5": "parmaklar",
        "el_tenar": "basparmak",
        "el_hipotenar": "el_avuc",
    }


def test_a_wrong_parent_or_key_is_refused(tmp_path) -> None:
    text = FILE.read_text(encoding="utf-8")
    bad = tmp_path / LOCALISATION_FILE
    bad.write_text(
        text.replace("el_tenar: {parent: basparmak", "el_tenar: {parent: parmaklar"), encoding="utf-8"
    )
    with pytest.raises(LocalisationError):
        load_localisation(bad)
    bad.write_text(text.replace("    bm_thumb_side:", "    bm_unknown:"), encoding="utf-8")
    with pytest.raises(LocalisationError):
        load_localisation(bad)


def test_the_signoff_list_has_every_word_tr_and_ar(doc) -> None:
    listed = DOC.read_text(encoding="utf-8")
    words = doc.body_map_words
    for fine in words.fine.values():
        assert fine.label["tr"] in listed and fine.label["ar"] in listed
    for texts in words.ui.values():
        assert texts["tr"] in listed and texts["ar"] in listed
    assert body_map_words_sha256(words) in listed
