"""The onset question names what started (owner test on the pod, kit 3f.2e, cardiology visit).

The booth asked "Şikâyetiniz ne zamandır var?" and then "Yaklaşık kaç gün önce başladı?" without saying
what had started. Onset is now ONE question (``onset``) naming the patient's complaint, taken from a told
or confirmed answer ("Göğüs ağrınız ne zaman başladı?"); with no complaint known the generic subject is
used ("Şikâyetiniz ne zaman başladı?"). The count and unit come from the words of that one answer
(``onset_amount``/``onset_unit``); the day, week and month count questions are never asked
(``engine.ONSET_COUNT_QUESTIONS``).

Wording only, Turkish sessions only: the options, the units, the triggers, the rules and triage are the
pack's and unchanged (P2: triage reads the answers). Never for a child answering (the child's own signed
wording stays), nor for a rephrasing after "Anlamadım" (the plain wording stays).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["ONSET_ITEMS", "SIGNED_TR", "SUBJECTS", "WHOSE", "onset_text", "subject"]

#: The items whose question names the complaint.
ONSET_ITEMS = frozenset({"onset"})

#: (item, value) → (the complaint said to the patient, said of someone else), in order of preference: the
#: first one answered or told names the onset. Second person plural possessive ("Göğüs ağrınız") and third
#: person possessive ("göğüs ağrısı": "Çocuğunuzun göğüs ağrısı", "Hastanın göğüs ağrısı").
SUBJECTS: tuple[tuple[str, str, str, str], ...] = (
    ("chest_pain_present", "yes", "Göğüs ağrınız", "göğüs ağrısı"),
    ("abdominal_pain", "yes", "Karın ağrınız", "karın ağrısı"),
    ("headache_present", "yes", "Baş ağrınız", "baş ağrısı"),
    ("ear_pain", "yes", "Kulak ağrınız", "kulak ağrısı"),
    ("pain_location", "back", "Bel ağrınız", "bel ağrısı"),
    ("pain_location", "neck", "Boyun ağrınız", "boyun ağrısı"),
    ("pain_location", "shoulder", "Omuz ağrınız", "omuz ağrısı"),
    ("pain_location", "knee", "Diz ağrınız", "diz ağrısı"),
    ("pain_location", "hip", "Kalça ağrınız", "kalça ağrısı"),
    ("pain_location", "hand_wrist", "El ya da el bileği ağrınız", "el ya da el bileği ağrısı"),
    ("pain_location", "foot_ankle", "Ayak ya da ayak bileği ağrınız", "ayak ya da ayak bileği ağrısı"),
    ("palpitations", "yes", "Çarpıntınız", "çarpıntısı"),
    ("cough_present", "yes", "Öksürüğünüz", "öksürüğü"),
    ("cough", "yes", "Öksürüğünüz", "öksürüğü"),
    (
        "vomiting_diarrhoea",
        "yes",
        "Kusma ya da ishal şikâyetiniz",
        "kusma ya da ishal şikâyeti",
    ),  # C-MED: one item
    ("rash", "yes", "Döküntünüz", "döküntüsü"),
    ("fever_present", "yes", "Ateşiniz", "ateşi"),
    ("child_fever", "yes", "Ateşiniz", "ateşi"),
    ("pain_present", "yes", "Ağrınız", "ağrısı"),
)
_GENERIC = ("Şikâyetiniz", "şikâyeti")

_REST = {"onset": "ne zaman başladı?"}


def _matches(value: Any, wanted: str) -> bool:
    if isinstance(value, list | tuple | set | frozenset):
        return wanted in value
    return value == wanted


def subject(answers: Mapping[str, Any]) -> tuple[str, str]:
    """(said to the patient, said of someone else) of the first complaint answered or told, else the
    generic "Şikâyetiniz" / "şikâyeti"."""
    for item_id, wanted, you, theirs in SUBJECTS:
        if item_id in answers and _matches(answers[item_id], wanted):
            return you, theirs
    return _GENERIC


def onset_text(item_id: str, answers: Mapping[str, Any], *, whose: str | None = None) -> str | None:
    """The onset question of ``item_id`` naming the complaint; None for any other item. ``whose``: the
    possessor when the question is about someone else ("Çocuğunuzun", "Hastanın"); None: the patient."""
    rest = _REST.get(item_id)
    if rest is None:
        return None
    you, theirs = subject(answers)
    return f"{you} {rest}" if whose is None else f"{whose} {theirs} {rest}"


#: Every onset wording this module can say, signed as one table (C-MED gate 3f.2e, clinician role): the
#: patient's form, the parent's ("Çocuğunuzun …") and a relative's ("Hastanın …"), each with every subject
#: of :data:`SUBJECTS` and the generic one. A question is said only in one of these words; the guard tests
#: of signed wording include this table.
WHOSE = ("Çocuğunuzun", "Hastanın")
SIGNED_TR: frozenset[str] = frozenset(
    text
    for rest in _REST.values()
    for you, theirs in (*((y, t) for _, _, y, t in SUBJECTS), _GENERIC)
    for text in (f"{you} {rest}", *(f"{w} {theirs} {rest}" for w in WHOSE))
)
