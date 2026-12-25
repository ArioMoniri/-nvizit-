"""Medicine and condition capture: the signed lexicons and the deterministic list reader."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from onvizit_protocols.medicines import (
    OK_SCORE,
    LexiconError,
    apply_stt,
    default_lexicon_dir,
    entry_line_tr,
    fold,
    frequency_tr,
    list_kind,
    load_lexicons,
    low_words,
    numbers_unsure,
    parse_conditions,
    parse_list,
    parse_medicines,
    phonetic,
    strip_list_filler,
    unmatched_parts,
)

LEX = load_lexicons(default_lexicon_dir())


def one(text: str):
    entries = parse_medicines(text)
    assert len(entries) == 1, [e.as_dict() for e in entries]
    return entries[0]


# --------------------------------------------------------------------------- lexicon schema


def test_lexicons_load_and_are_signed_by_the_pharmacist() -> None:
    """Revision 7 (content/packs/SIGNOFF.md): the pharmacist signed both lexicons, recorded by Vivax
    Teknoloji on the clinical owner's instruction; no person's name is recorded on their behalf."""
    lex = load_lexicons()
    assert lex.medicines.status == "signed" and lex.conditions.status == "signed"
    assert lex.medicines.version == "1.1.0"  # revision 9 (P5), 13 ("glukofen"), 14 (ATC codes, TİTCK list)
    assert lex.conditions.version == "1.1.1"  # revision 14: ICD-10 codes, vague words; 15: "kireç"
    assert (
        lex.version
        == "medicines_tr@1.1.0+medicines_titck_tr@2026-12-11+conditions_tr@1.1.1+allergens_tr@1.1.0"
    )
    for signoff, at, revision, role in (
        (lex.medicines.signoff, "2026-12-13", 14, "pharmacist and clinician"),
        (lex.conditions.signoff, "2026-12-14", 15, "clinician"),
    ):
        assert signoff == {
            "role": role,
            "recorded_by": "Vivax Teknoloji",
            "on_instruction_of": "clinical owner",
            "at": at,
            "revision": revision,
        }
    hand = [i for i in lex.medicines.ingredients if not lex.medicines.is_titck(i)]
    assert 150 <= len(hand) <= 250  # revision 14: plus the TİTCK list's ingredients
    assert 1500 <= lex.medicines.size <= 2500
    assert lex.conditions.size >= 40
    assert lex.version.startswith("medicines_tr@") and "+conditions_tr@" in lex.version
    assert len(lex.medicines.sha256) == 64


def test_lexicon_covers_every_required_class() -> None:
    data = yaml.safe_load((default_lexicon_dir() / "medicines_tr.yaml").read_text("utf-8"))
    classes = {i["class"] for i in data["ingredients"]}
    for required in (
        "antihypertensive",
        "antidiabetic",
        "insulin",
        "anticoagulant",
        "antiplatelet",
        "statin",
        "ppi",
        "analgesic",
        "nsaid",
        "thyroid",
        "inhaler",
        "antidepressant",
        "antiepileptic",
        "antibiotic",
        "contraceptive",
    ):
        assert required in classes, required


def test_lexicon_readme_states_source_and_review() -> None:
    readme = (default_lexicon_dir() / "README.md").read_text("utf-8")
    assert "general knowledge" in readme and "pharmacist" in readme
    assert "Status: signed" in readme and "revision 7" in readme and "awaiting pharmacist" not in readme


def _write(tmp: Path, med: dict, cond: dict | None = None) -> Path:
    base = yaml.safe_load((default_lexicon_dir() / "conditions_tr.yaml").read_text("utf-8"))
    (tmp / "medicines_tr.yaml").write_text(yaml.safe_dump(med, allow_unicode=True), "utf-8")
    (tmp / "conditions_tr.yaml").write_text(yaml.safe_dump(cond or base, allow_unicode=True), "utf-8")
    return tmp


def _med(**over):
    data = {
        "schema": "onvizit.lexicon.medicines/1",
        "lexicon": "medicines_tr",
        "version": "9",
        "status": "draft",
        "language": "tr",
        "classes": ["antidiabetic"],
        "ingredients": [{"name": "metformin", "class": "antidiabetic", "brands": ["Glifor"]}],
    }
    data.update(over)
    return data


def test_loader_accepts_a_minimal_lexicon(tmp_path: Path) -> None:
    lex = load_lexicons(_write(tmp_path, _med()))
    assert [e.ingredient for e in parse_medicines("Glifor", lex)] == ["metformin"]
    assert lex.medicines.signoff is None


def test_signing_changes_no_match(tmp_path: Path) -> None:
    """The sign-off is metadata: a draft and a signed copy of the same lexicon read every text the same."""
    signed = load_lexicons()
    for name in ("medicines_tr.yaml", "conditions_tr.yaml"):
        data = yaml.safe_load((default_lexicon_dir() / name).read_text("utf-8"))
        data.update(status="draft", version="0.0.0-draft")
        data.pop("signoff")
        (tmp_path / name).write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")
    # revision 14: the TİTCK list is read beside either copy
    titck = default_lexicon_dir() / "medicines_titck_tr.yaml"
    (tmp_path / titck.name).write_bytes(titck.read_bytes())
    draft = load_lexicons(tmp_path)
    assert draft.medicines.status == "draft" and draft.medicines.names == signed.medicines.names
    texts = [
        "her gün aspirin bi de ağrı kesici içiyorum, metformin 1000 günde 2",
        "Glifor'u sabah akşam, Coumadin 5 mg, tansiyon hapı",
        "metformil ve kumadin",
    ]
    for text in texts:
        assert [e.as_dict() for e in parse_medicines(text, draft)] == [
            e.as_dict() for e in parse_medicines(text, signed)
        ]
    text = "şekerim var, bir de guatr ve tansiyon"
    assert [e.as_dict() for e in parse_conditions(text, draft)] == [
        e.as_dict() for e in parse_conditions(text, signed)
    ]


@pytest.mark.parametrize(
    "over",
    [
        {"schema": "x"},
        {"version": ""},
        {"status": "signed"},  # signed without a signoff record
        {"status": "reviewed"},
        {"signoff": {"role": "pharmacist", "recorded_by": "x", "at": "2026-12-11"}},  # a draft with a signoff
        {"status": "signed", "signoff": {"role": "pharmacist", "at": "2026-12-11"}},
        {"status": "signed", "signoff": {"role": "", "recorded_by": "x", "at": "2026-12-11"}},
        {"status": "signed", "signoff": "pharmacist"},
        {"language": "en"},
        {"ingredients": [{"name": "metformin", "class": "nope"}]},
        {"ingredients": []},
        {
            "ingredients": [
                {"name": "metformin", "class": "antidiabetic", "brands": ["Glifor"]},
                {"name": "gliklazid", "class": "antidiabetic", "brands": ["Glifor"]},
            ]
        },
        {"ingredients": [{"name": "metformin", "class": "antidiabetic"}] * 2},
    ],
)
def test_loader_rejects_bad_lexicons(tmp_path: Path, over: dict) -> None:
    with pytest.raises(LexiconError):
        load_lexicons(_write(tmp_path, _med(**over)))


# --------------------------------------------------------------------------- folding


def test_fold_and_phonetic() -> None:
    assert fold("Şeker İlacı ÇÖĞÜ") == "seker ilaci cogu"
    assert phonetic("Coumadin") == phonetic("kumadin")
    assert phonetic("Cymbalta") == "simbalta"
    assert phonetic("Xanax") == "ksanaks"


# --------------------------------------------------------------------------- names


def test_live_quote_keeps_every_medicine() -> None:
    entries = parse_medicines(
        "her gün aspirin bi de ağrı kesici içiyorum, şeker hastasıyım metformin kullanıyom"
    )
    assert [(e.name, e.match, e.status) for e in entries] == [
        ("Aspirin", "exact", "ok"),
        (None, "unknown", "unknown"),
        ("metformin", "exact", "ok"),
    ]
    assert entries[0].ingredient == "asetilsalisilik asit"
    assert entries[0].frequency and entries[0].frequency["per"] == "day"
    assert entries[1].drug_class == "analgesic" and entries[1].said == "ağrı kesici"


@pytest.mark.parametrize(
    ("said", "ingredient"),
    [
        ("Glifor", "metformin"),
        ("glifor'u", "metformin"),
        ("metformini", "metformin"),
        ("METFORMİN", "metformin"),
        ("Coraspin", "asetilsalisilik asit"),
        ("Levotiron", "levotiroksin"),
        ("Arveles", "deksketoprofen"),
        ("Majezik", "flurbiprofen"),
        ("Lantus", "insülin glarjin"),
        ("insülin glarjin", "insülin glarjin"),
        ("Co-Diovan", "valsartan + hidroklorotiyazid"),
        ("asetilsalisilik asit", "asetilsalisilik asit"),
        ("Pantpas", "pantoprazol"),
        ("Xarelto", "rivaroksaban"),
        ("Ventolin", "salbutamol"),
        ("Lustral", "sertralin"),
        ("Keppra", "levetirasetam"),
        ("Augmentin", "amoksisilin + klavulanik asit"),
        ("Yasmin", "etinilestradiol + drospirenon"),
        ("warfarin", "varfarin"),
    ],
)
def test_exact_names(said: str, ingredient: str) -> None:
    e = one(said)
    assert (e.ingredient, e.match, e.status) == (ingredient, "exact", "ok")


@pytest.mark.parametrize(
    ("heard", "ingredient", "status"),
    [
        ("metformil", "metformin", "check"),  # STT: n heard as l
        ("metformın", "metformin", "ok"),  # dotless ı folds to i: exact
        ("kumadin", "varfarin", "ok"),  # same sound as Coumadin
        ("lantis", "insülin glarjin", "check"),
        ("atorvastatın", "atorvastatin", "ok"),
        ("atorvastain", "atorvastatin", "check"),
        ("simbalta", "duloksetin", "ok"),
        ("levotroksin", "levotiroksin", "check"),
        ("klopidogrel", "klopidogrel", "ok"),
        ("parasetemol", "parasetamol", "check"),
    ],
)
def test_misheard_names(heard: str, ingredient: str, status: str) -> None:
    e = one(f"{heard} kullanıyorum")
    assert e.ingredient == ingredient
    assert e.status == status
    if status == "check":
        assert e.match == "fuzzy" and e.score < OK_SCORE and e.suggestions


def test_ordinary_words_are_not_drugs() -> None:
    assert parse_medicines("her gün düzenli içiyorum, doktorum yazdı") == []
    assert parse_medicines("ilaç kullanmıyorum") == []


@pytest.mark.parametrize(
    ("text", "hint"),
    [
        ("tansiyon hapı", "antihypertensive"),
        ("tansiyon ilacı içiyorum", "antihypertensive"),
        ("kan sulandırıcı", "anticoagulant"),
        ("şeker ilacı", "antidiabetic"),
        ("insülin yapıyorum", "insulin"),
        ("mide ilacı", "ppi"),
        ("doğum kontrol hapı", "contraceptive"),
    ],
)
def test_class_words_are_unknown_with_hint(text: str, hint: str) -> None:
    e = one(text)
    assert (e.name, e.match, e.status, e.drug_class, e.reason) == (
        None,
        "unknown",
        "unknown",
        hint,
        "class_only",
    )


def test_dont_know_the_name() -> None:
    e = one("adını bilmiyorum")
    assert (e.match, e.status, e.reason, e.said) == ("unknown", "unknown", "no_name", "adını bilmiyorum")
    # with a class word the hint entry carries it; no second entry
    e = one("tansiyon hapı içiyorum ama adını hatırlamıyorum")
    assert e.drug_class == "antihypertensive"


def test_unknown_name_with_a_dose_is_kept_as_said() -> None:
    e = one("Zorbex 20 mg")
    assert (e.name, e.match, e.dose, e.unit, e.reason) == (None, "unknown", 20, "mg", "not_in_lexicon")


def test_same_ingredient_twice_is_one_entry() -> None:
    e = one("Glifor yani metformin 1000")
    assert (e.name, e.ingredient, e.dose) == ("Glifor", "metformin", 1000)


# --------------------------------------------------------------------------- doses and frequency


@pytest.mark.parametrize(
    ("text", "dose", "unit"),
    [
        ("metformin 1000 mg", 1000, "mg"),
        ("metformin bin miligram", 1000, "mg"),
        ("metformin 1.000 mg", 1000, "mg"),
        ("Glifor iki yüz elli", 250, None),
        ("yarım tablet Levotiron", 0.5, "tablet"),
        ("Levotiron bir buçuk tablet", 1.5, "tablet"),
        ("Lantus 20 ünite", 20, "unit"),
        ("Lantus yirmi ünite", 20, "unit"),
        ("Euthyrox 50 mcg", 50, "mcg"),
        ("Ventolin iki puf", 2, "puff"),
        ("Coraspin 100", 100, None),
        ("Concor 2,5", 2.5, None),
        ("Augmentin bir tane", 1, "tablet"),
    ],
)
def test_doses(text: str, dose: float, unit: str | None) -> None:
    e = one(text)
    assert (e.dose, e.unit) == (dose, unit)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("metformin günde 2", {"times": 2, "per": "day"}),
        ("metformin günde iki kez", {"times": 2, "per": "day"}),
        ("Glifor sabah akşam", {"times": 2, "per": "day", "when": ["morning", "evening"]}),
        ("Levotiron aç karnına", {"food": "fasting"}),
        ("Glifor tok karnına", {"food": "with_food"}),
        ("Lantus gece yatarken", {"when": ["bedtime"]}),
        ("Ventolin gerektiğinde", {"as_needed": True}),
        ("Coumadin gün aşırı", {"every_other_day": True}),
        ("Fosamax haftada bir", {"times": 1, "per": "week"}),
        ("her gün aspirin", {"per": "day"}),
        ("2x1 Augmentin", {"times": 2, "per": "day"}),
    ],
)
def test_frequency(text: str, expected: dict) -> None:
    e = one(text)
    assert e.frequency is not None
    for k, v in expected.items():
        assert e.frequency[k] == v, (k, e.frequency)


def test_a_dose_is_never_judged() -> None:
    e = one("metformin 50000 mg günde 9")
    assert (e.dose, e.unit, e.status) == (50000, "mg", "ok")
    assert e.frequency and e.frequency["times"] == 9


def test_several_with_doses() -> None:
    entries = parse_medicines("Concor 5, Coraspin 100 ve Ator 20 akşam")
    assert [(e.name, e.dose) for e in entries] == [("Concor", 5), ("Coraspin", 100), ("Ator", 20)]
    assert entries[2].frequency and entries[2].frequency["when"] == ["evening"]


# --------------------------------------------------------------------------- conditions


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("şekerim var bir de guatr", ["diabetes", "goitre"]),
        ("tansiyon hastasıyım", ["hypertension"]),
        ("yüksek tansiyon, astım", ["hypertension", "asthma"]),
        ("KOAH ve kalp yetmezliği", ["copd", "heart_failure"]),
        ("böbrek taşı", ["kidney_stone"]),
        ("sarılık geçirdim", ["hepatitis"]),
        ("sara hastalığım var", ["epilepsy"]),
        ("şekerim yok ama tansiyonum var", ["hypertension"]),
        ("annemde şeker var", []),
    ],
)
def test_conditions(text: str, codes: list[str]) -> None:
    assert [e.code for e in parse_conditions(text)] == codes


def test_condition_misheard_and_unknown() -> None:
    [e] = parse_conditions("hipertansyon")
    assert (e.code, e.match) == ("hypertension", "fuzzy")
    [e] = parse_conditions("Wilson hastalığı var")
    assert (e.name, e.match, e.status, e.reason) == (None, "unknown", "unknown", "not_in_lexicon")
    [e] = parse_conditions("bir hastalığım var adını bilmiyorum")
    assert e.reason == "no_name"


def test_list_kinds() -> None:
    assert list_kind("medicine_list") == "medicines"
    assert list_kind("allergy_list") == "allergies"
    assert list_kind("chronic_illness_list") == "conditions"
    assert list_kind("chief_complaint") is None
    # drug allergies against the medicine lexicon, the rest against the allergen lexicon (2026-12-12)
    assert [(e.ingredient, e.code) for e in parse_list("allergies", "penisilin ve polen")] == [
        ("penisilin", None),
        (None, "pollen"),
    ]
    assert [e.code for e in parse_list("conditions", "astım")] == ["asthma"]


# --------------------------------------------------------------------------- speech confidence


def test_low_confidence_word_is_checked() -> None:
    low = low_words([{"w": "metformin", "p": 0.31}, {"w": "kullanıyorum", "p": 0.97}])
    assert low == {"metformin"}
    [e] = apply_stt(parse_medicines("metformin kullanıyorum"), low)
    assert (e.status, e.reason, e.suggestions) == ("check", "stt", ("metformin",))
    [e] = apply_stt(parse_medicines("metformin kullanıyorum"), low_words([{"w": "metformin", "p": 0.9}]))
    assert e.status == "ok"
    # words without a probability (older relay) never lower a status
    assert low_words([{"w": "metformin"}]) == frozenset()


def test_numbers_unsure() -> None:
    assert numbers_unsure("yüz yetmiş beş", low_words([{"w": "yetmiş", "p": 0.2}]))
    assert not numbers_unsure("yüz yetmiş beş", low_words([{"w": "yetmiş", "p": 0.9}]))
    assert numbers_unsure("175 santim", {"175"})
    assert not numbers_unsure("boyum uzun", {"boyum"})


# --------------------------------------------------------------------------- staff wording


def test_staff_lines() -> None:
    [e] = parse_medicines("Glifor 1000 mg sabah akşam tok karnına")
    assert (
        entry_line_tr(e.as_dict()) == "Glifor (metformin) 1000 mg · günde 2 kez · sabah, akşam · tok karnına"
    )
    assert frequency_tr({"per": "day"}) == "her gün"
    assert frequency_tr(None) is None
    assert entry_line_tr({"said": "tansiyon hapı", "name": None}) == "tansiyon hapı"
    assert entry_line_tr(
        {"name": "Levotiron", "ingredient": "levotiroksin", "dose": 0.5, "unit": "tablet"}
    ) == ("Levotiron (levotiroksin) 0,5 tablet")


def test_an_ambiguous_fuzzy_name_shows_every_suggestion_never_only_the_first() -> None:
    """Sim review r12 M5: a heard name as close to one brand as to another ("eelix": Delix or Eliquis)
    names both for staff to check, never only the first suggestion. ("glukofen", the round's own case,
    is the signed Glucophage alias since pack revision 13.)"""
    [e] = parse_medicines("eelix")
    assert (e.match, e.reason, e.suggestions) == ("fuzzy", "ambiguous", ("Delix", "Eliquis"))
    assert entry_line_tr(e.as_dict()) == "Delix / Eliquis? (doğrulayınız)"
    [g] = parse_medicines("glukofen")
    assert (g.match, g.name) == ("exact", "Glucophage")
    stored = {"said": "glukofen", "name": "Glucobay", "ingredient": "akarboz", "match": "fuzzy"}
    assert entry_line_tr(
        {**stored, "suggestions": ["Glucobay", "Glucophage"], "decision": "unconfirmed"}
    ) == ("Glucobay / Glucophage? (doğrulayınız)")
    # a name the patient picked or confirmed is that name only
    assert entry_line_tr({**stored, "suggestions": ["Glucobay", "Glucophage"], "decision": "confirmed"}) == (
        "Glucobay (akarboz)"
    )
    # a single fuzzy suggestion keeps the usual line
    assert entry_line_tr({**stored, "suggestions": ["Glucobay"]}) == "Glucobay (akarboz)"


def test_deterministic() -> None:
    text = "her gün aspirin bi de ağrı kesici içiyorum, metformil 1000"
    assert [e.as_dict() for e in parse_medicines(text)] == [e.as_dict() for e in parse_medicines(text)]


# --------------------------------------------------------------------------- a relative's (sim r5 R5-C2)


@pytest.mark.parametrize(
    "text",
    [
        "şeker babam var",  # the review's probe: the relative after the illness word
        "annem tansiyon hastası",
        "tansiyon annemde var",
        "astım kardeşimde var",
        "babamın şekeri var",
        "annemde şeker var",
        "ailede şeker var",
    ],
)
def test_a_relatives_condition_is_never_the_patients(text: str) -> None:
    """Sim review r5 R5-C2: "şeker babam var" was read as the patient's Diyabet, status ``ok``."""
    assert parse_conditions(text) == []


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("babam gibi bende de şeker var", "diabetes"),  # r5: before, [] (the patient's own lost)
        ("bende de şeker var babam gibi", "diabetes"),
        ("annem gibi benim de tansiyonum var", "hypertension"),
        ("annemde de var ben de tansiyon hastasıyım", "hypertension"),
    ],
)
def test_a_self_marker_keeps_the_patients_own_condition_checked(text: str, code: str) -> None:
    """With "bende", "benim", "ben de" the condition is the patient's too, but a relative in the same
    clause makes it ``check``: never confirmed without the patient's tap."""
    [e] = parse_conditions(text)
    assert (e.code, e.status, e.reason) == (code, "check", "relative")
    assert e.suggestions == (e.name,)


