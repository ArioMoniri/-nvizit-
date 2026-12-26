"""Which of the patient's side questions and closing reply go to the doctor (``_onvizit.patient_questions``).

Form audit 2026-12-24 (C-FORM item 3): the list was mostly noise and the card shows it first. Kept: the
patient's own questions for the doctor, once each. Left out (the booth still answered each one, and the
side replies stay in ``_onvizit.side_replies``):

* questions about the queue or the waiting (topic ``wait``): for the staff, not the doctor;
* logistics: the bus, parking, old reports, water, who minds a relative outside;
* answers and irritation the topic reader took for a question ("Yok yok yok, oldu mu?", "Bunu kaç kere
  soracaksınız?", "Emin değilim, tamam mı?");
* the patient repeating the onset question back ("ne zaman başladı?", "kaç gün önce başladı?");
* the same words again (case, spacing and punctuation aside).

A closing reply is never dropped as noise (it answers "a question for your doctor?"), only as a repeat.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .understand import tokens

__all__ = [
    "CLOSING_TOLD_TR",
    "for_doctor",
    "is_noise",
    "is_question",
    "split_closing",
    "tells_symptom",
    "with_closing",
]

#: A reply that opens with an answer word is an answer, not a question ("Yok tabii, nereden çıktı bu?").
_ANSWER_OPENERS = frozenset("yok hayir evet tabii tabi he hee emin bilmiyorum".split())
#: Irritation at being asked ("kaç kere soracaksınız", "oldu mu", "tamam mı") and asking the booth for
#: water ("Su verir misin?"), folded word pairs.
_IRRITATION = (
    ("kac", "kere"),
    ("kac", "defa"),
    ("oldu", "mu"),
    ("tamam", "mi"),
    ("nereden", "cikti"),
    ("su", "verir"),
)
#: Logistics word stems (folded): transport, parking, the queue, records, comfort, relatives outside.
_LOGISTICS = (
    "otobus",
    "otopark",
    "park",
    "taksi",
    "servis",
    "sira",
    "kuyruk",
    "rapor",
    "emekli",
    "tuvalet",
    "cay",
    "kahve",
    "disarida",
    "bekliyor",
)


#: Form audit 2026-12-24 (C-FORM item 2): the öykü's sentence for what the patient told, not asked, at the
#: closing question ("Dün akşam da biraz kan gördüm."), in the patient's own words.
CLOSING_TOLD_TR = "Görüşmenin sonunda şunu da ekledi: «{text}»"
#: Question words and particles (folded) that make a reply a question even without a "?".
_QUESTION_WORDS = frozenset(
    "mi mu misin musun miyim muyum midir mudur ne neden niye nicin nasil kac hangi nerede nerde kim".split()
)


#: C-MED ruling 2026-12-24: alarm and symptom word stems (folded) that make a closing reply something told,
#: even with a question in it ("kan gördüm, bu önemli mi?").
_ALARM_STEMS = (
    "kan",
    "bayil",
    "nefes",
    "gogus",
    "uyus",
    "felc",
    "agri",
    "aci",
    "sanci",
    "kust",
    "kusm",
    "ates",
    "nobet",
    "havale",
    "sislik",
    "sisti",
    "morar",
    "carpinti",
    "dustum",
    "dusme",
)


def tells_symptom(text: str) -> bool:
    """Whether the reply names an alarm or symptom word ("kan gördüm", "bayıldım", "nefesim daraldı")."""
    return any(w.startswith(_ALARM_STEMS) for w in _words(text))


def is_question(text: str) -> bool:
    """Whether the patient only asks something ("?" or a question word or particle, and no symptom or
    alarm word, C-MED ruling 2026-12-24): "Ameliyat gerekir mi", "bu ciddi mi"; "Dün akşam da biraz kan
    gördüm." and "kan gördüm, bu önemli mi?" are told, not asked."""
    if tells_symptom(text):
        return False
    return any(mark in text for mark in "?؟？") or any(w in _QUESTION_WORDS for w in _words(text))


def split_closing(entries: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Form audit 2026-12-24 (C-FORM item 2): ``entries`` without a closing reply that asks nothing, and
    that reply's words ("" when none): a symptom told at the closing question goes into the öykü
    (:func:`with_closing`), not only the questions list."""
    closing = [str(e.get("text") or "").strip() for e in entries if e.get("source") == "closing"]
    told = next((t for t in closing if t and not is_question(t)), "")
    kept = [dict(e) for e in entries if not (told and e.get("source") == "closing")]
    return kept, told


def with_closing(oyku: str, told: str) -> str:
    """The öykü with what the patient told at the closing question, as its last sentence."""
    told = " ".join(told.split())
    if not told:
        return oyku
    return f"{oyku.rstrip()} {CLOSING_TOLD_TR.format(text=told)}".strip()


def _words(text: str) -> list[str]:
    return [w for w in tokens(text) if w.isalnum()]


def _logistics(words: Sequence[str]) -> bool:
    for w in words:
        for stem in _LOGISTICS:
            # Short stems ("su", "park", "sira") whole or with a case ending only: "suyu", "parkta".
            if w == stem or (w.startswith(stem) and (len(stem) >= 5 or len(w) - len(stem) <= 3)):
                return True
    return False


def is_noise(text: str, topic: str | None = None) -> bool:
    """Whether a side question is no question for the doctor (see the module doc)."""
    if topic == "wait":
        return True
    words = _words(text)
    if not words:
        return True
    if words[0] in _ANSWER_OPENERS:
        return True
    if any(a in words and b in words[words.index(a) + 1 : words.index(a) + 2] for a, b in _IRRITATION):
        return True
    if any(w.startswith("basla") for w in words) and ("kac" in words or "zaman" in words):
        return True  # the onset question said back
    if "doktor" in words and any(w in ("nerede", "nerde", "gelecek", "gelir") for w in words):
        return True  # where the doctor is: the queue
    return _logistics(words)


def for_doctor(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """``entries`` (``source`` ``side`` with an optional ``topic``, or ``closing``; ``text``) in order,
    without the noise and without repeats. ``topic`` is not written out."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()
    for e in entries:
        text = str(e.get("text") or "").strip()
        key = tuple(_words(text))
        if not key or key in seen:
            continue
        if e.get("source") != "closing" and is_noise(text, e.get("topic")):
            continue
        seen.add(key)
        out.append({k: v for k, v in e.items() if k != "topic"})
    return out
