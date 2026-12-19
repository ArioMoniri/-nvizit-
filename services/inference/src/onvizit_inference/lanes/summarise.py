"""Summary lane: patient-view Turkish readback built only from confirmed facts.

The model writes sentences, each citing the fact ids it is based on. A validator rejects the whole
output when a sentence cites an unknown fact, introduces a number that is not in its cited facts
(digits and Turkish number words compare by value), a clinical term found in none of the summary's
facts, uses diagnosis/treatment/assessment wording, or addresses the patient with "sen".
On rejection, timeout, missing consent or a cold GPU, a deterministic template built from the same
facts is returned instead.
"""

from __future__ import annotations

import json
import re
from typing import Any

from onvizit_protocols import to_spoken_tr
from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.model import LlmError, parse_json_object
from onvizit_inference.pii import tr_lower
from onvizit_inference.prompts import Prompt, load_prompt

MAX_SENTENCE = 240

# Diagnosis, treatment, prognosis and severity-assessment wording that must never reach the patient view.
FORBIDDEN = (
    r"tanı",
    r"teşhis",
    r"hastalığınız",
    r"hastalığınızın",
    r"tedavi",
    r"reçete",
    r"ilaç\s+al",
    r"ilacınızı",
    r"doz",
    r"ameliyat",
    r"kanser",
    r"tümör",
    r"kalp\s+krizi",
    r"enfarktüs",
    r"inme",
    r"felç",
    r"migren",
    r"enfeksiyon",
    r"zatürre",
    r"pnömoni",
    r"astım",
    r"koah",
    r"diyabet",
    r"şeker\s+hastası",
    r"hipertansiyon",
    r"emboli",
    r"kırık",
    r"muhtemelen",
    r"büyük\s+olasılıkla",
    r"olası",
    r"şüphe",
    r"ciddi",
    r"önemsiz",
    r"endişe\s+etmeyin",
    r"merak\s+etmeyin",
    r"acil",
    r"tehlikeli",
    r"geçecektir",
    r"iyileşeceksiniz",
    r"önerilir",
    r"öneririz",
    r"yapmalısınız",
    r"kullanmalısınız",
)
_FORBIDDEN_RE = re.compile(r"(?<![a-zçğıöşü])(?:" + "|".join(FORBIDDEN) + r")", re.IGNORECASE)
_SEN_FORM = re.compile(r"(?<![a-zçğıöşü])(?:sen|senin|sana|seni|sende|senden|seninle)(?![a-zçğıöşü])")
# Clinical vocabulary: if any of these stems appears in a sentence, it must appear in the cited facts.
CLINICAL_STEMS = (
    "ağrı",
    "ateş",
    "öksür",
    "balgam",
    "nefes",
    "bulantı",
    "kusma",
    "baş dön",
    "çarpıntı",
    "şişlik",
    "ishal",
    "kabız",
    "halsiz",
    "yorgun",
    "uyuşma",
    "karıncalan",
    "bayıl",
    "kanama",
    "döküntü",
    "kaşıntı",
    "kilo",
    "terleme",
    "titreme",
    "görme",
    "konuşma",
    "yutma",
    "idrar",
    "tansiyon",
    "nabız",
    "şeker",
    "ilaç",
    "alerji",
    "sigara",
    "alkol",
    "ameliyat",
    "hamile",
    "gebelik",
    "boğaz",
    "göğüs",
    "karın",
    "boyun",
    "dizim",
    "dizler",
    "omuz",
    "kalça",
    "bilek",
    "sırt",
    "eklem",
)
_STEM_RES = tuple((stem, re.compile(rf"(?<![a-zçğıöşü]){re.escape(stem)}")) for stem in CLINICAL_STEMS)
_NUMBER_WORDS = frozenset(
    "sıfır bir iki üç dört beş altı yedi sekiz dokuz on yirmi otuz kırk elli altmış yetmiş seksen doksan "
    "yüz bin milyon buçuk virgül".split()
)
_WORD = re.compile(r"[a-zçğıöşüâîû0-9]+")


def _number_runs(text: str) -> list[str]:
    """Numbers said in ``text`` as normalised word runs: digits and number words compare equal
    ("2 gün" ~ "iki gün", "38,5" ~ "otuz sekiz buçuk", "21" ~ "yirmi bir" but not "yirmi")."""
    spoken = tr_lower(to_spoken_tr(text)).replace("virgül beş", "buçuk")
    runs: list[str] = []
    current: list[str] = []
    for word in [*_WORD.findall(spoken), ""]:
        if word in _NUMBER_WORDS:
            current.append(word)
            continue
        # A lone "bir" is the article ("bir ağrı"), not the number one.
        if current and current != ["bir"]:
            runs.append(" ".join(current))
        current = []
    return runs


