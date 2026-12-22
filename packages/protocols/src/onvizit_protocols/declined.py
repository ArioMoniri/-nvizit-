"""Pack revision 33 (DRAFT, pending the owner's sign-off; on-site sim item 6): the gentle path when a patient
says
they do not want to talk ("Konuşmak istemiyorum").

Where the department allows it (:data:`DEPARTMENTS`, psikiyatri), a story that only declines to talk ends the
story; the booth says a short acknowledging line (``declined_ack``), asks only the safety questions (the red
flags of the department that are open, self-harm risk among them: :func:`safety_items`) and closes politely
(``declined_close``). The staff handoff carries :data:`STAFF_LINE_TR`.

Mechanism: the API appends ``finish_early_requested`` with reason :data:`REASON`; the engine then sets
``FrontierInput.safety_only``, and the frontier keeps only red-flag items. Ordering and cutting only: every
red flag
that is open is still asked (P6, P8 for red flags), and triage reads the answers as always (P2). Nothing here
is
switched on until the owner signs it (``booth_service.R33_DECLINED_PATH``).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

__all__ = [
    "DEPARTMENTS",
    "DRAFT_LINES",
    "PHRASE_ACK",
    "PHRASE_CLOSE",
    "REASON",
    "STAFF_LINE_TR",
    "declines_to_talk",
    "safety_items",
]

#: The ``finish_early_requested`` reason of the gentle path.
REASON = "declined_to_talk"
#: Departments where a refusal takes the gentle path (draft: psikiyatri only).
DEPARTMENTS = frozenset({"psikiyatri"})
#: Staff only, Turkish, never shown or spoken to the patient, never triage. DRAFT, pending sign-off.
STAFF_LINE_TR = "Hasta konuşmak istemediğini belirtti; yalnızca güvenlik soruları soruldu."
#: Booth phrase ids. The lines are drafts (:data:`DRAFT_LINES`); they go into content/phrases with their
#: translations (and the phrase sign-off) only once the owner signs them.
PHRASE_ACK = "declined_ack"
PHRASE_CLOSE = "declined_close"
#: DRAFT lines, pending the owner's sign-off: "siz" form, Arabic formal plural, Russian "Вы". Never spoken
#: until signed.
DRAFT_LINES: dict[str, dict[str, str]] = {
    PHRASE_ACK: {
        "tr": "Anlıyorum, konuşmak istemiyorsanız sorun değil. Güvenliğiniz için yalnızca birkaç "
        "kısa soru soracağım.",
        "en": "I understand, it is fine if you do not want to talk. For your safety I will ask "
        "only a few short questions.",
        "ar": "أفهم ذلك، لا بأس إن كنتم لا ترغبون في الحديث. من أجل سلامتكم سأطرح عليكم بضعة "
        "أسئلة قصيرة فقط.",
        "ru": "Я понимаю, ничего страшного, если Вы не хотите разговаривать. Ради Вашей "
        "безопасности я задам всего несколько коротких вопросов.",
    },
    PHRASE_CLOSE: {
        "tr": "Teşekkür ederim. Bu kadar. Doktorunuz sizinle yüz yüze görüşecek; lütfen sıranızı bekleyin.",
        "en": "Thank you. That is all. Your doctor will talk with you in person; please wait to be called.",
        "ar": "شكرًا لكم. هذا كل شيء. سيتحدث معكم طبيبكم وجهًا لوجه؛ يُرجى انتظار دوركم.",
        "ru": "Спасибо. Это всё. Врач поговорит с Вами лично; пожалуйста, подождите, пока Вас вызовут.",
    },
}

_VERBS = r"(?:konus|anlat|soyle|cevap ver|yanit ver|soru cevapla|bir sey soyle|paylas)"
#: "konuşmak istemiyorum", "anlatmak istemiyom", "bir şey söylemek istemiyorum", "cevap vermek istemem" …
_DECLINE = re.compile(
    r"(?:^|\b)(?:hic\s+|su an\s+|simdi\s+|pek\s+)?"
    + _VERBS
    + r"\w*\s+(?:hic\s+)?(?:istemiyor\w*|istemiyo\w*|istemem\w*)"
)
#: Words that turn the clause into something else: a wish to talk to someone ("doktorla konuşmak istiyorum" is
#: not a refusal, nor "konuşmak istemiyorum ama ağrım var" a story with nothing in it).
_BUT = re.compile(r"\b(?:ama|fakat|ancak|lakin|yalniz)\b")


def _fold(text: str) -> str:
    text = text.replace("I", "ı").replace("İ", "i").lower().replace("ı", "i")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def declines_to_talk(text: str) -> bool:
    """Whether ``text`` only declines to talk ("Konuşmak istemiyorum.", "Hiç anlatmak istemiyorum"): a refusal
    clause and nothing that tells a complaint after an "ama". Words only; never a model."""
    said = _fold(text or "")
    if not said or not _DECLINE.search(said):
        return False
    if _BUT.search(said):
        return False
    # A long text tells something else as well: it is a story, not a refusal.
    return len(said.split()) <= 8


def safety_items(pack: object, ids: Iterable[str]) -> set[str]:
    """The safety questions among ``ids``: the red-flag items (self-harm risk, harm to others, the universal
    bleeding screen and any red flag a told answer opened)."""
    items = getattr(pack, "items", {})
    return {i for i in ids if getattr(items.get(i), "red_flag", False)}
