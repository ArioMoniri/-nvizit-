"""The T.C. screen's lines as stored clips, before any session (#425; coordinator decision for kit 3f).

The booth's first screens come before a session exists, so the session speech (``POST /api/v1/tts``) and
its clips answer 401 there. These lines are fixed, signed booth texts (owner decision 162, the T.C.
messages of PR #363), so the pod may play their stored clips by phrase key alone: no session, no free text
and no speech synthesis. A key is served only when the clip of its exact text is on this pod (the shipped
clip manifest, or a clip the question catalogue rendered here); any other key, and any key without such a
clip, answers 404. The texts must equal the booth's own (``apps/patient-web/src/i18n/{tr,en,ar,ru}.ts``,
``stage.onboarding``; kit 3f.2: in every language): ``tests/test_booth_phrase_clips.py`` checks that they do.

Nothing of the patient is in them.
"""

from __future__ import annotations

import re
from typing import Any

from onvizit_protocols.compiler import clip_sha256, normalise_clip_text

from onvizit_api.catalogue import shipped_clips

#: Phrase key → the Turkish line the T.C. screen shows (and says) at that step.
ONBOARDING_TR: dict[str, str] = {
    "ask": "Merhaba. Başlamak için T.C. kimlik numaranızı tuşlayın.",
    "pick": "Bugün birden fazla randevunuz var. Hangisi için geldiniz?",
    "found": "Randevunuz bulundu.",
    "exists": "Bu randevu için ön görüşmeyi daha önce doldurdunuz. Baştan yapmak ister misiniz?",
    "notFound": "Randevunuzu bulamadım. Lütfen danışmaya başvurun.",
    "invalid": "Numarada bir hata var gibi. Bir kez daha tuşlar mısınız?",
    "expired": "Biraz zaman geçti. Güvenliğiniz için numaranızı yeniden tuşlar mısınız?",
    "gone": "Bu randevuyu bulamadım. Numaranızı yeniden tuşlar mısınız?",
}
#: The same lines in English (``apps/patient-web/src/i18n/en.ts``, kit 3f.2: every language is voiced).
ONBOARDING_EN: dict[str, str] = {
    "ask": "Hello. To begin, please key in your T.C. identity number.",
    "pick": "You have more than one appointment today. Which one are you here for?",
    "found": "We found your appointment.",
    "exists": "You have already filled in the pre-visit for this appointment. Would you like to start again?",
    "notFound": "I could not find your appointment. Please ask at the information desk.",
    "invalid": "There seems to be a mistake in the number. Could you key it in once more?",
    "expired": "Some time has passed. For your safety, please key in your number again.",
    "gone": "I could not find this appointment. Please key in your number again.",
}
#: Arabic (``ar.ts``).
ONBOARDING_AR: dict[str, str] = {
    "ask": "مرحبًا. للبدء، أدخلوا رقم الهوية T.C. من فضلكم.",
    "pick": "لديكم أكثر من موعد اليوم. لأي موعد جئتم؟",
    "found": "وجدنا موعدكم.",
    "exists": "لقد أكملتم المقابلة المسبقة لهذا الموعد من قبل. هل تريدون البدء من جديد؟",
    "notFound": "لم أجد موعدكم. يرجى مراجعة مكتب الاستعلامات.",
    "invalid": "يبدو أن في الرقم خطأ. هل تدخلونه مرة أخرى؟",
    "expired": "مرّ بعض الوقت. حفاظًا على أمانكم، أدخلوا رقمكم مرة أخرى من فضلكم.",
    "gone": "لم أجد هذا الموعد. أدخلوا رقمكم مرة أخرى من فضلكم.",
}
#: Russian (``ru.ts``).
ONBOARDING_RU: dict[str, str] = {
    "ask": "Здравствуйте. Чтобы начать, наберите ваш номер T.C.",
    "pick": "Сегодня у вас несколько записей. На какую вы пришли?",
    "found": "Мы нашли вашу запись.",
    "exists": "Вы уже заполнили предварительную беседу по этой записи. Хотите начать заново?",
    "notFound": "Я не нашла вашу запись. Пожалуйста, обратитесь в справочную.",
    "invalid": "Кажется, в номере ошибка. Наберите его ещё раз, пожалуйста.",
    "expired": "Прошло некоторое время. Для вашей безопасности введите номер ещё раз.",
    "gone": "Я не нашла эту запись. Пожалуйста, введите номер ещё раз.",
}
PHRASES: dict[str, dict[str, str]] = {
    "tr": ONBOARDING_TR,
    "en": ONBOARDING_EN,
    "ar": ONBOARDING_AR,
    "ru": ONBOARDING_RU,
}
KEY = re.compile(r"^[A-Za-z]{1,32}$")


def clip_of(settings: Any, catalogue: Any, key: str, language: str) -> str | None:
    """The clip key of phrase ``key`` in ``language`` when its clip is on this pod; None otherwise."""
    text = PHRASES.get(language, {}).get(key) if KEY.match(key) else None
    if text is None:
        return None
    sha = clip_sha256(normalise_clip_text(text, language), language)
    rendered = catalogue is not None and sha in getattr(catalogue, "voice_assets", {})
    return sha if sha in shipped_clips(settings.clips_manifest) or rendered else None
