"""RB-27 grounding module: one failing case per reject code, template-only classes, coverage, the
30 % rule and the note/story fact-set cross-check. No model is called anywhere in this file."""

from __future__ import annotations

import pytest
from onvizit_inference.lanes.grounding import (
    REJECT_CODES,
    GroundFact,
    ModelSentence,
    TemplateLine,
    assemble,
    check_sentence,
    fact_polarities,
    same_fact_set,
    template_only_reason,
)

FACTS = [
    {"id": "chief_complaint", "label_tr": "Ana şikâyet", "value_tr": "başım zonkluyor", "polarity": "value"},
    {"id": "dizziness", "label_tr": "Baş dönmesi", "value_tr": "Evet", "polarity": "yes"},
    {"id": "nausea", "label_tr": "Bulantı", "value_tr": "Evet", "polarity": "yes"},
    {"id": "fever_present", "label_tr": "Ateş", "value_tr": "Hayır", "polarity": "no"},
    {"id": "vomiting", "label_tr": "Kusma", "value_tr": "Bilmiyorum", "polarity": "unknown"},
    {"id": "onset", "label_tr": "Şikâyetin başlangıcı", "value_tr": "3 gün önce", "polarity": "value"},
    {
        "id": "chronic",
        "label_tr": "Uzun süreli hastalıklar",
        "value_tr": "şeker hastalığı",
        "polarity": "value",
    },
    {"id": "pain_frequency", "label_tr": "Ağrının sıklığı", "value_tr": "sürekli", "polarity": "value"},
    {
        "id": "medicine_list",
        "label_tr": "Kullanılan ilaçlar",
        "value_tr": "metformin 1000 mg",
        "polarity": "value",
        "classes": ["medicine_dose"],
    },
    {
        "id": "allergy_list",
        "label_tr": "Alerjiler",
        "value_tr": "penisilin",
        "polarity": "value",
        "classes": ["allergy"],
    },
    {
        "id": "worst_headache",
        "label_tr": "Hayatının en şiddetli baş ağrısı",
        "value_tr": "Evet",
        "polarity": "yes",
        "classes": ["red_flag"],
    },
]
TEMPLATES = [
    {
        "fact_ids": ["chief_complaint"],
        "step": "complaint",
        "text": "Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: başım zonkluyor.",
    },
    {"fact_ids": ["onset"], "step": "complaint", "text": "Şikâyeti 3 gün önce başlamış."},
    {"fact_ids": ["pain_frequency"], "step": "complaint", "text": "Ağrısı sürekli."},
    {
        "fact_ids": ["worst_headache"],
        "step": "symptoms",
        "text": "Hayatının en şiddetli baş ağrısı olduğunu belirtiyor.",
    },
    {"fact_ids": ["dizziness"], "step": "symptoms", "text": "Baş dönmesi olduğunu belirtiyor."},
    {"fact_ids": ["nausea"], "step": "symptoms", "text": "Bulantı olduğunu belirtiyor."},
    {"fact_ids": ["fever_present"], "step": "negatives", "text": "Ateş olmadığını belirtiyor."},
    {"fact_ids": ["vomiting"], "step": "unknown", "text": "Şu konularda bilmediğini söylüyor: kusma."},
    {
        "fact_ids": ["chronic"],
        "step": "past",
        "text": "Uzun süreli hastalık olarak şunları belirtiyor: şeker hastalığı.",
    },
    {
        "fact_ids": ["medicine_list"],
        "step": "medicines",
        "text": "Düzenli olarak şu ilaçları kullanıyor: metformin 1000 mg.",
    },
    {
        "fact_ids": ["allergy_list"],
        "step": "allergies",
        "text": "Şunlara alerjisi olduğunu söylüyor: penisilin.",
    },
]
# Role words only, as the synthetic identities of tools/devtools: never a person's name.
IDENTIFIERS = ["Deneme Hasta-001"]


def facts() -> dict[str, GroundFact]:
    return {f["id"]: GroundFact(**f) for f in FACTS}


def templates() -> list[TemplateLine]:
    return [TemplateLine(**t) for t in TEMPLATES]


def codes(text: str, ids: list[str], audience: str = "doctor", **kw) -> list[str]:
    return check_sentence(text, ids, facts(), audience, **kw)


