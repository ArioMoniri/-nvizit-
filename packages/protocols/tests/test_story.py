"""Story brief (story.py): the read-back as an anamnez, from fixed templates and confirmed answers only."""

from __future__ import annotations

import re
import string
from functools import cache
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, to_spoken, to_spoken_tr
from onvizit_protocols.compiler import CompiledPack
from onvizit_protocols.story import (
    CHILD_COMMON,
    CHILD_TEMPLATES,
    MED_CLAUSES,
    MED_LABELS,
    NONE_CODES,
    STEPS,
    TEMPLATES,
    medicine_entry_text,
    story_text,
    tidy_story_text,
)
from onvizit_protocols.summary import build_patient_summary

LANGS = ("tr", "en", "ar", "ru")


@cache
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def a(value: Any) -> dict[str, Any]:
    return {"value": value, "evidence": [{"kind": "answer", "ref": "event:1"}]}


def brief(dept: str, answers: dict[str, Any], lang: str = "tr", voice: str = "patient", **kw: Any) -> str:
    """The full story brief of the summary rows in ``voice``. Owner report 2026-12: the patient's signed
    read-back is the short ``brief_text`` (test_owner_1213.py); the story templates read here are the
    staff brief's and the patient voice's own."""
    reg = repo()
    localized = reg.localized(dept, lang) if lang != "tr" else None
    summary = build_patient_summary(
        reg.pack(dept), list(answers), answers, [], set(), "GREEN", localized, voice=voice, **kw
    )
    if voice == "staff":
        return str(summary["readback_text_tr"])
    rows = [i for sec in summary["sections"] for i in sec["items"]]
    return story_text(reg.pack(dept), rows, answers, lang, localized=localized, lists=kw.get("lists"))


HEADACHE = {
    "chief_complaint": a("3 gündür başım zonklayarak ağrıyor"),
    "onset": a("few_days"),
    "onset_amount": a(3),
    "onset_unit": a("gun"),
    "severity": a(6),
    "pain_present": a("yes"),
    "pain_sites": a(["bas"]),
    "pain_qualities": a(["zonklayici"]),
    "fever_present": a("no"),
    "worst_headache": a("no"),
    "severe_bleeding": a("no"),
    "allergies": a("yes"),
    "allergy_list": a("Yumuşatıcı (yumoş)"),
    "current_medicines": a("yes"),
    "medicine_list": a("Metpamid (metoclop; Ne için: Mide)"),
    "dizziness": a("yes"),
}


def test_headache_reads_like_a_history_note() -> None:
    assert brief("noroloji", HEADACHE) == (
        "Şikâyetinizi kendi sözlerinizle şöyle anlattınız: 3 gündür başım zonklayarak ağrıyor. "
        "Şikâyetiniz 3 gün önce başladı. Şikâyetinizin şiddetini 10 üzerinden 6 olarak verdiniz. "
        "Şu anda ağrınız var. Ağrının yeri olarak şunları gösterdiniz: baş. "
        "Ağrınızı şöyle tarif ettiniz: zonklayıcı. "
        "Ayrıca baş dönmesi olduğunu belirttiniz. "
        # Pack revision 17 (sign-off item 15): the worst-headache label without "ani".
        "Durmayan kanama ve hayatının en şiddetli baş ağrısı olmadığını belirttiniz. "
        "Düzenli olarak şu ilaçları kullanıyorsunuz: Metpamid (metoclop; Ne için: Mide). "
        "Şunlara alerjiniz olduğunu söylediniz: Yumuşatıcı (yumoş)."
    )


def test_staff_brief_is_the_same_story_in_the_third_person() -> None:
    staff = brief("noroloji", HEADACHE, voice="staff")
    assert staff.startswith("Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: 3 gündür başım")
    assert "Şikâyeti 3 gün önce başlamış." in staff
    assert "Ayrıca baş dönmesi tarif ediyor." in staff
    assert "olmadığını belirtiyor." in staff
    assert "belirttiniz" not in staff and "Hasta ayrıca" not in staff


