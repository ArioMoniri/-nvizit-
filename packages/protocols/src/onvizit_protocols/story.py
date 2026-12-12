"""Story brief: the read-back written like a doctor's history note (anamnez).

The brief the patient reads, hears and signs is built here from fixed sentence templates filled only with
the patient's confirmed answers, in pack (or signed pack translation) text and the patient's own words.
No model writes any of it, and the same answers always give the same text (P15, document hash).

Order, as in an anamnez:

1. the main complaint, with its onset, severity, site and character;
2. accompanying symptoms;
3. pertinent negatives (only questions asked and answered "no", grouped in one sentence, P9), then the
   questions answered "I don't know";
4. past history and long-term illnesses;
5. medicines, in the patient's own words (what each is for, when the patient said it);
6. allergies;
7. family history;
8. social history;
9. other answers (age, sex, height, weight, blood group, ...).

Every answered item appears somewhere: a template where one fits, otherwise the generic
"<label>: <value>." sentence. Free text and list entries keep the patient's own words. Nothing here names
a diagnosis or a differential: labels and options are the signed pack text of the questions asked.

``voice="patient"`` is second person ("belirttiniz"): the patient reads and signs it. ``voice="staff"`` is
the matching third-person note ("Hasta … tarif ediyor") for the staff view; only it states, at the end and
marked as such, the facts the patient told but has not confirmed (P2). The patient's brief never carries
an unconfirmed fact (sim review r8 F2): the summary and read-back screens come only once none is pending.

The templates are patient-facing text, signed with their translations (content/phrases/SIGNOFF.md,
"Story brief templates", 2026-12-12). The staff voice is Turkish (staff read Turkish); its English entry is
for tests and logs, and any other language falls back to Turkish.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .compiler import CompiledPack
from .i18n import LocalizedPack

__all__ = [
    "CATEGORY",
    "CHILD_COMMON",
    "CHILD_TEMPLATES",
    "NONE_CODES",
    "NOUN_LISTS",
    "STEPS",
    "TEMPLATES",
    "VOICES",
    "story_text",
    "tidy_story_text",
]

VOICES = ("patient", "staff")

#: The anamnez steps, in the order the brief reads them.
STEPS = ("complaint", "symptoms", "negatives", "past", "medicines", "allergies", "family", "social", "other")

#: Item → step, for the items whose section alone does not say it. Any other item takes its section's step
#: (:data:`_SECTION_STEP`); an unknown section reads under "other".
CATEGORY: Mapping[str, str] = {
    **dict.fromkeys(
        (
            "chief_complaint",
            "onset",
            "onset_amount",
            "onset_unit",
            "severity",
            "severity_peak",
            "pain_present",
            "pain_sites",
            "pain_location",
            "pain_qualities",
            "pain_score",
            "pain_frequency",
        ),
        "complaint",
    ),
    **dict.fromkeys(
        (
            "current_medicines",
            "medicine_list",
            "antipyretic_given",
            "antipyretic_hours_ago",
            "hormonal_contraception",
            "analgesic_days_month",
        ),
        "medicines",
    ),
    **dict.fromkeys(("allergies", "allergy_list"), "allergies"),
    "family_history": "family",
    **dict.fromkeys(("smoking", "smoking_years", "smoking_per_day", "exposure"), "social"),
    **dict.fromkeys(
        (
            "age_years",
            "sex",
            "height_cm",
            "weight_kg",
            "blood_group",
            "father_blood_group",
            "fall_risk",
            "infant_under_3_months",
        ),
        "other",
    ),
}
_SECTION_STEP = {
    "complaint": "symptoms",
    "pain": "complaint",
    "warning_signs": "symptoms",
    "details": "symptoms",
    "history": "past",
    "medications": "medicines",
}
#: Multi-choice items whose options are nouns read together with the yes answers of their step
#: ("Ayrıca halsizlik, bulantı ve uyku sorunu olduğunu belirttiniz").
NOUN_LISTS = frozenset(
    {
        "digestive_symptoms",
        "general_symptoms",
        "hyperglycaemia_symptoms",
        "vomiting_diarrhoea",
        "chronic_conditions",
        "heart_history",
    }
)
#: Multi-choice option codes that answer "none of these": read as that question's negative.
NONE_CODES = frozenset({"none", "hicbiri"})

#: A yes list item read by its own list: its "yes" says nothing the list does not.
_LIST_OF = {
    "allergies": "allergy_list",
    "current_medicines": "medicine_list",
    "chronic_illness": "chronic_illness_list",
    "previous_surgery": "surgery_list",
}
#: Free-text and choice items with their own sentence (template key).
_OWN = {
    "chief_complaint": "complaint",
    "medicine_list": "medicines",
    "allergy_list": "allergies",
    "chronic_illness_list": "chronic_list",
    "surgery_list": "surgery_list",
    "pain_frequency": "pain_frequency",
}
#: Yes/no items whose label is not a noun: their own sentence for "yes" and for "no".
_YES_NO_OWN = {
    "pain_present": ("pain_now", None),
    "antipyretic_given": ("antipyretic_yes", "antipyretic_no"),
    "hormonal_contraception": ("contraception_yes", "contraception_no"),
    "recent_chemotherapy": ("chemo_yes", "chemo_no"),
}
#: Scales with their own sentence ("10 üzerinden 6").
_SCALES = {"severity": "severity", "severity_peak": "severity_peak", "pain_score": "pain_score"}

_PATIENT_TR = {
    "complaint": "Şikâyetinizi kendi sözlerinizle şöyle anlattınız: {value}.",
    "onset": "Şikâyetiniz {value} başladı.",
    "severity": "Şikâyetinizin şiddetini {max} üzerinden {value} olarak verdiniz.",
    "severity_peak": "En kötü anında şiddetini {max} üzerinden {value} olarak verdiniz.",
    "pain_score": "Ağrınızı {max} üzerinden {value} olarak puanladınız.",
    "pain_now": "Şu anda ağrınız var.",
    "pain_sites": "Ağrının yeri olarak şunları gösterdiniz: {value}.",
    "pain_qualities": "Ağrınızı şöyle tarif ettiniz: {value}.",
    "pain_frequency": "Ağrınız {value}.",
    "medicines": "Düzenli olarak şu ilaçları kullanıyorsunuz: {value}.",
    "allergies": "Şunlara alerjiniz olduğunu söylediniz: {value}.",
    "chronic_list": "Uzun süreli hastalık olarak şunları belirttiniz: {value}.",
    "surgery_list": "Daha önce şu ameliyatları geçirdiğinizi belirttiniz: {value}.",
    "family": "Ailenizde şunlar olduğunu belirttiniz: {value}.",
    "age": "{value} yaşındasınız.",
    "antipyretic_yes": "Ateş düşürücü verdiğinizi belirttiniz.",
    "antipyretic_no": "Ateş düşürücü vermediğinizi belirttiniz.",
    "contraception_yes": "Hormonlu doğum kontrolü kullandığınızı belirttiniz.",
    "contraception_no": "Hormonlu doğum kontrolü kullanmadığınızı belirttiniz.",
    "chemo_yes": "Son bir ayda kemoterapi aldığınızı belirttiniz.",
    "chemo_no": "Son bir ayda kemoterapi almadığınızı belirttiniz.",
    "yes": "{value} olduğunu belirttiniz.",
    "yes_also": "Ayrıca {value} olduğunu belirttiniz.",
    "no": "{value} olmadığını belirttiniz.",
    "unknown": "Şu konularda bilmediğinizi söylediniz: {value}.",
    "fact": "{label}: {value}.",
}
_PATIENT_EN = {
    "complaint": "In your own words, you described your complaint like this: {value}.",
    "onset": "It started {value}.",
    "severity": "You rated how much it bothers you as {value} out of {max}.",
    "severity_peak": "At its worst, you rated it {value} out of {max}.",
    "pain_score": "You scored your pain {value} out of {max}.",
    "pain_now": "You have pain right now.",
    "pain_sites": "You showed where the pain is: {value}.",
    "pain_qualities": "You described your pain like this: {value}.",
    "pain_frequency": "How often the pain comes: {value}.",
    "medicines": "You take these medicines regularly: {value}.",
    "allergies": "You said you are allergic to: {value}.",
    "chronic_list": "You listed these long-term conditions: {value}.",
    "surgery_list": "You said you have had these operations: {value}.",
    "family": "You said your family has had: {value}.",
    "age": "You are {value} years old.",
    "antipyretic_yes": "You said a fever reducer was given.",
    "antipyretic_no": "You said no fever reducer was given.",
    "contraception_yes": "You said you use hormonal contraception.",
    "contraception_no": "You said you do not use hormonal contraception.",
    "chemo_yes": "You said you have had chemotherapy in the last month.",
    "chemo_no": "You said you have not had chemotherapy in the last month.",
    "yes": "You mentioned: {value}.",
    "yes_also": "You also mentioned: {value}.",
    "no": "You said you do not have: {value}.",
    "unknown": "You said you did not know about: {value}.",
    "fact": "{label}: {value}.",
}
_PATIENT_AR = {
    "complaint": "وصفتم شكواكم بكلماتكم هكذا: {value}.",
    "onset": "بدأت الشكوى {value}.",
    "severity": "قيّمتم شدة الشكوى بـ {value} من {max}.",
    "severity_peak": "وفي أسوأ حالاتها قيّمتموها بـ {value} من {max}.",
    "pain_score": "قيّمتم ألمكم بـ {value} من {max}.",
    "pain_now": "لديكم ألم الآن.",
    "pain_sites": "أشرتم إلى مكان الألم: {value}.",
    "pain_qualities": "وصفتم ألمكم هكذا: {value}.",
    "pain_frequency": "عن تكرار الألم: {value}.",
    "medicines": "تستخدمون هذه الأدوية بانتظام: {value}.",
    "allergies": "ذكرتم أن لديكم حساسية من: {value}.",
    "chronic_list": "ذكرتم هذه الحالات المزمنة: {value}.",
    "surgery_list": "ذكرتم أنكم أجريتم هذه العمليات: {value}.",
    "family": "ذكرتم أن في عائلتكم: {value}.",
    "age": "عمركم {value} سنة.",
    "antipyretic_yes": "ذكرتم أنه أُعطي خافض للحرارة.",
    "antipyretic_no": "ذكرتم أنه لم يُعطَ خافض للحرارة.",
    "contraception_yes": "ذكرتم أنكم تستخدمون وسيلة منع حمل هرمونية.",
    "contraception_no": "ذكرتم أنكم لا تستخدمون وسيلة منع حمل هرمونية.",
    "chemo_yes": "ذكرتم أنكم تلقيتم علاجًا كيميائيًا خلال الشهر الماضي.",
    "chemo_no": "ذكرتم أنكم لم تتلقوا علاجًا كيميائيًا خلال الشهر الماضي.",
    "yes": "ذكرتم: {value}.",
    "yes_also": "وذكرتم أيضًا: {value}.",
    "no": "ذكرتم عدم وجود: {value}.",
    "unknown": "ذكرتم أنكم لا تعرفون: {value}.",
    "fact": "{label}: {value}.",
}
_PATIENT_RU = {
    "complaint": "Своими словами Вы описали жалобу так: {value}.",
    "onset": "Жалоба появилась {value}.",
    "severity": "Вы оценили выраженность жалобы на {value} из {max}.",
    "severity_peak": "В худший момент Вы оценили её на {value} из {max}.",
    "pain_score": "Вы оценили боль на {value} из {max}.",
    "pain_now": "Сейчас у Вас есть боль.",
    "pain_sites": "Вы показали, где болит: {value}.",
    "pain_qualities": "Вы описали боль так: {value}.",
    "pain_frequency": "Как часто бывает боль: {value}.",
    "medicines": "Вы регулярно принимаете эти лекарства: {value}.",
    "allergies": "Вы сказали, что у Вас аллергия на: {value}.",
    "chronic_list": "Вы назвали эти хронические заболевания: {value}.",
    "surgery_list": "Вы сказали, что перенесли эти операции: {value}.",
    "family": "Вы сказали, что в семье были: {value}.",
    "age": "Ваш возраст: {value}.",
    "antipyretic_yes": "Вы сказали, что жаропонижающее давали.",
    "antipyretic_no": "Вы сказали, что жаропонижающее не давали.",
    "contraception_yes": "Вы сказали, что используете гормональную контрацепцию.",
    "contraception_no": "Вы сказали, что не используете гормональную контрацепцию.",
    "chemo_yes": "Вы сказали, что в последний месяц получали химиотерапию.",
    "chemo_no": "Вы сказали, что в последний месяц не получали химиотерапию.",
    "yes": "Вы отметили: {value}.",
    "yes_also": "Вы также отметили: {value}.",
    "no": "Вы указали, что отсутствуют: {value}.",
    "unknown": "Вы сказали, что не знаете: {value}.",
    "fact": "{label}: {value}.",
}
_STAFF_TR = {
    "complaint": "Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: {value}.",
    "onset": "Şikâyeti {value} başlamış.",
    "severity": "Şiddetini {max} üzerinden {value} olarak veriyor.",
    "severity_peak": "En kötü anında şiddetini {max} üzerinden {value} olarak veriyor.",
    "pain_score": "Ağrısını {max} üzerinden {value} olarak puanlıyor.",
    "pain_now": "Şu anda ağrısı var.",
    "pain_sites": "Ağrının yeri olarak şunları gösteriyor: {value}.",
    "pain_qualities": "Ağrısını şöyle tarif ediyor: {value}.",
    "pain_frequency": "Ağrısı {value}.",
    "medicines": "Düzenli olarak şu ilaçları kullanıyor: {value}.",
    "allergies": "Şunlara alerjisi olduğunu söylüyor: {value}.",
    "chronic_list": "Uzun süreli hastalık olarak şunları belirtiyor: {value}.",
    "surgery_list": "Daha önce şu ameliyatları geçirdiğini belirtiyor: {value}.",
    "family": "Ailesinde şunlar olduğunu belirtiyor: {value}.",
    "age": "Hasta {value} yaşında.",
    "antipyretic_yes": "Ateş düşürücü verildiğini belirtiyor.",
    "antipyretic_no": "Ateş düşürücü verilmediğini belirtiyor.",
    "contraception_yes": "Hormonlu doğum kontrolü kullandığını belirtiyor.",
    "contraception_no": "Hormonlu doğum kontrolü kullanmadığını belirtiyor.",
    "chemo_yes": "Son bir ayda kemoterapi aldığını belirtiyor.",
    "chemo_no": "Son bir ayda kemoterapi almadığını belirtiyor.",
    "yes": "{value} olduğunu belirtiyor.",
    "yes_also": "Ayrıca {value} tarif ediyor.",
    "no": "{value} olmadığını belirtiyor.",
    "unknown": "Şu konularda bilmediğini söylüyor: {value}.",
    "fact": "{label}: {value}.",
    "told": "Hasta ayrıca şunları anlattı (doğrulanmadı): {value}.",
}
_STAFF_EN = {
    "complaint": "In the patient's own words: {value}.",
    "onset": "It started {value}.",
    "severity": "The patient rates it {value} out of {max}.",
    "severity_peak": "At its worst, the patient rates it {value} out of {max}.",
    "pain_score": "The patient scores the pain {value} out of {max}.",
    "pain_now": "The patient has pain right now.",
    "pain_sites": "Pain site shown by the patient: {value}.",
    "pain_qualities": "The patient describes the pain as: {value}.",
    "pain_frequency": "How often the pain comes: {value}.",
    "medicines": "The patient takes these medicines regularly: {value}.",
    "allergies": "The patient reports allergies to: {value}.",
    "chronic_list": "Long-term conditions reported: {value}.",
    "surgery_list": "Previous operations reported: {value}.",
    "family": "The patient reports in the family: {value}.",
    "age": "The patient is {value} years old.",
    "antipyretic_yes": "The patient reports that a fever reducer was given.",
    "antipyretic_no": "The patient reports that no fever reducer was given.",
    "contraception_yes": "The patient reports using hormonal contraception.",
    "contraception_no": "The patient reports not using hormonal contraception.",
    "chemo_yes": "The patient reports chemotherapy in the last month.",
    "chemo_no": "The patient reports no chemotherapy in the last month.",
    "yes": "The patient reports: {value}.",
    "yes_also": "The patient also reports: {value}.",
    "no": "The patient reports no: {value}.",
    "unknown": "The patient does not know: {value}.",
    "fact": "{label}: {value}.",
    "told": "The patient also told (not confirmed): {value}.",
}
#: Child packs (built on ``common_cocuk``): a parent or carer answers, so the sentences about the patient
#: speak of "your child" (staff: the complaint as told, not "in the patient's own words"). Only the keys
#: that name the patient are overridden; every other sentence is the same.
_CHILD_PATIENT_TR = {
    "complaint": "Çocuğunuzun şikâyetini şöyle anlattınız: {value}.",
    "onset": "Çocuğunuzun şikâyeti {value} başladı.",
    "severity": "Çocuğunuzun şikâyetinin şiddetini {max} üzerinden {value} olarak verdiniz.",
    "pain_score": "Çocuğunuzun ağrısını {max} üzerinden {value} olarak puanladınız.",
    "pain_now": "Çocuğunuzun şu anda ağrısı var.",
    "pain_qualities": "Çocuğunuzun ağrısını şöyle tarif ettiniz: {value}.",
    "pain_frequency": "Çocuğunuzun ağrısı {value}.",
    "medicines": "Çocuğunuz düzenli olarak şu ilaçları kullanıyor: {value}.",
    "allergies": "Çocuğunuzun şunlara alerjisi olduğunu söylediniz: {value}.",
    "chronic_list": "Çocuğunuzun uzun süreli hastalıkları olarak şunları belirttiniz: {value}.",
    "surgery_list": "Çocuğunuzun daha önce şu ameliyatları geçirdiğini belirttiniz: {value}.",
    "age": "Çocuğunuz {value} yaşında.",
}
_CHILD_PATIENT_EN = {
    "complaint": "You described your child's complaint like this: {value}.",
    "onset": "Your child's complaint started {value}.",
    "severity": "You rated how much it bothers your child as {value} out of {max}.",
    "pain_score": "You scored your child's pain {value} out of {max}.",
    "pain_now": "Your child has pain right now.",
    "pain_qualities": "You described your child's pain like this: {value}.",
    "pain_frequency": "How often your child's pain comes: {value}.",
    "medicines": "Your child takes these medicines regularly: {value}.",
    "allergies": "You said your child is allergic to: {value}.",
    "chronic_list": "You listed these long-term conditions of your child: {value}.",
    "surgery_list": "You said your child has had these operations: {value}.",
    "age": "Your child is {value} years old.",
}
_CHILD_PATIENT_AR = {
    "complaint": "وصفتم شكوى طفلكم هكذا: {value}.",
    "onset": "بدأت شكوى طفلكم {value}.",
    "severity": "قيّمتم شدة شكوى طفلكم بـ {value} من {max}.",
    "pain_score": "قيّمتم ألم طفلكم بـ {value} من {max}.",
    "pain_now": "لدى طفلكم ألم الآن.",
    "pain_qualities": "وصفتم ألم طفلكم هكذا: {value}.",
    "pain_frequency": "عن تكرار ألم طفلكم: {value}.",
    "medicines": "يستخدم طفلكم هذه الأدوية بانتظام: {value}.",
    "allergies": "ذكرتم أن لدى طفلكم حساسية من: {value}.",
    "chronic_list": "ذكرتم هذه الحالات المزمنة لدى طفلكم: {value}.",
    "surgery_list": "ذكرتم أن طفلكم أجرى هذه العمليات: {value}.",
    "age": "عمر طفلكم {value} سنة.",
}
_CHILD_PATIENT_RU = {
    "complaint": "Вы описали жалобу ребёнка так: {value}.",
    "onset": "Жалоба у ребёнка появилась {value}.",
    "severity": "Вы оценили выраженность жалобы ребёнка на {value} из {max}.",
    "pain_score": "Вы оценили боль ребёнка на {value} из {max}.",
    "pain_now": "Сейчас у ребёнка есть боль.",
    "pain_qualities": "Вы описали боль ребёнка так: {value}.",
    "pain_frequency": "Как часто бывает боль у ребёнка: {value}.",
    "medicines": "Ребёнок регулярно принимает эти лекарства: {value}.",
    "allergies": "Вы сказали, что у ребёнка аллергия на: {value}.",
    "chronic_list": "Вы назвали эти хронические заболевания ребёнка: {value}.",
    "surgery_list": "Вы сказали, что ребёнок перенёс эти операции: {value}.",
    "age": "Возраст ребёнка: {value}.",
}
#: ``CHILD_TEMPLATES[voice][language][key]``: the child-pack overrides of :data:`TEMPLATES`.
CHILD_TEMPLATES: Mapping[str, Mapping[str, Mapping[str, str]]] = {
    "patient": {
        "tr": _CHILD_PATIENT_TR,
        "en": _CHILD_PATIENT_EN,
        "ar": _CHILD_PATIENT_AR,
        "ru": _CHILD_PATIENT_RU,
    },
    "staff": {
        "tr": {"complaint": "Şikâyet şöyle anlatılıyor: {value}."},
        "en": {"complaint": "The complaint as told: {value}."},
    },
}
#: The common pack a child department pack is built on.
CHILD_COMMON = "common_cocuk"

#: ``TEMPLATES[voice][language][key]``: the only sentences the brief is made of.
TEMPLATES: Mapping[str, Mapping[str, Mapping[str, str]]] = {
    "patient": {"tr": _PATIENT_TR, "en": _PATIENT_EN, "ar": _PATIENT_AR, "ru": _PATIENT_RU},
    "staff": {"tr": _STAFF_TR, "en": _STAFF_EN},
}

_SEPARATOR = {"ar": "، "}
_AND = {"tr": " ve ", "en": " and ", "ar": " و", "ru": " и "}
_TRAILING = re.compile(r"[\s.;,:]+$")
_DOUBLE_STOP = re.compile(r"(?<=[.!?…])\.(?=\s|$)")
_DECIMAL_COMMA = frozenset({"tr", "ru"})


def _number(v: Any, language: str) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace(".", ",") if language in _DECIMAL_COMMA else str(v)


def _lower_first(text: str, language: str) -> str:
    """Pack text read inside a sentence: first letter lower case, unless the word is an acronym."""
    if not text or (len(text) > 1 and text[1].isupper()):
        return text
    first = text[0]
    if language == "tr" and first in "Iİ":
        return ("ı" if first == "I" else "i") + text[1:]
    return first.lower() + text[1:]


def _upper_first(text: str, language: str) -> str:
    if not text:
        return text
    first = text[0]
    if language == "tr" and first in "iı":
        return ("İ" if first == "i" else "I") + text[1:]
    return first.upper() + text[1:]


def _join(words: Iterable[str], language: str) -> str:
    """ "a, b ve c" (each word once, in order)."""
    unique = list(dict.fromkeys(w for w in words if w))
    if len(unique) < 2:
        return "".join(unique)
    sep = _SEPARATOR.get(language, ", ")
    return sep.join(unique[:-1]) + _AND.get(language, ", ") + unique[-1]


def _clause(text: str) -> str:
    """A value read before the template's own full stop: trailing stops and separators dropped."""
    return _TRAILING.sub("", str(text))