def test_a_grounded_sentence_passes_for_both_audiences() -> None:
    assert codes("Hasta baş dönmesi ve bulantı tarif ediyor.", ["dizziness", "nausea"]) == []
    assert codes("Başım dönüyor ve bulantım var.", ["dizziness", "nausea"], "patient") == []


@pytest.mark.parametrize(
    ("text", "ids", "audience", "code"),
    [
        ("Baş dönmesi tarif ediyor.", [], "doctor", "no_citation"),
        ("Baş dönmesi tarif ediyor.", ["not_a_fact"], "doctor", "unknown_fact"),
        ("Baş dönmesi tarif ediyor. " * 12, ["dizziness"], "doctor", "too_long"),
        ("Baş dönmesi var. Bulantı var.", ["dizziness", "nausea"], "doctor", "too_long"),
        # changed number: three days became five; a number word counts by value
        ("Baş dönmesi 5 gündür var.", ["dizziness", "onset"], "doctor", "number_not_in_facts"),
        ("Baş dönmesi beş gündür var.", ["dizziness", "onset"], "doctor", "number_not_in_facts"),
        # invented symptom, added medicine
        ("Baş dönmesi ve çarpıntı tarif ediyor.", ["dizziness"], "doctor", "term_not_in_facts"),
        ("Baş dönmesi için aspirin kullanıyor.", ["dizziness"], "doctor", "term_not_in_facts"),
        # a name no lexicon knows, and a finding outside the clinical word list
        ("Baş dönmesi için zorbitol kullanıyor.", ["dizziness"], "doctor", "term_not_in_facts"),
        ("Baş dönmesi ve kulak çınlaması tarif ediyor.", ["dizziness"], "doctor", "term_not_in_facts"),
        # flipped negation, both ways, and a "don't know" stated as a fact
        ("Baş dönmesi yok.", ["dizziness"], "doctor", "polarity"),
        ("Ateşi var.", ["fever_present"], "doctor", "polarity"),
        ("Kusması var.", ["vomiting"], "doctor", "polarity"),
        # assessment and plan for the doctor; advice, reassurance and "sen" for the patient
        ("Baş dönmesi ile uyumlu bulgular düşünüldü.", ["dizziness"], "doctor", "forbidden_wording"),
        ("Baş dönmesi için tetkik önerildi.", ["dizziness"], "doctor", "forbidden_wording"),
        ("Başım dönüyor ama merak etmeyin, geçecektir.", ["dizziness"], "patient", "forbidden_wording"),
        ("Senin başın dönüyor.", ["dizziness"], "patient", "forbidden_wording"),
        # added diagnosis
        ("Baş dönmesi var, migren atağı.", ["dizziness"], "doctor", "diagnosis_word"),
        ("Başım dönüyor, tansiyon hastasıyım.", ["dizziness"], "patient", "diagnosis_word"),
        # shifted frequency, intensity, certainty, time order and cause
        ("Baş dönmesi sık sık oluyor.", ["dizziness"], "doctor", "modifier_not_in_facts"),
        ("Şiddetli baş dönmesi tarif ediyor.", ["dizziness"], "doctor", "modifier_not_in_facts"),
        ("Baş dönmesi galiba var.", ["dizziness"], "doctor", "modifier_not_in_facts"),
        (
            "Bulantıdan sonra baş dönmesi başlamış.",
            ["dizziness", "nausea"],
            "doctor",
            "modifier_not_in_facts",
        ),
        ("Bulantı nedeniyle baş dönmesi oluyor.", ["dizziness", "nausea"], "doctor", "modifier_not_in_facts"),
        # a template-only class is never model-worded
        ("Ateşi olmamış.", ["fever_present"], "doctor", "template_only"),
        # a qualifying word of the fact left out
        ("Baş ağrısı yaşıyor.", ["worst_headache"], "doctor", "qualifier_dropped"),
        ("Metformin kullanıyor.", ["medicine_list"], "doctor", "template_only"),
        ("Penisilin alerjisi var.", ["allergy_list"], "doctor", "template_only"),
        ("Şikâyeti 3 gün önce başlamış.", ["onset"], "doctor", "template_only"),
        ("Hayatının en şiddetli baş ağrısını yaşıyor.", ["worst_headache"], "doctor", "template_only"),
    ],
)
def test_one_failing_case_per_reject_code(text: str, ids: list[str], audience: str, code: str) -> None:
    assert code in codes(text, ids, audience)


