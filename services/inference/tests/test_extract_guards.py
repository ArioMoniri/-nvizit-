"""Deterministic guards on extracted facts (live simulation 2026-12-11, review C7, C8, C9, M6).

Every text below was typed by a simulated patient; every dropped fact was proposed by the extraction
model (Qwen3-30B-A3B) in the narrative or in the reply-fact pass, which runs this same lane.
"""

from __future__ import annotations

import json

import pytest
from onvizit_inference.lanes.catalogue import CatalogueItem, Option, Unit
from onvizit_inference.lanes.extract import validate_output
from onvizit_inference.pii import scrub
from onvizit_protocols.normalise_tr import normalise_tr

from tests.conftest import AUTH, LLM, chat_response


def yn(item_id: str, label: str, red_flag: bool = False, label_texts: tuple[str, ...] = ()) -> CatalogueItem:
    return CatalogueItem(
        item_id=item_id, label_tr=label, kind="yes_no", red_flag=red_flag, label_texts=list(label_texts)
    )


# Labels as in content/packs (noroloji, dahiliye, kardiyoloji, pediatri, common).
CHIEF = CatalogueItem(item_id="chief_complaint", label_tr="Ana şikâyet", kind="free_text")
MEDICINE_LIST = CatalogueItem(item_id="medicine_list", label_tr="Kullanılan ilaçlar", kind="free_text")
NOROLOJI = [
    CHIEF,
    yn("dizziness", "Baş dönmesi"),
    yn("pain_present", "Ağrı"),
    yn("headache_present", "Baş ağrısı"),
    yn("numbness_tingling", "Karıncalanma"),
    yn("vision_change", "Görme değişikliği"),
    yn("seizure", "Nöbet"),
    yn("sudden_one_side_weakness", "Tek tarafta ani güçsüzlük veya uyuşma", red_flag=True),
    yn("sudden_speech_difficulty", "Ani konuşma güçlüğü", red_flag=True),
    yn("memory_change", "Unutkanlık"),
]
DAHILIYE = [
    CHIEF,
    MEDICINE_LIST,
    yn("allergies", "Alerji"),
    yn("pain_present", "Ağrı"),
    yn("fever_present", "Ateş"),
    yn("abdominal_pain", "Karın ağrısı"),
    yn("previous_surgery", "Geçirilmiş ameliyat"),
    yn("hypertension", "Yüksek tansiyon"),
    yn("diabetes", "Diyabet (şeker hastalığı)"),
    yn("chronic_illness", "Bilinen uzun süreli hastalık"),
    yn("current_medicines", "Düzenli kullanılan ilaç"),
    yn("fatigue", "Halsizlik"),
    CatalogueItem(
        item_id="digestive_symptoms",
        label_tr="Mide ve bağırsak şikâyetleri",
        kind="multi_choice",
        options=[Option(code="nausea", text_tr="Bulantı"), Option(code="none", text_tr="Hiçbiri")],
    ),
]
KARDIYOLOJI = [
    yn("chest_pain_present", "Göğüs ağrısı"),
    yn("palpitations", "Çarpıntı"),
    yn("exertional_dyspnea", "Eforla nefes darlığı"),
    yn("leg_swelling", "Bacaklarda şişlik"),
]
PEDIATRI = [CHIEF, yn("child_fever", "Ateş"), yn("infant_under_3_months", "Üç aylıktan küçük bebek")]


def run(facts, catalogue, text, department="noroloji", language="tr"):
    parsed = {
        "facts": [{"item_id": i, "value": v, "quote": q} for i, v, q in facts],
        "yellow_review_candidates": [],
    }
    return validate_output(parsed, catalogue, scrub(text), language, department=department)


def kept(v) -> dict[str, object]:
    return {f["item_id"]: f["value"] for f in v.facts}


# --- C7: a "no" needs the item's own term in the negated clause --------------------------------

