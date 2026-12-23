"""The T.C. screen's lines as stored clips, before any session (#425; coordinator decision for kit 3f).

The booth's first screens come before a session exists, so the session speech (``POST /api/v1/tts``) and
its clips answer 401 there. These lines are fixed, signed booth texts (owner decision 162, the T.C.
messages of PR #363), so the pod may play their stored clips by phrase key alone: no session, no free text
and no speech synthesis. A key is served only when the clip of its exact text is on this pod (the shipped
clip manifest, or a clip the question catalogue rendered here); any other key, and any key without such a
clip, answers 404. The texts must equal the booth's own (``apps/patient-web/src/i18n/tr.ts``,
``stage.onboarding``): ``tests/test_booth_phrase_clips.py`` checks that they do.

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
PHRASES: dict[str, dict[str, str]] = {"tr": ONBOARDING_TR}
KEY = re.compile(r"^[A-Za-z]{1,32}$")


def clip_of(settings: Any, catalogue: Any, key: str, language: str) -> str | None:
    """The clip key of phrase ``key`` in ``language`` when its clip is on this pod; None otherwise."""
    text = PHRASES.get(language, {}).get(key) if KEY.match(key) else None
    if text is None:
        return None
    sha = clip_sha256(normalise_clip_text(text, language), language)
    rendered = catalogue is not None and sha in getattr(catalogue, "voice_assets", {})
    return sha if sha in shipped_clips(settings.clips_manifest) or rendered else None