def test_an_identifier_in_the_sentence_is_rejected() -> None:
    assert "identifier" in codes(
        "Deneme Hasta-001 baş dönmesi tarif ediyor.", ["dizziness"], identifiers=IDENTIFIERS
    )
    assert "identifier" in codes("Baş dönmesi 12.03.2024 tarihinde olmuş.", ["dizziness"])
    assert "identifier" in codes("Baş dönmesi var, telefonu 0532 123 45 67.", ["dizziness"])


def test_every_reject_code_has_a_case_above() -> None:
    covered = {p[3] for p in test_one_failing_case_per_reject_code.pytestmark[0].args[1]} | {"identifier"}
    assert covered == set(REJECT_CODES) - {"judge"}


def test_a_stated_condition_and_a_stated_modifier_may_be_named() -> None:
    assert codes("Hasta şeker hastalığı olduğunu belirtiyor.", ["chronic"]) == []
    assert codes("Ağrısı sürekli.", ["pain_frequency"]) == []


@pytest.mark.parametrize(
    ("fact_id", "reason"),
    [
        ("fever_present", "negative"),
        ("vomiting", "unknown"),
        ("onset", "onset"),  # 12-24 demo review: the onset is read with its signed verb
        ("medicine_list", "medicine_dose"),
        ("allergy_list", "allergy"),
        ("worst_headache", "red_flag"),
        ("dizziness", None),
        ("chronic", None),
    ],
)
def test_template_only_classes(fact_id: str, reason: str | None) -> None:
    assert template_only_reason(facts()[fact_id]) == reason


def test_pregnancy_and_allergy_are_template_only_even_when_the_caller_forgot_the_class() -> None:
    assert (
        template_only_reason(GroundFact(id="pregnancy", label_tr="Gebelik", value_tr="Evet", polarity="yes"))
        == "pregnancy"
    )
    assert (
        template_only_reason(GroundFact(id="x", label_tr="Hamile misiniz?", value_tr="Evet", polarity="yes"))
        == "pregnancy"
    )
    assert (
        template_only_reason(GroundFact(id="allergies", label_tr="Alerji", value_tr="Evet", polarity="yes"))
        == "allergy"
    )
    assert (
        template_only_reason(
            GroundFact(id="x", label_tr="Rule", value_tr="Evet", polarity="yes", classes=["red_rule_input"])
        )
        == "red_rule_input"
    )


def sentence(text: str, *ids: str) -> ModelSentence:
    return ModelSentence(text=text, fact_ids=list(ids))


def test_model_down_gives_the_whole_template_in_order() -> None:
    out = assemble(None, facts(), templates(), "doctor")
    assert out.mode == "template" and out.template_share == 1.0
    assert [s["text"] for s in out.sentences] == [t["text"] for t in TEMPLATES]
    assert [s["n"] for s in out.sentences] == list(range(1, len(TEMPLATES) + 1))
    assert all(s["origin"] == "template" for s in out.sentences)


def test_a_rejected_sentence_is_replaced_by_the_templates_of_its_facts_and_nothing_is_missing() -> None:
    model = [
        sentence("Hasta baş dönmesi tarif ediyor.", "dizziness"),
        sentence("Bulantısı mevcut.", "nausea"),
        sentence("Hasta başının zonkladığını söylüyor.", "chief_complaint"),
        sentence("Ağrısı sürekli.", "pain_frequency"),
        sentence("Ateşi var.", "fever_present"),  # flipped: replaced by the signed negative
    ]
    out = assemble(model, facts(), templates(), "doctor")
    assert out.mode == "mixed"
    texts = [s["text"] for s in out.sentences]
    assert "Ateşi var." not in texts and "Ateş olmadığını belirtiyor." in texts
    # coverage: every confirmed fact is stated exactly once, model or template
    cited = [i for s in out.sentences for i in s["fact_ids"]]
    assert sorted(cited) == sorted(f["id"] for f in FACTS)
    by_text = {s["text"]: s for s in out.sentences}
    assert by_text["Hasta baş dönmesi tarif ediyor."]["origin"] == "model"
    assert by_text["Ateş olmadığını belirtiyor."]["origin"] == "template"
    assert out.rejected == {"template_only": 1, "polarity": 1}
    # the anamnez order of the templates is kept: the complaint first, allergies last
    assert out.sentences[0]["fact_ids"] == ["chief_complaint"]
    assert out.sentences[-1]["fact_ids"] == ["allergy_list"]
    assert [s["n"] for s in out.sentences] == list(range(1, len(out.sentences) + 1))


