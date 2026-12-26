"""End-check edits in the patient's own words → the item's value (deterministic, no model).

Live simulation round 2 (2026-12-11, R2-M1): edits were silently narrowed or replaced. "bel, sag
bacak, sag ayak" became ``[bel, sag_bacak]`` (the earlier sites gone, "sağ ayak" lost), a migraine's
``[throbbing, nausea]`` became ``[nausea]``, and "su an yok, merdiven cikinca oluyi" became "no".

* **Multi choice.** The edit adds to the fact's previous options, clause by clause. A clause with a
  removal word ("değil", "yok", "çıkar", "hariç") takes its options out instead. "Hiçbiri" alone
  replaces the list; a real option drops "Hiçbiri". Words of a clause that no option explains are
  reported (``unmatched``), never silently dropped. Nothing mapped, or nothing left: unreadable.
* **Yes/no.** Read by ``understand`` only, never the keyword reading's "no". When it abstains, the
  item's own term in the words ("ağrıyo" for Ağrı) is a "yes" with the words kept as a note
  (``noted``); otherwise unreadable (the booth asks again about that fact only).
* **Detail beyond the code** (sim review round 3, M3). "evet kirk senedur iciyrum" is ``current``
  smoking, "haftada 3" is ``weekly``, "evet zikzak ışıklar" is a yes: the same code, but the 40 years,
  the 3 a week and the zigzag lights are content the code cannot hold. ``edit_residue`` lists the
  words no yes/no word, option, label or filler explains (and any number), so the booth keeps the
  patient's words as a note on that decision. Words with no yes/no reading and no item term stay
  unreadable even on a fact told "yes" ("zikzak ışıklar" alone, like "mavi bulut"): unrelated words
  never confirm a fact (P2); the booth asks again about that fact.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from . import answer_support as _support
from .answer_support import ItemTerms, interpret_answer
from .item_mentions import term_score, tokens
from .item_vocab import term_word
from .understand import (
    RED_FLAG_GUARDS,
    _about_kin,
    _ankle_text,
    flank_word_spans,
    has_kin,
    kin_at,
    understand,
    without_kin,
)

__all__ = [
    "EDIT_PROTECTED_RED_INPUTS",
    "ChoiceEdit",
    "YesNoEdit",
    "edit_residue",
    "premise_denied",
    "read_choice_edit",
    "read_yes_no_edit",
]

#: C-MED ruling (b) on decision 218: RED-rule inputs that are no red flag but whose review edits get the
#: red flags' protection (an edit the reader abstains on never leaves their "no" standing; a "bilmiyorum"
#: never weakens their "yes"): the exertional chest pain follow-ups (``answer_support.CAREFUL_RED_INPUTS``).
EDIT_PROTECTED_RED_INPUTS: frozenset[str] = _support.CAREFUL_RED_INPUTS

_NONE_CODES = frozenset({"none", "hicbiri"})
# Folded word starts that take the clause's options out of the list.
_REMOVAL = ("degil", "yok", "haric")
# Sim review r17 M1: "çıkar" (take out) only as a whole word or its imperative/passive forms, never the
# converb "çıkarken" (while climbing) of "Merdiven çıkarken ya da inerken".
_REMOVAL_WORDS = frozenset(
    "cikar cikart cikarin cikartin cikarsin cikartsin cikarilsin cikartilsin cikarabilirsiniz cikarir".split()
)
# Clause boundaries in the original text (lists are said with commas, "ve", "ile", "bir de").
_CLAUSE = re.compile(r"[.;!?,\n:/]+|\b(?:ama|fakat|ancak|ve|ile|veya|ya da)\b", re.IGNORECASE)
# Words that carry no content of their own in an edit (folded).
_FILLER = frozenset(
    (
        "bazen biraz cok az da de ki mi mu ya yani hem sadece ayrica simdi suan an su bu artik hep "
        "hepsi falan filan gibi diye dedim ben bende benim bana var evet hayir tamam oluyor oluyo "
        "taraf tarafta tarafim yer yerde yerim agri agrisi agriyor agriyo"
    ).split()
)


@dataclass(frozen=True)
class ChoiceEdit:
    #: The new list of codes, or None when the words give no readable list.
    codes: list[str] | None
    #: Clauses (the patient's words) with content no option explains.
    unmatched: tuple[str, ...] = ()
    #: Sim review r15 M2 (c): a relative named on an item about relatives ("Babam şeker hastası"): whose
    #: illness it is, which no option holds; the booth keeps the words as a note.
    kin: bool = False
    #: Sim review r22 C8: one compound ("kol bileği": the wrist of the arm) read as two new options; the
    #: booth shows the fact again as a check instead of committing more than the words named.
    ambiguous: bool = False


@dataclass(frozen=True)
class YesNoEdit:
    value: str | None
    #: Read from the item's own term, not a yes/no word: keep the words as a note.
    noted: bool = False


def _is_removal(word: str) -> bool:
    return word.startswith(_REMOVAL) or word in _REMOVAL_WORDS


_BREAK = re.compile(r"[.;!?,\n:/]+")


def _same_length_fold(text: str) -> str:
    """``fold`` character by character, so positions in the result are positions in ``text``."""
    out = []
    for ch in text:
        f = _support.fold(ch)
        out.append(f if len(f) == 1 else (f[:1] or " "))
    return "".join(out)


def _whole_options(item: ItemTerms, text: str) -> tuple[list[str], set[str], str]:
    """Sim review r17 M1: options said in full ("Merdiven çıkarken ya da inerken"), read before the
    clauses are cut, so an option's own "ya da", "ve" or comma never splits it. (added, removed, the text
    with those spans blanked out). An option's span in a clause with a removal word is taken out."""
    folded = _same_length_fold(text)
    added: list[str] = []
    removed: set[str] = set()
    spans: list[tuple[int, int]] = []
    for code, texts in item.options.items():
        for option in texts:
            toks = _support._tokens(option)
            if len(toks) < 2 or not _CLAUSE.search(option):
                continue  # only an option a clause cut would split ("… ya da …", "… ve …", a comma)
            pattern = r"\b" + r"\W+".join(re.escape(t) + r"\w*" for t in toks) + r"\b"
            for m in re.finditer(pattern, folded):
                if any(a < m.end() and m.start() < b for a, b in spans):
                    continue
                left = _BREAK.split(folded[: m.start()])[-1]
                right = _BREAK.split(folded[m.end() :])[0]
                if any(_is_removal(w) for w in _support._tokens(left + " " + right)):
                    removed.add(code)
                elif code not in added:
                    added.append(code)
                spans.append((m.start(), m.end()))
    rest = text
    for a, b in sorted(spans, reverse=True):
        rest = rest[:a] + "," + rest[b:]
    return added, removed, rest


