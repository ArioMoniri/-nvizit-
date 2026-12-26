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

``voice="patient"`` is second person: the patient reads and signs it. Owner request 2026-12-24: its lines
state the facts plainly ("Göğüs ağrısı var.", "Ateş yok."), and the read-back closes once with
:data:`READBACK_CLOSING` ("Bunları belirttiniz. Doğru mu?") instead of "… belirttiniz" on every line.
``voice="staff"`` is the matching third-person note ("Hasta … tarif ediyor") for the staff view; only it
states, at the end and marked as such, the facts the patient told but has not confirmed (P2). The patient's
brief never carries an unconfirmed fact (sim review r8 F2): the summary and read-back screens come only once
none is pending.

The templates are patient-facing text, signed with their translations (content/phrases/SIGNOFF.md,
"Story brief templates", 2026-12-12). The staff voice is Turkish (staff read Turkish); its English entry is
for tests and logs, and any other language falls back to Turkish.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .compiler import CompiledPack
from .decision_model import MINOR_COMPLAINT_MODULES
from .i18n import LocalizedPack

__all__ = [
    "BRIEF_COMPLAINT_MAX",
    "BRIEF_FINDINGS_MAX",
    "CATEGORY",
    "ago",
    "CHILD_COMMON",
    "CHILD_TEMPLATES",
    "MED_CLAUSES",
    "MED_LABELS",
    "NONE_CODES",
    "NOTE_HEADINGS",
    "NOUN_LISTS",
    "STEPS",
    "TEMPLATES",
    "TemplateSentence",
    "brief_text",
    "cut_words",
    "fact_sheet",
    "note_step",
    "medicine_entry_text",
    "note_text",
    "sentence_for",
    "sentence_record",
    "sheet_lines",
    "story_text",
    "template_sentences",
    "tidy_story_text",
    "onset_range_said",
    "with_onset_range",
]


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
    # Pack revision 23 (sign-off items H1 to H8, P1, P3): siblings, children and the family detail are
    # Soygeçmiş, with the family history.
    **dict.fromkeys(
        (
            "family_history",
            "family_history_detail",
            "siblings_sisters",
            "siblings_brothers",
            "children_any",
            "children_daughters",
            "children_sons",
            "children_health",
            "children_health_list",
        ),
        "family",
    ),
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
#: 12-24 demo review (C-FORM v1.0.1): the asked worst severity ("severity_worst", label "… (sorulan)") is read
#: with the signed peak sentence, never as "<internal label>: 8 / 10".
_SCALES = {
    "severity": "severity",
    "severity_peak": "severity_peak",
    "severity_worst": "severity_peak",
    "pain_score": "pain_score",
}
#: 12-24 demo review: the age and sex the appointment gave (engine source "appointment", never asked) are
#: read as the appointment's, in one sentence ("Randevu bilgisine göre: 61 yaş, erkek."), never as told.
_FROM_APPOINTMENT = ("age_years", "sex")
#: The appointment's age in the other booth languages, without plural forms ("age 61").
_APPOINTMENT_AGE = {"en": "age {value}", "ar": "العمر {value}", "ru": "возраст {value}"}
#: Owner sign-off 2026-12-26 ("Approve, fix EN"): in English the verbal severity is read as an adjective
#: ("moderate"), not the option's adverbial text ("Moderately"); the other languages use the option text.
_SEVERITY_VERBAL_WORDS = {"en": {"az": "mild", "orta": "moderate", "cok": "severe"}}
#: Numbers read in their own sentence: ``{item_id: template key}``.
_NUMBERS = {
    "fever_max": "fever_max",
    "child_fever_max": "fever_max",
    "fever_days": "fever_days",
    "analgesic_days_month": "analgesic_days",
}
#: Obstetric numbers, read together in one sentence in this order: ``{item_id: template key}``.
_OBSTETRIC = {
    "gravida": "ob_gravida",
    "parite": "ob_parite",
    "abortus": "ob_abortus",
    "dc_count": "ob_dc",
    "ectopic_count": "ob_ectopic",
    "living_children": "ob_living",
}
#: "N <unit> ago" per language for the onset amount; unit codes are those of ``onset_unit`` (read by the
#: summary too).
AGO = {
    "tr": {"gun": "{n} gün önce", "hafta": "{n} hafta önce", "ay": "{n} ay önce", "yil": "{n} yıl önce"},
    "en": {"gun": "{n} days ago", "hafta": "{n} weeks ago", "ay": "{n} months ago", "yil": "{n} years ago"},
    "ar": {"gun": "قبل {n} يوم", "hafta": "قبل {n} أسبوع", "ay": "قبل {n} شهر", "yil": "قبل {n} سنة"},
    "ru": {"gun": "{n} дн. назад", "hafta": "{n} нед. назад", "ay": "{n} мес. назад", "yil": "{n} г. назад"},
}
#: The signed unit word in each ``AGO`` line that agrees with its number (``plurals.unit_word``); Russian
#: abbreviates ("дн.") and Turkish never inflects.
_AGO_WORD = {
    "en": {"gun": "days", "hafta": "weeks", "ay": "months", "yil": "years"},
    "ar": {"gun": "يوم", "hafta": "أسبوع", "ay": "شهر", "yil": "سنة"},
}


def ago(language: str, unit: str, n: Any, shown: str | None = None) -> str:
    """ "N <unit> ago" in ``language`` with the unit word agreeing with ``n`` ("1 day ago", "قبل 3 أيام");
    ``shown`` is the number as said (a range "4-5"), the plural follows ``n``."""
    from .plurals import unit_word

    text = AGO[language][unit].format(n=shown if shown is not None else _number(n, language))
    base = _AGO_WORD.get(language, {}).get(unit)
    if base and isinstance(n, int | float) and not isinstance(n, bool):
        text = text.replace(base, unit_word(base, n, language, after_preposition=True), 1)
    return text


#: The onset number asked when the onset answer gave a bucket only, with its unit code (sim review r13
#: m11: read in the onset sentence, not as a line of its own).
_ONSET_COUNTS = {"onset_days_count": "gun", "onset_weeks_count": "hafta", "onset_months_count": "ay"}
_SMOKING = frozenset({"current", "former", "never"})
_SEX_DECLINED = "belirtmek_istemiyorum"