def test_more_than_thirty_percent_rejections_fall_back_to_the_whole_template() -> None:
    model = [
        sentence("Hasta baş dönmesi tarif ediyor.", "dizziness"),
        sentence("Bulantı ve çarpıntı tarif ediyor.", "nausea"),  # invented symptom
        sentence("Hasta başının zonkladığını söylüyor.", "chief_complaint"),
    ]
    out = assemble(model, facts(), templates(), "doctor")
    assert out.mode == "template"
    assert all(s["origin"] == "template" for s in out.sentences)
    assert out.rejected == {"term_not_in_facts": 1}


def test_a_template_only_replacement_alone_does_not_count_as_a_rejection_share() -> None:
    model = [
        sentence("Hasta baş dönmesi tarif ediyor.", "dizziness"),
        sentence("Ateşi olmamış.", "fever_present"),
        sentence("Kusup kusmadığını bilmiyor.", "vomiting"),
    ]
    out = assemble(model, facts(), templates(), "doctor")
    assert out.mode == "mixed"
    assert "Hasta baş dönmesi tarif ediyor." in [s["text"] for s in out.sentences]
    assert "Ateşi olmamış." not in [s["text"] for s in out.sentences]


def test_deleted_sentences_are_replaced_and_count_towards_the_share() -> None:
    model = [
        sentence("Hasta baş dönmesi tarif ediyor.", "dizziness"),
        sentence("Bulantısı mevcut.", "nausea"),
    ]
    out = assemble(model, facts(), templates(), "doctor", deleted={0})
    assert out.mode == "template" and out.rejected == {"judge": 1}


def test_a_fact_with_no_template_line_gets_the_generic_signed_form() -> None:
    lines = [t for t in templates() if t.fact_ids != ["nausea"]]
    out = assemble(None, facts(), lines, "doctor")
    assert "Bulantı: Evet." in [s["text"] for s in out.sentences]


def test_a_sentence_where_the_scrubber_fires_is_not_recordable() -> None:
    f = {"x": GroundFact(id="x", label_tr="Not", value_tr="Deneme Hasta-001 ile geldim", polarity="value")}
    lines = [TemplateLine(fact_ids=["x"], step="other", text="Not: Deneme Hasta-001 ile geldim.")]
    out = assemble(None, f, lines, "patient", identifiers=IDENTIFIERS)
    assert out.sentences[0]["recordable"] is False
    assert assemble(None, facts(), templates(), "patient").sentences[1]["recordable"] is True


def test_note_and_story_must_state_the_same_fact_polarity_set() -> None:
    note = assemble(None, facts(), templates(), "doctor")
    story = assemble(None, facts(), templates(), "patient")
    assert fact_polarities(note.sentences, facts()) == fact_polarities(story.sentences, facts())
    assert ("fever_present", "no") in fact_polarities(note.sentences, facts())
    assert same_fact_set(note.fact_polarity, story.fact_polarity)
    short = [s for s in story.sentences if s["fact_ids"] != ["fever_present"]]
    assert not same_fact_set(note.fact_polarity, sorted(fact_polarities(short, facts())))


def test_a_negative_template_line_states_one_fact() -> None:
    with pytest.raises(ValueError, match="one fact"):
        assemble(
            None,
            facts(),
            [
                TemplateLine(
                    fact_ids=["fever_present", "dizziness"], step="negatives", text="Ateş ve baş dönmesi yok."
                )
            ],
            "doctor",
        )


def test_a_repeated_sentence_is_said_once_and_a_deleted_one_stays_deleted() -> None:
    twice = [sentence("Hasta baş dönmesi tarif ediyor.", "dizziness")] * 2 + [
        sentence("Bulantısı mevcut.", "nausea")
    ]
    out = assemble(twice, facts(), templates(), "doctor")
    assert [s["text"] for s in out.sentences].count("Hasta baş dönmesi tarif ediyor.") == 1
    assert out.rejected == {}
    out = assemble(
        [*twice, sentence("Ağrısı sürekli.", "pain_frequency")], facts(), templates(), "doctor", deleted={0}
    )
    assert "Hasta baş dönmesi tarif ediyor." not in [s["text"] for s in out.sentences]
    assert "Baş dönmesi olduğunu belirtiyor." in [s["text"] for s in out.sentences]
    assert out.rejected == {"judge": 2}


