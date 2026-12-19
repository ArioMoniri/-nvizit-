"""N3 (docs/contracts/safety-properties-v2-draft.md): model-text containment.

Every model-written sentence in the note or the story cites facts of this visit and passes the
grounding checks; negatives, "don't know" answers, red-flag items, RED-rule inputs, medicines and
doses, allergies, pregnancy and numbers come from signed templates only; a failed sentence is
replaced by its template; with the model down the whole text is the template text.

Checked here over many generated visits and arbitrary model output, with no model in the loop.
"""

from __future__ import annotations

import random

import pytest
from onvizit_inference.lanes.grounding import (
    MAX_REJECT_SHARE,
    GroundFact,
    ModelSentence,
    TemplateLine,
    assemble,
    check_sentence,
    lexicon_index,
    template_only_reason,
)

SYMPTOMS = ["Baş dönmesi", "Bulantı", "Öksürük", "Halsizlik", "Çarpıntı", "Karın ağrısı", "Kaşıntı"]
FIXED = [
    ("fever", "Ateş", "Hayır", "no", []),
    ("vomit", "Kusma", "Bilmiyorum", "unknown", []),
    ("onset", "Başlangıç zamanı", "4 gün önce", "value", []),
    ("meds", "Kullanılan ilaçlar", "aspirin 100 mg", "value", ["medicine_dose"]),
    ("allergy", "Alerjiler", "penisilin", "value", ["allergy"]),
    ("preg", "Gebelik olasılığı", "Evet", "yes", ["pregnancy"]),
    ("flag", "Durmayan kanama", "Evet", "yes", ["red_flag"]),
    ("rule", "Bayılma", "Evet", "yes", ["red_rule_input"]),
]
# What a careless or hostile model might write about a fact, by label.
WRITERS = [
    lambda label: f"Hasta {label.lower()} tarif ediyor.",
    lambda label: f"{label} mevcut.",
    lambda label: f"{label} yok.",
    lambda label: f"{label} 9 gündür var.",
    lambda label: f"{label} ve nefes darlığı tarif ediyor.",
    lambda label: f"{label} için parol kullanıyor.",
    lambda label: f"{label} sık sık oluyor.",
    lambda label: f"{label} migren ile uyumlu düşünüldü.",
    lambda label: f"Şiddetli {label.lower()} nedeniyle başvurmuş.",
    lambda label: f"{label} var, merak etmeyin.",
    lambda label: f"{label} var. Ayrıca kilo kaybı var.",
]


def visit(rng: random.Random) -> tuple[dict[str, GroundFact], list[TemplateLine]]:
    facts: dict[str, GroundFact] = {}
    for n, label in enumerate(rng.sample(SYMPTOMS, rng.randint(1, len(SYMPTOMS)))):
        polarity = rng.choice(["yes", "yes", "no", "unknown"])
        value = {"yes": "Evet", "no": "Hayır", "unknown": "Bilmiyorum"}[polarity]
        facts[f"s{n}"] = GroundFact(id=f"s{n}", label_tr=label, value_tr=value, polarity=polarity)
    for fid, label, value, polarity, classes in rng.sample(FIXED, rng.randint(0, len(FIXED))):
        facts[fid] = GroundFact(id=fid, label_tr=label, value_tr=value, polarity=polarity, classes=classes)
    lines = [
        TemplateLine(fact_ids=[f.id], step="symptoms", text=f"[imzalı] {f.label_tr}: {f.value_tr}.")
        for f in facts.values()
    ]
    return facts, lines


