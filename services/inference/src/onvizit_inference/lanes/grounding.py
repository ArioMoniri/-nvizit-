"""Grounding: model-written sentences may only restate what the patient confirmed.

Shared by the doctor-note lane (``note.py``) and the patient-story lane (``story_text.py``), and the
home of the word lists the summary lane already used. Nothing here calls a model.

The model returns sentences that each cite the fact ids they state. :func:`check_sentence` runs the
deterministic checks and returns reject codes (codes only, never text):

==========================  ====================================================================
``no_citation``             the sentence cites no fact
``unknown_fact``            it cites an id that is not a confirmed fact of this visit
``too_long``                longer than the limit, or more than one sentence
``number_not_in_facts``     a number (digits or Turkish number words, by value) not in its facts
``term_not_in_facts``       a clinical word, a lexicon name (medicine, condition, allergen) or
                            any other word outside the reporting vocabulary, not in its facts
``polarity``                a "no" stated without a negation, a "don't know" without an
                            uncertainty word, or a negation over facts that hold none
``forbidden_wording``       doctor: assessment, plan or probability wording; patient: advice,
                            reassurance, prognosis, severity judgement or the "sen" form
``identifier``              a name, number, phone, address or date the scrubber removes
``diagnosis_word``          a disease or diagnosis word the cited facts do not hold
``modifier_not_in_facts``   a frequency, intensity, certainty, time-order or causal word the
                            cited facts do not hold
``template_only``           it cites a fact of a template-only class (below)
``judge``                   set by the caller: the judge voted the sentence down
==========================  ====================================================================

Template-only classes (:func:`template_only_reason`): any "no" or "don't know" fact, red-flag items,
RED-rule inputs, medicines with doses, allergies, pregnancy and any value with a number. A model
sentence citing one is replaced unconditionally by the signed template sentence.

:func:`assemble` builds the final text: a rejected sentence is replaced by the template sentences of
the facts it cited; every confirmed fact no surviving sentence states gets its template sentence
(coverage: nothing the patient confirmed is missing); above :data:`MAX_REJECT_SHARE` rejected
sentences, or with no model output at all, the whole text is the template text. Ungrounded content
is dropped, never repaired and never invented.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

from onvizit_protocols import to_spoken_tr
from onvizit_protocols.answer_support import fold
from onvizit_protocols.story import sentence_record
from pydantic import BaseModel, ConfigDict, Field

from onvizit_inference.lanes.polarity import has_negation, has_uncertainty
from onvizit_inference.pii import scrub, tr_lower

Audience = Literal["doctor", "patient"]
Polarity = Literal["yes", "no", "unknown", "value"]
FactClass = Literal["red_flag", "red_rule_input", "medicine_dose", "allergy", "pregnancy"]

MAX_SENTENCE = 240
#: Above this share of rejected model sentences the whole text is the template text.
MAX_REJECT_SHARE = 0.30
REJECT_CODES = (
    "no_citation",
    "unknown_fact",
    "too_long",
    "number_not_in_facts",
    "term_not_in_facts",
    "polarity",
    "forbidden_wording",
    "identifier",
    "diagnosis_word",
    "modifier_not_in_facts",
    "template_only",
    "judge",
)

_L = "a-zçğıöşüâîû"
_START = rf"(?<![{_L}])"


def _any(patterns: Iterable[str]) -> re.Pattern[str]:
    return re.compile(_START + "(?:" + "|".join(patterns) + ")", re.IGNORECASE)


# ---- wording that never reaches the patient's text (advice, reassurance, prognosis, judgement)
ADVICE = (
    r"ilaç\s+al",
    r"ilacınızı",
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
# ---- disease, diagnosis and treatment words: only when the cited facts hold them (a condition the
# patient stated is a fact and may be named; nothing else names one)
DIAGNOSIS_WORDS = (
    r"tanı",
    r"teşhis",
    r"hastalığınız",
    r"hastalığınızın",
    r"tedavi",
    r"reçete",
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
)
#: The summary lane's list (patient view): both lists above.
FORBIDDEN = (*DIAGNOSIS_WORDS, *ADVICE)
_SEN_FORM = re.compile(rf"{_START}(?:sen|senin|sana|seni|sende|senden|seninle)(?![{_L}])")
_ADVICE_RE = _any(ADVICE)
# ---- wording that never reaches the doctor's note: assessment, plan, probability
ASSESSMENT = (
    r"düşünül",
    r"ön\s+tanı",
    r"ayırıcı\s+tanı",
    r"öneril",
    r"öneri(?:si|ler)?(?![a-zçğıöşü])",
    r"muhtemelen",
    r"büyük\s+olasılıkla",
    r"olası",
    r"ile\s+uyumlu",
    r"lehine",
    r"değerlendiril",
    r"planlan",
    r"tetkik",
    r"isten(?:meli|di|ecek)",
    r"şüphe",
    r"dışlan",
    r"ekarte",
    r"takip\s+edil",
    r"kontrole\s+çağ",
)
_ASSESSMENT_RE = _any(ASSESSMENT)
_DIAGNOSIS_RE = _any((*DIAGNOSIS_WORDS, rf"[{_L}]+\s+hasta(?:sı|lığı)"))

# Clinical vocabulary: a stem that appears in a sentence must appear in its cited facts.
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
_STEM_RES = tuple((stem, re.compile(_START + re.escape(stem))) for stem in CLINICAL_STEMS)

# ---- the closed list of words that change what a finding means. Each is a pattern on folded text
# (lower case, no Turkish letters); a pattern found in a sentence must be found in its cited facts.
_F = r"(?<![a-z])"
MODIFIERS: Mapping[str, tuple[str, ...]] = {
    "frequency": (
        r"sik(?:ca|lik\w*)?(?![a-z])",
        r"surekli",
        r"devamli",
        r"hep(?![a-z])",
        r"her\s+zaman",
        r"her\s+gun",
        r"her\s+gece",
        r"bazen",
        r"ara\s+sira",
        r"arada(?:\s+bir)?(?![a-z])",
        r"nadir\w*",
        r"seyrek\w*",
        r"aralikli",
        r"gunde(?![a-z])",
        r"haftada(?![a-z])",
        r"ayda(?![a-z])",
        r"yilda(?![a-z])",
        r"tekrarla\w*",
    ),
    "intensity": (
        r"cok(?![a-z])",
        r"asiri",
        r"siddetli",
        r"hafif\w*",
        r"orta\s+(?:derece|siddet)\w*",
        r"dayanilmaz",
        r"biraz",
        r"az(?![a-z])",
        r"yogun",
        r"fazla",
        r"agir(?![a-z])",
        r"belirgin",
        r"kotu\w*",
        r"artan|artiyor|artmis|artti",
        r"azalan|azaliyor|azalmis|azaldi",
    ),
    "certainty": (
        r"kesin\w*",
        r"galiba",
        r"sanirim",
        r"belki",
        r"herhalde",
        r"emin(?![a-z])",
        r"olabilir",
        r"mutlaka",
        r"muhtemel\w*",
    ),
    "time_order": (
        r"once(?![a-z])",
        r"sonra\w*",
        r"ardindan",
        r"beri(?![a-z])",
        r"giderek",
        r"gittikce",
        r"aniden",
        r"birden(?:bire)?(?![a-z])",
        r"yavas\s+yavas",
        r"geceleri",
        r"sabahlari",
        r"aksamlari",
        r"ilk\s+(?:kez|defa)",
        r"yeni(?![a-z])",
        r"eskiden",
        r"suredir",
        r"zamandir",
    ),
    "causal": (
        r"cunku",
        r"nedeniyle",
        r"yuzunden",
        r"sebebiyle",
        r"dolayi\w*",
        r"bagli(?![a-z])",
        r"sonucu\w*",
        r"tetikl\w*",
        r"neden\s+ol\w*",
        r"yol\s+ac\w*",
        r"kaynakl\w*",
        r"bu\s+yuzden",
    ),
}
_MODIFIER_RES = tuple(re.compile(_F + p) for group in MODIFIERS.values() for p in group)

# ---- any other word. A sentence may add only the words of reporting and grammar below; every other
# word of three letters or more must share its first three letters with a word of the cited facts
# ("dönüyor" ~ "dönmesi", "karnım" ~ "karın"), so a name or a finding no lexicon knows cannot slip in.
_COMMON_PREFIX = 3
REPORTING_WORDS = frozenset(
    "ve ile bir bu şu da de ki ise ama hem veya ya var için gibi kadar daha ben biz bana bende beni "
    "benim bunu buna bunun şunu şunlar olan olarak olup hasta hastanın ayrıca ancak fakat birlikte "
    "beraber eşlik mevcut durum şekilde biçimde tarafta yönünde üzere dair ilişkin konusunda hakkında "
    "kendi kendisi diğer aynı sahip yer yeri yerde yok değil hiç şeklinde biçiminde tarzında".split()
)
REPORTING_STEMS = (
    "tarif",
    "ediyor",
    "etmekte",
    "belirt",
    "söyl",
    "ifade",
    "anlat",
    "bildir",
    "göster",
    "olduğu",
    "oluyor",
    "olmakta",
    # a "no" and a "don't know" need their own words; whether they may be said is the polarity check
    "olmadı",
    "olmamış",
    "olmayan",
    "bilmiyor",
    "bilmediği",
    "bulun",
    "şikâyet",
    "şikayet",
    "yakınma",
    "öykü",
    "nitelik",
    "özellik",
    "yaşıyor",
    "hissed",
    "kullan",
    "içiyor",
    "alıyor",
)
_NUMBER_WORDS = frozenset(
    "sıfır bir iki üç dört beş altı yedi sekiz dokuz on yirmi otuz kırk elli altmış yetmiş seksen doksan "
    "yüz bin milyon buçuk virgül".split()
)
_WORD = re.compile(r"[a-zçğıöşüâîû0-9]+")
_MORE_THAN_ONE = re.compile(r"[.!?…]\s+\S")
_PREGNANCY = re.compile(_START + r"(?:gebe|hamile)")
_ALLERGY_IDS = frozenset({"allergies", "allergy_list"})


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


# ---------------------------------------------------------------------------------- lexicon names

# Case endings a lexicon name may carry in a sentence ("aspirini", "penisiline"), on folded text.
_SUFFIXES = (
    "",
    *"i u e a m".split(),
    *"in un im um yi yu ye ya si su de da te ta le la".split(),
    *"den dan ten tan nin nun ini unu ine una yle yla ler lar".split(),
    *"leri lari".split(),
)
_FOLDED_WORD = re.compile(r"[a-z0-9]+")
_FOLDED_LETTERS = re.compile(r"[a-z]{3,}")
_REPORTING_WORDS = frozenset(fold(w) for w in (*REPORTING_WORDS, *_NUMBER_WORDS))
_REPORTING_STEMS = tuple(fold(w) for w in REPORTING_STEMS)


def novel_words(folded: str, cited_folded: str) -> list[str]:
    """Words of a (folded) sentence that neither the cited facts nor the reporting vocabulary hold."""
    cited = {w[:_COMMON_PREFIX] for w in _FOLDED_LETTERS.findall(cited_folded)}
    return [
        w
        for w in _FOLDED_LETTERS.findall(folded)
        if w not in _REPORTING_WORDS
        and not w.startswith(_REPORTING_STEMS)
        and w[:_COMMON_PREFIX] not in cited
    ]


@dataclass(frozen=True)
class LexiconIndex:
    """Surface forms of the signed lexicons (medicine, condition and allergen names), folded."""

    single: frozenset[str]
    multi: Mapping[str, tuple[tuple[str, ...], ...]]  # first word → the longer names starting with it

    def found(self, text: str) -> set[tuple[str, ...]]:
        """The lexicon names said in ``text`` (a last word may carry a case ending)."""
        words = _FOLDED_WORD.findall(fold(text))
        out: set[tuple[str, ...]] = set()
        for i, word in enumerate(words):
            for suffix in _SUFFIXES:
                stem = word[: len(word) - len(suffix)] if suffix else word
                if (not suffix or word.endswith(suffix)) and stem in self.single:
                    out.add((stem,))
            for name in self.multi.get(word, ()):
                rest = words[i + 1 : i + len(name)]
                if len(rest) == len(name) - 1 and all(
                    r == n or (j == len(rest) - 1 and r.startswith(n))
                    for j, (r, n) in enumerate(zip(rest, name[1:], strict=True))
                ):
                    out.add(name)
        return out


_EMPTY_INDEX = LexiconIndex(frozenset(), {})


@lru_cache(maxsize=1)
def lexicon_index() -> LexiconIndex:
    """The index of the signed lexicons, or an empty one where they are not installed (the clinical
    stems and every other check still run)."""
    try:
        from onvizit_protocols.medicines import load_lexicons

        lex = load_lexicons()
    except Exception:  # noqa: BLE001  a missing or unreadable lexicon must not take the lane down
        return _EMPTY_INDEX
    names: set[tuple[str, ...]] = {n.words for n in lex.medicines.names}
    names.update(w for c in lex.conditions.conditions for w in c.words)
    if lex.allergens is not None:
        names.update(w for a in lex.allergens.allergens for w in a.words)
    single = frozenset(n[0] for n in names if len(n) == 1 and len(n[0]) >= 3)
    multi: dict[str, list[tuple[str, ...]]] = {}
    for n in names:
        if len(n) > 1:
            multi.setdefault(n[0], []).append(n)
    return LexiconIndex(single, {k: tuple(v) for k, v in multi.items()})


# ------------------------------------------------------------------------------------------ models


class GroundFact(BaseModel):
    """One confirmed fact of this visit, as shown: its label, its value and what kind of answer it is."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128)
    label_tr: str = Field(max_length=200)
    value_tr: str = Field(max_length=8000)
    polarity: Polarity = "value"
    #: Template-only classes the caller knows from the signed pack (a red-flag item, an input of a
    #: RED rule, a medicine with a dose, an allergy, pregnancy).
    classes: list[FactClass] = Field(default_factory=list, max_length=5)

    @property
    def said(self) -> str:
        return f"{self.label_tr} {self.value_tr}"