def _clause_codes(item: ItemTerms, words: Sequence[str]) -> list[str]:
    """The options a clause names. Sim review r9 (C3): a kin word never names an option. On an item
    about relatives ("Anne, baba ya da kardeşlerinizde …") the kin word only says whose illness it is and
    is left out ("annemde migren var" is not the early heart disease option "Anne, baba, kardeş …"); on
    any other item a clause about a relative names none of the patient's own options."""
    if has_kin(words):
        if not _about_kin(item):
            return []
        words = without_kin(words)
    text = " ".join(words)
    if not text:
        return []
    found = [c.value for c in understand(item, text).candidates]
    found += [c.value for c in interpret_answer(item, text)]
    # A site with no option of its own reads as "Diğer" in a reply (body-site table, panel 2.3); an edit
    # keeps the patient's words as the note instead ("sol el"), unless they said the option itself.
    # Sim review r15 M2 (c): a generic head word ("hasta", "hastalık", "sorun") never names "Başka bir
    # hastalık" beside the illness it heads ("babam şeker hastası" is diabetes only).
    named = [w for w in words if not w.startswith(_GENERIC)]
    found = [v for v in found if v not in _FALLBACK or _explained_by(item, v, named)]
    return list(dict.fromkeys(v for v in found if isinstance(v, str) and v in item.options))


