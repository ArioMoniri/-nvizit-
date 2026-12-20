"""What the whole story says around an alert cue (the independent review of pack revision 22, 2026-12-19).

BLUF: three checks the story reader (``decision_model.match_alerts`` and ``narrative_fill``) makes on a
signed alert cue with the story's folded words, so a cue said about something else tells nothing:

- ``subject_said`` (P1): the movement row's subject words of revision 22 ("yavru", "ikiz", "cocu",
  "torun", "haftali") are the unborn baby only when the story states the pregnancy ("hamileyim", "gebeyim",
  "karnımda", "34 haftalığım"); none of them, nor "bebiş", with a child's body part, an animal or a born
  child's place in the sentence ("çocuğumun bacağı", "yavru kedim", "çocuk parkta"). "bebe" is as before.
- ``cue_context_ok`` (P2): "suyu geldi" / "suyu geliyo" / "suları geldi" are the waters only when the
  story states the pregnancy and the word before is no other owner's genitive ("evin", "musluğun",
  "yeğenimin"; a spouse's or daughter's is the patient in a relative's report: "eşimin").
- ``cue_context_ok`` (SC4): a cue whose verb is in a past tense ("yetmiyordu", "azalmıştı") in a story that
  says the patient is well now ("şimdi iyiyim", "artık geçti") is the past, not a finding now.

Never turns a cue into a finding; each check only sets a cue aside. The words are the owner's to confirm
(scratchpad cue list of the review)."""

from __future__ import annotations

import re
from collections.abc import Sequence

#: P1: the subject stems of revision 22 that are the unborn baby only with the pregnancy stated.
SUBJECT_NEEDS_PREGNANCY = ("yavru", "ikiz", "cocu", "torun", "haftali")
#: P1: the subject stems that never stand for the unborn baby beside a born child's word.
SUBJECT_GUARDED = (*SUBJECT_NEEDS_PREGNANCY, "bebis")
#: P1: the pregnancy stated in the story (folded word starts).
PREGNANCY_WORDS = ("hamile", "gebe", "karnimda", "karninda")
#: P1: a born child's body part, an animal, or a born child's place or age (whole folded words).
BORN_CHILD = re.compile(
    r"^(?:bacag\w*|bacak\w*|kolu\w*|kolun\w*|kollar\w*|ayag\w*|ayak\w*|eli|elini|elleri\w*|parmag\w*|"
    r"parmak\w*|boyn\w*|kedi\w*|kopeg\w*|kopek\w*|kus|kusu|kusum|kusun|kuslar\w*|kuzu\w*|buzag\w*|"
    r"civciv\w*|tavsan\w*|hayvan\w*|okul\w*|park\w*|kres\w*|anaokul\w*|arkadas\w*|oyuncag\w*|"
    r"oyuncak\w*|yasind\w*)$"
)
_NUMBER_WORDS = frozenset("bir iki uc dort bes alti yedi sekiz dokuz on yirmi otuz kirk".split())
#: P2: the third-person waters cues (first word) that need the pregnancy and the patient as the owner.
WATERS_WORDS = frozenset({"suyu", "sulari"})
#: P2: a relative whose genitive before "suyu" is the patient in a relative's report.
_KIN_OWNER = (
    "esim",
    "karim",
    "hanimim",
    "kizim",
    "gelinim",
    "ablam",
    "kardesim",
    "baldizim",
    "eltim",
    "gorumcem",
)
_NOT_GENITIVE = frozenset({"icin", "dun", "bugun", "gun", "evvelsi", "simdiden"})
#: SC4: a verb in a past tense (continuous, pluperfect).
_PAST_TAIL = re.compile(r"(?:yordu|yordum|misti|mistim|mustu|mustum|diydi|tiydi|diydim|tiydim)$")
_WELL_NOW_LEAD = frozenset({"simdi", "artik", "suan"})
_WELL_NOW = ("iyi", "rahat", "gecti", "yok", "duzeld")


def pregnancy_stated(story: Sequence[str]) -> bool:
    """Does the story (folded words) state the pregnancy: "hamileyim", "gebe", "karnımda", "34 haftalığım"?"""
    for k, w in enumerate(story):
        if w.startswith(PREGNANCY_WORDS):
            return True
        if w.startswith("haftali") and k > 0 and (story[k - 1].isdigit() or story[k - 1] in _NUMBER_WORDS):
            return True
    return False


def subject_said(words: Sequence[str], story: Sequence[str], subject: tuple[str, ...]) -> bool:
    """P1: does the sentence (folded ``words``) name the row's ``subject`` as the unborn baby?"""
    hits = [w for w in words if w.startswith(subject)]
    if not hits:
        return False
    if any(not w.startswith(SUBJECT_GUARDED) for w in hits):
        return True  # "bebek", "bebeğim": as before
    if any(BORN_CHILD.match(w) for w in words):
        return False
    return not all(w.startswith(SUBJECT_NEEDS_PREGNANCY) for w in hits) or pregnancy_stated(story)


def _other_owner(word: str) -> bool:
    """P2: ``word`` (before "suyu") is a genitive noun of an owner that is not the patient."""
    if word in _NOT_GENITIVE or len(word) < 3 or not word.endswith(("in", "un")):
        return False
    return not word.startswith(_KIN_OWNER)


def well_now(story: Sequence[str]) -> bool:
    """SC4: the story says the patient is well now ("şimdi iyiyim", "artık geçti", "şu an rahatım")."""
    return any(
        w in _WELL_NOW_LEAD and k + 1 < len(story) and story[k + 1].startswith(_WELL_NOW)
        for k, w in enumerate(story)
    )


def cue_context_ok(phrase: Sequence[str], words: Sequence[str], at: int, story: Sequence[str]) -> bool:
    """Is the cue ``phrase``, said at ``words[at:]``, a finding of the story (``story``: its folded words)?"""
    if phrase and phrase[0] in WATERS_WORDS:
        if not pregnancy_stated(story) or (at > 0 and _other_owner(words[at - 1])):
            return False
    last = words[at + len(phrase) - 1] if at + len(phrase) - 1 < len(words) else ""
    return not (_PAST_TAIL.search(last) and well_now(story))