TIA_1 = (
    "Merhaba. Bi kaç gündür başım dönüyor, ayağa kalkınca hafif sersemlik gibi. "
    "Çok değil ama eşim zorla getirdi."
)
TIA_2 = (
    "Bi de bu sabah kahvaltıda bi tuhaflık oldu, sağ elim çay bardağını tutamadı, düşürdüm. Konuşurken de "
    "dilim peltekleşti biraz, eşim fark etti. Bi 15 dakika sürdü herhalde, sonra geçti zaten. "
    "Şimdi bişeyim yok."
)
NOT_SAID = [
    "pain_present",
    "headache_present",
    "numbness_tingling",
    "vision_change",
    "seizure",
    "sudden_one_side_weakness",
    "sudden_speech_difficulty",
    "memory_change",
]


def test_one_hedge_does_not_back_eight_no_facts_including_stroke_red_flags():
    facts = [("dizziness", "yes", "başım dönüyor")] + [(i, "no", "Çok değil ama") for i in NOT_SAID]
    v = run(facts, NOROLOJI, TIA_1)
    assert kept(v) == {"dizziness": "yes"}
    assert v.dropped == {"red_flag_no": 2, "no_without_item_term": 6}


def test_nothing_now_is_not_a_no_for_dizziness():
    facts = [(i, "no", "Şimdi bişeyim yok") for i in ("dizziness", "numbness_tingling", "seizure")]
    v = run(facts, NOROLOJI, TIA_2)
    assert v.facts == [] and v.dropped == {"no_without_item_term": 3}


def test_reply_no_to_bleeding_does_not_deny_unrelated_items():
    """M6: the reply-fact pass sends the reply without the answered item (and without red flags)."""
    items = [
        "allergies",
        "pain_present",
        "fever_present",
        "abdominal_pain",
        "previous_surgery",
        "hypertension",
    ]
    reply = "yok, mafi kan. ama ağız kuru olmak hep"
    v = run([(i, "no", "yok, mafi kan") for i in items], DAHILIYE, reply, "dahiliye")
    assert v.facts == [] and v.dropped == {"no_without_item_term": 6}


def test_reply_yes_needs_the_item_term():
    reply = "dedim ya merdivende sikisiyi. simdi yok"
    facts = [
        ("palpitations", "yes", "merdivende sikisiyi"),
        ("exertional_dyspnea", "no", "simdi yok"),
        ("leg_swelling", "no", "simdi yok"),
    ]
    v = run(facts, KARDIYOLOJI, reply, "kardiyoloji")
    assert v.facts == []
    assert v.dropped == {"yes_without_item_term": 1, "no_without_item_term": 2}


@pytest.mark.parametrize(
    ("item_id", "value", "quote", "text"),
    [
        ("dizziness", "no", "başım dönmüyor", "başım dönmüyor"),
        ("dizziness", "yes", "basim donuyo", "iki gundur basim donuyo"),
        ("headache_present", "no", "Baş ağrım yok", "Baş ağrım yok, ateşim var"),
        ("pain_present", "no", "simdi agri yok", "simdi agri yok. oglum zorla getirdi"),
        ("seizure", "no", "Nöbet geçirmedim", "Nöbet geçirmedim"),
        ("memory_change", "no", "unutkanlık yok", "unutkanlık yok"),
    ],
)
def test_stated_items_survive(item_id, value, quote, text):
    v = run([(item_id, value, quote)], NOROLOJI, text)
    assert kept(v) == {item_id: value} and v.dropped == {}


def test_the_term_must_be_in_the_negated_clause():
    text = "Başım ağrıyor ama ateşim yok"
    v = run([("headache_present", "no", text)], NOROLOJI, text)
    assert v.facts == [] and v.dropped == {"no_without_item_term": 1}


def test_one_span_backs_at_most_one_no_keeping_the_best_term_match():
    text = "Baş ağrım yok"
    facts = [("pain_present", "no", text), ("headache_present", "no", text)]
    v = run(facts, NOROLOJI, text)
    assert kept(v) == {"headache_present": "no"}
    assert v.dropped == {"no_span_shared": 1}


def test_none_of_a_multi_choice_needs_the_item_term_too():
    text = "yok bayilmadum"
    v = run([("digestive_symptoms", "none", "yok bayilmadum")], DAHILIYE, text, "dahiliye")
    assert v.facts == []