def test_a_relative_in_another_clause_leaves_the_patients_own_ok() -> None:
    entries = parse_conditions("babamda şeker var. bende tansiyon var")
    assert [(e.code, e.status) for e in entries] == [("hypertension", "ok")]
    assert [(e.code, e.status) for e in parse_conditions("şekerim var, annemde de astım var")] == [
        ("diabetes", "ok")
    ]


@pytest.mark.parametrize(
    "text", ["annem coraspin kullanıyor", "eşim metformin içiyor", "babamın ilacı Concor"]
)
def test_a_relatives_medicine_is_never_the_patients(text: str) -> None:
    """The same guard for medicines and drug allergies: one clause about a relative is not the patient's."""
    assert parse_medicines(text) == []


def test_a_relatives_medicine_with_a_self_marker_is_checked() -> None:
    [e] = parse_medicines("annem gibi ben de coraspin içiyorum")
    assert (e.name, e.status, e.reason) == ("Coraspin", "check", "relative")


def test_one_relative_word_list() -> None:
    """R5-C2: the list readers, the reply reader and the story cue fill share one relative-word list."""
    from onvizit_protocols import medicines, narrative_fill, understand

    assert medicines.KIN is understand.KIN and narrative_fill._KIN is understand.KIN
    assert not hasattr(medicines, "_KIN")


