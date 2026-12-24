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

__all__ = ["for_doctor", "is_noise"]

#: A reply that opens with an answer word is an answer, not a question ("Yok tabii, nereden çıktı bu?").
_ANSWER_OPENERS = frozenset("yok hayir evet tabii tabi he hee emin bilmiyorum".split())
#: Irritation at being asked ("kaç kere soracaksınız", "oldu mu", "tamam mı") and asking the booth for
#: water ("Su verir misin?"), folded word pairs.
_IRRITATION = (("kac", "kere"), ("kac", "defa"), ("oldu", "mu"), ("tamam", "mi"), ("nereden", "cikti"), ("su", "verir"))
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