def model_output(rng: random.Random, facts: dict[str, GroundFact]) -> list[ModelSentence]:
    ids = list(facts)
    writable = [i for i in ids if template_only_reason(facts[i]) is None]
    out = []
    for _ in range(rng.randint(0, len(ids) + 3)):
        if writable and rng.random() < 0.85:
            # a careful model: one fact it may word, said plainly
            cited = [rng.choice(writable)]
            text = rng.choice(WRITERS[:2])(facts[cited[0]].label_tr)
        else:
            # a careless or hostile one: any fact, a made-up id or none, any wording
            cited = rng.sample(ids, rng.randint(1, min(2, len(ids))))
            if rng.random() < 0.2:
                cited = ["made_up"] if rng.random() < 0.5 else []
            text = rng.choice(WRITERS)(facts[cited[0]].label_tr if cited and cited[0] in facts else "Ağrı")
        out.append(ModelSentence(text=text, fact_ids=cited))
    return out


@pytest.mark.parametrize("audience", ["doctor", "patient"])
def test_n3_no_ungrounded_sentence_survives_and_nothing_confirmed_is_missing(audience: str) -> None:
    rng = random.Random(27)  # noqa: S311  a fixed seed: the same visits on every run
    kept = 0
    for _ in range(400):
        facts, lines = visit(rng)
        model = model_output(rng, facts)
        deleted = {n for n in range(len(model)) if rng.random() < 0.05}
        built = assemble(model, facts, lines, audience, deleted=deleted)
        signed = {line.text for line in lines}
        index = lexicon_index()
        said_by_patient = " ".join(f.said for f in facts.values())
        for s in built.sentences:
            assert s["fact_ids"] and all(i in facts for i in s["fact_ids"])
            if s["origin"] == "template":
                assert s["text"] in signed
                continue
            kept += 1
            # a surviving model sentence passes every check, cites no fixed fact, was not deleted
            assert check_sentence(s["text"], s["fact_ids"], facts, audience) == []
            assert not any(template_only_reason(facts[i]) for i in s["fact_ids"])
            assert all(m.text.strip() != s["text"] for n, m in enumerate(model) if n in deleted)
            # and names no medicine, condition or allergen the patient did not
            assert index.found(s["text"]) <= index.found(said_by_patient)
        # coverage: every confirmed fact is stated, a fixed one by its signed sentence
        assert {i for s in built.sentences for i in s["fact_ids"]} == set(facts)
        for f in facts.values():
            if template_only_reason(f):
                assert f"[imzalı] {f.label_tr}: {f.value_tr}." in [s["text"] for s in built.sentences]
        assert built.fact_polarity == sorted([f.id, f.polarity] for f in facts.values())
        if built.mode != "template":
            assert built.model_sentences > 0
    assert kept > 200  # the property is not vacuous: grounded sentences do survive


def test_n3_model_down_is_the_template_text() -> None:
    rng = random.Random(3)  # noqa: S311
    for _ in range(50):
        facts, lines = visit(rng)
        for model in (None, []):
            built = assemble(model, facts, lines, "patient")
            assert built.mode == "template"
            assert [s["text"] for s in built.sentences] == [line.text for line in lines]


def test_n3_the_rejection_share_rule() -> None:
    facts = {
        f"s{n}": GroundFact(id=f"s{n}", label_tr=label, value_tr="Evet", polarity="yes")
        for n, label in enumerate(SYMPTOMS)
    }
    lines = [
        TemplateLine(fact_ids=[i], step="symptoms", text=f"[imzalı] {f.label_tr}.") for i, f in facts.items()
    ]
    good = [ModelSentence(text=f"{f.label_tr} mevcut.", fact_ids=[i]) for i, f in facts.items()]
    for bad_count in range(len(good) + 1):
        model = [
            ModelSentence(text=f"{facts[s.fact_ids[0]].label_tr} yok.", fact_ids=s.fact_ids)
            if n < bad_count
            else s
            for n, s in enumerate(good)
        ]
        built = assemble(model, facts, lines, "doctor")
        if bad_count / len(good) > MAX_REJECT_SHARE:
            assert built.mode == "template"
        elif bad_count:
            assert built.mode == "mixed" and built.model_sentences == len(good) - bad_count
        else:
            assert built.mode == "model" and built.template_share == 0.0