def test_told_facts_only_in_the_staff_brief_and_marked_unconfirmed() -> None:
    """P2 and sim review r8 F2: the patient's signed brief never states an unconfirmed fact; staff read it
    last, marked as told and not confirmed."""
    answers = {"severe_bleeding": a("no")}
    told = {"hypertension": "yes", "medicine_list": "aspirin"}
    patient = brief("dahiliye", answers, told=told)
    staff = brief("dahiliye", answers, voice="staff", told=told)
    assert patient == "Durmayan kanama olmadığını belirttiniz."
    assert staff == (
        "Durmayan kanama olmadığını belirtiyor. Hasta ayrıca şunları anlattı (doğrulanmadı): "
        "Kullanılan ilaçlar: aspirin; Yüksek tansiyon: Evet."
    )


def test_negatives_only_for_questions_asked_and_answered_no() -> None:
    """P9: an unasked or skipped item is never a negative; only answered "no" rows are."""
    reg = repo()
    pack = reg.pack("dahiliye")
    answers = {"severe_bleeding": a("no")}
    summary = build_patient_summary(
        pack,
        ["severe_bleeding", "blood_vomit_stool", "fever_present"],
        answers,
        ["fever_present"],
        set(),
        "GREEN",
    )
    rows = [i for sec in summary["sections"] for i in sec["items"]]
    text = story_text(pack, rows, answers)  # owner report 2026-12: the full story brief
    assert text == "Durmayan kanama olmadığını belirttiniz."
    assert summary["readback_text_tr"] == ""  # the patient's brief names no negative
    assert "ateş" not in text.lower() and "kan" not in text.replace("kanama", "")
    assert build_patient_summary(pack, ["severe_bleeding"], {}, [], set(), "GREEN")["readback_text_tr"] == ""


def test_unknown_answers_are_said_as_not_known_never_as_negatives() -> None:
    text = brief("dahiliye", {"severe_bleeding": a("unknown"), "allergies": a("unknown")})
    # Read in the summary's order (sections, then pack order): history and medicines before warning signs.
    assert text == "Şu konularda bilmediğinizi söylediniz: alerji ve durmayan kanama."


def test_none_of_these_reads_as_that_questions_negative() -> None:
    text = brief("endokrinoloji", {"family_history": a(["none"]), "general_symptoms": a(["none"])})
    assert text == "Genel şikâyetler olmadığını belirttiniz. Ailede hastalık olmadığını belirttiniz."


def test_order_follows_the_anamnez() -> None:
    answers = {
        "age_years": a(40),
        "smoking": a("current"),
        "family_history": a(["diabetes"]),
        "allergies": a("no"),
        "current_medicines": a("yes"),  # pack revision 15 (item 17): "regularly" needs a yes
        "medicine_list": a("Beloc"),
        "hypertension": a("yes"),
        "chest_pain_present": a("no"),
        "palpitations": a("yes"),
        "chief_complaint": a("kalbim çarpıyor"),
    }
    text = brief("kardiyoloji", answers)
    marks = [
        "kalbim çarpıyor",
        "Ayrıca çarpıntı",
        "Göğüs ağrısı olmadığını",
        "Yüksek tansiyon olduğunu",
        "şu ilaçları kullanıyorsunuz: Beloc",
        "Alerji olmadığını",
        "Ailenizde şunlar olduğunu belirttiniz: şeker hastalığı",
        "Sigara içtiğinizi belirttiniz.",
        "40 yaşındasınız.",
    ]
    positions = [text.index(m) for m in marks]
    assert positions == sorted(positions), text
    assert len(STEPS) == 9


@pytest.mark.parametrize("lang", LANGS)
def test_same_answers_same_brief(lang: str) -> None:
    """P15 and the document hash: the brief is a function of the answers alone."""
    assert brief("noroloji", HEADACHE, lang) == brief("noroloji", dict(reversed(HEADACHE.items())), lang)