_FALLBACK = frozenset({"diger", "other"})
#: Generic head words, folded starts: they say "an illness", never which one.
_GENERIC = ("hasta", "rahatsiz", "sorun", "problem")


def _explained_by(item: ItemTerms, code: object, words: Sequence[str]) -> bool:
    texts = item.options.get(code, ()) if isinstance(code, str) else ()
    return any(_support._token_match(t, w) for text in texts for t in _support._tokens(text) for w in words)


def _explained(word: str, item: ItemTerms, codes: Sequence[str]) -> bool:
    for code in codes:
        for text in item.options.get(code, ()):
            if any(_support._token_match(t, word) for t in _support._tokens(text)):
                return True
    return False


#: Option words that name no attribute of a two-attribute option (``_named_in_part``).
_PART_GENERIC = frozenset({"yuksek", "dusuk", "hastaligi", "hastalik", "sorunu", "agrisi", "diger", "baska"})


def _named_in_part(item: ItemTerms, code: str, words: Sequence[str]) -> bool:
    """Sim review r16 M9 (as ``understand._partial_options``): an option of two attributes joined by "ve"
    ("Kırmızı ve kabarık") whose words name one attribute and not the other ("kırmızı")."""
    for text in item.options.get(code, ())[:1]:
        toks = _support._tokens(text)
        if "ve" not in toks:
            return False
        attrs = [t for t in toks if t != "ve" and len(t) >= 4 and t not in _PART_GENERIC]
        named = [a for a in attrs if any(_support._token_match(a, w) for w in words)]
        return bool(named) and len(named) < len(attrs)
    return False


def read_choice_edit(item: ItemTerms, previous: object, text: str) -> ChoiceEdit:
    """The edit's words → the new option list (see the module docstring).

    Sim review r19 M7: "Sol bel, böğrün arkası": a "böğür" word (``understand.flank_word_spans``) never
    adds the chest it folds like ("boğrum"); its clause stays the patient's note (``unmatched``)."""
    edit = _read_choice_edit(item, previous, text)
    before = previous if isinstance(previous, list) else []
    if edit.codes and _CHEST in edit.codes and _CHEST not in before and (flank := flank_word_spans(text)):
        bare = text
        for a, b in reversed(flank):
            bare = bare[:a] + " " + bare[b:]
        if _CHEST not in (_read_choice_edit(item, previous, bare).codes or []):
            codes = [c for c in edit.codes if c != _CHEST]
            words = [text[a:b] for a, b in flank]
            kept = tuple(edit.unmatched) + tuple(w for w in words if not any(w in u for u in edit.unmatched))
            edit = replace(edit, codes=codes or None, unmatched=kept)
    return edit


_CHEST = "gogus"


#: Sim review r22 C8: the possessed head of a Turkish compound ("bileği", "kapağı", "parmağı"), folded.
_POSSESSED = re.compile(r"^\w{2,}(?:g[iu]|s[iu]|[iu])m?$")


def _compound_split(item: ItemTerms, words: Sequence[str], new: Sequence[str]) -> bool:
    """Sim review r22 C8: two neighbouring words, the second the possessed head of a compound ("kol
    bileği"), that name two different new options: one place read as two."""
    for a, b in zip(words, words[1:], strict=False):
        if not _POSSESSED.match(b):
            continue
        left = {c for c in new if _explained_by(item, c, [a])}
        right = {c for c in new if _explained_by(item, c, [b])}
        if left and right and not (left & right) and left != right:
            return True
    return False