_PATIENT_TR = {
    "complaint": "Şikâyetinizi kendi sözlerinizle şöyle anlattınız: {value}.",
    "onset": "Şikâyetiniz {value} başladı.",
    "severity": "Şikâyetinizin şiddetini {max} üzerinden {value} olarak verdiniz.",
    "severity_peak": "En kötü anında şiddetini {max} üzerinden {value} olarak verdiniz.",
    "pain_score": "Ağrınızı {max} üzerinden {value} olarak puanladınız.",
    "pain_now": "Şu anda ağrınız var.",
    "pain_sites": "Ağrının yeri: {value}.",
    "pain_qualities": "Ağrınızı şöyle tarif ettiniz: {value}.",
    "pain_frequency": "Ağrınız {value}.",
    "medicines": "Düzenli olarak şu ilaçları kullanıyorsunuz: {value}.",
    # Pack revision 15 (sign-off item 17): medicines not said to be taken regularly.
    "medicines_said": "Kullandığınız ilaçlar: {value}.",
    "allergies": "Alerjileriniz: {value}.",
    "chronic_list": "Uzun süreli hastalıklar: {value}.",
    "surgery_list": "Geçirilmiş ameliyatlar: {value}.",
    "family": "Ailede: {value}.",
    "age": "{value} yaşındasınız.",
    "antipyretic_yes": "Ateş düşürücü verildi.",
    "antipyretic_no": "Ateş düşürücü verilmedi.",
    "contraception_yes": "Hormonlu doğum kontrolü kullanıyorsunuz.",
    "contraception_no": "Hormonlu doğum kontrolü kullanmıyorsunuz.",
    "chemo_yes": "Son bir ayda kemoterapi aldınız.",
    "chemo_no": "Son bir ayda kemoterapi almadınız.",
    "yes": "{value} var.",
    "yes_also": "Ayrıca {value} var.",
    "no": "{value} yok.",
    "unknown": "Bilmiyorum: {value}.",
    "fact": "{label}: {value}.",
    "sex": "Cinsiyet: {value}.",
    "sex_declined": "Cinsiyet: belirtilmedi.",
    "from_appointment": "Randevu bilginize göre: {value}.",
    "severity_verbal": "Şikâyetinizin şiddetini sözle şöyle anlattınız: {value}.",
    "smoking_current": "Sigara içiyorsunuz.",
    "smoking_former": "Eskiden sigara içiyordunuz.",
    "smoking_never": "Hiç sigara içmediniz.",
    "smoking_amount": "Toplam {years} yıl, günde yaklaşık {per_day} sigara.",
    "smoking_years": "Toplam {value} yıl sigara.",
    "smoking_per_day": "Günde yaklaşık {value} sigara.",
    "cp_trigger": "Göğüs ağrınızın daha çok geldiği zaman: {value}.",
    "cp_character": "Göğüs ağrınızı şöyle tarif ettiniz: {value}.",
    "fever_max": "En yüksek ateşiniz: {value} derece.",
    "fever_days": "{value} gündür ateş.",
    "analgesic_days": "Ayda {value} gün ağrı kesici.",
    "obstetric": "Gebelik öykünüzü şöyle verdiniz: {value}.",
    "ob_gravida": "gebelik {value}",
    "ob_parite": "doğum {value}",
    "ob_abortus": "düşük {value}",
    "ob_dc": "küretaj {value}",
    "ob_ectopic": "dış gebelik {value}",
    "ob_living": "yaşayan çocuk {value}",
}
_PATIENT_EN = {
    "complaint": "In your own words, you described your complaint like this: {value}.",
    "onset": "It started {value}.",
    "severity": "You rated how much it bothers you as {value} out of {max}.",
    "severity_peak": "At its worst, you rated it {value} out of {max}.",
    "pain_score": "You scored your pain {value} out of {max}.",
    "pain_now": "You have pain right now.",
    "pain_sites": "Where the pain is: {value}.",
    "pain_qualities": "You described your pain like this: {value}.",
    "pain_frequency": "How often the pain comes: {value}.",
    "medicines": "You take these medicines regularly: {value}.",
    "medicines_said": "Your medicines: {value}.",
    "allergies": "Your allergies: {value}.",
    "chronic_list": "Long-term conditions: {value}.",
    "surgery_list": "Past operations: {value}.",
    "family": "In your family: {value}.",
    "age": "You are {value} years old.",
    "antipyretic_yes": "A fever reducer was given.",
    "antipyretic_no": "No fever reducer was given.",
    "contraception_yes": "You use hormonal contraception.",
    "contraception_no": "You do not use hormonal contraception.",
    "chemo_yes": "Chemotherapy in the last month.",
    "chemo_no": "No chemotherapy in the last month.",
    "yes": "Present: {value}.",
    "yes_also": "Also present: {value}.",
    "no": "Not present: {value}.",
    "unknown": "Not known: {value}.",
    "fact": "{label}: {value}.",
    "sex": "Sex: {value}.",
    "sex_declined": "Sex: not stated.",
    "from_appointment": "From your appointment: {value}.",
    "severity_verbal": "In words, you described the severity as: {value}.",
    "smoking_current": "You smoke.",
    "smoking_former": "You used to smoke.",
    "smoking_never": "You have never smoked.",
    "smoking_amount": "{years} years of smoking in total, about {per_day} cigarettes a day.",
    "smoking_years": "{value} years of smoking in total.",
    "smoking_per_day": "About {value} cigarettes a day.",
    "cp_trigger": "When your chest pain mostly comes: {value}.",
    "cp_character": "You described your chest pain as: {value}.",
    "fever_max": "Your highest temperature: {value} degrees.",
    "fever_days": "Fever for {value} days.",
    "analgesic_days": "Painkillers on {value} days a month.",
    "obstetric": "Your pregnancy history: {value}.",
    "ob_gravida": "pregnancies {value}",
    "ob_parite": "births {value}",
    "ob_abortus": "miscarriages {value}",
    "ob_dc": "D&C {value}",
    "ob_ectopic": "ectopic pregnancies {value}",
    "ob_living": "living children {value}",
}
_PATIENT_AR = {
    "complaint": "وصفتم شكواكم بكلماتكم هكذا: {value}.",
    "onset": "بدأت الشكوى {value}.",
    "severity": "قيّمتم شدة الشكوى بـ {value} من {max}.",
    "severity_peak": "وفي أسوأ حالاتها قيّمتموها بـ {value} من {max}.",
    "pain_score": "قيّمتم ألمكم بـ {value} من {max}.",
    "pain_now": "لديكم ألم الآن.",
    "pain_sites": "مكان الألم: {value}.",
    "pain_qualities": "وصفتم ألمكم هكذا: {value}.",
    "pain_frequency": "عن تكرار الألم: {value}.",
    "medicines": "تستخدمون هذه الأدوية بانتظام: {value}.",
    "medicines_said": "الأدوية التي تستخدمونها: {value}.",
    "allergies": "الحساسية لديكم: {value}.",
    "chronic_list": "الحالات المزمنة: {value}.",
    "surgery_list": "العمليات السابقة: {value}.",
    "family": "في العائلة: {value}.",
    "age": "عمركم {value} سنة.",
    "antipyretic_yes": "أُعطي خافض للحرارة.",
    "antipyretic_no": "لم يُعطَ خافض للحرارة.",
    "contraception_yes": "تستخدمون وسيلة منع حمل هرمونية.",
    "contraception_no": "لا تستخدمون وسيلة منع حمل هرمونية.",
    "chemo_yes": "تلقيتم علاجًا كيميائيًا خلال الشهر الماضي.",
    "chemo_no": "لم تتلقوا علاجًا كيميائيًا خلال الشهر الماضي.",
    "yes": "يوجد: {value}.",
    "yes_also": "ويوجد أيضًا: {value}.",
    "no": "لا يوجد: {value}.",
    "unknown": "غير معروف: {value}.",
    "fact": "{label}: {value}.",
    "sex": "الجنس: {value}.",
    "sex_declined": "الجنس: لم يُذكر.",
    "from_appointment": "حسب بيانات موعدكم: {value}.",
    "severity_verbal": "وصفتم شدة الشكوى بالكلمات: {value}.",
    "smoking_current": "تدخّنون.",
    "smoking_former": "كنتم تدخّنون سابقًا.",
    "smoking_never": "لم تدخّنوا أبدًا.",
    "smoking_amount": "التدخين {years} سنة في المجموع، نحو {per_day} سيجارة في اليوم.",
    "smoking_years": "التدخين {value} سنة في المجموع.",
    "smoking_per_day": "نحو {value} سيجارة في اليوم.",
    "cp_trigger": "متى يأتي ألم الصدر غالبًا: {value}.",
    "cp_character": "وصفتم ألم الصدر هكذا: {value}.",
    "fever_max": "أعلى حرارة: {value} درجة.",
    "fever_days": "حمّى منذ {value} يوم.",
    "analgesic_days": "مسكّن للألم {value} يومًا في الشهر.",
    "obstetric": "تاريخ الحمل لديكم: {value}.",
    "ob_gravida": "الحمل {value}",
    "ob_parite": "الولادات {value}",
    "ob_abortus": "الإجهاض {value}",
    "ob_dc": "الكحت {value}",
    "ob_ectopic": "الحمل خارج الرحم {value}",
    "ob_living": "الأطفال الأحياء {value}",
}
_PATIENT_RU = {
    "complaint": "Своими словами Вы описали жалобу так: {value}.",
    "onset": "Жалоба появилась {value}.",
    "severity": "Вы оценили выраженность жалобы на {value} из {max}.",
    "severity_peak": "В худший момент Вы оценили её на {value} из {max}.",
    "pain_score": "Вы оценили боль на {value} из {max}.",
    "pain_now": "Сейчас у Вас есть боль.",
    "pain_sites": "Где болит: {value}.",
    "pain_qualities": "Вы описали боль так: {value}.",
    "pain_frequency": "Как часто бывает боль: {value}.",
    "medicines": "Вы регулярно принимаете эти лекарства: {value}.",
    "medicines_said": "Ваши лекарства: {value}.",
    "allergies": "Ваши аллергии: {value}.",
    "chronic_list": "Хронические заболевания: {value}.",
    "surgery_list": "Перенесённые операции: {value}.",
    "family": "В семье: {value}.",
    "age": "Ваш возраст: {value}.",
    "antipyretic_yes": "Жаропонижающее давали.",
    "antipyretic_no": "Жаропонижающее не давали.",
    "contraception_yes": "Вы используете гормональную контрацепцию.",
    "contraception_no": "Вы не используете гормональную контрацепцию.",
    "chemo_yes": "В последний месяц была химиотерапия.",
    "chemo_no": "В последний месяц химиотерапии не было.",
    "yes": "Есть: {value}.",
    "yes_also": "Также есть: {value}.",
    "no": "Нет: {value}.",
    "unknown": "Не знаю: {value}.",
    "fact": "{label}: {value}.",
    "sex": "Пол: {value}.",
    "sex_declined": "Пол: не указан.",
    "from_appointment": "По данным Вашей записи: {value}.",
    "severity_verbal": "Словами Вы описали силу жалобы так: {value}.",
    "smoking_current": "Вы курите.",
    "smoking_former": "Раньше вы курили.",
    "smoking_never": "Вы никогда не курили.",
    "smoking_amount": "Курение всего лет: {years}, сигарет в день: около {per_day}.",
    "smoking_years": "Курение всего лет: {value}.",
    "smoking_per_day": "Сигарет в день: около {value}.",
    "cp_trigger": "Когда чаще всего возникает боль в груди: {value}.",
    "cp_character": "Вы описали боль в груди так: {value}.",
    "fever_max": "Самая высокая температура (в градусах): {value}.",
    "fever_days": "Температура держится дней: {value}.",
    "analgesic_days": "Обезболивающие дней в месяц: {value}.",
    "obstetric": "Беременности и роды: {value}.",
    "ob_gravida": "беременностей {value}",
    "ob_parite": "родов {value}",
    "ob_abortus": "выкидышей {value}",
    "ob_dc": "выскабливаний {value}",
    "ob_ectopic": "внематочных беременностей {value}",
    "ob_living": "живых детей {value}",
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
    "medicines_said": "Kullandığını söylediği ilaçlar: {value}.",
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
    "sex": "Cinsiyet olarak {value} belirtiyor.",
    "sex_declined": "Cinsiyetini belirtmek istemediğini söylüyor.",
    "from_appointment": "Randevu bilgisine göre: {value}.",
    "severity_verbal": "Şikâyetinin şiddetini sözle şöyle anlatıyor: {value}.",
    "smoking_current": "Sigara içtiğini belirtiyor.",
    "smoking_former": "Eskiden sigara içtiğini belirtiyor.",
    "smoking_never": "Hiç sigara içmediğini belirtiyor.",
    "smoking_amount": "Toplam {years} yıl, günde yaklaşık {per_day} sigara içtiğini söylüyor.",
    "smoking_years": "Toplam {value} yıl sigara içtiğini söylüyor.",
    "smoking_per_day": "Günde yaklaşık {value} sigara içtiğini söylüyor.",
    "cp_trigger": "Göğüs ağrısının daha çok ne zaman geldiğini şöyle belirtiyor: {value}.",
    "cp_character": "Göğüs ağrısını şöyle tarif ediyor: {value}.",
    "fever_max": "Ateşinin en yüksek {value} derece olduğunu söylüyor.",
    "fever_days": "Ateşinin {value} gündür sürdüğünü söylüyor.",
    "analgesic_days": "Ayda {value} gün ağrı kesici aldığını söylüyor.",
    "obstetric": "Gebelik öyküsü: {value}.",
    "ob_gravida": "gebelik {value}",
    "ob_parite": "doğum {value}",
    "ob_abortus": "düşük {value}",
    "ob_dc": "küretaj {value}",
    "ob_ectopic": "dış gebelik {value}",
    "ob_living": "yaşayan çocuk {value}",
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
    "medicines_said": "Medicines the patient said they use: {value}.",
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
    "sex": "The patient gives their sex as {value}.",
    "sex_declined": "The patient prefers not to state their sex.",
    "from_appointment": "From the appointment: {value}.",
    "severity_verbal": "In words, the patient describes the severity as: {value}.",
    "smoking_current": "The patient says they smoke.",
    "smoking_former": "The patient says they used to smoke.",
    "smoking_never": "The patient says they have never smoked.",
    "smoking_amount": "The patient smoked {years} years in total, about {per_day} cigarettes a day.",
    "smoking_years": "The patient says they smoked for {value} years in total.",
    "smoking_per_day": "The patient gives about {value} cigarettes a day.",
    "cp_trigger": "The patient says the chest pain mostly comes: {value}.",
    "cp_character": "The patient describes the chest pain as: {value}.",
    "fever_max": "The patient says the highest temperature was {value} degrees.",
    "fever_days": "The patient says the fever has lasted {value} days.",
    "analgesic_days": "The patient says they take painkillers on {value} days a month.",
    "obstetric": "Pregnancy history: {value}.",
    "ob_gravida": "pregnancies {value}",
    "ob_parite": "births {value}",
    "ob_abortus": "miscarriages {value}",
    "ob_dc": "D&C {value}",
    "ob_ectopic": "ectopic pregnancies {value}",
    "ob_living": "living children {value}",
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
    "medicines_said": "Çocuğunuzun kullandığı ilaçlar: {value}.",
    "allergies": "Çocuğunuzun alerjileri: {value}.",
    "chronic_list": "Çocuğunuzun uzun süreli hastalıkları: {value}.",
    "surgery_list": "Çocuğunuzun geçirdiği ameliyatlar: {value}.",
    "age": "Çocuğunuz {value} yaşında.",
    "sex": "Çocuğunuzun cinsiyeti: {value}.",
    "sex_declined": "Çocuğunuzun cinsiyeti: belirtilmedi.",
    "from_appointment": "Randevu bilgisine göre çocuğunuz: {value}.",
    "severity_verbal": "Çocuğunuzun şikâyetinin şiddetini sözle şöyle anlattınız: {value}.",
    "fever_max": "Çocuğunuzun en yüksek ateşi: {value} derece.",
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
    "medicines_said": "Your child's medicines: {value}.",
    "allergies": "Your child's allergies: {value}.",
    "chronic_list": "Your child's long-term conditions: {value}.",
    "surgery_list": "Your child's past operations: {value}.",
    "age": "Your child is {value} years old.",
    "sex": "Your child's sex: {value}.",
    "sex_declined": "Your child's sex: not stated.",
    "from_appointment": "From the appointment, your child: {value}.",
    "severity_verbal": "In words, you described the severity of your child's complaint as: {value}.",
    "fever_max": "Your child's highest temperature: {value} degrees.",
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
    "medicines_said": "الأدوية التي يستخدمها طفلكم: {value}.",
    "allergies": "الحساسية لدى طفلكم: {value}.",
    "chronic_list": "الحالات المزمنة لدى طفلكم: {value}.",
    "surgery_list": "العمليات التي أجراها طفلكم: {value}.",
    "age": "عمر طفلكم {value} سنة.",
    "sex": "جنس طفلكم: {value}.",
    "sex_declined": "جنس طفلكم: لم يُذكر.",
    "from_appointment": "حسب بيانات الموعد، طفلكم: {value}.",
    "severity_verbal": "وصفتم شدة شكوى طفلكم بالكلمات: {value}.",
    "fever_max": "أعلى حرارة لطفلكم: {value} درجة.",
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
    "medicines_said": "Лекарства ребёнка: {value}.",
    "allergies": "Аллергии ребёнка: {value}.",
    "chronic_list": "Хронические заболевания ребёнка: {value}.",
    "surgery_list": "Операции, перенесённые ребёнком: {value}.",
    "age": "Возраст ребёнка: {value}.",
    "sex": "Пол ребёнка: {value}.",
    "sex_declined": "Пол ребёнка: не указан.",
    "from_appointment": "По данным записи, ребёнок: {value}.",
    "severity_verbal": "Словами Вы описали силу жалобы ребёнка так: {value}.",
    "fever_max": "Самая высокая температура ребёнка (в градусах): {value}.",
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
        "tr": {
            "complaint": "Şikâyet şöyle anlatılıyor: {value}.",
            "sex": "Çocuğun cinsiyeti olarak {value} belirtiliyor.",
            "sex_declined": "Çocuğun cinsiyetinin belirtilmesi istenmiyor.",
            "from_appointment": "Randevu bilgisine göre çocuk: {value}.",
            "fever_max": "Çocuğun ateşinin en yüksek {value} derece olduğu söyleniyor.",
        },
        "en": {
            "complaint": "The complaint as told: {value}.",
            "sex": "The child's sex is given as {value}.",
            "sex_declined": "The parent prefers not to state the child's sex.",
            "from_appointment": "From the appointment, the child: {value}.",
            "fever_max": "The child's highest temperature is given as {value} degrees.",
        },
    },
}
#: The common pack a child department pack is built on.
CHILD_COMMON = "common_cocuk"