def tidy_story_text(text: str) -> str:
    """After the patient's own words are put in (vault references resolved), a template's full stop that
    follows the patient's own closing punctuation is dropped ("ağrıyor.." → "ağrıyor."). Display only."""
    return _DOUBLE_STOP.sub("", text)


@dataclass
class _Step:
    #: The step's own sentences (the medicine list, the allergy list, ...), read before the rest.
    first: list[str] = field(default_factory=list)
    sentences: list[str] = field(default_factory=list)
    yes: list[str] = field(default_factory=list)
    no: list[str] = field(default_factory=list)


def _step_of(item_id: str, section: str) -> str:
    return CATEGORY.get(item_id) or _SECTION_STEP.get(section, "other")


def story_text(
    pack: CompiledPack,
    rows: Iterable[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
    language: str = "tr",
    *,
    voice: str = "patient",
    localized: LocalizedPack | None = None,
    told: Mapping[str, str] | None = None,
) -> str:
    """The story brief from the summary rows (``item_id``, ``label_tr``, ``value_tr``, ``status``, in the
    summary's language) and the confirmed answers (their codes and numbers).

    Only rows with status ``answered`` or ``unknown`` are read (P2, P9): a skipped or unasked item is never
    stated, least of all as a negative. ``told`` (staff voice only): ``{item_id: shown value}`` of facts
    told but not confirmed, read last in one sentence marked as unconfirmed."""
    if voice not in TEMPLATES:
        raise ValueError(f"unknown voice {voice!r}")
    by_lang = TEMPLATES[voice]
    lang = language if language in by_lang else "tr"
    t = dict(by_lang[lang])
    if CHILD_COMMON in pack.source_pack_ids:
        t.update(CHILD_TEMPLATES[voice].get(lang, {}))
    options_of = (
        (lambda i: localized.options.get(i, {}))
        if localized is not None
        else (lambda i: {o.code: o.text_tr for o in pack.items[i].options})
    )

    shown = [
        r
        for r in rows
        if r.get("status") in {"answered", "unknown"}
        and str(r.get("item_id")) in pack.items
        and r.get("label_tr")
        and r.get("value_tr") is not None
    ]
    by_id = {str(r["item_id"]): r for r in shown}
    answered = {i for i, r in by_id.items() if r.get("status") == "answered"}
    steps = {s: _Step() for s in STEPS}
    unknown: list[str] = []

    def value_of(item_id: str) -> Any:
        return (answers.get(item_id) or {}).get("value")

    def say(key: str, **kw: str) -> str:
        return _upper_first(t[key].format(**kw), lang)

    def words(item_id: str, codes: Iterable[Any]) -> list[str]:
        opts = options_of(item_id)
        return [_lower_first(opts[c], lang) for c in codes if c in opts and c not in NONE_CODES]

    # Onset: the amount and unit are read in the onset sentence when it already says them (as in the
    # read-back, sim review r8 F15); a lone amount reads as the onset.
    skip: set[str] = set()
    onset_text: str | None = None
    if "onset" in answered:
        onset_text = str(by_id["onset"]["value_tr"])
        amount = by_id.get("onset_amount")
        if amount is not None and str(amount["value_tr"]) == onset_text:
            skip.update(("onset_amount", "onset_unit"))
    elif "onset_amount" in answered:
        onset_text = str(by_id["onset_amount"]["value_tr"])
        skip.update(("onset_amount", "onset_unit"))
    if "onset_amount" in answered and "onset_unit" in by_id:
        skip.add("onset_unit")
    # The yes of a list item whose list is answered: the list says it.
    skip.update(y for y, lst in _LIST_OF.items() if lst in answered and value_of(y) == "yes")
    # Pain site: the sites and the location in one sentence, said at the first of them that has words.
    sites = value_of("pain_sites")
    site_only = words("pain_sites", sites) if "pain_sites" in answered and isinstance(sites, list) else []
    location_words = (
        words("pain_location", [value_of("pain_location")]) if "pain_location" in answered else []
    )
    site_words = site_only + location_words

    for r in shown:
        item_id = str(r["item_id"])
        if item_id in skip:
            continue
        item = pack.items[item_id]
        step_name = _step_of(item_id, item.section)
        step = steps[step_name]
        # A "no" of the complaint or a symptom is a pertinent negative, read in one sentence (step 3).
        no_step = steps["negatives"] if step_name in ("complaint", "symptoms") else step
        label = str(r["label_tr"])
        value = value_of(item_id)
        if r.get("status") == "unknown":
            unknown.append(_lower_first(label, lang))
            continue
        rendered = _clause(str(r["value_tr"]))
        if item_id == "onset" or (item_id == "onset_amount" and "onset" not in answered):
            step.sentences.append(say("onset", value=_lower_first(_clause(onset_text or rendered), lang)))
        elif item_id in _SCALES and item.max is not None and isinstance(value, int | float):
            step.sentences.append(
                say(_SCALES[item_id], value=_number(value, lang), max=_number(item.max, lang))
            )
        elif item_id in ("pain_sites", "pain_location"):
            own_words = site_only if item_id == "pain_sites" else location_words
            if not own_words:
                step.sentences.append(say("fact", label=label, value=rendered))
            elif item_id == "pain_sites" or not site_only:
                step.sentences.append(say("pain_sites", value=_join(site_words, lang)))
        elif item_id == "pain_qualities" and isinstance(value, list) and words(item_id, value):
            step.sentences.append(say("pain_qualities", value=_join(words(item_id, value), lang)))
        elif item_id == "age_years" and isinstance(value, int | float) and not isinstance(value, bool):
            step.sentences.append(say("age", value=_number(value, lang)))
        elif item.kind == "yes_no" and value in ("yes", "no"):
            own = _YES_NO_OWN.get(item_id)
            key = (own[0] if value == "yes" else own[1]) if own else None
            if key is not None:
                step.sentences.append(say(key))
            elif value == "yes":
                step.yes.append(_lower_first(label, lang))
            else:
                no_step.no.append(_lower_first(label, lang))
        elif item.kind == "multi_choice" and isinstance(value, list):
            picked = words(item_id, value)
            if not picked and any(c in NONE_CODES for c in value):
                no_step.no.append(_lower_first(label, lang))
            elif item_id in NOUN_LISTS and picked:
                step.yes += picked
            elif item_id == "family_history" and picked:
                step.sentences.append(say("family", value=_join(picked, lang)))
            else:
                step.sentences.append(say("fact", label=label, value=rendered))
        elif item_id in _OWN and rendered:
            shown_value = _lower_first(rendered, lang) if item.kind != "free_text" else rendered
            # Outside the complaint (read in its own order), a list's sentence leads its step.
            (step.sentences if step_name == "complaint" else step.first).append(
                say(_OWN[item_id], value=shown_value)
            )
        else:
            step.sentences.append(say("fact", label=label, value=rendered))

    out: list[str] = []
    complaint, symptoms = steps["complaint"], steps["symptoms"]
    out += complaint.first + complaint.sentences
    if complaint.yes:
        out.append(say("yes", value=_join(complaint.yes, lang)))
    if symptoms.yes:
        out.append(say("yes_also" if out else "yes", value=_join(symptoms.yes, lang)))
    out += symptoms.first + symptoms.sentences
    if steps["negatives"].no:
        out.append(say("no", value=_join(steps["negatives"].no, lang)))
    if unknown:
        out.append(say("unknown", value=_join(unknown, lang)))
    for name in STEPS[3:]:
        step = steps[name]
        out += step.first
        if step.yes:
            out.append(say("yes", value=_join(step.yes, lang)))
        out += step.sentences
        if step.no:
            out.append(say("no", value=_join(step.no, lang)))
    if voice == "staff" and told:
        labels = {
            i: (localized.labels[i] if localized is not None else pack.items[i].label_tr)
            for i in told
            if i in pack.items
        }
        pairs = [f"{labels[i]}: {_clause(told[i])}" for i in pack.item_order if i in told and i in labels]
        if pairs:
            out.append(say("told", value="; ".join(pairs)))
    return " ".join(out)
