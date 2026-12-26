"""Patient languages: which the booth offers, the startup safety gate, and patient-facing texts.

BLUF: Turkish is always offered. Another language is offered only when ONVIZIT_BOOTH_LANGUAGES lists
it AND every pack has a complete, current translation AND the read-back has every signed line in it.
Unsigned (AI draft) translations also need ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS=true, which production
refuses. Production also refuses to start
while the Turkish pack wording is not signed (content/packs/SIGNOFF.md); staging logs a warning.
"""

from __future__ import annotations

import logging
from functools import cache
from pathlib import Path
from typing import Any

from onvizit_api.engine_adapter import RegistryFacade

logger = logging.getLogger("onvizit.languages")

ORDER = ("tr", "en", "ar", "ru")
NAMES = {"tr": "Türkçe", "en": "English", "ar": "العربية", "ru": "Русский"}
RTL = frozenset({"ar"})


class LanguageGateError(RuntimeError):
    """The configured languages or pack wording may not be served in this environment."""


def configured(raw: str) -> list[str]:
    """ONVIZIT_BOOTH_LANGUAGES → codes in display order; Turkish always included."""
    codes = {c.strip().lower() for c in raw.split(",") if c.strip()}
    unknown = sorted(codes - set(ORDER))
    if unknown:
        raise ValueError(f"ONVIZIT_BOOTH_LANGUAGES: unknown language(s) {', '.join(unknown)}")
    return [c for c in ORDER if c == "tr" or c in codes]


def _status(registry: RegistryFacade, code: str) -> Any:
    fn = getattr(registry, "language_status", None)
    return fn(code) if callable(fn) else None


def check_startup(registry: RegistryFacade, settings: Any) -> list[str]:
    """Raise ``LanguageGateError`` when a configured language or the wording may not be served;
    return warnings (logged) for what staging may serve. Call once at startup with the real registry."""
    warnings: list[str] = []
    for code in configured(settings.booth_languages):
        if code == "tr":
            continue
        gaps = read_back_gaps(code)
        if gaps:
            # The read-back is built in the patient's language from signed lines only; a line it cannot
            # say there is never said in Turkish instead.
            raise LanguageGateError(
                f"language {code}: the read-back lacks signed lines ({'; '.join(gaps[:3])})"
            )
        status = _status(registry, code)
        if status is None or not status.complete:
            problems = "; ".join(status.problems[:3]) if status else "no translations loaded"
            raise LanguageGateError(f"language {code}: translation incomplete or stale ({problems})")
        if not status.reviewed:
            if not settings.allow_unreviewed_translations:
                raise LanguageGateError(
                    f"language {code}: translation is an unreviewed draft; sign it off or set "
                    "ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS=true (never in production)"
                )
            warnings.append(f"language {code}: serving an unreviewed draft translation")
    pending = unsigned_wording(registry, Path(settings.packs_dir))
    if pending:
        message = "pack wording not clinically signed: " + ", ".join(f"{k}={v}" for k, v in pending.items())
        if settings.env == "production":
            raise LanguageGateError(message)
        warnings.append(message)
    for w in warnings:
        logger.warning("language_gate %s", w)
    return warnings


def read_back_gaps(code: str) -> list[str]:
    """The signed read-back lines with no wording in ``code`` (``summary.readback_gaps``)."""
    from onvizit_protocols.summary import readback_gaps

    return readback_gaps(code)


def unsigned_wording(registry: RegistryFacade, packs_dir: Path) -> dict[str, str]:
    """Department → ``pending``/``unsigned`` for packs whose hash is not in SIGNOFF.md's signed table."""
    from onvizit_protocols.signoff import read_signoff_record, wording_status

    codes = [d if isinstance(d, str) else d.code for d in registry.departments() or []]
    # The signed packs as loaded: a structure revision signed in the admin panel is recorded there, not here.
    signed_hash = getattr(registry, "signed_pack_hash", registry.pack_hash)
    hashes = {code: signed_hash(code) for code in codes}
    status = wording_status(hashes, read_signoff_record(packs_dir / "SIGNOFF.md"))
    return {code: s for code, s in status.items() if s != "signed"}