def _read_choice_edit(item: ItemTerms, previous: object, text: str) -> ChoiceEdit:
    text = _ankle_text(item, text)  # sim review r22 C8: "ayak bileği" is the ankle, never a wrist
    add, remove, text = _whole_options(item, text)
    unmatched: list[str] = []
    kin = False
    # Sim review r16 M9: the words of the clauses that add (a clause cut at "ve" may name one attribute
    # of "Kırmızı ve kabarık" while the next names the other).
    said = [
        w
        for clause in _CLAUSE.split(text)
        if clause and clause.strip()
        for words in [_support._tokens(clause)]
        if not any(_is_removal(w) for w in words)
        for w in words
    ]
    for clause in _CLAUSE.split(text):
        if not clause or not clause.strip():
            continue
        words = _support._tokens(clause)
        removal = any(_is_removal(w) for w in words)
        kept = [w for w in words if not _is_removal(w)]
        codes = _clause_codes(item, kept)
        kin = kin or bool(codes and not removal and _about_kin(item) and has_kin(kept))
        partial = [] if removal else [c for c in codes if _named_in_part(item, c, said)]
        if partial:
            # Sim review r16 M9: "kırmızı" names "Kırmızı ve kabarık" only in part: never the coded option;
            # the words stay the patient's note (``unmatched``).
            codes = [c for c in codes if c not in partial]
            unmatched.append(clause.strip())
        before_codes = previous if isinstance(previous, list) else []
        if not removal and _compound_split(item, kept, [c for c in codes if c not in before_codes]):
            return ChoiceEdit(None, (clause.strip(),), ambiguous=True)
        if removal:
            remove.update(codes)
        else:
            add += [c for c in codes if c not in add]
        left = [
            w
            for j, w in enumerate(kept)
            if len(w) >= 3
            and not w.isdigit()
            and w not in _FILLER
            and w not in _support._STOP
            and not _explained(w, item, codes)
            and not (codes and kin_at(kept, j) and _about_kin(item))  # "babamda şeker var": whose it is
        ]
        if left and not partial:
            unmatched.append(clause.strip())
    if not add and not remove:
        return ChoiceEdit(None, tuple(unmatched))
    before = [c for c in previous if isinstance(c, str)] if isinstance(previous, list) else []
    real_added = [c for c in add if c not in _NONE_CODES]
    if real_added or not add:
        merged = [c for c in dict.fromkeys([*before, *real_added]) if c not in _NONE_CODES]
    else:
        merged = [c for c in add if c in _NONE_CODES][:1]
    merged = [c for c in merged if c not in remove]
    return ChoiceEdit(merged or None, tuple(unmatched), kin)


#: Sim review r15 M2 (b): label words that set the question's time frame ("Haftalar içinde …"), folded
#: starts. Said with "değil" ("haftalardır değil, 5 gündür var") they deny the question's premise.
_PREMISE_STARTS = ("hafta", "gun", "ay", "yil", "sene", "saat", "dakika", "ani", "surekli")
_DENY = frozenset({"degil", "degildi", "degildir", "degilki"})
_DENY_GAP = frozenset({"de", "da", "ki", "hic", "yani", "ya"})


def premise_denied(item: ItemTerms, text: str) -> bool:
    """Sim review r15 M2 (b): does the edit deny a time-frame word of the fact's label ("Haftalar içinde
    artan baş ağrısı" edited "haftalardır değil, 5 gündür var")? Then neither yes nor no: the booth asks
    again about that fact."""
    label = [t for lb in item.labels for t in _support._tokens(lb) if t.startswith(_PREMISE_STARTS)]
    if not label:
        return False
    for clause in _CLAUSE.split(text):
        words = _support._tokens(clause or "")
        for k, w in enumerate(words):
            if not any(_support._token_match(t, w) for t in label):
                continue
            j = k + 1
            while j < len(words) and words[j] in _DENY_GAP:
                j += 1
            if j < len(words) and words[j] in _DENY:
                return True
    return False