class SummaryFact(BaseModel):
    item_id: str = Field(min_length=1, max_length=128)
    label_tr: str = Field(max_length=200)
    value_tr: str = Field(max_length=400)


class SummariseRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    facts: list[SummaryFact] = Field(max_length=200)
    department: str | None = None
    ai_processing_cross_border: bool = False


def summary_schema(item_ids: list[str], max_sentences: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "sentences": {
                "type": "array",
                "maxItems": max_sentences,
                "items": {
                    "type": "object",
                    "properties": {
                        "item_ids": {
                            "type": "array",
                            "minItems": 1,
                            "items": {"type": "string", "enum": item_ids},
                        },
                        "text": {"type": "string", "minLength": 1, "maxLength": MAX_SENTENCE},
                    },
                    "required": ["item_ids", "text"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["sentences"],
        "additionalProperties": False,
    }


def template_summary(facts: list[SummaryFact]) -> str:
    """Deterministic, validator-safe readback built only from the confirmed facts."""
    if not facts:
        return "Henüz onayladığınız bir bilgi yok."
    lines = ["Bize verdiğiniz bilgileri sırayla okuyoruz."]
    for f in facts:
        label = f.label_tr.strip().rstrip(".:") or "Bilgi"
        value = f.value_tr.strip().rstrip(".")
        lines.append(f"{label}: {value}.")
    lines.append("Lütfen bu bilgilerin doğru olup olmadığını kontrol ediniz.")
    return " ".join(lines)


def validate_sentences(raw: Any, facts: list[SummaryFact]) -> list[str]:
    """Returns violation codes; an empty list means the output may be shown to the patient."""
    if not isinstance(raw, list) or not raw:
        return ["no_sentences"]
    by_id = {f.item_id: f for f in facts}
    all_terms = tr_lower(" ".join(f"{f.label_tr} {f.value_tr}" for f in facts))
    violations: list[str] = []
    for sentence in raw:
        if not isinstance(sentence, dict):
            violations.append("bad_sentence")
            continue
        ids = sentence.get("item_ids")
        text = sentence.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_SENTENCE:
            violations.append("bad_text")
            continue
        if not isinstance(ids, list) or not ids or any(i not in by_id for i in ids):
            violations.append("unknown_fact")
            continue
        low = tr_lower(text)
        # Numbers must come from the sentence's own facts; clinical terms from any fact of the summary
        # ("Ağrınız 3 gündür." citing the duration is grounded by the main complaint "boğaz ağrısı").
        cited = " ".join(f"{by_id[i].label_tr} {by_id[i].value_tr}" for i in ids)
        if _FORBIDDEN_RE.search(low):
            violations.append("forbidden_wording")
        if _SEN_FORM.search(low):
            violations.append("informal_address")
        grounded_numbers = set(_number_runs(cited))
        if any(run not in grounded_numbers for run in _number_runs(text)):
            violations.append("ungrounded_number")
        for stem, pattern in _STEM_RES:
            if pattern.search(low) and stem not in all_terms:
                violations.append("ungrounded_term")
                break
    return violations


async def summarise(deps: LaneDeps, req: SummariseRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("summary")
    input_obj = {"facts": [f.model_dump() for f in req.facts]}
    template = template_summary(req.facts)

    def done(text: str, source: str, outcome: str, valid: bool, resolved: Any = None) -> LaneOutcome:
        body = {"readback_text_tr": text, "source": source}
        if source == "template":
            body["degraded"] = outcome in {"degraded", "no_consent", "disabled", "timeout", "error"}
        return finish(
            deps,
            lane="summary",
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj=input_obj,
            output_obj=body,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={**body, "run_id": run_id},
        )

    if not req.facts:
        return done(template, "template", "short_circuit", True)
    if not req.ai_processing_cross_border:
        return done(template, "template", "no_consent", True)
    cfg = await deps.registry.lane("summary")
    if not cfg.enabled:
        return done(template, "template", "disabled", True)
    resolved = await deps.registry.resolve("summary")
    if resolved is None:
        return done(template, "template", "degraded", True)
    ids = list(dict.fromkeys(f.item_id for f in req.facts))
    user = {"onayli_bilgiler": [f.model_dump() for f in req.facts]}
    messages = [
        {"role": "system", "content": prompt.text},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    try:
        result = await deps.llm.chat(
            resolved,
            messages,
            structured={"json": summary_schema(ids, len(ids) + 2)},
            max_tokens=900,
        )
    except LlmError as exc:
        return done(template, "template", "timeout" if exc.code == "timeout" else "error", True, resolved)
    parsed = parse_json_object(result.text)
    sentences = parsed.get("sentences") if parsed else None
    violations = validate_sentences(sentences, req.facts)
    if violations:
        return done(template, "template", "invalid", False, resolved)
    text = " ".join(s["text"].strip() for s in sentences or [])
    return done(text, "llm", "ok", True, resolved)