def installed(settings: Any, code: str) -> bool:
    """Whether the booth's own texts of ``code`` are on this server (``ui_phrases_<code>.yaml``): with the
    pack translations, what a language needs to be offered (site N6)."""
    if code == "tr":
        return True
    try:
        return (phrases_dir(settings) / f"ui_phrases_{code}.yaml").is_file()
    except (AttributeError, TypeError):
        return True  # a settings object without content paths (unit tests of the gate): the packs decide


def enabled(registry: RegistryFacade, settings: Any) -> list[str]:
    """Languages offered right now: configured, with complete (and signed, or allowed) pack translations
    and the booth's texts installed (the startup gate already refused bad configurations)."""
    out = []
    for code in configured(settings.booth_languages):
        status = _status(registry, code) if code != "tr" else None
        if code == "tr" or (
            status is not None
            and status.complete
            and (status.reviewed or settings.allow_unreviewed_translations)
            and installed(settings, code)
        ):
            out.append(code)
    return out


def listing(registry: RegistryFacade, settings: Any) -> list[dict[str, Any]]:
    """``GET /api/v1/booth/languages``."""
    out = []
    for code in enabled(registry, settings):
        status = _status(registry, code)
        out.append(
            {
                "code": code,
                "name": NAMES[code],
                "dir": "rtl" if code in RTL else "ltr",
                "reviewed": True if code == "tr" else bool(status and status.reviewed),
            }
        )
    return out


def department_names(registry: RegistryFacade, code: str) -> dict[str, str | None]:
    """Department name in en/ar/ru (null where no complete translation exists)."""
    out: dict[str, str | None] = {}
    localized = getattr(registry, "localized", None)
    for lang in ORDER[1:]:
        name = None
        status = _status(registry, lang)
        if callable(localized) and status is not None and status.complete:
            try:
                name = localized(code, lang).department_name
            except KeyError:
                name = None
        out[lang] = name
    return out


def phrases_dir(settings: Any) -> Path:
    return Path(settings.phrases_dir) if settings.phrases_dir else Path(settings.packs_dir).parent / "phrases"


@cache
def _phrases(directory: Path, lang: str) -> dict[str, str]:
    from onvizit_protocols.phrases import load_phrases

    return {p.id: p.text for p in load_phrases(directory, lang).phrases}


def phrases(settings: Any, lang: str) -> dict[str, str]:
    """Booth assistant phrases ``{id: text}`` in ``lang`` (content/phrases)."""
    return _phrases(phrases_dir(settings), lang)