class TemplateLine(BaseModel):
    """A signed template sentence and the facts it states (``onvizit_protocols.story``)."""

    model_config = ConfigDict(extra="forbid")
    fact_ids: list[str] = Field(min_length=1, max_length=12)
    step: str = Field(min_length=1, max_length=24)
    text: str = Field(min_length=1, max_length=12000)


class ModelSentence(BaseModel):
    text: str
    fact_ids: list[str]


_CLASS_ORDER: tuple[FactClass, ...] = ("red_flag", "red_rule_input", "medicine_dose", "allergy", "pregnancy")


def template_only_reason(fact: GroundFact) -> str | None:
    """Why this fact is never model-worded, or None when a model sentence may state it."""
    if fact.polarity == "no":
        return "negative"
    if fact.polarity == "unknown":
        return "unknown"
    for name in _CLASS_ORDER:
        if name in fact.classes:
            return name
    low = tr_lower(fact.said)
    if fact.id in _ALLERGY_IDS or re.search(_START + "alerji", low):
        return "allergy"
    if fact.id.startswith("pregnan") or _PREGNANCY.search(low):
        return "pregnancy"
    if _number_runs(fact.value_tr):
        return "number"
    return None


# ------------------------------------------------------------------------------------------ checks


def check_sentence(
    text: str,
    fact_ids: Sequence[str],
    facts: Mapping[str, GroundFact],
    audience: Audience,
    *,
    identifiers: Iterable[str] = (),
    max_len: int = MAX_SENTENCE,
) -> list[str]:
    """Reject codes for one model sentence, in the order of :data:`REJECT_CODES`; empty = grounded."""
    if not fact_ids:
        return ["no_citation"]
    if any(i not in facts for i in fact_ids):
        return ["unknown_fact"]
    cited = [facts[i] for i in dict.fromkeys(fact_ids)]
    cited_text = " ".join(f.said for f in cited)
    low, cited_low = tr_lower(text), tr_lower(cited_text)
    folded, cited_folded = fold(text), fold(cited_text)
    found: list[str] = []

    if not text.strip() or len(text) > max_len or _MORE_THAN_ONE.search(text.strip()):
        found.append("too_long")

    grounded_numbers = set(_number_runs(cited_text))
    if any(run not in grounded_numbers for run in _number_runs(text)):
        found.append("number_not_in_facts")

    index = lexicon_index()
    if (
        any(p.search(low) and stem not in cited_low for stem, p in _STEM_RES)
        or not (index.found(text) <= index.found(cited_text))
        or novel_words(folded, cited_folded)
    ):
        found.append("term_not_in_facts")

    negated = has_negation(text, "tr")
    polarities = {f.polarity for f in cited}
    if (
        ("no" in polarities and not negated)
        or ("unknown" in polarities and not has_uncertainty(text, "tr"))
        or (negated and "no" not in polarities and not has_negation(cited_text, "tr"))
    ):
        found.append("polarity")

    if audience == "doctor":
        forbidden = bool(_ASSESSMENT_RE.search(low))
    else:
        forbidden = bool(_ADVICE_RE.search(low) or _SEN_FORM.search(low))
    if forbidden:
        found.append("forbidden_wording")

    if scrub(text, identifiers).redaction_count:
        found.append("identifier")

    if any(m.group(0) not in cited_low for m in _DIAGNOSIS_RE.finditer(low)):
        found.append("diagnosis_word")

    if any(p.search(folded) and not p.search(cited_folded) for p in _MODIFIER_RES):
        found.append("modifier_not_in_facts")

    if any(template_only_reason(f) for f in cited):
        found.append("template_only")
    return found


