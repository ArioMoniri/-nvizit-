"""The signed-template checks of a panel draft: the form of address ("siz", "sen" for the child who answers)
and no diagnosis language. The checks pass every signed text as it is and catch the lines they are for."""

from __future__ import annotations

from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.answerer import OVERLAY_FILE, load_overlay
from onvizit_protocols.overlay_texts import signed_overlay_texts
from onvizit_protocols.wording_check import address_problem, diagnosis_problem, wording_problems


def test_every_signed_patient_line_passes_the_siz_check() -> None:
    registry = PackRegistry.load(REPO_PACKS)
    for dept in registry.departments():
        for key, clip in registry.pack(dept.code).clips.items():
            assert address_problem(clip.text_tr) is None, (dept.code, key)
            assert diagnosis_problem(clip.text_tr) is None, (dept.code, key)
    for text, sources in signed_overlay_texts(registry).items():
        if any(".child" in s for s in sources):
            continue
        assert address_problem(text) is None, sources


def test_every_signed_child_answer_line_passes_the_sen_check() -> None:
    overlay = load_overlay(REPO_PACKS.parent / "overlays" / OVERLAY_FILE)
    assert overlay is not None
    for item_id, entry in overlay.items.items():
        for text in (entry.child_tr, entry.child_help_tr, *(entry.child_options_tr or {}).values()):
            if text:
                assert address_problem(text, "sen") is None, item_id
        if entry.parent_tr:
            assert address_problem(entry.parent_tr) is None, item_id


def test_the_familiar_form_is_caught_in_a_polite_line() -> None:
    for line in (
        "Sen nerede ağrı hissediyorsun?",
        "Bugün kendini nasıl hissediyorsun?",
        "Ateşin oldu mu, söyle.",
        "Ağrı şu an var mı, anlat.",
        "Daha önce ameliyat oldun mu, hatırlıyor musun?",
        "İlaç kullanabilir misin?",
    ):
        assert address_problem(line) == "sen_form", line
    for line in (
        "Ağrınız var mı?",
        "Kendi sözlerinizle anlatın.",
        "Bunu neden sorduğumuzu merak edebilirsiniz.",
        "Ateş var mı?",
        # A relative's line: the reflexive is the patient's (pack revision 33, the told confirmations).
        "Hastanın son günlerde kendine zarar verdiğini söylediniz. Doğru anladım mı?",
    ):
        assert address_problem(line) is None, line
    # Without the patient named the same reflexive still addresses the reader familiarly.
    assert address_problem("Son günlerde kendine zarar verdin mi?") == "sen_form"


def test_the_polite_form_is_caught_in_a_child_line() -> None:
    for line in ("Ağrınız var mı?", "Kendi sözlerinizle anlatın.", "Siz nasılsınız?", "Ateşiniz çıktı mı?"):
        assert address_problem(line, "sen") == "siz_form", line
    for line in ("Ağrın var mı?", "Kaç yaşındasın?", "Boynun ağrıyor mu?", "Ateş var mı?"):
        assert address_problem(line, "sen") is None, line


def test_wording_problems_in_order() -> None:
    assert wording_problems("Ağrınız var mı?", "tr") == []
    assert wording_problems("Ağrın var mı, söyle?", "tr") == ["sen_form"]
    assert wording_problems("Tedavi için reçete gerekir.", "tr") == ["diagnosis_language"]
    assert wording_problems("Ağrı var mı? Ateş var mı?", "tr") == ["several_questions"]
    # Only Turkish is read for the form of address.
    assert wording_problems("Do you have pain?", "en") == []