def test_red_flag_no_is_never_taken_from_text():
    text = "Başım dönüyor. Tek tarafta ani güçsüzlük olmadı"
    v = run([("sudden_one_side_weakness", "no", "Tek tarafta ani güçsüzlük olmadı")], NOROLOJI, text)
    assert v.facts == [] and v.dropped == {"red_flag_no": 1}


def test_red_flag_yes_is_still_proposed():
    text = "sağ elim çay bardağını tutamadı, konuşurken dilim peltekleşti"
    v = run([("sudden_speech_difficulty", "yes", "konuşurken dilim peltekleşti")], NOROLOJI, text)
    assert kept(v) == {"sudden_speech_difficulty": "yes"}


# --- C8: another person's condition is not the patient's ---------------------------------------

SYRIAN = "babam şeker hastası, insülin yapmak. ben de çok yorgun, iş yapmak zor. şukran"


def test_fathers_diabetes_is_not_the_patients():
    facts = [
        ("diabetes", "yes", "babam şeker hastası"),
        ("chronic_illness", "yes", "şeker hastası"),
        ("current_medicines", "yes", "insülin yapmak"),
        ("medicine_list", "insülin", "insülin yapmak"),
        ("fatigue", "yes", "çok yorgun"),
    ]
    v = run(facts, DAHILIYE, SYRIAN, "dahiliye")
    assert kept(v) == {"fatigue": "yes"}
    assert v.dropped == {"other_person": 4}


@pytest.mark.parametrize(
    "kin",
    ["babam", "annem", "kardeşim", "eşim", "ablam", "abim", "dedem", "ninem", "baba", "anne", "Annemin"],
)
def test_kinship_subjects(kin):
    text = f"{kin} şeker hastası. Ben yorgunum."
    v = run([("diabetes", "yes", f"{kin} şeker hastası")], DAHILIYE, text, "dahiliye")
    assert v.facts == [] and v.dropped == {"other_person": 1}


def test_still_is_not_an_aunt():
    text = "Başım hâlâ dönüyor. Ateşim yok."
    v = run([("dizziness", "yes", "Başım hâlâ dönüyor")], NOROLOJI, text)
    assert kept(v) == {"dizziness": "yes"}


@pytest.mark.parametrize("kin", ["oğlum", "kızım", "oglum"])
def test_son_or_daughter_is_another_person_outside_pediatrics(kin):
    text = f"{kin} 3 gündür ateşi var"
    v = run([("fever_present", "yes", "3 gündür ateşi var")], DAHILIYE, text, "dahiliye")
    assert v.facts == []


@pytest.mark.parametrize("kin", ["oğlum", "kızım", "oglum"])
def test_in_pediatrics_the_child_is_the_patient(kin):
    text = f"{kin} 4 yasinda, 3 gundur atesi var 39a kadar cikiyo"
    v = run([("child_fever", "yes", "3 gundur atesi var")], PEDIATRI, text, "pediatri")
    assert kept(v) == {"child_fever": "yes"}


def test_in_pediatrics_a_parent_is_still_another_person():
    text = "babasinin da atesi var. oglum 3 gundur atesli"
    v = run([("child_fever", "yes", "babasinin da atesi var")], PEDIATRI, text, "pediatri")
    assert v.dropped == {"other_person": 1}


@pytest.mark.parametrize(
    ("text", "item_id", "value", "quote"),
    [
        # a later clause naming the spouse does not take the patient's words with it
        (TIA_2, "sudden_speech_difficulty", "yes", "Konuşurken de dilim peltekleşti"),
        # forms of address are not subjects
        (
            "valla kızım nerden başlasam, 3 haftadır yemekten sonra bi yanma oluyo",
            "chief_complaint",
            "3 haftadır yemekten sonra bi yanma oluyor",
            "3 haftadır yemekten sonra bi yanma oluyo",
        ),
        ("dedim ya kızım, başım dönüyor", "dizziness", "yes", "başım dönüyor"),
        # the patient's own statement after a relative's
        ("babam şeker hastası, ben de şeker hastasıyım", "diabetes", "yes", "ben de şeker hastasıyım"),
    ],
)
def test_patient_statements_next_to_a_relative_are_kept(text, item_id, value, quote):
    v = run([(item_id, value, quote)], NOROLOJI + DAHILIYE[1:], text, "dahiliye")
    assert item_id in kept(v), v.dropped