# ---------------------------------------------------------------------------------------- assemble


@dataclass(frozen=True)
class Assembled:
    #: ``sentence_record`` dicts plus ``step``, numbered from 1 in reading order.
    sentences: list[dict[str, Any]]
    mode: Literal["model", "mixed", "template"]
    template_share: float
    #: Reject code → how many model sentences carried it. Codes and counts only.
    rejected: dict[str, int]
    #: Sorted ``[fact id, polarity]`` pairs the text states (the note/story cross-check).
    fact_polarity: list[list[str]]
    model_sentences: int


def fact_polarities(
    sentences: Iterable[Mapping[str, Any]], facts: Mapping[str, GroundFact]
) -> set[tuple[str, str]]:
    return {(i, facts[i].polarity) for s in sentences for i in s["fact_ids"] if i in facts}


def same_fact_set(a: Iterable[Sequence[str]], b: Iterable[Sequence[str]]) -> bool:
    """Whether two texts state the same ``(fact id, polarity)`` set (note and story must, or both
    fall back to their templates)."""
    return {tuple(x) for x in a} == {tuple(x) for x in b}


def check_templates(templates: Sequence[TemplateLine], facts: Mapping[str, GroundFact]) -> None:
    """A template line names confirmed facts only, and a negative or "don't know" line one fact."""
    for line in templates:
        if any(i not in facts for i in line.fact_ids):
            raise ValueError("a template line cites a fact that was not sent")
        if len(line.fact_ids) > 1 and any(facts[i].polarity in ("no", "unknown") for i in line.fact_ids):
            raise ValueError("a negative or unknown template line states one fact")


