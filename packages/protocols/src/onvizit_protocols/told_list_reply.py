"""Sim review r24 F2: does a "yes" to the told-list check that names the told medicines confirm the list?

P2 (a fall, a head strike, Coumadin told in the story): the regular-medicine gate was put as the check of the
told list ("Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?") and answered "evet coumadin
iciyorum her aksam". A tap or a bare "evet" confirmed the list; these words answered the gate alone, so the
list was asked again with the same check and RED came one answer later. Deterministic, the signed lexicon
only: the reply confirms the told list when it says yes and every other word is the lexicon's exact name of
a medicine (with the dose, frequency or "take" words the lexicon reads with it), at least one of them a
told name, or glue ("bi de", "dedim ya", "başka bir şey yok"). Any other word ("ama", "değil", "bıraktım",
a name the lexicon does not read exactly) leaves the list to its own check, as before.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .medicines import Lexicons, fold, parse_medicines
from .understand import tokens, yes_no_reply

#: Words that carry nothing beside the yes and the names (folded).
_GLUE = frozenset(
    "bi bir de da ve ile dedim diyorum ya yani iste sadece zaten onu bunu ben hep "
    "abi abla hocam efendim valla vallahi".split()
)
#: Taking a medicine, said in the present ("içiyorum", "kullanıyom", "alıyorum"), folded; never a past,
#: stopped or negated form.
_TAKING = re.compile(r"^(?:kullan|ic|al)(?:iyor|iyo)(?:um|m|uz|lar)?$")
#: "başka bir şey yok", "başka yok", "başka ilaç yok", folded tokens.
_NOTHING_ELSE = re.compile(r"\bbaska (?:(?:bir|bi) )?(?:(?:sey|bisey|birsey|ilac|ilacim) )?yok\b")


def told_list_restated(
    text: str | None, told_names: Sequence[str], lexicons: Lexicons | None
) -> list[str] | None:
    """The names the reply adds to the told list (empty when it only restates it) when the reply confirms
    the told list; None when it does not (no yes, a word that is neither a name nor glue, a name that is
    not exact, no told name)."""
    if not isinstance(text, str) or not text.strip() or lexicons is None or not told_names or "?" in text:
        return None
    entries = parse_medicines(text, lexicons)
    if not entries or any(
        not e.name or e.match != "exact" or e.status != "ok" or e.reason is not None or e.uncertain
        for e in entries
    ):
        return None
    told = {fold(n) for n in told_names}
    said = list(dict.fromkeys(str(e.name) for e in entries))
    if not any(fold(n) in told for n in said):
        return None
    rest = list(text)
    for e in entries:
        if not 0 <= e.start < e.end <= len(text):
            return None
        rest[e.start : e.end] = [" "] * (e.end - e.start)
    words = " ".join(tokens(_NOTHING_ELSE.sub(" ", " ".join(tokens("".join(rest)))))).split()
    if not any(yes_no_reply(w) == "yes" for w in words):
        return None
    if not all(w in _GLUE or _TAKING.match(w) or yes_no_reply(w) == "yes" for w in words):
        return None
    return [n for n in said if fold(n) not in told]