# --------------------------------------------------------------------------- said filler (sim r12 M8)


@pytest.mark.parametrize(
    ("kind", "text", "left"),
    [
        ("allergies", "penisilin kızım, başka yok", []),
        ("allergies", "penisilin var kizim, kucukken dokuntu yapmisti", ["kucukken dokuntu yapmisti"]),
        ("medicines", "dedim ya glifo, coraspin", []),
        ("medicines", "şimdi saydım ya evladım. aspirin, arveles, lansor", []),
        ("medicines", "evladım bir de zırtapoz", ["bir de zırtapoz"]),
    ],
)
def test_said_filler_never_makes_a_list_entry_of_its_own(kind: str, text: str, left: list[str]) -> None:
    """Sim review r12 M8: "dedim ya", "kızım", "evladım", "saydım ya" are how the patient talks, never a
    list entry ("penisilin kızım" was a junk entry next to penisilin); a part keeps its real words."""
    entries = [e.as_dict() for e in parse_list(kind, text, LEX)]
    assert unmatched_parts(text, entries) == left


def test_strip_list_filler() -> None:
    assert strip_list_filler("penisilin kızım, başka yok") == "penisilin, başka yok"
    assert (
        strip_list_filler("şimdi saydım ya evladım. aspirin kardiyo, glukofen") == "aspirin kardiyo, glukofen"
    )
    assert strip_list_filler("kızım") == "kızım"  # nothing else left: unchanged
    assert strip_list_filler("kızımın ilacı") == "kızımın ilacı"  # a relative's, never filler
    assert strip_list_filler("ya da aspirin") == "ya da aspirin"