def read_yes_no_edit(item: ItemTerms, text: str, previous: object = None) -> YesNoEdit:
    """``understand``'s single reading; a typed abstention (``Understanding.abstain``) is None; no
    reading at all with an item term is "yes" (noted), else None. An edit that denies the label's time
    frame (``premise_denied``) is None (sim review r15 M2).

    Sim review r23 C3: on a red flag recorded "no" (``previous``), an edit the reader abstains on never
    leaves that "no" standing: "unknown", the words kept as the note (the signed unknown rule then
    applies and the fact is no longer a denial). Words with no reading at all stay unreadable."""
    protected = item.red_flag or item.item_id in EDIT_PROTECTED_RED_INPUTS
    lifted = YesNoEdit("unknown", noted=True) if protected and previous == "no" else YesNoEdit(None)
    if premise_denied(item, text):
        return lifted
    lead = _explicit_no_lead(item, text)
    if lead is not None:
        return YesNoEdit("no", noted=lead)
    reading = understand(item, text)
    if reading.abstain is not None:
        return lifted  # a typed abstention ("şimdi yok" to a past event): ask again
    values = {c.value for c in reading.candidates}
    if len(values) == 1 and values <= {"yes", "no", "unknown"}:
        return YesNoEdit(next(iter(values)))
    if not values and term_score(item, tokens(text)) > 0:
        return YesNoEdit("yes", noted=True)
    return YesNoEdit(None)


_FIRST_CLAUSE = re.compile(r"[.,;:!?\n]|\b(?:ama|fakat|ancak)\b")
_LEAD_NO = frozenset({"hayir", "hayr", "yok", "yoo", "yo"})
_NOT_SO = re.compile(r"^(?:degil|deyil)(?:im|di|dir)?$")


def _explicit_no_lead(item: ItemTerms, text: str) -> bool | None:
    """Sim review r20 (major): an edit whose first clause is an explicit no ("Hayir duzenli degil, ara
    sira minoset iciyom", "düzenli değil, ara sıra …"): the "no" applies and the rest is the patient's
    note. True when there are words beyond the no (kept as the note), False when not, None when the edit
    does not start so. Never on a red flag or a question about a time window or a past event, where a
    "no" is only read with every guard (``understand``)."""
    if item.red_flag or item.past_event or _support.time_window_question(item.question):
        return None
    if item.item_id in RED_FLAG_GUARDS:
        return None
    folded = _support.fold(text)
    first, *after = _FIRST_CLAUSE.split(folded, maxsplit=1)
    if after and term_score(item, tokens(after[0])) > 0:
        return None  # "hayır değil, sıkışıyor arada": the item itself said after it, never a no here
    words = _support._tokens(first)
    if not words:
        return None
    leads = words[0] in _LEAD_NO and not any(w in {"evet", "var"} for w in words[1:])
    if not leads and not (len(words) <= 3 and _NOT_SO.match(words[-1])):
        return None
    rest = [w for w in _support._tokens(folded) if w not in _LEAD_NO and not _NOT_SO.match(w)]
    return bool(rest)


# Yes/no and unknown words: they say the code, never detail.
_POLARITY = frozenset(
    "evet hayir yok var he hi yo yoo dogru tamam aynen olur bilmiyorum bilmem emin degilim degil".split()
)


def edit_residue(item: ItemTerms, value: object, text: str, numbers_used: bool = False) -> tuple[str, ...]:
    """Words of an edit that the code ``value`` does not say: not a yes/no word, filler, option word of
    the chosen code(s) or label word; any number counts unless ``numbers_used`` (an onset edit's
    amount went to its derived item). Empty: the edit was only the code."""
    words = _support._tokens(text)
    chosen = value if isinstance(value, list) else [value]
    said = [
        t for code in chosen if isinstance(code, str) for o in item.options.get(code, ()) for t in tokens(o)
    ]
    said += [t for label in item.labels for t in tokens(label)]
    numbered = {k for a, b, _ in _support._numbers_in(words) for k in range(a, b)}
    left: list[str] = []
    for k, w in enumerate(words):
        if k in numbered and w not in {"bir", "bi", "one"}:  # "bir" is mostly the article
            if not numbers_used:
                left.append(w)
            continue
        if len(w) < 3 or w in _FILLER or w in _support._STOP or w in _POLARITY:
            continue
        if any(_support._token_match(t, w) for t in said) or term_word(item.item_id, item.labels, w):
            continue
        left.append(w)
    return tuple(left)