def _lines(templates: Sequence[TemplateLine], facts: Mapping[str, GroundFact]) -> list[TemplateLine]:
    """The template lines, plus the generic signed "<label>: <value>." for a fact none of them states."""
    stated = {i for line in templates for i in line.fact_ids}
    generic = [
        TemplateLine(
            fact_ids=[f.id],
            step="other",
            text=f"{f.label_tr.strip().rstrip('.:') or 'Bilgi'}: {f.value_tr.strip().rstrip('.')}.",
        )
        for f in facts.values()
        if f.id not in stated
    ]
    return [*templates, *generic]


def assemble(
    model: Sequence[ModelSentence] | None,
    facts: Mapping[str, GroundFact],
    templates: Sequence[TemplateLine],
    audience: Audience,
    *,
    identifiers: Iterable[str] = (),
    deleted: Collection[int] = (),
) -> Assembled:
    """The final sentences from the model's (``None``: no usable model output) and the templates.

    ``deleted``: indices of ``model`` the judge voted down; they are replaced like any rejected
    sentence and count towards the rejection share. The judge can only delete."""
    check_templates(templates, facts)
    identifiers = tuple(identifiers)
    lines = _lines(templates, facts)
    order = {i: n for n, line in enumerate(lines) for i in line.fact_ids}

    kept: list[ModelSentence] = []
    rejected: Counter[str] = Counter()
    failed = 0
    # A sentence the judge deleted stays deleted wherever the model repeated it.
    deleted_texts = {s.text.strip() for n, s in enumerate(model or ()) if n in deleted}
    said: set[str] = set()
    for sentence in model or ():
        codes = check_sentence(sentence.text, sentence.fact_ids, facts, audience, identifiers=identifiers)
        if not codes and sentence.text.strip() in deleted_texts:
            codes = ["judge"]
        if not codes:
            # Each fact is stated once: a sentence that only repeats stated facts is left out.
            if not set(sentence.fact_ids) <= said:
                kept.append(sentence)
                said.update(sentence.fact_ids)
            continue
        rejected.update(codes)
        # A template-only replacement is a class rule, not a sign of an ungrounded text.
        failed += codes != ["template_only"]
    total = len(model or ())
    if not total or failed / total > MAX_REJECT_SHARE:
        kept = []

    covered = {i for s in kept for i in s.fact_ids}
    parts: list[tuple[int, str, str, list[str], str]] = [
        (
            min(order[i] for i in s.fact_ids),
            lines[min(order[i] for i in s.fact_ids)].step,
            s.text.strip(),
            list(dict.fromkeys(s.fact_ids)),
            "model",
        )
        for s in kept
    ]
    parts += [
        (n, line.step, line.text, list(line.fact_ids), "template")
        for n, line in enumerate(lines)
        if any(i not in covered for i in line.fact_ids)
    ]
    parts.sort(key=lambda p: p[0])
    sentences = [
        {
            **sentence_record(n, text, ids, origin, recordable=scrub(text, identifiers).redaction_count == 0),
            "step": step,
        }
        for n, (_, step, text, ids, origin) in enumerate(parts, start=1)
    ]
    from_template = sum(1 for s in sentences if s["origin"] == "template")
    mode: Literal["model", "mixed", "template"] = (
        "template" if from_template == len(sentences) else "model" if not from_template else "mixed"
    )
    return Assembled(
        sentences=sentences,
        mode=mode,
        template_share=round(from_template / len(sentences), 3) if sentences else 1.0,
        rejected=dict(rejected),
        fact_polarity=[list(p) for p in sorted(fact_polarities(sentences, facts))],
        model_sentences=len(sentences) - from_template,
    )