# --- C9: free text is the patient's words, normalised -------------------------------------------

PED = (
    "oglum 4 yasinda, 3 gundur atesi var 39a kadar cikiyo, oksuruyo burnu akiyo. "
    "bi de sag kulagini cekistiriyo surekli."
)


def test_free_text_rewrite_that_flips_polarity_is_replaced_by_the_normalised_quote():
    quote = "oksuruyo burnu akiyo. bi de sag kulagini cekistiriyo"
    rewrite = "Öksürüyor, burnu akmıyor. Ayrıca sağ kulaklarını çekiştiriyor"
    v = run([("chief_complaint", rewrite, quote)], PEDIATRI, PED, "pediatri")
    (fact,) = v.facts
    assert fact["value"] == normalise_tr(quote) == fact["value_tr"]
    assert "akıyor" in fact["value"] and "akmıyor" not in fact["value"]
    assert "kulağını" in fact["value"] and "kulaklarını" not in fact["value"]
    assert v.replaced == {"free_text_rewrite": 1}


def test_free_text_rewrite_into_another_person_is_replaced():
    text = "belim agriyo. sag bacaa vuruyo ayaa kadar"
    v = run(
        [("chief_complaint", "sağ bacağa vuruyorum ayak kadar", "sag bacaa vuruyo ayaa kadar")],
        DAHILIYE,
        text,
        "ortopedi",
    )
    (fact,) = v.facts
    assert "vuruyorum" not in fact["value"] and "vuruyor" in fact["value"]


def test_free_text_that_drops_a_negation_is_replaced():
    text = "ilaç kullanmıyorum"
    v = run([("medicine_list", "ilaç kullanıyorum", text)], DAHILIYE, text, "dahiliye")
    (fact,) = v.facts
    assert fact["value"] == normalise_tr(text)


@pytest.mark.parametrize(
    ("value", "quote"),
    [
        ("tansiyon ilacı", "tansiyon ilaci iciyorum"),
        ("penisilin", "penisiline alerjim var"),
        ("yok", "İlaç yok"),
    ],
)
def test_free_text_made_of_the_patients_own_words_is_kept(value, quote):
    v = run([("medicine_list", value, quote)], DAHILIYE, quote, "dahiliye")
    assert kept(v) == {"medicine_list": value} and v.replaced == {}


def test_non_turkish_free_text_whose_negation_differs_is_dropped():
    text = "my nose is running"
    v = run([("chief_complaint", "my nose is not running", text)], DAHILIYE, text, "dahiliye", "en")
    assert v.facts == [] and v.dropped == {"free_text_negation_flip": 1}


# --- metrics: counts per guard, no text ---------------------------------------------------------


def test_guard_drops_and_replacements_are_counted_without_text(client, router):
    out = {
        "facts": [
            {"item_id": "diabetes", "value": "yes", "quote": "babam şeker hastası"},
            {"item_id": "allergies", "value": "no", "quote": "Şimdi bişeyim yok"},
            {"item_id": "chief_complaint", "value": "burnu akmıyor", "quote": "burnu akiyo"},
        ],
        "yellow_review_candidates": [],
    }
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(json.dumps(out, ensure_ascii=False))
    )
    body = {
        "session_id": "s-1",
        "text": "babam şeker hastası. burnu akiyo. Şimdi bişeyim yok.",
        "department": "dahiliye",
        "catalogue": [c.model_dump() for c in DAHILIYE],
        "ai_processing_cross_border": True,
    }
    resp = client.post("/internal/extract", json=body, headers=AUTH)
    assert [(f["item_id"], f["value"]) for f in resp.json()["facts"]] == [("chief_complaint", "burnu akıyor")]
    metrics = client.get("/metrics").text
    assert 'onvizit_inference_extraction_dropped_total{reason="other_person"} 1.0' in metrics
    assert 'onvizit_inference_extraction_dropped_total{reason="no_without_item_term"} 1.0' in metrics
    assert 'onvizit_inference_extraction_replaced_total{reason="free_text_rewrite"} 1.0' in metrics
    assert "babam" not in metrics and "akiyo" not in metrics