# Patient-visible error messages in the session language; staff-only errors stay Turkish. Keys are the
# SafeError codes a patient can meet at the booth.
PATIENT_ERRORS: dict[str, dict[str, str]] = {
    "question_mismatch": {
        "en": "This question is not being asked right now.",
        "ar": "هذا السؤال غير مطروح الآن.",
        "ru": "Этот вопрос сейчас не задаётся.",
    },
    "invalid_answer": {
        "en": "This answer could not be accepted. Please try again.",
        "ar": "تعذّر قبول هذه الإجابة. يُرجى المحاولة مرة أخرى.",
        "ru": "Этот ответ не удалось принять. Пожалуйста, попробуйте ещё раз.",
    },
    "edit_not_understood": {
        "en": "Your correction could not be understood. Please choose an option or write it differently.",
        "ar": "تعذّر فهم تصحيحكم. يُرجى اختيار أحد الخيارات أو كتابته بطريقة أخرى.",
        "ru": "Не удалось понять Ваше исправление. Пожалуйста, выберите вариант или напишите иначе.",
    },
    "skip_not_allowed": {
        "en": "This question cannot be skipped.",
        "ar": "لا يمكن تخطي هذا السؤال.",
        "ru": "Этот вопрос нельзя пропустить.",
    },
    "consent_required": {
        "en": "To continue, we need your permission to process your health information.",
        "ar": "للمتابعة، نحتاج إلى موافقتكم على معالجة معلوماتكم الصحية.",
        "ru": "Чтобы продолжить, нам нужно Ваше согласие на обработку сведений о здоровье.",
    },
    "document_changed": {
        "en": "The summary has changed. Please check it again.",
        "ar": "تغيّر الملخص. يُرجى مراجعته مرة أخرى.",
        "ru": "Сводка изменилась. Пожалуйста, проверьте её ещё раз.",
    },
    "invalid_audio": {
        "en": "The recording could not be used. Please try again.",
        "ar": "تعذّر استخدام التسجيل. يُرجى المحاولة مرة أخرى.",
        "ru": "Запись не удалось использовать. Пожалуйста, попробуйте ещё раз.",
    },
    "unsupported_media_type": {
        "en": "This recording format is not supported.",
        "ar": "صيغة التسجيل هذه غير مدعومة.",
        "ru": "Этот формат записи не поддерживается.",
    },
    "invalid_signature_image": {
        "en": "The signature could not be read. Please sign again.",
        "ar": "تعذّرت قراءة التوقيع. يُرجى التوقيع مرة أخرى.",
        "ru": "Подпись не удалось прочитать. Пожалуйста, распишитесь ещё раз.",
    },
    "attestations_required": {
        "en": "Please tick every confirmation box before signing.",
        "ar": "يُرجى تحديد جميع خانات التأكيد قبل التوقيع.",
        "ru": "Пожалуйста, отметьте все подтверждения перед подписью.",
    },
    "session_closed": {
        "en": "This session has ended. Please ask a staff member for help.",
        "ar": "انتهت هذه الجلسة. يُرجى طلب المساعدة من أحد الموظفين.",
        "ru": "Этот сеанс завершён. Пожалуйста, обратитесь к сотруднику.",
    },
    "consent_language_mismatch": {
        "en": "The consent text does not match the session language. Please start again.",
        "ar": "نص الموافقة لا يطابق لغة الجلسة. يُرجى البدء من جديد.",
        "ru": "Текст согласия не совпадает с языком сеанса. Пожалуйста, начните заново.",
    },
    "not_answered": {
        "en": "This question has not been answered yet.",
        "ar": "لم تتم الإجابة عن هذا السؤال بعد.",
        "ru": "На этот вопрос ещё нет ответа.",
    },
    # The consent texts cannot be read: the patient is sent to staff (12-24 review A2). The booth's approved
    # body for its kiosk, department and elsewhere refusals, word for word (apps/patient-web i18n).
    "consent_texts_unavailable": {
        "en": "Please ask a staff member.",
        "ar": "يُرجى مراجعة أحد الموظفين.",
        "ru": "Пожалуйста, обратитесь к сотруднику.",
    },
    "rate_limited": {
        "en": "Please wait a moment and try again.",
        "ar": "يُرجى الانتظار قليلًا ثم المحاولة مرة أخرى.",
        "ru": "Пожалуйста, подождите немного и попробуйте ещё раз.",
    },
}
# Fallback for any other error a patient sees at the booth.
GENERIC_ERROR = {
    "en": "Something went wrong. Please try again or ask a staff member.",
    "ar": "حدث خطأ ما. يُرجى المحاولة مرة أخرى أو طلب المساعدة من أحد الموظفين.",
    "ru": "Что-то пошло не так. Пожалуйста, попробуйте ещё раз или обратитесь к сотруднику.",
}


def patient_error(code: str, lang: str) -> str | None:
    """The patient-language message for an error code; None for Turkish."""
    if lang == "tr" or lang not in ORDER:
        return None
    return PATIENT_ERRORS.get(code, GENERIC_ERROR).get(lang, GENERIC_ERROR[lang])
