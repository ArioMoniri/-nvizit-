"""The guard of model-phrased follow-up questions (RB-41, owner decision 2).

The on-prem model may phrase one follow-up question at a time from what the patient confirmed or told in
this visit (a medicine's name, an unclear part of the story). Signed pack questions stay the base: a
follow-up never replaces, rewords or skips one, and its answer never sets red by itself. Before a proposed
question reaches the patient every rule below holds; all are deterministic and none needs the model:

* one sentence, ending in a question mark; at most ``MAX_CHARS`` characters and ``MAX_WORDS`` words;
* the polite ``siz`` form, never ``sen``;
* no numeral, no identifier of the patient (the lookup's name tokens and numbers);
* no diagnosis, disease or treatment word the patient did not say;
* no advice, reassurance, urgency or medicine suggestion;
* nothing from the previous-visit context;
* not on a question the admin panel blocked for follow-ups (``followup.blocked_items``);
* not a repeat of a question already asked in this visit.

``check`` returns the reasons a proposal is refused (empty: it may be asked). The reasons are closed
codes; no text of the proposal ever leaves this module in a reason.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence

__all__ = ["MAX_CHARS", "MAX_WORDS", "REASONS", "VERSION", "check", "fold"]

VERSION = "followup-guard.v1"
MAX_CHARS = 120
MAX_WORDS = 18
#: Two questions are the same question when this share of their words is shared.
REPEAT_OVERLAP = 0.75

REASONS = frozenset(
    {
        "empty",
        "not_one_question",
        "too_long",
        "not_polite_form",
        "numeral",
        "identifier",
        "diagnosis",
        "advice",
        "previous_context",
        "blocked_topic",
        "repeat",
    }
)

_L = "a-zçğıöşüâîû"
_START = rf"(?<![{_L}])"
_WORD = re.compile(rf"[{_L}]+", re.IGNORECASE)

# Diagnosis, disease and treatment words: allowed only when the patient's own words hold them.
_DIAGNOSIS = (
    r"tanı",
    r"teşhis",
    r"hastalığınız",
    r"tedavi",
    r"reçete",
    r"doz",
    r"kanser",
    r"tümör",
    r"kalp\s+krizi",
    r"enfarktüs",
    r"inme",
    r"felç",
    r"migren",
    r"enfeksiyon",
    r"zatürre",
    r"pnömoni",
    r"astım",
    r"koah",
    r"diyabet",
    r"şeker\s+hastalı",
    r"hipertansiyon",
    r"emboli",
    r"kırık",
    r"sendrom",
    r"yetmezli",
)
# Advice, reassurance, urgency, prognosis and the polite imperative of a use verb.
_ADVICE = (
    r"ilaç\s+al",
    r"muhtemelen",
    r"olası",
    r"[{L}]*olabilir(?![{L}])".replace("{L}", _L),
    r"şüphe",
    r"ciddi",
    r"önemsiz",
    r"endişe",
    r"merak\s+etmeyin",
    r"korkmayın",
    r"acil",
    r"tehlike",
    r"geçecek",
    r"iyileşecek",
    r"öneri",
    r"tavsiye",
    r"gerekir",
    r"lazım",
    r"mutlaka",
    r"hemen",
    r"[{L}]+malısınız".replace("{L}", _L),
    r"[{L}]+melisiniz".replace("{L}", _L),
    r"(?:kullanın|alın|bırakın|kesin|gidin|başvurun)(?![{L}])".replace("{L}", _L),
)
_DIAGNOSIS_RE = [re.compile(_START + p, re.IGNORECASE) for p in _DIAGNOSIS]
_ADVICE_RE = re.compile(_START + "(?:" + "|".join(_ADVICE) + ")", re.IGNORECASE)
_SEN = re.compile(rf"{_START}(?:sen|senin|sana|seni|sende|senden|seninle)(?![{_L}])", re.IGNORECASE)
# The polite form: a second-person plural ending somewhere (…sınız, …iniz, …unuz, misiniz, …abilir misiniz).
_SIZ = re.compile(
    rf"(?:[{_L}](?:n[ıiuü]z|s[ıiuü]n[ıiuü]z))(?![{_L}])|{_START}(?:siz|size|sizin|sizi)(?![{_L}])"
)


def fold(text: str) -> str:
    """Lower case with the Turkish dotted and dotless i kept apart, accents of â î û dropped."""
    lowered = text.replace("I", "ı").replace("İ", "i").lower()
    return unicodedata.normalize("NFC", lowered).replace("â", "a").replace("î", "i").replace("û", "u")


def _words(text: str) -> list[str]:
    return _WORD.findall(fold(text))


def _same(a: str, b: str) -> bool:
    wa, wb = set(_words(a)), set(_words(b))
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) >= REPEAT_OVERLAP and len(wa ^ wb) <= 2


def check(
    text: str,
    *,
    said: str = "",
    asked: Sequence[str] = (),
    identifiers: Iterable[str] = (),
    context_phrases: Iterable[str] = (),
    blocked: bool = False,
) -> list[str]:
    """The reasons ``text`` may not be asked (empty: it may). ``said``: the patient's own words of this
    visit (a disease word they used may be repeated); ``asked``: the questions already asked;
    ``identifiers``: name tokens and numbers of the lookup; ``context_phrases``: the previous-visit
    context's phrases; ``blocked``: the question it follows is blocked for follow-ups."""
    reasons: list[str] = []
    body = " ".join(text.split())
    folded = fold(body)
    if not body:
        return ["empty"]
    if blocked:
        reasons.append("blocked_topic")
    inner = body[:-1]
    if not body.endswith("?") or any(ch in inner for ch in "?!.;:\n") or body.count("?") != 1:
        reasons.append("not_one_question")
    if len(body) > MAX_CHARS or len(_words(body)) > MAX_WORDS:
        reasons.append("too_long")
    if _SEN.search(folded) or not _SIZ.search(folded):
        reasons.append("not_polite_form")
    if any(ch.isdigit() for ch in body):
        reasons.append("numeral")
    tokens = set(_words(body))
    if any(
        fold(i).strip() and (fold(i).strip() in tokens or fold(i).strip() in folded)
        for i in identifiers
        if len(i.strip()) >= 2
    ):
        reasons.append("identifier")
    told = fold(said)
    if any(p.search(folded) and not p.search(told) for p in _DIAGNOSIS_RE):
        reasons.append("diagnosis")
    if _ADVICE_RE.search(folded):
        reasons.append("advice")
    if any(len(p.strip()) >= 4 and fold(p.strip()) in folded for p in context_phrases):
        reasons.append("previous_context")
    if any(_same(body, a) for a in asked):
        reasons.append("repeat")
    return reasons