# --- R2-M2 (round 2): an "unknown" needs the item term like a "no" ------------------------------

ALLERGY_REPLY = "bilmiyorum alerji. yok galiba"
NOT_ASKED = ["chronic_illness", "diabetes", "hypertension", "previous_surgery", "urination_change"]
DAHILIYE_R2 = [
    *DAHILIYE,
    yn("urination_change", "İdrarda değişiklik"),
    CatalogueItem(
        item_id="blood_group",
        label_tr="Kan grubu",
        kind="single_choice",
        options=[Option(code="a_pos", text_tr="A Rh+"), Option(code="unknown", text_tr="Bilmiyorum")],
    ),
]


def test_one_bilmiyorum_does_not_fill_unrelated_items_as_unknown():
    """The live reply to the allergy question filled six items "Bilmiyorum" from one span."""
    facts = [(i, "unknown", "bilmiyorum") for i in [*NOT_ASKED, "blood_group"]]
    v = run(facts, DAHILIYE_R2, ALLERGY_REPLY, "dahiliye")
    assert v.facts == [] and v.dropped == {"unknown_without_item_term": 6}


def test_an_unknown_that_names_its_item_survives():
    v = run([("allergies", "unknown", "bilmiyorum alerji")], DAHILIYE_R2, ALLERGY_REPLY, "dahiliye")
    assert kept(v) == {"allergies": "unknown"} and v.dropped == {}


def test_the_item_term_must_be_in_the_uncertain_clause():
    quote = "şekerim var, tansiyon yok. ameliyat bilmiyorum"
    v = run([("diabetes", "unknown", quote)], DAHILIYE_R2, quote + ". iyiyim", "dahiliye")
    assert v.facts == [] and v.dropped == {"unknown_without_item_term": 1}


def test_one_span_backs_at_most_one_unknown():
    quote = "şeker tansiyon bilmiyorum"
    facts = [("diabetes", "unknown", quote), ("hypertension", "unknown", quote)]
    v = run(facts, DAHILIYE_R2, quote + ". başka yok", "dahiliye")
    assert kept(v) == {"diabetes": "unknown"}
    assert v.dropped == {"unknown_span_shared": 1}


def test_a_red_flag_is_never_unknown_from_text():
    quote = "konuşmam bozuldu mu bilmiyorum"
    v = run([("sudden_speech_difficulty", "unknown", quote)], NOROLOJI, quote + ". başım dönüyor")
    assert v.facts == [] and v.dropped == {"red_flag_unknown": 1}


# ---------------------------------------------------------------- live simulation round 3 (M1, m3)

BLOOD_GROUP = CatalogueItem(
    item_id="blood_group",
    label_tr="Kan grubu",
    kind="single_choice",
    options=[
        Option(code="a_rh_pozitif", text_tr="A Rh pozitif"),
        Option(code="bilmiyorum", text_tr="Bilmiyorum"),
    ],
)
HEIGHT = CatalogueItem(
    item_id="height_cm", label_tr="Boy (beyan)", kind="number", unit=Unit(code="cm", text_tr="santimetre")
)
WEIGHT = CatalogueItem(
    item_id="weight_kg", label_tr="Kilo (beyan)", kind="number", unit=Unit(code="kg", text_tr="kilogram")
)
HISTORY = [*DAHILIYE, BLOOD_GROUP, HEIGHT, WEIGHT]


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("tansiyon hapi. adini bilmeyrum dedim. beyaz kucuk bi hap sabahlari", "adini bilmeyrum dedim"),
        ("alerji yok bilmemek", "bilmemek"),
    ],
)
def test_a_bilmiyorum_option_needs_its_item_term(text, quote):
    """Sim review r3 M1: the "Bilmiyorum" option of the blood group is an "unknown" for the guards."""
    v = run([("blood_group", "bilmiyorum", quote)], HISTORY, text, "dahiliye")
    assert v.facts == [] and v.dropped == {"unknown_without_item_term": 1}