# --------------------------------------------------------------------------- C-SIM verify-5 finding 15


@pytest.mark.parametrize(
    "text",
    [
        "Amlodipin kullanıyorum ara sıra, bir de adını bilmediğim bir antibiyotik.",
        "Adını bilmediğim bir antibiyotik içiyorum.",
        "Adını hatırlamadığım bir tansiyon hapı içiyorum.",
    ],
)
def test_a_name_not_known_is_never_a_medicine_of_its_own(text: str) -> None:
    entries = parse_medicines(text, LEX)
    # The words that say the name is not known go with the nameless one ("adını bilmediğim bir antibiyotik").
    assert not any(
        e.name and ("bilmedi" in e.said.casefold() or "hatırlamadı" in e.said.casefold()) for e in entries
    )
    assert not any(e.reason == "not_in_lexicon" for e in entries)  # no phantom «bilmediğim 1»
    nameless = [e for e in entries if e.name is None]
    assert len(nameless) == 1 and nameless[0].drug_class is not None


@pytest.mark.parametrize(
    "text", ["Amlodipin ara sıra.", "Amlodipin kullanıyorum ara sıra.", "Ara sıra parol alıyorum."]
)
def test_ara_sira_is_one_frequency_on_its_medicine(text: str) -> None:
    (entry,) = parse_medicines(text, LEX)
    assert entry.frequency and entry.frequency["as_needed"] is True
    assert "ara sıra" in entry.said.casefold()