def test_without_the_lexicons_every_other_check_still_runs(monkeypatch) -> None:
    import dataclasses

    from onvizit_inference.lanes import grounding
    from onvizit_protocols import medicines

    real = medicines.load_lexicons()

    def broken():
        raise OSError("no lexicon folder")

    grounding.lexicon_index.cache_clear()
    monkeypatch.setattr(medicines, "load_lexicons", broken)
    try:
        assert grounding.lexicon_index().found("aspirin ve penisilin") == set()
        assert "term_not_in_facts" in codes("Baş dönmesi ve çarpıntı tarif ediyor.", ["dizziness"])
        assert "term_not_in_facts" in codes("Baş dönmesi için aspirin kullanıyor.", ["dizziness"])
        assert codes("Hasta baş dönmesi tarif ediyor.", ["dizziness"]) == []
        # a lexicon folder without the allergen file: medicines and conditions are still indexed
        grounding.lexicon_index.cache_clear()
        monkeypatch.setattr(medicines, "load_lexicons", lambda: dataclasses.replace(real, allergens=None))
        assert grounding.lexicon_index().found("aspirin ve şeker hastalığı") >= {
            ("aspirin",),
            ("seker", "hastaligi"),
        }
    finally:
        grounding.lexicon_index.cache_clear()


# ---- review round 2: privative suffix, dropped qualifier, misattributed family history, derived word

R2_FACTS = [
    {"id": "complaint", "label_tr": "Ana şikâyet", "value_tr": "Başım ağrıyor", "polarity": "value"},
    {"id": "fever", "label_tr": "Ateş", "value_tr": "Evet", "polarity": "yes"},
    {"id": "nausea", "label_tr": "Bulantı", "value_tr": "Evet", "polarity": "yes"},
    {"id": "pain", "label_tr": "Karın ağrısı", "value_tr": "Evet", "polarity": "yes"},
    {"id": "fatigue", "label_tr": "Halsizlik", "value_tr": "Evet", "polarity": "yes"},
    {"id": "family_heart", "label_tr": "Ailede kalp hastalığı", "value_tr": "Evet", "polarity": "yes"},
    {"id": "family_list", "label_tr": "Aile öyküsü", "value_tr": "şeker hastalığı", "polarity": "value"},
    {"id": "exertion", "label_tr": "Eforla nefes darlığı", "value_tr": "Evet", "polarity": "yes"},
    {"id": "one_side", "label_tr": "Tek taraflı baş ağrısı", "value_tr": "Evet", "polarity": "yes"},
    {"id": "alcohol", "label_tr": "Alkol", "value_tr": "Evet", "polarity": "yes"},
    {"id": "diabetes", "label_tr": "Diyabet (şeker hastalığı)", "value_tr": "Evet", "polarity": "yes"},
    {
        "id": "past_surgery",
        "label_tr": "Geçirilmiş ameliyatlar",
        "value_tr": "apandisit",
        "polarity": "value",
    },
]


def r2(text: str, ids: list[str], audience: str = "doctor") -> list[str]:
    return check_sentence(text, ids, {f["id"]: GroundFact(**f) for f in R2_FACTS}, audience)


@pytest.mark.parametrize(
    ("text", "ids", "audience"),
    [
        ("Hasta ateşsiz, bulantısız.", ["fever", "nausea"], "doctor"),
        ("Hasta ateşsiz.", ["fever"], "doctor"),
        ("Hasta bulantısız.", ["nausea"], "doctor"),
        ("Hasta ağrısız bir baş tarif ediyor.", ["complaint"], "doctor"),
        ("Karın ağrısız.", ["pain"], "doctor"),
        ("Bulantısız ve ateşsizim.", ["fever", "nausea"], "patient"),
        ("Ateşsizim.", ["fever"], "patient"),
        ("Bulantısızdır.", ["nausea"], "patient"),
        ("Karnım ağrısız.", ["pain"], "patient"),
        ("Ateş olmaksızın bulantı var.", ["fever", "nausea"], "doctor"),
        ("Hasta ne ateş ne bulantı tarif ediyor.", ["fever", "nausea"], "doctor"),
        ("Ne ateşim ne de bulantım var.", ["fever", "nausea"], "patient"),
    ],
)
def test_a_privative_suffix_is_a_negation(text: str, ids: list[str], audience: str) -> None:
    assert "polarity" in r2(text, ids, audience)


