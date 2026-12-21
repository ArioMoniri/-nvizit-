"""Sample pre-visit output (Kadın Hastalıkları ve Doğum) built with the product's own builder.

Synthetic patient; no real person. Usage: python make_sample.py <repo root> <out dir>"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

from onvizit_api import previsit_output
from onvizit_api.model_text import KINDS, for_record, local_template
from onvizit_protocols import PackRegistry, previsit
from onvizit_protocols.form_maps import FormMapRegistry

ROOT, OUT = Path(sys.argv[1]), Path(sys.argv[2])
DAY = dt.date(2026, 12, 21)
WRITTEN = dt.datetime(2026, 12, 21, 9, 42, 5, tzinfo=dt.UTC)
APPROVED = dt.datetime(2026, 12, 21, 9, 41, 50, tzinfo=dt.UTC)
IDENTIFIERS = ["Deneme Hasta-002", "P-000002"]
HEADER = {
    "name": "Deneme Hasta",
    "age": "29",
    "sex": "Kadın",
    "department": "Kadın Hastalıkları ve Doğum",
    "doctor": "Uzm. Dr. (örnek)",
    "appointment_time": "10:15",
}
ANSWERS = {
    "chief_complaint": (
        "İki gündür kasıklarımda kramp gibi ağrı var, "
        "dün akşamdan beri de hafif lekelenme şeklinde kanamam oldu"
    ),
    "onset": "few_days",
    "onset_amount": 2,
    "onset_unit": "gun",
    "severity": 4,
    "age_years": 29,
    "sex": "kadin",
    "pregnancy": "yes",
    "pregnancy_confirmed": "yes",
    "gestation_weeks": 9,
    "lmp_days_ago": 63,
    "gravida": 2,
    "parite": 1,
    "abortus": 0,
    "dc_count": 1,
    "ectopic_count": 0,
    "living_children": 1,
    "blood_group": "a_rh_negatif",
    "father_blood_group": "b_rh_pozitif",
    "anti_d_received": "yes",
    "preg_vaginal_bleeding": "yes",
    "severe_bleeding": "no",
    "preg_severe_abdominal_pain": "no",
    "preg_fluid_leak": "no",
    "obs_severe_headache_vision": "no",
    "obs_upper_abdominal_pain": "no",
    "obs_sudden_swelling": "no",
    "obs_previous_caesarean": "yes",
    "pain_present": "yes",
    "pain_score": 4,
    "pain_frequency": "aralikli",
    "pain_sites": ["alt_karin"],
    "pain_qualities": ["kunt", "sikistirici"],
    "allergies": "yes",
    "allergy_list": "penisilin (kaşıntı ve kızarıklık)",
    "current_medicines": "yes",
    "medicine_list": "folik asit 400 mcg günde 1 tablet",
    "on_blood_thinner": "no",
    "chronic_illness": "no",
    "diabetes": "no",
    "hypertension": "no",
    "previous_surgery": "yes",
    "surgery_list": "sezaryen, 2023",
    "family_history": ["diabetes"],
    "family_history_detail": "annemde şeker hastalığı",
    "fall_risk": ["hicbiri"],
    "smoking": "never",
    "alcohol_use": "hic",
    "height_cm": 165,
    "weight_kg": 62,
}
OTHER: dict[str, str] = {}

# The side question asked during the interview (topic "doctor"): the booth's reply is guidance to the
# doctor only, never medical advice (owner decisions 98, 99).
SIDE = [
    {
        "item_id": "preg_vaginal_bleeding",
        "topic": "doctor",
        "question": "Bu kanama bebeğe zarar verir mi?",
        "reply": None,  # filled from the signed line below
        "source": "signed",
        "at": "2026-12-21T09:36:12+00:00",
        "validator": "side-reply-guard.v1",
    }
]
QUESTIONS = [
    {"source": "side", "text": "Bu kanama bebeğe zarar verir mi?", "at": "2026-12-21T09:36:12+00:00"},
    {
        "source": "closing",
        "text": "Ultrason ne zaman yapılacak?\nFolik asidi ne kadar süre kullanmam gerekiyor?",
        "at": "2026-12-21T09:41:20+00:00",
    },
]
FOLLOWUPS = [
    {
        "id": "fu-1",
        "text": "Kanamanın rengi ve miktarı nasıl, günde kaç ped değiştiriyorsunuz?",
        "text_sha256": None,
        "fact_ids": ["preg_vaginal_bleeding", "severe_bleeding"],
        "answer": "Kahverengi, lekelenme gibi; ped değiştirmem gerekmedi",
        "asked_at": "2026-12-21T09:37:02+00:00",
        "validator": "followup-guard.v1",
    }
]
ICD = {
    "status": "ok",
    "kind": "suggestion",
    "tables": {"icd10": "ICD-10 (kurum içe aktarımı, örnek)", "icd11": "WHO ICD-11 MMS 2026-01 (Türkçe)"},
    "council": {
        "seats": 3,
        "answered": 3,
        "quorum": 2,
        "run_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a10",
        "tally": [],
    },
    "items": [
        {
            "icd10": {"code": "O20.0", "title": "Abortus tehdidi"},
            "icd11": {
                "code": "JA40.0",
                "title": "Abortus tehdidi",
                "uri": "http://id.who.int/icd/release/11/mms/1929927516",
            },
            "mapped": True,
            "group": "symptom",
            "level": "leaf",
            "side": "",
            "fact_ids": ["chief_complaint", "preg_vaginal_bleeding", "pregnancy"],
        },
        {
            "icd10": {"code": "R10.3", "title": "Alt abdomenin diğer kısımlarına lokalize ağrı"},
            "icd11": {
                "code": "MD81.12",
                "title": "Alt abdomenin diğer kısımlarına lokalize ağrı",
                "uri": "http://id.who.int/icd/release/11/mms/2047598004",
            },
            "mapped": True,
            "group": "symptom",
            "level": "leaf",
            "side": "",
            "fact_ids": ["chief_complaint", "pain_sites"],
        },
    ],
}


def main() -> None:
    import hashlib

    import yaml

    pack = PackRegistry.load(ROOT / "content" / "packs").pack("kadin_dogum")
    field_map = FormMapRegistry.load(ROOT / "content" / "forms").select("kadin_dogum")
    lines = {
        p["id"]: p.get("text_tr")
        for p in yaml.safe_load((ROOT / "content/phrases/ui_phrases_tr.yaml").read_text())["phrases"]
    }
    SIDE[0]["reply"] = lines["side_reply_1"]
    FOLLOWUPS[0]["text_sha256"] = hashlib.sha256(FOLLOWUPS[0]["text"].encode()).hexdigest()
    answers = {
        item: {"value": value, "source": "answer", "evidence": [{"kind": "answer", "ref": f"event:{n}"}]}
        for n, (item, value) in enumerate(ANSWERS.items(), start=1)
    }
    for item, text in OTHER.items():
        answers[item]["evidence"].append({"kind": "note", "ref": text})
    # Told in her own story and confirmed by a question: status told_confirmed.
    answers["family_history"]["source"] = "narrative"
    # Told in the story but not yet confirmed: "Hastanın anlattığı, doğrulanmamış bilgiler".
    told = {"gyn_last_smear_years": 2}
    # Skipped by the patient ("Atla") and one the plan never reached: "Yanıtlanmayan sorular".
    skipped = ["high_cholesterol"]
    active = [*answers, "gyn_last_smear_years", "high_cholesterol", "preg_reduced_movements"]
    sheets = previsit.sheets(pack, answers, active=active, skipped=skipped, told=told)
    texts = {k: for_record(k, local_template(k, getattr(sheets, k), IDENTIFIERS), IDENTIFIERS) for k in KINDS}
    out = previsit_output.build(
        pack=pack,
        field_map=field_map,
        answers=answers,
        sheets=sheets,
        texts=texts,
        visit_date=DAY,
        written_at=WRITTEN,
        page_header=HEADER,
        requested_department="kadin_dogum",
        approved_at=APPROVED,
        followups=FOLLOWUPS,
        side_replies=SIDE,
        patient_questions=QUESTIONS,
        icd_suggestions=ICD,
        identifiers=IDENTIFIERS,
    )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "onvizit-sample-kadin-dogum.json").write_text(
        json.dumps(out.content, ensure_ascii=False, indent=2) + "\n"
    )
    (OUT / "onvizit-sample-kadin-dogum.html").write_text(out.html)
    (OUT / "onvizit-sample-kadin-dogum.story.txt").write_text(out.patient_story + "\n")
    print("red", out.red, "unmapped", out.unmapped, "sha", out.content_sha256)


main()