@pytest.mark.parametrize("lang", LANGS)
def test_spoken_brief_has_no_numerals(lang: str) -> None:
    """P12: the read-aloud uses the same text; its spoken form (what reaches TTS) spells every number."""
    answers = {**HEADACHE, "age_years": a(34), "weight_kg": a(72.5), "height_cm": a(170)}
    text = brief("noroloji", answers, lang)
    assert re.search(r"\d", text)  # numbers are written as digits on screen
    spoken = to_spoken_tr(text) if lang == "tr" else to_spoken(text, lang)
    assert not re.search(r"\d", spoken), spoken


def test_templates_are_complete_and_fill_only_known_fields() -> None:
    keys = set(TEMPLATES["patient"]["tr"])
    for voice, langs in TEMPLATES.items():
        for lang, table in langs.items():
            expected = keys | ({"told"} if voice == "staff" else set())
            assert set(table) == expected, (voice, lang)
            for key, text in table.items():
                fields = {f for _, f, _, _ in string.Formatter().parse(text) if f}
                assert fields <= {"value", "label", "max", "years", "per_day"}, (voice, lang, key)
                assert fields == {
                    f
                    for _, f, _, _ in string.Formatter().parse(TEMPLATES["patient"]["tr"].get(key, text))
                    if f
                }
    assert set(TEMPLATES["patient"]) == set(LANGS) == set(CHILD_TEMPLATES["patient"])
    for voice, langs in CHILD_TEMPLATES.items():
        for lang, table in langs.items():
            for key, text in table.items():
                base = TEMPLATES[voice][lang][key]
                assert {f for _, f, _, _ in string.Formatter().parse(text) if f} == {
                    f for _, f, _, _ in string.Formatter().parse(base) if f
                }, (voice, lang, key)


@pytest.mark.parametrize(
    ("lang", "start"),
    [("tr", "Çocuğunuzun şikâyetini şöyle anlattınız: "), ("en", "You described your child's")],
)
def test_child_packs_speak_of_your_child(lang: str, start: str) -> None:
    """Pediatri (``common_cocuk``): a parent answers, so the brief says "your child", never "you"."""
    answers = {"chief_complaint": a("ateşi var"), "age_years": a(4), "child_fever": a("yes")}
    text = brief("pediatri", answers, lang)
    assert text.startswith(start)
    assert ("Çocuğunuz 4 yaşında." if lang == "tr" else "Your child is 4 years old.") in text
    staff = brief("pediatri", answers, voice="staff")
    assert staff.startswith("Şikâyet şöyle anlatılıyor: ateşi var.")


def test_no_diagnosis_words_in_any_template() -> None:
    banned = ("tanı", "teşhis", "olası", "diagnos", "differential", "ayırıcı", "تشخيص", "диагноз")
    for langs in (*TEMPLATES.values(), *CHILD_TEMPLATES.values()):
        for table in langs.values():
            for text in table.values():
                assert not any(b in text.lower() for b in banned), text


def test_unknown_voice_is_refused() -> None:
    with pytest.raises(ValueError, match="voice"):
        story_text(repo().pack("genel"), [], {}, "tr", voice="doctor")


def test_tidy_story_text_drops_a_doubled_full_stop() -> None:
    assert tidy_story_text("anlattınız: başım ağrıyor.. Sonra") == "anlattınız: başım ağrıyor. Sonra"
    assert tidy_story_text("Ne?. Evet.") == "Ne? Evet."
    assert tidy_story_text("3.5 gün.") == "3.5 gün."


# ------------------------------------------------------------------ every answered item appears


def _fold(text: str, lang: str) -> str:
    if lang == "tr":
        text = text.replace("İ", "i").replace("I", "ı")
    return text.lower()


def _number(v: Any, lang: str) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace(".", ",") if lang in {"tr", "ru"} else str(v)