def test_a_privative_word_the_fact_itself_holds_is_not_a_negation() -> None:
    assert r2("Hasta halsizlik tarif ediyor.", ["fatigue"]) == []
    assert r2("Halsizim.", ["fatigue"], "patient") == []


@pytest.mark.parametrize(
    ("text", "ids", "audience"),
    [
        # a family history stated as the patient's own disease
        ("Hastada kalp hastalığı var.", ["family_heart"], "doctor"),
        ("Kalp hastalığı var.", ["family_heart"], "doctor"),
        ("Kalp hastalığım var.", ["family_heart"], "patient"),
        ("Şeker hastalığım var.", ["family_list"], "patient"),
        ("Hastada şeker hastalığı var.", ["family_list"], "doctor"),
        # a qualifier of the label dropped
        ("Hasta nefes darlığı tarif ediyor.", ["exertion"], "doctor"),
        ("Nefes darlığım var.", ["exertion"], "patient"),
        ("Hasta baş ağrısı tarif ediyor.", ["one_side"], "doctor"),
        ("Hastada apandisit var.", ["past_surgery"], "doctor"),
        # a derived word that states something else
        ("Hasta alkolik.", ["alcohol"], "doctor"),
        ("Alkoliğim.", ["alcohol"], "patient"),
        ("Hasta alkolizm tarif ediyor.", ["alcohol"], "doctor"),
    ],
)
def test_a_dropped_qualifier_or_a_derived_word_is_rejected(text: str, ids: list[str], audience: str) -> None:
    assert set(r2(text, ids, audience)) - {"template_only"}


def test_a_sentence_that_keeps_the_label_words_still_passes() -> None:
    assert r2("Hasta eforla nefes darlığı tarif ediyor.", ["exertion"]) == []
    assert r2("Eforla nefes darlığım oluyor.", ["exertion"], "patient") == []
    assert r2("Hasta tek taraflı baş ağrısı tarif ediyor.", ["one_side"]) == []
    assert r2("Hasta alkol kullandığını belirtiyor.", ["alcohol"]) == []
    # a synonym in brackets is not a qualifier
    assert r2("Hastada diyabet var.", ["diabetes"]) == []
    assert r2("Hasta başının ağrıdığını belirtiyor.", ["complaint"]) == []


def test_family_history_is_template_only() -> None:
    by_id = {f["id"]: GroundFact(**f) for f in R2_FACTS}
    assert template_only_reason(by_id["family_heart"]) == "family_history"
    assert template_only_reason(by_id["family_list"]) == "family_history"
    assert "template_only" in r2("Hastanın ailesinde kalp hastalığı var.", ["family_heart"])


def test_the_reviewers_text_is_not_kept_as_model_sentences() -> None:
    by_id = {
        f["id"]: GroundFact(**f)
        for f in R2_FACTS
        if f["id"] in ("complaint", "fever", "nausea", "family_heart")
    }
    model = [
        ModelSentence(text="Hasta başının ağrıdığını belirtiyor.", fact_ids=["complaint"]),
        ModelSentence(text="Hasta ateşsiz, bulantısız.", fact_ids=["fever", "nausea"]),
        ModelSentence(text="Hastada kalp hastalığı var.", fact_ids=["family_heart"]),
    ]
    out = assemble(model, by_id, [], "doctor")
    assert out.mode == "template"
    assert out.rejected.get("polarity") == 1
    texts = [s["text"] for s in out.sentences]
    assert "Ateş: Evet." in texts and "Ailede kalp hastalığı: Evet." in texts