#: A medicine's clauses, read in brackets after its name: "Metpamid (mide için)", "Beloc (sabah bir tane)".
MED_CLAUSES: Mapping[str, Mapping[str, str]] = {
    "tr": {"purpose": "{value} için", "prescriber": "{value} yazdı"},
    "en": {"purpose": "for {value}", "prescriber": "prescribed by {value}"},
    "ar": {"purpose": "من أجل {value}", "prescriber": "وصفه: {value}"},
    "ru": {"purpose": "назначение: {value}", "prescriber": "назначил(а): {value}"},
}
#: The answers the medicine clarification records (``clarify.details``), in the words the patient tapped:
#: the signed labels of the booth's clarification screens (patient-web ``medClarify``), first letter lower
#: case. "Other" answers are not read: the patient's own words stand.
MED_LABELS: Mapping[str, Mapping[str, Mapping[str, str]]] = {
    "tr": {
        "indication": {
            "blood_pressure": "tansiyon",
            "diabetes": "şeker",
            "heart": "kalp",
            "cholesterol": "kolesterol",
            "stomach": "mide",
            "pain": "ağrı",
            "thyroid": "tiroit",
            "blood_thinner": "kan sulandırıcı",
            "breathing": "nefes, astım",
            "mood_sleep": "sinir, uyku",
        },
        "prescriber": {
            "family": "aile hekimi",
            "internal": "dahiliye",
            "cardiology": "kardiyoloji",
            "endocrinology": "endokrinoloji",
            "psychiatry": "psikiyatri",
            "neurology": "nöroloji",
            "chest": "göğüs hastalıkları",
        },
        "times": {
            "1": "günde 1",
            "2": "günde 2",
            "3": "günde 3",
            "4": "günde 4 ya da daha fazla",
            "as_needed": "sadece gerektiğinde",
        },
    },
    "en": {
        "indication": {
            "blood_pressure": "blood pressure",
            "diabetes": "diabetes",
            "heart": "heart",
            "cholesterol": "cholesterol",
            "stomach": "stomach",
            "pain": "pain",
            "thyroid": "thyroid",
            "blood_thinner": "blood thinner",
            "breathing": "breathing, asthma",
            "mood_sleep": "nerves, sleep",
        },
        "prescriber": {
            "family": "family doctor",
            "internal": "internal medicine",
            "cardiology": "cardiology",
            "endocrinology": "endocrinology",
            "psychiatry": "psychiatry",
            "neurology": "neurology",
            "chest": "chest diseases",
        },
        "times": {
            "1": "once a day",
            "2": "twice a day",
            "3": "3 times a day",
            "4": "4 or more times a day",
            "as_needed": "only when needed",
        },
    },
    "ar": {
        "indication": {
            "blood_pressure": "ضغط الدم",
            "diabetes": "السكري",
            "heart": "القلب",
            "cholesterol": "الكوليسترول",
            "stomach": "المعدة",
            "pain": "الألم",
            "thyroid": "الغدة الدرقية",
            "blood_thinner": "مميّع للدم",
            "breathing": "التنفس، الربو",
            "mood_sleep": "الأعصاب، النوم",
        },
        "prescriber": {
            "family": "طبيب الأسرة",
            "internal": "الأمراض الباطنية",
            "cardiology": "أمراض القلب",
            "endocrinology": "الغدد الصماء",
            "psychiatry": "الطب النفسي",
            "neurology": "الأعصاب",
            "chest": "الأمراض الصدرية",
        },
        "times": {
            "1": "مرة في اليوم",
            "2": "مرتان في اليوم",
            "3": "3 مرات في اليوم",
            "4": "4 مرات أو أكثر في اليوم",
            "as_needed": "عند الحاجة فقط",
        },
    },
    "ru": {
        "indication": {
            "blood_pressure": "давление",
            "diabetes": "диабет",
            "heart": "сердце",
            "cholesterol": "холестерин",
            "stomach": "желудок",
            "pain": "боль",
            "thyroid": "щитовидная железа",
            "blood_thinner": "разжижение крови",
            "breathing": "дыхание, астма",
            "mood_sleep": "нервы, сон",
        },
        "prescriber": {
            "family": "семейный врач",
            "internal": "терапия",
            "cardiology": "кардиология",
            "endocrinology": "эндокринология",
            "psychiatry": "психиатрия",
            "neurology": "неврология",
            "chest": "пульмонология",
        },
        "times": {
            "1": "1 раз в день",
            "2": "2 раза в день",
            "3": "3 раза в день",
            "4": "4 раза в день или чаще",
            "as_needed": "только при необходимости",
        },
    },
}
#: The list decisions that name a medicine the patient confirmed, corrected, typed or picked.
_NAMED = frozenset({"confirmed", "corrected", "typed", "picked"})
#: Words the patient said around a name that only say it is a medicine ("Beloc ilacı").
_FILLER = frozenset({"ilaç", "ilacı", "ilacım", "hap", "hapı", "tablet", "medicine", "pill"})
_CLAUSE_STRIP = " ,;:.-–—()"