@pytest.mark.parametrize(
    "text", ["Ara sıra bir tane parol.", "Parol ara sıra bir tane.", "Ara sıra iki tane parol."]
)
def test_ara_sira_with_a_dose_is_no_medicine_of_its_own(text: str) -> None:
    # Finding 15 verifier: "sıra" with a number is never an unknown medicine said with a dose.
    (entry,) = parse_medicines(text, LEX)
    assert entry.name == "Parol" or entry.ingredient == "parasetamol"
    assert entry.frequency and entry.frequency["as_needed"] is True


def test_the_words_of_a_nameless_entry_stay_with_it() -> None:
    # Finding 15 verifier: never "Coraspin (ve adını bilmediğim bir)" with a dose of 1 for coraspin.
    first, second = parse_medicines("Coraspin ve adını bilmediğim bir antibiyotik 500 mg.", LEX)
    assert first.said.casefold() == "coraspin" and first.dose is None
    assert second.name is None and "bilmediğim" in second.said and second.dose == 500


@pytest.mark.parametrize(("text", "dose"), [("Unutturin 5 mg alıyorum.", 5), ("Arada bir tane parol.", 1)])
def test_a_name_or_dose_is_not_taken_for_a_not_known_word(text: str, dose: int) -> None:
    (entry,) = parse_medicines(text, LEX)
    assert entry.dose == dose


@pytest.mark.parametrize(
    "text", ["Bilmediğim 20 mg bir ilaç.", "Unuttuğum 1 ilaç var.", "Adını bilmediğimiz bir ilaç."]
)
def test_a_medicine_whose_name_is_not_known_is_kept(text: str) -> None:
    (entry,) = parse_medicines(text, LEX)
    assert entry.name is None and entry.status == "unknown"