def test_a_bilmiyorum_option_with_its_term_survives():
    text = "kan grubumu bilmiyorum"
    v = run([("blood_group", "bilmiyorum", text)], HISTORY, text, "dahiliye")
    assert kept(v) == {"blood_group": "bilmiyorum"}


def test_the_centimetres_of_a_height_are_never_a_weight():
    """Sim review r3 M1: "bir yetmiş beş" to the height question gave "Kilo (beyan): 75 kilogram"."""
    v = run([("weight_kg", 75, "yetmiş beş")], HISTORY, "bir yetmiş beş", "dahiliye")
    assert v.facts == [] and v.dropped == {"number_in_height": 1}
    v = run([("weight_kg", 75, "bi 75 kilo")], HISTORY, "boyum bir yetmiş, bi 75 kilo", "dahiliye")
    assert kept(v) == {"weight_kg": 75}


def test_a_medicine_list_keeps_the_drugs_of_every_clause():
    """Sim review r3 m3: "aspirin, ağrı kesici" was stored and metformin lost."""
    text = "her gün aspirin bi de ağrı kesici içiyorum, şeker hastasıyım metformin kullanıyom"
    v = run(
        [("medicine_list", "aspirin, ağrı kesici", "her gün aspirin bi de ağrı kesici içiyorum")],
        HISTORY,
        text,
        "dahiliye",
    )
    [fact] = v.facts
    assert "metformin" in fact["value"] and fact["value"].startswith("aspirin, ağrı kesici")
    assert len(fact["spans"]) == 2 and text[fact["spans"][1]["start"] : fact["spans"][1]["end"]].endswith(
        "metformin kullanıyom"
    )
    assert v.replaced == {"medicine_clauses_added": 1}


def test_someone_elses_medicine_is_not_added():
    text = "aspirin içiyorum. babam insülin kullanıyor"
    v = run([("medicine_list", "aspirin", "aspirin içiyorum")], HISTORY, text, "dahiliye")
    assert kept(v) == {"medicine_list": "aspirin"}


# ---------------------------------------------------------------- live simulation round 5 (R5-M4, R5-m12)

PAIN_SITES = CatalogueItem(
    item_id="pain_sites",
    label_tr="Ağrının yeri",
    kind="multi_choice",
    options=[
        Option(code="bas", text_tr="Baş"),
        Option(code="karin", text_tr="Karın"),
        Option(code="bel", text_tr="Bel"),
    ],
)
R5 = [*HISTORY, PAIN_SITES]


@pytest.mark.parametrize(
    ("text", "quote", "value"),
    [
        ("evet dedim ya! altı kilo vermek, iki ayda", "altı kilo vermek", 6),  # sim r5 R5-M4 (P7)
        ("evet dedim ya! altı kilo vermek, iki ayda", "altı kilo", 6),
        ("son iki ayda 6 kilo verdim", "6 kilo verdim", 6),
        ("zayıfladım 8 kilo", "8 kilo", 8),
        ("5 kilo gitti iki ayda", "5 kilo gitti", 5),
        ("kilom 10 kilo düştü", "10 kilo düştü", 10),
        ("4 kilo kaybettim", "4 kilo", 4),
        ("3 kilo aldım son ayda", "3 kilo aldım", 3),
    ],
)
def test_a_weight_change_is_never_the_body_weight(text, quote, value):
    """Sim review r5 R5-M4: "altı kilo vermek" was offered as "Kilo (beyan): 6 kilogram"."""
    v = run([("weight_kg", value, quote)], R5, text, "dahiliye")
    assert v.facts == [] and v.dropped == {"weight_change_not_weight": 1}