def _rest_of(said: str, heard: str) -> str:
    """The patient's words about a medicine besides its name: "Beloc sabah bir tane" → "sabah bir tane"."""
    said, heard = said.strip(), heard.strip()
    if not heard:
        return ""
    at = said.casefold().find(heard.casefold())
    if at < 0:
        return ""
    rest = f"{said[:at]} {said[at + len(heard) :]}".strip(_CLAUSE_STRIP)
    rest = " ".join(rest.split())
    return "" if rest.casefold() in _FILLER else rest


def _said_not_regular(current_medicines: Any, entries: Iterable[Mapping[str, Any]] | None) -> bool:
    """Pack revision 15 (sign-off item 17): the medicine list is read as "the medicines you said you
    use", not "regularly", when the regular-medicines question was not answered yes or an entry is
    taken only when needed (the clarification's ``times: as_needed``)."""
    if current_medicines != "yes":
        return True
    for e in entries or ():
        clarify = e.get("clarify") if isinstance(e.get("clarify"), Mapping) else {}
        d = clarify.get("details") if isinstance(clarify.get("details"), Mapping) else {}
        if d.get("times") == "as_needed":
            return True
    return False


def medicine_entry_text(entry: Mapping[str, Any], language: str = "tr") -> str:
    """One medicine as the brief reads it: its name (as the patient confirmed, corrected, typed or picked
    it; otherwise the patient's own words), then in brackets what the medicine clarification recorded
    (what it is for, how often, who prescribed it) and the patient's own words about it ("Metpamid (mide
    için)", "Beloc (sabah bir tane)"). Only structured fields are read; a field that is missing leaves the
    patient's words as they are."""
    lang = language if language in MED_LABELS else "tr"
    labels, clauses = MED_LABELS[lang], MED_CLAUSES[lang]
    said = str(entry.get("said") or "").strip()
    heard = str(entry.get("heard") or "").strip() or said
    name = str(entry.get("name") or "").strip()
    named = entry.get("decision") in _NAMED and bool(name)
    head = name if named else heard or said
    rest = _rest_of(said, heard) if said else ""
    if not named and not rest and said and said.casefold() != head.casefold():
        head = said
    clarify = entry.get("clarify") if isinstance(entry.get("clarify"), Mapping) else {}
    d = clarify.get("details") if isinstance(clarify.get("details"), Mapping) else {}
    parts: list[str] = []
    purpose = labels["indication"].get(str(d.get("indication")))
    if purpose:
        parts.append(clauses["purpose"].format(value=purpose))
    if rest:
        parts.append(rest)
    else:
        times = labels["times"].get(str(d.get("times")))
        if times:
            parts.append(times)
    prescriber = labels["prescriber"].get(str(d.get("prescriber")))
    if prescriber:
        parts.append(clauses["prescriber"].format(value=prescriber))
    sep = "؛ " if lang == "ar" else "; "
    return f"{head} ({sep.join(parts)})" if parts and head else head or sep.join(parts)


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


#: Pack revision 17 (sign-off item 12, sim review r19 m8): the staff sentence for a pregnancy the patient
#: stated ("gebe olduğunu belirtiyor"), in place of the "possible pregnancy" label sentence. Staff voice only;
#: the patient's read-back is unchanged. Signed in content/phrases/SIGNOFF.md.
STAFF_PREGNANT_STATED = {"tr": "Gebe olduğunu belirtiyor.", "en": "The patient states she is pregnant."}
#: Pack revision 19 (sign-off item 9, sim review r22 minor): a heart attack in the patient's own heart history
#: is a past one; the staff sentence names it so ("Geçirilmiş kalp krizi.") in place of "Kalp krizi olduğunu
#: belirtiyor.", which read as a heart attack now. Staff voice only; the patient's read-back is unchanged.
#: Signed in content/phrases/SIGNOFF.md.
STAFF_PRIOR_MI = {"tr": "Geçirilmiş kalp krizi.", "en": "Previous heart attack."}


def _pregnancy_stated(answers: Mapping[str, Any]) -> bool:
    """Pack revision 17 (sign-off item 12, sim review r19 m8): the pregnancy is one the patient stated (told
    in her story and confirmed, or with its week answered, ``gestation_weeks``), not only possible."""
    told = str((answers.get("pregnancy") or {}).get("source") or "").startswith("narrative")
    return told or "gestation_weeks" in answers


def _number(v: Any, language: str) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace(".", ",") if language in _DECIMAL_COMMA else str(v)


#: Owner request 2026-12-24: the patient's read-back lists the facts plainly and says once, at the end, that
#: the patient stated them (one closing line, no facts, so no «Düzelt»). Patient voice only.
READBACK_CLOSING = {
    "tr": "Bunları belirttiniz. Doğru mu?",
    "en": "You stated these. Is that correct?",
    "ar": "هذا ما ذكرتموه. هل هو صحيح؟",
    "ru": "Это то, что вы указали. Всё верно?",
}


#: C-MED (#271): a relative answering for an adult patient hears it said for the patient.
READBACK_CLOSING_RELATIVE = {
    "tr": "Hasta için bunları belirttiniz. Doğru mu?",
    "en": "You stated these for the patient. Is that correct?",
    "ar": "هذا ما ذكرتموه عن المريض. هل هو صحيح؟",
    "ru": "Это то, что вы указали о пациенте. Всё верно?",
}


def readback_closing(language: str, *, relative: bool = False) -> str:
    """The closing line of the patient's read-back in ``language`` (Turkish when not signed); ``relative``
    when a relative answered for an adult patient."""
    table = READBACK_CLOSING_RELATIVE if relative else READBACK_CLOSING
    return table.get(language, table["tr"])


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
    """ "a, b ve c" (each word once, in order). Sim review r18 m11: a word another one already says in
    brackets ("şeker hastalığı" beside "diyabet (şeker hastalığı)") is said once."""
    unique = list(dict.fromkeys(w for w in words if w))
    unique = [w for w in unique if not any(o != w and f"({w.casefold()})" in o.casefold() for o in unique)]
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


#: Sim review r18 M9: a site answered "Diğer" with the patient's words kept as its note ("boğaz") reads
#: back as those words, never as "diğer" (the signed sentence, only its value substituted).
SITE_ITEMS = frozenset({"pain_sites", "pain_location"})
SITE_OTHER_CODES = frozenset({"diger", "other"})


def site_note(answers: Mapping[str, Any], item_id: str) -> str | None:
    """The note kept with a site item's answer (its last ``note`` evidence: the patient's words or their
    vault reference, resolved for display), or None."""
    if item_id not in SITE_ITEMS:
        return None
    answer = answers.get(item_id)
    if not isinstance(answer, Mapping):
        return None
    notes = [
        str(ev["ref"])
        for ev in answer.get("evidence") or []
        if isinstance(ev, Mapping)
        and ev.get("kind") == "note"
        and isinstance(ev.get("ref"), str)
        and ev["ref"]
    ]
    return notes[-1] if notes else None


def _step_of(item_id: str, section: str) -> str:
    return CATEGORY.get(item_id) or _SECTION_STEP.get(section, "other")


#: Where a fact is filed in the doctor's story field when that is not the step the brief reads it in:
#: who the patient is and a current pregnancy open the complaint line, what the patient declared about
#: their own record is past history, and only declared height and weight are declared measurements.
_NOTE_STEP: Mapping[str, str] = {
    **dict.fromkeys(
        (
            "age_years",
            "sex",
            "infant_under_3_months",
            "pregnancy",
            "pregnancy_confirmed",
            "gestation_weeks",
            "lmp_days_ago",
        ),
        "complaint",
    ),
    **dict.fromkeys(("fall_risk", "blood_group", "father_blood_group"), "past"),
    "alcohol_use": "social",
}


def note_step(item_id: str, section: str) -> str:
    """The :data:`NOTE_HEADINGS` key of a fact in the doctor's story field. It follows the fact's own
    topic whatever the answer was: a "no" or a "don't know" about an allergy is filed under the
    allergies, not among the symptoms."""
    if item_id.startswith("allerg"):
        return "allergies"
    return _NOTE_STEP.get(item_id) or _step_of(item_id, section)


#: Sim review r17 m3: a range said with the number ("4 5 ay", "4-5 ay", "4 ile 5"): two close numbers.
_RANGE = re.compile(r"(?<![\d.,])(\d{1,3})\s*(?:-|–|/|,|\bile\b|\bveya\b|\bya da\b)?\s*(\d{1,3})(?![\d.,])")


def range_said(answer: Mapping[str, Any] | None, n: Any) -> str | None:
    """Sim review r17 m3: "4-5" when the answer's own words (its ``note`` evidence, the patient's reply)
    gave a range of two close numbers whose upper end is the recorded number ``n`` ("4 5 ay oldi" → 5
    recorded): the read-back says the range as said, never one end of it. None otherwise."""
    if not isinstance(answer, Mapping) or isinstance(n, bool) or not isinstance(n, int | float):
        return None
    for ev in answer.get("evidence") or []:
        if not isinstance(ev, Mapping) or ev.get("kind") != "note" or not isinstance(ev.get("ref"), str):
            continue
        for m in _RANGE.finditer(ev["ref"]):
            low, high = int(m.group(1)), int(m.group(2))
            if high == n and 0 < high - low <= 2:
                return f"{low}-{high}"
    return None


