# ruff: noqa: E501  (the signed texts stay on one line each, word for word)
"""C-FLOW v1.0.1 proxy wording (C-MED drafts 1, 2 and 4, signed by the owner "Sign as drafted", 2026-12-29).

* (a) In a relative's visit every first-tier red flag with a relative's wording is asked with exactly its
  signed ``text_proxy_tr``, in every pack (``self_harm_thoughts`` and ``harm_to_others`` have none: they
  are asked of the patient, see test_v101_handover); the patient's visit keeps the signed ``text_tr``.
* The texts are the drafts' word for word (the table below), and the three told-proxy confirmations.
* (f) The new pack hashes are listed under "Pending re-signoff" in SIGNOFF.md.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.signoff import read_signoff_record

REPO_PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)

#: Drafts 1 and 2 (non-◊ rows) and draft 4 §1 (replacing the ◊ rows), word for word: item -> text,
#: with the packs whose wording differs keyed by (pack, item).
SIGNED = {
    "sudden_one_side_weakness": "Hastanın yüzünün, kolunun ya da bacağının bir tarafında birden güçsüzlük veya uyuşma oldu mu?",
    "sudden_speech_difficulty": "Hastanın birden konuşmakta ya da kendisine söyleneni anlamakta zorlandığı oldu mu?",
    "worst_headache": "Hasta bu baş ağrısının, şimdiye kadar yaşadığı en şiddetli baş ağrısı olduğunu söylüyor mu?",
    "bladder_bowel_change": "Hastanın bel ağrısıyla birlikte idrarını ya da dışkısını tutmakta yeni bir sorun başladı mı?",
    "saddle_anaesthesia": "Hasta, apış arasında ya da oturduğu bölgede yeni başlayan bir uyuşmadan söz ediyor mu?",
    "weakness_progressive": "Hastanın bacağındaki güçsüzlük gittikçe artıyor mu?",
    "allergy_hives": "Şu anda hastanın vücudunda kurdeşen, yani kaşıntılı kabarıklıklar var mı?",
    "sudden_face_swelling": "Hastanın yüzünde, dudaklarında ya da dilinde aniden başlayan bir şişlik var mı?",
    "breathless_at_rest": "Hasta şu anda otururken bile nefes almakta çok zorlanıyor mu?",
    "coughing_blood": "Hastanın öksürürken ağzından kan geldi mi?",
    "severe_bleeding": "Şu anda hastanın vücudunun herhangi bir yerinde durmayan bir kanama var mı?",
    "blood_vomit_stool": "Hastanın kusmuğunda kan veya dışkısında kan ya da kapkara renk görüldü mü?",
    ("dahiliye", "abd_sudden_severe"): "Hastanın karın ağrısı birden başladı ve çok mu şiddetli?",
    (
        "gastroenteroloji",
        "abd_sudden_severe",
    ): "Hastanın karnında birden başlayan çok şiddetli bir ağrı var mı?",
    "rapid_breathing": "Son günlerde hastanın hızlı hızlı ya da derin derin nefes aldığı oldu mu?",
    "abd_faint": "Hasta karın ağrısıyla birlikte bayıldı mı, ya da ayağa kalkınca bayılacak gibi oldu mu?",
    "cp_abrupt_tearing": "Hasta, ağrısının birden ve çok şiddetli başladığını, yırtılır ya da parçalanır gibi hissettirdiğini söylüyor mu?",
    "ha_thunderclap": "Hasta, baş ağrısının bir dakikadan kısa sürede en şiddetli hâline ulaştığını söylüyor mu?",
    "ha_fever_stiff_neck": "Hastanın baş ağrısıyla birlikte ateşi var ve başını öne eğerken ensesi sert ya da çok ağrılı mı?",
    "rash_with_mouth_eye_sores": "Hastanın derisindeki döküntüyle birlikte ağzında, gözlerinde ya da cinsel bölgesinde yara veya su toplaması var mı?",
    "rash_fever_widespread": "Hastanın vücudunun birçok yerine yayılan bir döküntüyle birlikte ateşi var mı?",
    "face_neck_swelling_airway": "Hastanın yüzünde ya da boynunda şişlikle birlikte yutmakta veya nefes almakta zorluk var mı?",
    "fever_stiff_neck": "Hastanın ateşiyle birlikte ense sertliği, yani başını öne eğerken zorlanma var mı?",
    "fever_non_fading_rash": "Hastanın ateşiyle birlikte, üzerine bastırınca solmayan morumsu bir döküntüsü var mı?",
    "severe_pain_rigid_abdomen": "Hasta, karnında çok şiddetli bir ağrı olduğunu söylüyor mu?",
    "rigid_abdomen": "Hastanın karnı tahta gibi sert mi?",
    "vomiting_blood": "Hasta kan kustu mu, ya da kusmuğu kahve telvesi gibi koyu muydu?",
    "sudden_vision_loss": "Hasta, bir ya da iki gözünde aniden görme kaybı olduğunu söylüyor mu?",
    "painful_red_eye_vision": "Hastanın gözünde ağrı ve kızarıklıkla birlikte görmesinde bir değişiklik var mı?",
    "chemical_eye_injury": "Hastanın gözüne kimyasal bir madde, örneğin çamaşır suyu ya da kireç çözücü kaçtı mı?",
    "fever_after_chemo": "Şu anda hastanın ateşi var mı, ya da titreyerek üşüyor mu?",
    "preg_vaginal_bleeding": "Şu anda hastanın vajinasından kanama var mı?",
    "preg_severe_abdominal_pain": "Hasta, karnında çok şiddetli bir ağrı olduğunu söylüyor mu?",
    "preg_reduced_movements": "Hasta, bebeğinin hareketlerinin her zamankinden belirgin şekilde azaldığını söylüyor mu?",
    "preg_fluid_leak": "Hastanın vajinasından su gibi bir sıvı geliyor mu?",
    "cold_painful_limb": "Hastanın kolunda ya da bacağında aniden başlayan ağrıyla birlikte soğukluk, solukluk veya uyuşma var mı?",
    "tearing_chest_back_pain": "Hasta, göğsünde ya da sırtında aniden başlayan, yırtılır gibi çok şiddetli bir ağrı olduğunu söylüyor mu?",
    "cp_rest_20min": "Hastanın göğüs ağrısı dinlenirken başladı ve 20 dakikadan uzun sürdü mü?",
    "cp_cold_sweat": "Hastanın göğüs ağrısıyla birlikte soğuk soğuk terlediği oldu mu?",
    "cp_breathless_rest": "Hastanın bu nefes darlığı, durup dinlendiği halde devam etti mi?",
    "cp_crescendo": "Hasta, son haftalarda göğüs ağrısının eskisinden daha sık ya da daha az zorlanınca gelmeye başladığını söylüyor mu?",
    "syncope": "Son günlerde hastanın bayıldığı ya da kısa bir süre kendinden geçtiği oldu mu?",
    "breathing_difficulty_noisy": "Hasta nefes almakta zorlanıyor mu, ya da nefes alırken ıslık gibi bir ses çıkıyor mu?",
    "cannot_swallow_saliva": "Hasta tükürüğünü yutmakta zorlanıyor ya da ağzından akıtıyor mu?",
    "limb_cold_numb": "Hastanın yaralanan kolunda ya da bacağında soğukluk, solukluk veya his kaybı var mı?",
    "urinary_retention": "Hasta idrar yapmak istediği hâlde şu anda hiç yapamıyor mu?",
    "sudden_testicular_pain": "Hasta, testislerinden birinde aniden başlayan şiddetli bir ağrı olduğunu söylüyor mu?",
    "uro_faint_standing": "Hastanın ayağa kalkınca bayıldığı ya da başının döndüğü oluyor mu?",
    "uro_no_fluids": "Hasta su ya da başka bir sıvı içtiğinde hepsini kusuyor mu?",
    "uro_low_urine": "Hasta son bir günde her zamankinden çok daha az idrar mı yapıyor?",
}

TOLD_PROXY = {
    "saddle_anaesthesia": "Hastanın apış arasında ya da oturduğu bölgede yeni başlayan bir uyuşma olduğunu söylediniz. Doğru anladım mı?",
    "weakness_progressive": "Hastanın bacağındaki güçsüzlüğün gittikçe arttığını söylediniz. Doğru anladım mı?",
    "fever_after_chemo": "Şu anda hastanın ateşi olduğunu ya da titreyerek üşüdüğünü söylediniz. Doğru anladım mı?",
}

#: Asked of the patient themselves (draft 2 rows 6 and 44, draft 4 §3): never a relative's wording.
PATIENT_ONLY = {"self_harm_thoughts", "harm_to_others"}

ADULT = [d.code for d in REG.departments() if d.code != "pediatri"]


def _red_flags(dept: str) -> list[str]:
    pack = REG.pack(dept)
    return [i for i in pack.item_order if pack.items[i].tier == "T0" and pack.items[i].red_flag]


def _ask(dept: str, item_id: str, informant: str) -> dict[str, Any]:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", informant=informant)
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    # The item as the booth would ask it (``question_for``, pack revision 20): the relative's wording.
    question = ENGINE.question_for(log.events, item_id)
    assert question["item_id"] == item_id, (dept, item_id)
    return question


CASES = [(d, i) for d in ADULT for i in _red_flags(d) if i not in PATIENT_ONLY]


def test_every_adult_red_flag_but_the_two_patient_only_has_a_signed_relatives_wording() -> None:
    for dept in ADULT:
        pack = REG.pack(dept)
        for item_id in _red_flags(dept):
            has = pack.items[item_id].text_proxy_tr is not None
            assert has == (item_id not in PATIENT_ONLY), (dept, item_id)


@pytest.mark.parametrize(("dept", "item_id"), CASES)
def test_a_relative_is_asked_the_signed_proxy_text_verbatim(dept: str, item_id: str) -> None:
    item = REG.pack(dept).items[item_id]
    want = SIGNED.get((dept, item_id), SIGNED.get(item_id))
    if want is not None:  # the others had a signed relative's wording before v1.0.1
        assert item.text_proxy_tr == want, (dept, item_id)
    question = _ask(dept, item_id, "proxy")
    assert question["text_tr"] == item.text_proxy_tr
    assert _ask(dept, item_id, "patient")["text_tr"] == item.text_tr


def test_draft_4_texts_replace_the_open_rows_and_shared_items_have_one_text() -> None:
    texts: dict[str, set[str]] = {}
    for dept, item_id in CASES:
        texts.setdefault(item_id, set()).add(REG.pack(dept).items[item_id].text_proxy_tr)
    for item_id, found in texts.items():
        if item_id == "abd_sudden_severe":
            assert len(found) == 2  # dahiliye (draft 2 row 8) and gastroenteroloji (row 22) differ
        else:
            assert len(found) == 1, item_id
    # Every item of the table is asked somewhere.
    assert {k if isinstance(k, str) else k[1] for k in SIGNED} <= set(texts)


@pytest.mark.parametrize("item_id", sorted(TOLD_PROXY))
def test_the_told_proxy_confirmations(item_id: str) -> None:
    found = [d for d in ADULT if item_id in REG.pack(d).items]
    assert found
    for dept in found:
        assert REG.pack(dept).items[item_id].text_told_proxy_tr == TOLD_PROXY[item_id], dept


def test_the_new_pack_hashes_are_signed_and_only_the_translations_wait() -> None:
    """The relative's Turkish wording was signed 2026-12-29 (C-MED drafts 1, 2 and 4); its pack hashes, shared
    with revisions 44 to 47, moved to the signed table once C-MED's gate passed and revision 45 was signed
    (2026-12-30). Only the en/ar/ru drafts stay under Pending re-signoff."""
    record = read_signoff_record(REPO_PACKS / "SIGNOFF.md")
    text = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    pending = text.split("## Pending re-signoff", 1)[1].split("## Revisions", 1)[0]
    signed = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    assert "relative's wording in en/ar/ru" in pending and "i18n_drafts/proxy.yaml" in pending
    assert "Revisions 44 to 47 and the relative's Turkish wording (C-FLOW v1.0.1)" in signed
    for dept in ADULT:
        assert REG.pack_hash(dept) not in record.pending.get(dept, frozenset()), dept
        assert f"\n| `{dept}` | `{REG.pack_hash(dept)}` |\n" in signed, dept