@pytest.mark.parametrize(
    ("text", "quote", "value"),
    [
        ("75 kilo", "75 kilo", 75),
        ("kilom 82, son ayda 3 kilo verdim", "kilom 82", 82),
        ("boyum bir yetmiş, bi 75 kilo", "bi 75 kilo", 75),
    ],
)
def test_a_stated_weight_survives_the_weight_change_guard(text, quote, value):
    v = run([("weight_kg", value, quote)], R5, text, "dahiliye")
    assert kept(v) == {"weight_kg": value}


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("başım dönüyo", "başım dönüyo"),  # sim r5 R5-m12 (P6)
        ("sabahtan beri başım dönüyor, midem bulanıyor", "başım dönüyor"),
        ("başım dönüyo karnım ağrıyo", "başım dönüyo"),
    ],
)
def test_dizziness_is_never_a_head_pain_site(text, quote):
    """Sim review r5 R5-m12: "başım dönüyo" gave ``pain_sites`` "Baş" through the model lane."""
    v = run([("pain_sites", "bas", quote)], R5, text, "dahiliye")
    assert v.facts == [] and v.dropped == {"dizziness_not_head_pain": 1}


def test_dizziness_drops_only_the_head_from_several_sites():
    text = "başım dönüyo karnım ağrıyo"
    v = run([("pain_sites", "bas,karin", text)], R5, text, "dahiliye")
    assert kept(v) == {"pain_sites": ["karin"]}
    assert v.facts[0]["value_tr"] == "Karın"


@pytest.mark.parametrize(
    "text", ["başım ağrıyor", "başım dönüyor ve ağrıyor", "başım dönüyo, başım da ağrıyo"]
)
def test_a_head_pain_with_dizziness_keeps_its_site(text):
    v = run([("pain_sites", "bas", text)], R5, text, "dahiliye")
    assert kept(v) == {"pain_sites": ["bas"]}


# --- live bug 2026-12-12: a generic symptom word never fills a site item ------------------------


def test_a_vague_pain_never_fills_a_site_item():
    items = [*DAHILIYE, yn("headache_present", "Baş ağrısı")]
    facts = [
        ("abdominal_pain", "yes", "ağrım var"),
        ("headache_present", "yes", "ağrım var"),
        ("pain_present", "yes", "ağrım var"),
    ]
    v = run(facts, items, "ağrım var", department="dahiliye")
    assert kept(v) == {"pain_present": "yes"}
    assert sum(v.dropped.values()) == 2  # the support guard or the site guard, whichever runs first


def test_a_named_site_still_fills_its_item():
    v = run([("abdominal_pain", "yes", "karnım ağrıyor")], DAHILIYE, "karnım ağrıyor", department="dahiliye")
    assert kept(v) == {"abdominal_pain": "yes"}


# Site test 2026-12-22, finding 3: blood in the sputum told in a dahiliye complaint. The model read the
# signed red flag "Öksürükle kan gelmesi" and the guard dropped it (``yes_without_item_term``,
# ``value_unsupported``): the story stayed GREEN and the question was never asked.
COUGH = [
    CHIEF,
    yn("cough_present", "Öksürük"),
    yn("coughing_blood", "Öksürükle kan gelmesi", red_flag=True),
]


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("Üç gündür öksürüyorum, balgamımda kan var.", "balgamımda kan var"),
        ("Bir haftadır balgamda kan görüyorum.", "balgamda kan görüyorum"),
        ("Kanlı balgam çıkarıyorum.", "Kanlı balgam çıkarıyorum."),
        ("Öksürünce kan geliyor.", "Öksürünce kan geliyor."),
        ("Sabahları kan tükürüyorum.", "kan tükürüyorum"),
    ],
)
def test_coughing_blood_told_in_the_readers_words_is_kept_as_a_told_yes(text: str, quote: str) -> None:
    v = run([("coughing_blood", "yes", quote)], COUGH, text, department="dahiliye")
    assert kept(v) == {"coughing_blood": "yes"}, v.dropped
    assert v.facts[0]["confirm_explicitly"] is True  # a told red flag: always checked with the patient


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("Balgamımda kan yok.", "Balgamımda kan yok."),
        ("Kan şekerim yüksek, balgam da var.", "Kan şekerim yüksek"),
    ],
)
def test_no_coughing_blood_from_a_denial_or_other_blood(text: str, quote: str) -> None:
    v = run([("coughing_blood", "yes", quote)], COUGH, text, department="dahiliye")
    assert "coughing_blood" not in kept(v), kept(v)