def with_onset_range(
    text: str, rows: Iterable[Mapping[str, Any]], answers: Mapping[str, Any], language: str
) -> str:
    """Sim review r17 m3: the read-back's onset "5 ay önce" as "4-5 ay önce" when the onset count's own
    reply gave that range (``range_said`` over the row's note, its evidence resolved to the patient's
    words). Display only; the recorded number is unchanged."""
    rows = list(rows)
    for r in rows:
        unit = _ONSET_COUNTS.get(str(r.get("item_id")))
        if unit is None or unit not in AGO.get(language, {}):
            continue
        n = (answers.get(str(r["item_id"])) or {}).get("value")
        said = range_said(r, n)
        if said is None:
            continue
        ranged = ago(language, unit, n, said)
        if ranged not in text:
            text = text.replace(ago(language, unit, n), ranged, 1)
    return _with_told_onset_range(text, rows, answers, language)


#: Days of one onset unit, as ``summary._onset_bucket`` counts them.
_UNIT_DAYS = {"gun": 1, "hafta": 7, "ay": 30, "yil": 365}
_DURATION_UNIT = {"day": "gun", "week": "hafta", "month": "ay", "year": "yil"}


def onset_range_said(text: str) -> tuple[int, int, str] | None:
    """C-TRAIN test_m3 (v1.0.0 hotfix): the onset range the patient said ("4 5 aydır", "4-5 ay oldu",
    "4 ile 5 ay önce") as (low, high, unit code): two close whole numbers of one unit. None otherwise."""
    from .understand import parse_duration

    d = parse_duration(text)
    unit = _DURATION_UNIT.get(d.unit) if d is not None else None
    if d is None or unit is None or not d.is_range or d.amount is None or d.amount_high is None:
        return None
    low, high = d.amount, d.amount_high
    if not (float(low).is_integer() and float(high).is_integer() and 0 < high - low <= 2 and low >= 1):
        return None
    return int(low), int(high), unit


def _onset_texts(row: Mapping[str, Any]) -> list[str]:
    """The patient's own words behind the onset row: its note (the answer's words) and its story span."""
    out: list[str] = []
    for ev in row.get("evidence") or []:
        if not isinstance(ev, Mapping) or not isinstance(ev.get("ref"), str):
            continue
        if ev.get("kind") == "note":
            out.append(ev["ref"])
        elif ev.get("kind") == "narrative_span":
            turn, _, span = ev["ref"].rpartition("#")
            start, _, end = span.partition("-")
            if start.isdigit() and end.isdigit() and int(start) < int(end) <= len(turn):
                out.append(turn[int(start) : int(end)])
    return out


def _with_told_onset_range(
    text: str, rows: Iterable[Mapping[str, Any]], answers: Mapping[str, Any], language: str
) -> str:
    """C-TRAIN test_m3 (v1.0.0 hotfix): the onset said as a range ("4 5 aydır") is kept as the signed
    bucket ("Birkaç ay önce ya da daha da önce", no single number to store); the read-back repeats the
    range as told ("4-5 ay önce") when it falls in that bucket. Display only: the stored answer, the
    record and the form keep the bucket."""
    from .summary import _onset_bucket

    if language not in AGO:
        return text
    code = (answers.get("onset") or {}).get("value")
    for r in list(rows):
        if (
            r.get("item_id") != "onset"
            or r.get("status") != "answered"
            or not isinstance(r.get("value_tr"), str)
        ):
            continue
        # The row may already carry the patient's words after the label ("… önce (4 5 ay oldu)").
        bucket = r["value_tr"].split(" (", 1)[0]
        for said in _onset_texts(r):
            found = onset_range_said(said)
            if found is None:
                continue
            low, high, unit = found
            if code != _onset_bucket(high * _UNIT_DAYS[unit]) or code != _onset_bucket(
                low * _UNIT_DAYS[unit]
            ):
                continue
            ranged = ago(language, unit, high, f"{low}-{high}")
            # Only the onset sentence itself ("Şikâyetiniz … başladı."), never the same words elsewhere
            # (the patient's own quoted complaint "birkaç gün önce başladı" is never rewritten).
            for template in _ONSET_SENTENCES:
                before, _, after = template.partition("{value}")
                for shown in (bucket[:1].lower() + bucket[1:], bucket):
                    sentence = f"{before}{shown}{after}"
                    if shown and sentence in text:
                        return text.replace(sentence, f"{before}{ranged}{after}", 1)
    return text


#: Every onset sentence the read-back may say (patient, staff and child voices, each language).
_ONSET_SENTENCES = tuple(
    dict.fromkeys(
        t["onset"]
        for t in (
            _PATIENT_TR,
            _PATIENT_EN,
            _PATIENT_AR,
            _PATIENT_RU,
            _STAFF_TR,
            _STAFF_EN,
            _CHILD_PATIENT_TR,
            _CHILD_PATIENT_EN,
            _CHILD_PATIENT_AR,
            _CHILD_PATIENT_RU,
        )
        if isinstance(t.get("onset"), str) and "{value}" in t["onset"]
    )
)


def _onset_of(
    by_id: Mapping[str, Mapping[str, Any]], answers: Mapping[str, Mapping[str, Any]], lang: str
) -> tuple[str | None, set[str]]:
    """The onset as one value ("3 hafta önce") and the onset rows it already says (read once)."""
    answered = {i for i, r in by_id.items() if r.get("status") == "answered"}

    def value_of(item_id: str) -> Any:
        return (answers.get(item_id) or {}).get("value")

    def number_of_answer(item_id: str) -> int | float | None:
        v = value_of(item_id)
        ok = item_id in answered and isinstance(v, int | float) and not isinstance(v, bool)
        return v if ok else None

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
    # Sim review r13 m11: the onset number asked after a bucket answer is read in the onset sentence
    # ("3 hafta önce"), once; the amount and unit the onset answer already gave are then not repeated.
    amount_now = number_of_answer("onset_amount")
    for count_id, unit in _ONSET_COUNTS.items():
        n = number_of_answer(count_id)
        if n is None or onset_text is None:
            continue
        same = amount_now == n and value_of("onset_unit") == unit
        if not same and amount_now is None and unit in AGO.get(lang, {}):
            onset_text = ago(lang, unit, n, range_said(answers.get(count_id), n))
            same = True
        if same:
            skip.update((count_id, "onset_amount", "onset_unit") if "onset" in answered else (count_id,))
    if onset_text is not None or any(number_of_answer(c) is not None for c in _ONSET_COUNTS):
        # Form audit 2026-12-24 (C-FORM item 6): once the onset is known, an onset count left unknown is
        # no "bilmediğini söylüyor" ("dün" and "doesn't know the days" in one story).
        skip.update(
            i
            for i in (*_ONSET_COUNTS, "onset_amount", "onset_unit")
            if by_id.get(i, {}).get("status") == "unknown"
        )
    return onset_text, skip