def test_the_closed_word_lists_are_the_ones_the_clinician_role_approved() -> None:
    """Approved on 2026-12-19 (docs/review/onprem-signoff-2026-12-19.md): the who-and-when label words, the
    suffixes that change what a word means, and "tek" ~ "bir". A change here is a new approval: update
    the record and this digest together."""
    import hashlib
    import json
    from pathlib import Path

    from onvizit_inference.lanes import grounding

    lists = {
        "derived_suffixes": grounding._DERIVED.pattern,
        "same_word": {word: list(same) for word, same in grounding._SAME_WORD.items()},
        "who_when": list(grounding._WHO_WHEN),
    }
    text = json.dumps(lists, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(text.encode()).hexdigest()
    assert digest == "8e8533f2959cb5e6505add7d23aa3efa7d2f81a7fed4fe86aad8a529cd5a5df4"
    record = Path(__file__).resolve().parents[3] / "docs" / "review" / "onprem-signoff-2026-12-19.md"
    assert digest in record.read_text(encoding="utf-8")


def test_a_sentence_that_is_only_too_long_does_not_void_the_others():
    """One of three sentences over the length (a backend that does not hold ``maxLength``): it alone is
    replaced by its template; before, it counted towards the 30 % share and voided all three."""
    from onvizit_inference.lanes.grounding import ModelSentence, assemble

    model = [
        # Spoken to the patient as the templates are (12-24 demo review: one voice in the story).
        ModelSentence(text="Başınız zonkluyor.", fact_ids=["chief_complaint"]),
        ModelSentence(text="Başınız dönüyor ve bulantınız var.", fact_ids=["dizziness", "nausea"]),
        ModelSentence(text="Başınız zonkluyor " * 20 + ".", fact_ids=["chief_complaint"]),
    ]
    built = assemble(
        model, facts(), [TemplateLine(**t) for t in TEMPLATES], "patient", identifiers=IDENTIFIERS
    )
    assert built.rejected == {"too_long": 1} and built.mode == "mixed" and built.model_sentences == 2


def test_the_identifier_guard_ignores_the_note_s_role_word_and_the_cited_labels():
    """Site retest: the acceptance patients were "Test Hasta" / "Ornek Hasta" and every "Hasta …" sentence
    of the note was rejected as an identifier, although the model never sees a name (fact values are
    scrubbed before they are sent). A token that is a reporting word or a word of a cited label is the
    reporting or clinical word; a real name or a number still fires."""
    from onvizit_inference.lanes.grounding import GroundFact, check_sentence

    f = {
        "chief_complaint": GroundFact(
            id="chief_complaint", label_tr="Ana şikâyet", value_tr="karnım ağrıyor", polarity="value"
        ),
        "fever_now": GroundFact(id="fever_now", label_tr="Ateş", value_tr="Evet", polarity="yes"),
    }
    assert (
        check_sentence(
            "Hasta karnının ağrıdığını belirtiyor.",
            ["chief_complaint"],
            f,
            "doctor",
            identifiers=["Ornek Hasta"],
        )
        == []
    )
    assert (
        check_sentence(
            "Hasta ateşi olduğunu belirtiyor.", ["fever_now"], f, "doctor", identifiers=["Selvi", "Ateş"]
        )
        == []
    )
    named = check_sentence(
        "Ornek Hanım karnının ağrıdığını belirtiyor.",
        ["chief_complaint"],
        f,
        "doctor",
        identifiers=["Ornek Hasta"],
    )
    assert "identifier" in named
    numbered = check_sentence(
        "Hasta TEST-kabul-1 karnının ağrıdığını belirtiyor.",
        ["chief_complaint"],
        f,
        "doctor",
        identifiers=["TEST-kabul-1"],
    )
    assert "identifier" in numbered


def test_a_vowel_dropped_form_in_the_facts_grounds_the_plain_word():
    """ "karnım" (the patient's) grounds "karın" (the model's), "ağzım" grounds "ağız", "omzum" "omuz":
    the same word in another case. Morphology only; a different word is still not grounded."""
    from onvizit_inference.lanes.grounding import GroundFact, check_sentence

    f = {
        "chief_complaint": GroundFact(
            id="chief_complaint", label_tr="Ana şikâyet", value_tr="karnım ve omzum ağrıyor", polarity="value"
        ),
        "dry_mouth": GroundFact(id="dry_mouth", label_tr="Ağız kuruluğu", value_tr="Evet", polarity="yes"),
    }
    assert check_sentence("Hasta karın ve omuz ağrısı tarif ediyor.", ["chief_complaint"], f, "doctor") == []
    assert check_sentence("Ağzım kuruyor.", ["dry_mouth"], f, "patient") == []
    assert "term_not_in_facts" in check_sentence(
        "Hasta göğüs ağrısı tarif ediyor.", ["chief_complaint"], f, "doctor"
    )