def _answers(pack: CompiledPack, mode: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item_id in pack.item_order:
        item = pack.items[item_id]
        if mode == "unknown" and item.kind != "free_text":
            out[item_id] = a("unknown")
        elif item.kind == "yes_no":
            out[item_id] = a("no" if mode == "no" else "yes")
        elif item.kind == "single_choice":
            out[item_id] = a(item.options[-1 if mode == "no" else 0].code)
        elif item.kind == "multi_choice":
            codes = [o.code for o in item.options]
            none = [c for c in codes if c in NONE_CODES]
            out[item_id] = a(none if mode == "no" and none else [c for c in codes if c not in NONE_CODES][:2])
        elif item.kind in {"number", "scale"}:
            low = item.min if item.min is not None else 0
            out[item_id] = a(low + 3 if mode == "no" else low + 2)
        else:
            out[item_id] = a(f"Hastanın sözleri {item_id}.")
    return out


@pytest.mark.parametrize("mode", ["yes", "no", "unknown"])
@pytest.mark.parametrize("lang", LANGS)
def test_every_answered_item_of_every_pack_appears(lang: str, mode: str) -> None:
    """Walks every item of every shipped pack: each answered item is read somewhere in the brief, free text
    in the patient's own words (folded rows say it in the row that reads them: the onset's amount and unit,
    the yes of a list item whose list is answered)."""
    reg = repo()
    for info in reg.departments():
        pack = reg.pack(info.code)
        localized = reg.localized(info.code, lang) if lang != "tr" else None
        answers = _answers(pack, mode)
        summary = build_patient_summary(pack, list(answers), answers, [], set(), "GREEN", localized)
        rows = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        # Owner report 2026-12: the full story brief (the patient's signed read-back is brief_text).
        text = _fold(story_text(pack, list(rows.values()), answers, lang, localized=localized), lang)
        own = dict(TEMPLATES["patient"][lang])
        if CHILD_COMMON in pack.source_pack_ids:
            own.update(CHILD_TEMPLATES["patient"][lang])
        options = (
            dict(localized.options)
            if localized
            else {i: {o.code: o.text_tr for o in it.options} for i, it in pack.items.items()}
        )
        for item_id, row in rows.items():
            item, value = pack.items[item_id], answers[item_id]["value"]
            if row["status"] == "unknown":
                marks = [row["label_tr"]]
            elif item_id == "smoking":
                marks = [own[f"smoking_{value}"]]  # its own sentence per answer
            elif item_id == "sex" and value == "belirtmek_istemiyorum":
                marks = [own["sex_declined"]]
            elif item_id == "onset_unit":
                marks = [_number(answers["onset_amount"]["value"], lang)]
            elif (
                item_id in {"allergies", "current_medicines", "chronic_illness", "previous_surgery"}
                and value == "yes"
            ):
                marks = []  # read by its list's sentence, checked on the list row
            elif item_id == "current_medicines" and "medicine_list" in answers:
                marks = []  # sim review r13 m11: the list told after a "no" reads instead of the "no"
            elif item.kind == "yes_no":
                marks = (
                    [row["label_tr"]]
                    if item_id
                    not in {
                        "pain_present",
                        "antipyretic_given",
                        "hormonal_contraception",
                        "recent_chemotherapy",
                    }
                    else []
                )
            elif item.kind == "multi_choice":
                picked = [options[item_id][c] for c in value if c not in NONE_CODES]
                marks = picked or [row["label_tr"]]
            elif item.kind in {"number", "scale"}:
                marks = [_number(value, lang)]
            else:
                marks = [row["value_tr"].rstrip(".")]
            for mark in marks:
                assert _fold(mark, lang) in text, (info.code, lang, mode, item_id, mark)
        if mode == "yes" and "pain_present" in rows:
            assert _fold(own["pain_now"], lang) in text


def test_every_template_is_signed_verbatim() -> None:
    """The templates are signed patient-facing text (content/phrases/SIGNOFF.md, "Story brief templates"):
    changing one in code without a new sign-off fails here."""
    signoff = (REPO_PACKS.parent / "phrases" / "SIGNOFF.md").read_text(encoding="utf-8")
    section = signoff[signoff.index("## Story brief templates (2026-12-12)") :]
    for tables in (TEMPLATES, CHILD_TEMPLATES):
        for langs in tables.values():
            for table in langs.values():
                for text in table.values():
                    assert f" {text} |" in section, text
    for lang, clauses in MED_CLAUSES.items():
        for text in clauses.values():
            assert f" {text} |" in section, (lang, text)
    for lang, fields in MED_LABELS.items():
        for labels in fields.values():
            for text in labels.values():
                assert f" {text} |" in section, (lang, text)


@pytest.mark.parametrize(
    ("sites", "location", "said"),
    [
        (["bel", "boyun"], "knee", "Ağrının yeri olarak şunları gösterdiniz: bel, boyun ve diz."),
        (["bel"], "back", "Ağrının yeri olarak şunları gösterdiniz: bel."),
        (None, "knee", "Ağrının yeri olarak şunları gösterdiniz: diz."),
    ],
)
def test_pain_sites_and_location_read_in_one_sentence(
    sites: list[str] | None, location: str, said: str
) -> None:
    answers = {"pain_location": a(location), **({"pain_sites": a(sites)} if sites else {})}
    assert brief("ortopedi", answers) == said


# --------------------------------------------------------------------------- medicines as story clauses

BELOC = {"said": "Beloc sabah bir tane", "heard": "Beloc", "name": "Beloc", "decision": "confirmed"}
METPAMID = {
    "said": "metpamit",
    "heard": "metpamit",
    "name": "Metpamid",
    "decision": "picked",
    "clarify": {"mode": "dig", "outcome": "picked", "details": {"indication": "stomach"}},
}


@pytest.mark.parametrize(
    ("entry", "lang", "said"),
    [
        (BELOC, "tr", "Beloc (sabah bir tane)"),
        (METPAMID, "tr", "Metpamid (mide için)"),
        (METPAMID, "en", "Metpamid (for stomach)"),
        (
            {
                "said": "glifor",
                "heard": "glifor",
                "name": "Glifor",
                "decision": "corrected",
                "clarify": {
                    "details": {"indication": "diabetes", "times": "2", "prescriber": "endocrinology"}
                },
            },
            "tr",
            "Glifor (şeker için; günde 2; endokrinoloji yazdı)",
        ),
        (
            # Nameless: the patient's own words stand as the name; the answers the patient tapped follow.
            {
                "said": "beyaz küçük hap",
                "heard": "beyaz küçük hap",
                "name": None,
                "decision": "dont_know",
                "clarify": {"details": {"indication": "blood_pressure", "prescriber": "other"}},
            },
            "tr",
            "beyaz küçük hap (tansiyon için)",
        ),
        # An unconfirmed reading is not a name: the patient's words are kept as said.
        ({"said": "belok", "heard": "belok", "name": "Beloc", "decision": "unconfirmed"}, "tr", "belok"),
        # "Other" answers are not read; the patient's own words about the medicine win over "how often".
        (
            {**BELOC, "clarify": {"details": {"indication": "other", "times": "1"}}},
            "tr",
            "Beloc (sabah bir tane)",
        ),
        ({"said": "", "heard": "Coraspin", "name": "Coraspin", "decision": "typed"}, "tr", "Coraspin"),
        ({**BELOC, "said": "Beloc ilacı"}, "tr", "Beloc"),
    ],
)
def test_a_medicine_reads_with_its_purpose_and_the_patients_words(
    entry: dict[str, Any], lang: str, said: str
) -> None:
    assert medicine_entry_text(entry, lang) == said


def test_the_medicine_list_reads_from_its_entries_not_the_display_text() -> None:
    """The structured entries recorded with the list answer, never the client's annotation string."""
    lists = {"medicine_list": [METPAMID, BELOC]}
    text = brief("noroloji", HEADACHE, lists=lists)
    assert "kullanıyorsunuz: Metpamid (mide için) ve Beloc (sabah bir tane)." in text
    assert "Ne için" not in text
    staff = brief("noroloji", HEADACHE, voice="staff", lists=lists)
    assert "şu ilaçları kullanıyor: Metpamid (mide için) ve Beloc (sabah bir tane)." in staff
    # Without entries (an engine reading only the answer), the reply's text is read as before.
    assert "Metpamid (metoclop; Ne için: Mide)" in brief("noroloji", HEADACHE)


@pytest.mark.parametrize("lang", LANGS)
def test_medicine_labels_are_the_signed_booth_labels(lang: str) -> None:
    """``MED_LABELS`` mirrors the booth's clarification labels (patient-web ``medClarify``), first letter
    lower case: the brief says what the patient tapped, in the words they read."""
    ts = (REPO_PACKS.parents[1] / "apps" / "patient-web" / "src" / "i18n" / f"{lang}.ts").read_text("utf-8")
    block = ts[ts.index("medClarify: {") :]
    for field_name, labels in MED_LABELS[lang].items():
        body = block[block.index(f"\n    {field_name}: {{") :]
        body = body[: body.index("}")]
        found = dict(re.findall(r'"?(\w+)"?: "([^"]+)"', body))
        for code, label in labels.items():
            shown = found[code]
            expected = shown if lang in {"ar"} else shown[0].lower() + shown[1:]
            if lang == "tr" and shown[0] in "Iİ":
                expected = ("ı" if shown[0] == "I" else "i") + shown[1:]
            assert label == expected, (lang, field_name, code)


# --------------------------------------------------------------------------- answers told as story sentences


@pytest.mark.parametrize(
    ("dept", "answers", "said"),
    [
        ("kardiyoloji", {"sex": a("kadin")}, "Cinsiyet olarak kadın belirttiniz."),
        (
            "kardiyoloji",
            {"sex": a("belirtmek_istemiyorum")},
            "Cinsiyetinizi belirtmek istemediğinizi söylediniz.",
        ),
        ("pediatri", {"sex": a("kadin")}, "Çocuğunuzun cinsiyeti olarak kız belirttiniz."),
        ("kardiyoloji", {"smoking": a("former")}, "Eskiden sigara içtiğinizi belirttiniz."),
        (
            "kardiyoloji",
            {"smoking": a("current"), "smoking_years": a(20), "smoking_per_day": a(10)},
            "Sigara içtiğinizi belirttiniz. Toplam 20 yıl, günde yaklaşık 10 sigara içtiğinizi söylediniz.",
        ),
        ("kardiyoloji", {"smoking_years": a(5)}, "Toplam 5 yıl sigara içtiğinizi söylediniz."),
        ("kardiyoloji", {"smoking_per_day": a(5)}, "Günde yaklaşık 5 sigara içtiğinizi söylediniz."),
        (
            "kardiyoloji",
            {"cp_trigger": a("exertion")},
            "Göğüs ağrınızın daha çok ne zaman geldiğini şöyle belirttiniz: "
            "yürürken ya da merdiven çıkarken.",
        ),
        (
            "kardiyoloji",
            {"cp_character": a(["pressure", "burning"])},
            "Göğüs ağrınızı şöyle tarif ettiniz: baskı veya sıkışma ve yanma.",
        ),
        (
            "dahiliye",
            {"fever_max": a(38.5), "fever_days": a(3)},
            "Ateşinizin en yüksek 38,5 derece olduğunu söylediniz. Ateşinizin 3 gündür sürdüğünü söylediniz.",
        ),
        (
            "pediatri",
            {"child_fever_max": a(39)},
            "Çocuğunuzun ateşinin en yüksek 39 derece olduğunu söylediniz.",
        ),
        ("noroloji", {"analgesic_days_month": a(12)}, "Ayda 12 gün ağrı kesici aldığınızı söylediniz."),
        (
            "kadin_dogum",
            {"gravida": a(3), "parite": a(2), "abortus": a(1), "living_children": a(2)},
            "Gebelik öykünüzü şöyle verdiniz: gebelik 3, doğum 2, düşük 1 ve yaşayan çocuk 2.",
        ),
    ],
)
def test_common_answers_read_as_story_sentences(dept: str, answers: dict[str, Any], said: str) -> None:
    assert brief(dept, answers) == said


def test_new_story_sentences_in_the_staff_voice() -> None:
    answers = {"sex": a("erkek"), "smoking": a("never"), "fever_max": a(39), "gravida": a(1)}
    staff = brief("dahiliye", answers, voice="staff")
    assert "Cinsiyet olarak erkek belirtiyor." in staff
    assert "Ateşinin en yüksek 39 derece olduğunu söylüyor." in staff
    assert "Gebelik öyküsü: gebelik 1." in staff
    assert "belirttiniz" not in staff and "söylediniz" not in staff