def story_text(
    pack: CompiledPack,
    rows: Iterable[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
    language: str = "tr",
    *,
    voice: str = "patient",
    localized: LocalizedPack | None = None,
    told: Mapping[str, str] | None = None,
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    said: Mapping[str, str] | None = None,
    contradicted: Mapping[str, Any] | None = None,
) -> str:
    """The story brief from the summary rows (``item_id``, ``label_tr``, ``value_tr``, ``status``, in the
    summary's language) and the confirmed answers (their codes and numbers).

    Only rows with status ``answered`` or ``unknown`` are read (P2, P9): a skipped or unasked item is never
    stated, least of all as a negative. ``told`` (staff voice only): ``{item_id: shown value}`` of facts
    told but not confirmed, read last in one sentence marked as unconfirmed. ``lists``: ``{item_id:
    entries}`` recorded with a list answer (the API reads them from the vault); an answered medicine list
    is then read entry by entry (:func:`medicine_entry_text`) instead of as the reply's text. ``said`` (staff
    voice only, sim review r30 T5): ``{item_id: words}`` of "Bilmiyorum" answers the patient gave words to (a
    0-10 question answered "orta"): the item is not listed as not known, it is read with the signed "fact"
    template and the words under the signed staff label ("Şikâyetin şiddeti: Hastanın sözleri: orta.")."""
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

    # C-MED ruling 8020546853 (staff voice): an answer that contradicts what the story told is not read as a
    # bare "no" ("Yakın zamanda yaralanma olmadığını belirtti"); the contradiction is stated instead (below).
    against = {i: v for i, v in (contradicted or {}).items() if voice == "staff" and i in pack.items}
    shown = [
        r
        for r in rows
        if str(r.get("item_id")) not in against
        and r.get("status") in {"answered", "unknown"}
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
        note = site_note(answers, item_id)
        return [
            note if note is not None and c in SITE_OTHER_CODES else _lower_first(opts[c], lang)
            for c in codes
            if c in opts and c not in NONE_CODES
        ]

    onset_text, skip = _onset_of(by_id, answers, lang)
    # The yes of a list item whose list is answered: the list says it. Sim review r13 m11: so is a "no" of
    # the medicines question once a medicine list is answered (the list was told after it).
    skip.update(y for y, lst in _LIST_OF.items() if lst in answered and value_of(y) == "yes")
    if "medicine_list" in answered and value_of("current_medicines") == "no":
        skip.add("current_medicines")
    # Pain site: the sites and the location in one sentence, said at the first of them that has words.
    sites = value_of("pain_sites")
    site_only = words("pain_sites", sites) if "pain_sites" in answered and isinstance(sites, list) else []
    location_words = (
        words("pain_location", [value_of("pain_location")]) if "pain_location" in answered else []
    )
    # Sim review r14 m14: "diz" beside "sağ diz" names the same site again.
    in_sites = {x for w in site_only for x in [w, *w.split()]}
    site_words = site_only + [w for w in location_words if w not in in_sites]

    def number_of(item_id: str) -> int | float | None:
        v = value_of(item_id)
        ok = item_id in answered and isinstance(v, int | float) and not isinstance(v, bool)
        return v if ok else None

    # Sim review r14 m14: a pain score equal to the severity (derived from it) says the number again.
    if number_of("pain_score") is not None and number_of("pain_score") == number_of("severity"):
        skip.add("pain_score")
    # Obstetric numbers: one sentence, said at the first of them.
    obstetric = [
        t[key].format(value=_number(number_of(i), lang))
        for i, key in _OBSTETRIC.items()
        if number_of(i) is not None
    ]
    # Smoking: the years and the cigarettes a day in one sentence when both are answered.
    smoked = (number_of("smoking_years"), number_of("smoking_per_day"))
    # 12-24 demo review: the appointment's age and sex, one sentence, said at the first of them.
    appointment: dict[str, str] = {}
    for item_id in _FROM_APPOINTMENT:
        if item_id not in answered or (answers.get(item_id) or {}).get("source") != "appointment":
            continue
        if item_id == "sex":
            sex_words = words("sex", [value_of("sex")]) if value_of("sex") != _SEX_DECLINED else []
            if sex_words:
                appointment["sex"] = sex_words[0]
        elif number_of(item_id) is not None:
            if lang == "tr":
                appointment[item_id] = _clause(str(by_id[item_id]["value_tr"]))
            else:
                # The row's "61 yaş" is Turkish; the other languages say the number with their own word.
                appointment[item_id] = _APPOINTMENT_AGE[lang].format(value=_number(number_of(item_id), lang))
    appointment_parts = [appointment[i] for i in _FROM_APPOINTMENT if i in appointment]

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
            words_said = (said or {}).get(item_id) if voice == "staff" else None
            if words_said:
                step.sentences.append(say("fact", label=label, value=words_said))
            else:
                unknown.append(_lower_first(label, lang))
            continue
        rendered = _clause(str(r["value_tr"]))
        if item_id == "onset" or (item_id == "onset_amount" and "onset" not in answered):
            step.sentences.append(say("onset", value=_lower_first(_clause(onset_text or rendered), lang)))
        elif item_id in _OBSTETRIC and number_of(item_id) is not None:
            if obstetric:
                step.sentences.append(say("obstetric", value=_join(obstetric, lang)))
                obstetric = []
        elif item_id in ("smoking_years", "smoking_per_day") and number_of(item_id) is not None:
            if None not in smoked:  # said once, at the first of the two
                step.sentences.append(
                    say("smoking_amount", years=_number(smoked[0], lang), per_day=_number(smoked[1], lang))
                )
                skip.update(("smoking_years", "smoking_per_day"))
            else:
                step.sentences.append(say(item_id, value=_number(number_of(item_id), lang)))
        elif item_id in _NUMBERS and number_of(item_id) is not None:
            step.sentences.append(say(_NUMBERS[item_id], value=_number(value, lang)))
        elif item_id in appointment:
            if appointment_parts:
                step.sentences.append(
                    say("from_appointment", value=_SEPARATOR.get(lang, ", ").join(appointment_parts))
                )
                appointment_parts = []
        elif item_id == "severity_verbal" and words(item_id, [value]):
            verbal = _SEVERITY_VERBAL_WORDS.get(lang, {}).get(str(value)) or words(item_id, [value])[0]
            step.sentences.append(say("severity_verbal", value=verbal))
        elif item_id == "sex" and value == _SEX_DECLINED:
            step.sentences.append(say("sex_declined"))
        elif item_id == "sex" and words(item_id, [value]):
            step.sentences.append(say("sex", value=words(item_id, [value])[0]))
        elif item_id == "smoking" and value in _SMOKING:
            step.sentences.append(say(f"smoking_{value}"))
        elif item_id == "cp_trigger" and words(item_id, [value]):
            step.sentences.append(say("cp_trigger", value=words(item_id, [value])[0]))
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
        elif item_id == "pregnancy" and value == "yes" and voice == "staff" and _pregnancy_stated(answers):
            # Pack revision 17 (sign-off item 12, sim review r19 m8): staff voice only.
            step.sentences.append(STAFF_PREGNANT_STATED.get(lang, STAFF_PREGNANT_STATED["tr"]))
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
            elif item_id == "heart_history" and voice == "staff" and "heart_attack" in value:
                # Pack revision 19 (sign-off item 9): staff voice only.
                step.sentences.append(STAFF_PRIOR_MI.get(lang, STAFF_PRIOR_MI["tr"]))
                step.yes += words(item_id, [c for c in value if c != "heart_attack"])
            elif item_id in NOUN_LISTS and picked:
                step.yes += picked
            elif item_id == "cp_character" and picked:
                step.sentences.append(say("cp_character", value=_join(picked, lang)))
            elif item_id == "family_history" and picked:
                step.sentences.append(say("family", value=_join(picked, lang)))
            else:
                step.sentences.append(say("fact", label=label, value=rendered))
        elif item_id in _OWN and rendered:
            shown_value = _lower_first(rendered, lang) if item.kind != "free_text" else rendered
            entries = (lists or {}).get(item_id) if _OWN[item_id] == "medicines" else None
            if entries:
                shown_value = _join((medicine_entry_text(e, lang) for e in entries), lang) or shown_value
            key = _OWN[item_id]
            if key == "medicines" and _said_not_regular(value_of("current_medicines"), entries):
                key = "medicines_said"
            # Outside the complaint (read in its own order), a list's sentence leads its step.
            (step.sentences if step_name == "complaint" else step.first).append(say(key, value=shown_value))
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
    if against:
        for i in pack.item_order:
            if i in against:
                answer = (answers.get(i) or {}).get("value")
                label = (localized.labels.get(i) if localized is not None else None) or pack.items[i].label_tr
                out.append(contradiction_text(label, against[i], answer, options_of(i)))
    return " ".join(out)


#: C-MED ruling 8020546853 (staff voice, Turkish; wording for the owner's revision-30 sign-off): a told fact
#: the patient's answer then contradicted.
CONTRADICTION_TR = "Çelişki: {label}: hikâyede “{told}” anlattı; soruda “{answer}” dedi."
_YES_NO_TR = {"yes": "Evet", "no": "Hayır", "unknown": "Bilmiyorum"}


def contradiction_text(label: str, told: Any, answer: Any, options: Mapping[str, str]) -> str:
    def shown(v: Any) -> str:
        if isinstance(v, list):
            return ", ".join(shown(x) for x in v)
        return str(_YES_NO_TR.get(v) or options.get(v) or v)

    return CONTRADICTION_TR.format(label=label, told=shown(told), answer=shown(answer))


# --------------------------------------------------------------------------- fact-cited sentences
# The on-prem note and story lanes (services/inference, lanes/grounding.py) let a model write sentences
# that cite the facts they state. A sentence that fails a check is replaced by the signed template
# sentence of the facts it cited, and the whole text is these sentences when no model answers. So the
# brief is also available sentence by sentence, each naming its facts.

#: Facts the signed templates read in one sentence (the onset with its number, the cigarettes with the
#: years, a list with the yes that opened it, ...). Any other fact is a sentence of its own.
_TOGETHER: tuple[frozenset[str], ...] = (
    frozenset({"onset", "onset_amount", "onset_unit", *_ONSET_COUNTS}),
    frozenset({"smoking_years", "smoking_per_day"}),
    frozenset(_OBSTETRIC),
    frozenset(SITE_ITEMS),
    frozenset({"severity", "pain_score"}),
    frozenset(_FROM_APPOINTMENT),
    *(frozenset(pair) for pair in _LIST_OF.items()),
)
#: The order the sentences are read in: the brief's own (a "no" of the complaint or of a symptom is a
#: pertinent negative; the "don't know" answers follow them).
_SENTENCE_ORDER = ("complaint", "symptoms", "negatives", "unknown", *STEPS[3:])

#: The sub-headings of the doctor's story field, in the form's order (docs/contracts/onprem-v1.md,
#: section 10.1), by the step a sentence belongs to.
NOTE_HEADINGS: Mapping[str, str] = {
    "complaint": "Şikâyet ve seyir",
    "symptoms": "Eşlik eden belirtiler",
    "negatives": "Eşlik eden belirtiler",
    "unknown": "Eşlik eden belirtiler",
    "past": "Özgeçmiş",
    "medicines": "İlaçlar",
    "allergies": "Alerjiler",
    "family": "Soygeçmiş",
    "social": "Alışkanlıklar",
    "other": "Beyan edilen ölçümler",
}


@dataclass(frozen=True)
class TemplateSentence:
    """One signed template sentence (now and then two, read together) and the facts it states."""

    fact_ids: tuple[str, ...]
    #: A :data:`STEPS` member, or ``"unknown"`` for a "don't know" answer.
    step: str
    #: ``"yes"``, ``"no"``, ``"unknown"``, or ``"value"`` for anything that is not a plain yes or no.
    polarity: str
    text: str


def _polarity(row: Mapping[str, Any], value: Any) -> str:
    if row.get("status") == "unknown":
        return "unknown"
    if value == "no" or value == "never":
        return "no"
    if isinstance(value, list) and value and all(c in NONE_CODES for c in value):
        return "no"
    return "yes" if value == "yes" else "value"


def template_sentences(
    pack: CompiledPack,
    rows: Iterable[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
    language: str = "tr",
    *,
    voice: str = "patient",
    localized: LocalizedPack | None = None,
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> list[TemplateSentence]:
    """The brief of :func:`story_text` as sentences that each name the facts they state, in the brief's
    order. Same rows, answers and templates; nothing is worded here.

    A "no" and a "don't know" are always a sentence of their own (one fact per negative sentence), so
    replacing one sentence can never drop or flip another negative. Facts the templates read together
    (:data:`_TOGETHER`) stay in one sentence."""
    if voice not in TEMPLATES:
        raise ValueError(f"unknown voice {voice!r}")
    shown = [
        r
        for r in rows
        if r.get("status") in {"answered", "unknown"}
        and str(r.get("item_id")) in pack.items
        and r.get("label_tr")
        and r.get("value_tr") is not None
    ]
    by_id = {str(r["item_id"]): r for r in shown}

    def value_of(item_id: str) -> Any:
        return (answers.get(item_id) or {}).get("value")

    polarity = {i: _polarity(r, value_of(i)) for i, r in by_id.items()}
    # As in the brief: a "no" to the medicines question is not read once a medicine list is answered.
    if by_id.get("medicine_list", {}).get("status") == "answered" and value_of("current_medicines") == "no":
        polarity.pop("current_medicines", None)
    # 12-24 demo review (C-FORM v1.0.1): as in the brief, an onset count left "Bilmiyorum" is not read once
    # the onset is known; read alone it said "2 gün önce başlamış" and "bilmediğini: başlayalı geçen hafta".
    _, onset_skip = _onset_of(by_id, answers, language if language in TEMPLATES[voice] else "tr")
    for item_id in onset_skip:
        if polarity.get(item_id) == "unknown":
            polarity.pop(item_id)

    groups: list[tuple[str, ...]] = []
    placed: set[str] = set()
    for item_id in polarity:
        if item_id in placed:
            continue
        group = (item_id,)
        if polarity[item_id] not in ("no", "unknown"):
            together = next((t for t in _TOGETHER if item_id in t), frozenset())
            group = tuple(
                i
                for i in polarity
                if i == item_id or (i in together and polarity[i] not in ("no", "unknown"))
            )
        placed.update(group)
        groups.append(group)

    out: list[TemplateSentence] = []
    for group in groups:
        text = story_text(
            pack, [by_id[i] for i in group], answers, language, voice=voice, localized=localized, lists=lists
        )
        if not text:
            continue
        first = group[0]
        kind = polarity[first] if len(group) == 1 else "value"
        step = _step_of(first, pack.items[first].section)
        if kind == "unknown":
            step = "unknown"
        elif kind == "no" and step in ("complaint", "symptoms"):
            step = "negatives"
        out.append(TemplateSentence(group, step, kind, text))
    out.sort(key=lambda s: _SENTENCE_ORDER.index(s.step))
    return out


def sentence_for(
    pack: CompiledPack,
    rows: Iterable[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
    fact_ids: Iterable[str],
    language: str = "tr",
    *,
    voice: str = "patient",
    localized: LocalizedPack | None = None,
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> str:
    """The signed template text of exactly these facts, in ``voice`` ("" when none of them is shown)."""
    wanted = set(fact_ids)
    return story_text(
        pack,
        [r for r in rows if str(r.get("item_id")) in wanted],
        answers,
        language,
        voice=voice,
        localized=localized,
        lists=lists,
    )


def fact_sheet(
    pack: CompiledPack,
    rows: Iterable[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
    language: str = "tr",
    *,
    voice: str = "patient",
    localized: LocalizedPack | None = None,
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """What the note and story lanes are sent: the confirmed facts and their signed template sentences
    in ``voice`` (``{"facts": [...], "templates": [...]}``).

    Only confirmed answers are read (rows with status ``answered`` or ``unknown``, P2): a fact the patient
    told but has not confirmed is never part of it. Each fact carries how it was answered (``polarity``)
    and the template-only classes the signed pack knows: a red-flag item, an input of a RED rule, the
    medicines, the allergies, pregnancy and the obstetric numbers, and the family history. A model never
    words those."""
    from .answerer import child_reported
    from .frontier import red_rule_inputs

    rows = list(rows)
    lines = template_sentences(pack, rows, answers, language, voice=voice, localized=localized, lists=lists)
    by_id = {str(r.get("item_id")): r for r in rows}
    rule_inputs = red_rule_inputs(pack)
    facts: list[dict[str, Any]] = []
    for line in lines:
        for item_id in line.fact_ids:
            item = pack.items[item_id]
            step = _step_of(item_id, item.section)
            classes = [
                name
                for name, holds in (
                    ("red_flag", item.red_flag),
                    ("red_rule_input", item_id in rule_inputs),
                    ("medicine_dose", step == "medicines"),
                    ("allergy", step == "allergies"),
                    ("pregnancy", item_id.startswith("pregnan") or item_id in _OBSTETRIC),
                    ("family_history", step == "family"),
                )
                if holds
            ]
            facts.append(
                {
                    "id": item_id,
                    "label_tr": str(by_id[item_id]["label_tr"]),
                    "value_tr": str(by_id[item_id]["value_tr"]),
                    "polarity": line.polarity
                    if len(line.fact_ids) == 1
                    else _polarity(by_id[item_id], (answers.get(item_id) or {}).get("value")),
                    "classes": classes,
                }
            )
            if (answers.get(item_id) or {}).get("by") == "child" and child_reported(pack, item_id):
                # RB-47: a red-flag, medicine, allergy, dose or numeric answer the child gave is marked
                # for the doctor. Absent on every other fact, so their sheets hash as before.
                facts[-1]["reported_by"] = "child"
    templates = [
        {
            "fact_ids": list(line.fact_ids),
            # The doctor's note files a sentence by its topic; the patient's story keeps the brief's steps.
            "step": note_step(line.fact_ids[0], pack.items[line.fact_ids[0]].section)
            if voice == "staff"
            else line.step,
            "text": line.text,
        }
        for line in lines
    ]
    return {"facts": facts, "templates": templates}


def sheet_lines(sheet: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The signed template sentences of a :func:`fact_sheet`, plus the generic signed
    "<label>: <value>." for a fact none of them states: every confirmed fact has a sentence."""
    stated = {i for t in sheet["templates"] for i in t["fact_ids"]}
    generic = [
        {
            "fact_ids": [f["id"]],
            "step": "other",
            "text": f"{f['label_tr'].strip().rstrip('.:') or 'Bilgi'}: {f['value_tr'].strip().rstrip('.')}.",
        }
        for f in sheet["facts"]
        if f["id"] not in stated
    ]
    return [*sheet["templates"], *generic]


def sentence_record(
    n: int, text: str, fact_ids: Iterable[str], origin: str = "template", recordable: bool = True
) -> dict[str, Any]:
    """One sentence of a stored note or story: its number, text, the hash of that text, who worded it
    (``"template"`` or ``"model"``), the facts it states and whether it may be read for a recording."""
    return {
        "n": n,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "origin": origin,
        "fact_ids": list(fact_ids),
        "recordable": recordable,
    }


def cut_words(text: str, limit: int) -> str:
    """``text`` on one line within ``limit`` characters, cut at a word boundary (the complaint field)."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit + 1].rsplit(" ", 1)[0][:limit].rstrip(" ,;:")


def note_text(sentences: Iterable[tuple[str, str]]) -> str:
    """The doctor's story field from ``(step, sentence)`` pairs: one line per sub-heading of
    :data:`NOTE_HEADINGS`, in the form's order; a heading with no sentence is left out."""
    by_heading: dict[str, list[str]] = {h: [] for h in NOTE_HEADINGS.values()}
    for step, text in sentences:
        # One line per heading: a line break inside a reply must not read as a heading of its own.
        by_heading[NOTE_HEADINGS.get(step, NOTE_HEADINGS["other"])].append(" ".join(text.split()))
    return "\n".join(f"{h}: {' '.join(lines)}" for h, lines in by_heading.items() if lines)


#: Sim review r16 m8: yes/no findings that say the same thing ("Eforla nefes darlığı" and "Göğüs ağrısıyla
#: nefes darlığı" from "nefesim daralıyı yokuşta"): with both "yes", the short brief does not name the
#: second (the full story and its summary row still read it).
SAME_FINDING = (("exertional_dyspnea", "cp_breathless"),)


def _said_twice(is_yes: Any) -> set[str]:
    """Sim review r16 m8: the second item of each ``SAME_FINDING`` pair when both are "yes"."""
    return {b for a, b in SAME_FINDING if is_yes(a) and is_yes(b)}


#: Owner report 2026-12 (end-check read-back too long and raw): at most this many told findings are named
#: in the patient's brief; every one of them stays in the summary rows the patient checks one by one.
BRIEF_FINDINGS_MAX = 4
#: The complaint's own presence answers named in the brief's first sentence.
BRIEF_COMPLAINT_MAX = 3
#: The brief's sentences at most (owner report 2026-12).
BRIEF_SENTENCES_MAX = 5


def _told_in_story(answers: Mapping[str, Mapping[str, Any]], item_id: str) -> bool:
    """Sim review r17 M9: the answer rests on the patient's story (its evidence names a story span)."""
    evidence = (answers.get(item_id) or {}).get("evidence") or []
    return any(isinstance(e, Mapping) and e.get("kind") == "narrative_span" for e in evidence)


def _told_at(answers: Mapping[str, Mapping[str, Any]], item_id: str) -> tuple[str, int] | None:
    """Sim review r19 m7: where in the story the answer was first told: its earliest story span as (the
    turn's text reference, the span's start). The references are time-ordered ids, so an earlier turn
    sorts first. None when the answer rests on no story span."""
    out: list[tuple[str, int]] = []
    for e in (answers.get(item_id) or {}).get("evidence") or []:
        if isinstance(e, Mapping) and e.get("kind") == "narrative_span" and isinstance(e.get("ref"), str):
            ref, _, span = str(e["ref"]).rpartition("#")
            start = span.partition("-")[0]
            out.append((ref, int(start)) if ref and start.isdigit() else (str(e["ref"]), 0))
    return min(out) if out else None


def _site_in(sites: Iterable[str], labels: Iterable[str]) -> bool:
    """Sim review r19 m7: do the labels already name a site ("göğüs ağrısı" names "göğüs")? Sides and
    "ve" are no site words."""
    said = " ".join(labels).casefold()
    return any(
        w.casefold() in said for site in sites for w in site.split() if w.casefold() not in _SIDE_WORDS
    )


_SIDE_WORDS = frozenset({"sağ", "sol", "ve", "right", "left", "and"})


def brief_text(
    pack: CompiledPack,
    rows: Iterable[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
    language: str = "tr",
    *,
    localized: LocalizedPack | None = None,
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> str:
    """The patient's read-back: a brief history of today's visit (owner report 2026-12: "a brief history
    of the patient for that day, not a random text, and not so long, so the user doesn't churn").

    At most five short sentences, only from the signed patient templates of :data:`TEMPLATES` filled with
    signed labels and value texts: today's complaint first (its presence answers in the ``complaint``
    section, else where the pain is, else that there is pain now), when it started (once), the other told
    findings (red flags first, at most :data:`BRIEF_FINDINGS_MAX`), the regular medicines and the
    allergies. No signed template joins the complaint and its onset in one sentence, so they are two.
    Never the chief complaint's free text (the patient's raw story, which may name other people), never
    a negative, an "I don't know" or past history: every answer stays in the summary rows,
    each checkable and editable on its own. The same answers always give the same text (P15)."""
    lang = language if language in TEMPLATES["patient"] else "tr"
    t = dict(TEMPLATES["patient"][lang])
    if CHILD_COMMON in pack.source_pack_ids:
        t.update(CHILD_TEMPLATES["patient"].get(lang, {}))
    options_of = (
        (lambda i: localized.options.get(i, {}))
        if localized is not None
        else (lambda i: {o.code: o.text_tr for o in pack.items[i].options})
    )
    shown = [
        r
        for r in rows
        if r.get("status") == "answered"
        and str(r.get("item_id")) in pack.items
        and r.get("label_tr")
        and r.get("value_tr") is not None
    ]
    by_id = {str(r["item_id"]): r for r in shown}

    def value_of(item_id: str) -> Any:
        return (answers.get(item_id) or {}).get("value")

    def say(key: str, **kw: str) -> str:
        return _upper_first(t[key].format(**kw), lang)

    def words(item_id: str, codes: Iterable[Any]) -> list[str]:
        opts = options_of(item_id)
        note = site_note(answers, item_id)
        return [
            note if note is not None and c in SITE_OTHER_CODES else _lower_first(opts[c], lang)
            for c in codes
            if c in opts and c not in NONE_CODES
        ]

    # The told findings: the complaint's own presence questions (section ``complaint``: the department's
    # main symptoms, "Göğüs ağrısı", "Çarpıntı", "Kaşıntı") and the other symptoms, red flags first.
    complaint: list[tuple[bool, str]] = []
    others: list[tuple[bool, str]] = []
    #: Sim review r17 M9: the findings the patient told in the story (the chief complaint's own words).
    in_story: set[str] = set()
    #: Sim review r19 m7: where in the story each told finding was first said.
    told_at: dict[str, tuple[str, int]] = {}
    said_twice = _said_twice(lambda i: i in by_id and value_of(i) == "yes")
    for item_id, r in by_id.items():
        item = pack.items[item_id]
        if _step_of(item_id, item.section) not in ("complaint", "symptoms") or item_id in _YES_NO_OWN:
            continue
        if item_id in said_twice:
            continue
        into = complaint if item.section == "complaint" else others
        value = value_of(item_id)
        told = _told_in_story(answers, item_id)
        if item.kind == "yes_no" and value == "yes":
            label = _lower_first(str(r["label_tr"]), lang)
            into.append((item.red_flag, label))
            if told:
                in_story.add(label)
                told_at[label] = _told_at(answers, item_id) or ("", 0)
        elif item.kind == "multi_choice" and item_id in NOUN_LISTS and isinstance(value, list):
            found = words(item_id, value)
            into += [(item.red_flag, w) for w in found]
            if told:
                in_story.update(found)
                told_at.update({w: _told_at(answers, item_id) or ("", 0) for w in found})

    # Sim review r17 M9: within the complaint's own answers the ones the story told come first, and a
    # pain that only gates a minor module (``MINOR_COMPLAINT_MODULES``: the belly pain beside the
    # hyperglycaemia picture, sign-off item 25) goes last whenever another complaint answer is named.
    minor = {_lower_first(str(by_id[i]["label_tr"]), lang) for i in MINOR_COMPLAINT_MODULES if i in by_id}
    lead_words = {w for _, w in complaint if w not in minor}

    def rank(w: str) -> int:
        return 2 if w in minor and lead_words else 0 if w in in_story else 1

    def first(found: list[tuple[bool, str]], n: int) -> list[str]:
        return [w for _, w in sorted(found, key=lambda f: (not f[0], rank(f[1])))][:n]

    out: list[str] = []
    # 1. Today's complaint first, by its signed labels: its presence answers, else where the pain is, else
    # that there is pain now. (Coordinator follow-up 2026-12: the brief names the complaint first.)
    sites = value_of("pain_sites")
    site_only = words("pain_sites", sites) if "pain_sites" in by_id and isinstance(sites, list) else []
    location_words = words("pain_location", [value_of("pain_location")]) if "pain_location" in by_id else []
    # Sim review r16 m8: the same fold as the read-back ("sağ diz" beside "diz" names one site once).
    in_sites = {x for w in site_only for x in [w, *w.split()]}
    site_words = site_only + [w for w in location_words if w not in in_sites]
    # Sim review r17 M9: when the complaint's own answers and the pain site were only answered to
    # questions while the story told other findings ("çok su içmek, hep susamak" … "karın, biraz"), the
    # findings the patient told come first, and the pain asked about after them, last, as room allows.
    site_told = any(_told_in_story(answers, i) for i in ("pain_sites", "pain_location", "pain_present"))
    story_first = bool(in_story) and not any(w in in_story for _, w in complaint) and not site_told
    site_last = False
    if story_first:
        lead = [w for _, w in [*complaint, *others] if w in in_story][:BRIEF_COMPLAINT_MAX]
        others = [f for f in [*complaint, *others] if f[1] not in lead]
        out.append(say("yes", value=_join(lead, lang)))
        site_last = bool(site_words)
    named = first(complaint, BRIEF_COMPLAINT_MAX)
    # Sim review r19 m7: the read-back starts with the complaint as the story first told it: a finding
    # the story told before every one of the complaint's own answers ("ayaklarım şişiyo" before "merdiven
    # çıkarken nefesim daralıyo") leads the first sentence, and the pain site goes first whenever the
    # complaint's own labels do not name it ("sol kalça" before "Yakın zamanda yaralanma").
    if not story_first and named and told_at:
        lead_at = min((told_at[w] for w in named if w in told_at), default=None)
        earlier = sorted(
            (told_at[w], w) for _, w in others if w in told_at and (lead_at is None or told_at[w] < lead_at)
        )
        if earlier:
            head = earlier[0][1]
            named = [head, *named][:BRIEF_COMPLAINT_MAX]
            others = [f for f in others if f[1] != head]
    # Only a site the story told, read as a place (never the bare "Diğer"), and never a pain that was only
    # asked about after the story told other findings (sim review r17 M9: that pain is read last).
    other_site = any(
        c in SITE_OTHER_CODES and site_note(answers, i) is None
        for i in ("pain_sites", "pain_location")
        if i in by_id
        for c in (value_of(i) if isinstance(value_of(i), list) else [value_of(i)])
    )
    site_first = (
        bool(site_words)
        and any(_told_in_story(answers, i) for i in ("pain_sites", "pain_location"))
        and not other_site
        and not story_first
        and bool(named)
        and not _site_in(site_words, named)
    )
    if site_first:
        out.append(say("pain_sites", value=_join(site_words, lang)))
    if story_first:
        pass  # the told findings lead; the pain site is read last (below)
    elif named:
        out.append(say("yes", value=_join(named, lang)))
    elif site_words:
        out.append(say("pain_sites", value=_join(site_words, lang)))
    elif "pain_present" in by_id and value_of("pain_present") == "yes":
        out.append(say("pain_now"))
    else:
        # A complaint told by its choices only (dermatoloji: "Deri sorununun yeri"): the first answered
        # multi-choice of the complaint section, in the signed "<label>: <value>." sentence.
        chosen = next(
            (
                (str(r["label_tr"]), picked)
                for i, r in by_id.items()
                if pack.items[i].section == "complaint"
                and pack.items[i].kind == "multi_choice"
                and isinstance(value_of(i), list)
                and (picked := words(i, value_of(i)))
            ),
            None,
        )
        if chosen is not None:
            out.append(say("fact", label=chosen[0], value=_join(chosen[1], lang)))
    # 2. When it started, once (the onset's amount and unit rows are read in it).
    onset_text, _ = _onset_of(by_id, answers, lang)
    if onset_text:
        out.append(say("onset", value=_lower_first(_clause(onset_text), lang)))
    # 3. The other told findings, red flags first.
    named = first(others, BRIEF_FINDINGS_MAX)
    if named:
        out.append(say("yes_also" if out else "yes", value=_join(named, lang)))
    tail: list[str] = []
    medicines = by_id.get("medicine_list")
    if medicines is not None and _clause(str(medicines["value_tr"])):
        entries = (lists or {}).get("medicine_list")
        text = _join((medicine_entry_text(e, lang) for e in entries or []), lang) or _clause(
            str(medicines["value_tr"])
        )
        regular = not _said_not_regular(value_of("current_medicines"), entries)
        tail.append(say("medicines" if regular else "medicines_said", value=text))
    allergies = by_id.get("allergy_list")
    if allergies is not None and _clause(str(allergies["value_tr"])):
        tail.append(say("allergies", value=_clause(str(allergies["value_tr"]))))
    if site_last and len(out) + len(tail) < BRIEF_SENTENCES_MAX:
        out.append(say("pain_sites", value=_join(site_words, lang)))
    return " ".join([*out, *tail])
