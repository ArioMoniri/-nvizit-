"""Body sites and generic symptom words (``content/lexicon/body_sites_tr.yaml``, draft data).

Live bug (owner, 2026-12-12): a complaint told without a body site ("ağrım var", "kızarıklık var",
"şişlik var", "uyuşma var") was never localised, or a site was assumed ("ağrı" read as "bağrım", the
chest); a site said later ("dizim", "karın, biraz", "iki elimde") or in colloquial words ("gotum agriyor")
never reached the site items.

This module only reads the table and matches folded words: which generic symptoms a clause says
(``symptoms_in``), which body sites (``sites_in``, with the side of a limb), and which pack items a
symptom at a site fills (``fills``: only items and option codes the department's pack has, never a red
flag). The story and reply rules that use it are in ``narrative_fill`` (``site_facts_from_text``).
Deterministic, no model (P15).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

__all__ = [
    "ANY",
    "AskOption",
    "BodySites",
    "SiteHit",
    "default_body_sites_path",
    "load_body_sites",
]

_SCHEMA = "onvizit.lexicon.body_sites/1"
_STATUSES = ("draft", "signed")
#: A ``fills`` entry with this symptom takes every symptom.
ANY = "any"
_SIDES = ("sag", "sol")
_LEFT = frozenset({"sol", "soldaki", "solda", "solumda"})
_RIGHT = frozenset({"sag", "sagdaki", "sagda", "sagimda"})
_BOTH = frozenset({"iki", "ikisi", "ikisinde", "ikisinin", "ikiside", "her", "both"})
_PLURAL = re.compile(r"l[ae]r")
#: Symptom code → the panel's applicability letter (P pain, R rash, S swelling, N numbness).
_FALLBACK = frozenset({"diger", "other"})
_LETTER = {"pain": "P", "rash": "R", "swelling": "S", "numbness": "N"}


def default_body_sites_path() -> Path:
    """``content/lexicon/body_sites_tr.yaml`` of this checkout (beside the medicine lexicons)."""
    from .medicines import default_lexicon_dir

    return Path(default_lexicon_dir()) / "body_sites_tr.yaml"


@dataclass(frozen=True)
class _Matcher:
    words: frozenset[str]
    stems: tuple[str, ...]
    phrases: tuple[tuple[str, ...], ...]
    nots: tuple[tuple[str, ...], ...]

    def spans(self, words: Sequence[str]) -> list[tuple[int, int]]:
        """(start, end) token spans that name this entry, phrases first, never inside a ``not``."""
        blocked: set[int] = set()
        for phrase in self.nots:
            n = len(phrase)
            for i in range(len(words) - n + 1):
                if all(w.startswith(p) for w, p in zip(words[i : i + n], phrase, strict=True)):
                    blocked.update(range(i, i + n))
        out: list[tuple[int, int]] = []
        used: set[int] = set(blocked)
        for phrase in self.phrases:
            n = len(phrase)
            for i in range(len(words) - n + 1):
                if used & set(range(i, i + n)):
                    continue
                if all(w.startswith(p) for w, p in zip(words[i : i + n], phrase, strict=True)):
                    out.append((i, i + n))
                    used.update(range(i, i + n))
        for i, w in enumerate(words):
            if i in used:
                continue
            if w in self.words or any(w.startswith(s) for s in self.stems):
                out.append((i, i + 1))
        return sorted(out)


@dataclass(frozen=True)
class SiteHit:
    """A body site a clause names: its code, the sides said (``sag``/``sol``; both for "iki elim",
    "ellerim"; none when no side is said) and its token span."""

    code: str
    sides: frozenset[str]
    start: int
    end: int
    #: The form is ambiguous (panel 1.2): the question that settles it; never filled silently unless
    #: the site ``fill_as`` another (``boğrum``: the chest, asked once).
    ask: str | None = None
    #: A word that is a site only beside a symptom word ("yuz" is also 100).
    near: bool = False


@dataclass(frozen=True)
class AskOption:
    """One option of a site question: its key (the draft label's i18n key), the sites it means and,
    for the side question, the sides."""

    key: str
    sites: tuple[str, ...] = ()
    sides: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Fill:
    item: str
    symptoms: frozenset[str]
    sites: Mapping[str, Any]


@dataclass(frozen=True)
class BodySites:
    version: str
    status: str
    sha256: str
    symptom_matchers: Mapping[str, _Matcher]
    site_matchers: Mapping[str, _Matcher]
    labels: Mapping[str, str]
    limbs: frozenset[str]
    fill_rules: tuple[_Fill, ...]
    generic_rules: tuple[tuple[str, frozenset[str], Any], ...]
    asks: Mapping[str, tuple[AskOption, ...]]
    applies: Mapping[str, frozenset[str]]
    site_ask: Mapping[str, str]
    fill_as: Mapping[str, str]
    near_words: Mapping[str, frozenset[str]]
    signoff: Mapping[str, Any] | None = field(default=None, hash=False)
    #: Folded words never shown, spoken or quoted (vulgar forms; doctor panel 1): matching data only.
    unspoken: frozenset[str] = frozenset()

    # ------------------------------------------------------------------ matching

    def symptoms_in(self, words: Sequence[str]) -> list[tuple[str, int]]:
        """(symptom code, token index) of each generic symptom word, in order."""
        out = [(code, a) for code, m in self.symptom_matchers.items() for a, _b in m.spans(words)]
        return sorted(out, key=lambda x: x[1])

    def sites_in(self, words: Sequence[str]) -> list[SiteHit]:
        """The body sites ``words`` (folded tokens) name, in order, with the side of a limb. A word
        that is a symptom word is never a site ("ağrım" is never "bağrım")."""
        symptom_at = {i for _c, i in self.symptoms_in(words)}
        out: list[SiteHit] = []
        taken: set[int] = set()
        for code, m in self.site_matchers.items():
            for a, b in m.spans(words):
                if symptom_at & set(range(a, b)) or taken & set(range(a, b)):
                    continue
                taken.update(range(a, b))
                near = b - a == 1 and words[a] in self.near_words.get(code, frozenset())
                hit = SiteHit(code, self._sides(code, words, a, b), a, b, self.site_ask.get(code), near)
                out.append(hit)
        return sorted(out, key=lambda h: h.start)

    def speakable(self, words: Sequence[str]) -> bool:
        """May these folded words be quoted to staff (sim round 10, m1)? Never with a vulgar form."""
        return not any(w in self.unspoken for w in words)

    def label(self, code: str) -> str:
        """The site's neutral label (never the patient's word)."""
        return self.labels.get(self.fill_as.get(code, code), self.labels.get(code, code))

    def settled(self, hit: SiteHit) -> bool:
        """Can the site fill items without a question: not ambiguous, or ambiguous with a safe reading
        (``fill_as``)."""
        return hit.ask is None or hit.code in self.fill_as

    def applies_to(self, code: str, symptom: str | None) -> bool:
        if symptom is None:
            return True
        letter = _LETTER.get(symptom)
        allowed = self.applies.get(code)
        return letter is None or allowed is None or letter in allowed

    def _sides(self, code: str, words: Sequence[str], a: int, b: int) -> frozenset[str]:
        if code not in self.limbs:
            return frozenset()
        before = words[a - 1] if a > 0 else ""
        before2 = words[a - 2] if a > 1 else ""
        if before in _BOTH or before2 in _BOTH and before in _BOTH | {"iki"}:
            return frozenset(_SIDES)
        if before in _LEFT:
            return frozenset({"sol"})
        if before in _RIGHT:
            return frozenset({"sag"})
        if _PLURAL.search(words[a][2:]) and not words[a].startswith(("parmak", "parmag")):
            return frozenset(_SIDES)  # "ellerim", "dizlerim", "kollarım": both
        return frozenset()

    # ------------------------------------------------------------------ items

    def site_items(self) -> frozenset[str]:
        """Items that name a body site (never filled by a symptom word alone)."""
        return frozenset(r.item for r in self.fill_rules)

    def fills(
        self, symptom: str | None, sites: Iterable[SiteHit], specs: Iterable[Mapping[str, Any]]
    ) -> dict[str, Any]:
        """``{item: value}`` that ``symptom`` at ``sites`` fills among ``specs`` (the department's pack
        items: id, kind, options, red_flag, derived_from). Only option codes the item has; a multi
        choice gathers every site; a single choice only when the sites give one code; never a red flag
        or a derived item."""
        by_id = {
            str(c.get("item_id")): c for c in specs if not c.get("red_flag") and not c.get("derived_from")
        }
        sites = [h for h in sites if self.settled(h) and self.applies_to(h.code, symptom)]
        out: dict[str, Any] = {}
        for rule in self.fill_rules:
            spec = by_id.get(rule.item)
            if spec is None or not (
                ANY in rule.symptoms or (symptom is not None and symptom in rule.symptoms)
            ):
                continue
            kind = spec.get("kind")
            codes = {str(o.get("code")) for o in spec.get("options") or []}
            values: list[str] = []
            for hit in sites:
                target = rule.sites.get(self.fill_as.get(hit.code, hit.code))
                if isinstance(target, Mapping):
                    values += [str(target[s]) for s in _SIDES if s in hit.sides and s in target]
                elif target is not None:
                    values.append(str(target))
            values = list(dict.fromkeys(values))
            if not values:
                continue
            if len(values) > 1:
                values = [v for v in values if v not in _FALLBACK] or values
            if kind == "yes_no":
                if "yes" in values:
                    out[rule.item] = "yes"
            elif kind == "multi_choice":
                kept = [v for v in values if v in codes]
                if kept:
                    out[rule.item] = kept
            elif kind == "single_choice" and len(values) == 1 and values[0] in codes:
                out[rule.item] = values[0]
        # Two "Ağrının yeri" items in one pack (ortopedi: ``pain_location`` and ``pain_sites``): a real
        # code in one makes the other's "Diğer"/"Başka bir yer" say nothing more; it is left to ask.
        specific = any(
            (v not in _FALLBACK if isinstance(v, str) else any(x not in _FALLBACK for x in v))
            for k, v in out.items()
            if k in self._location_items and v != "yes"
        )
        if specific:
            out = {
                k: v
                for k, v in out.items()
                if not (
                    k in self._location_items and (v == ["diger"] or (isinstance(v, str) and v in _FALLBACK))
                )
            }
        return out

    @property
    def _location_items(self) -> frozenset[str]:
        """Items that say where (they have a "Diğer"/"Başka bir yer" code in the table)."""
        return frozenset(
            r.item
            for r in self.fill_rules
            if any(str(t) in _FALLBACK for t in r.sites.values() if isinstance(t, str))
        )

    def location_items_for(self, symptoms: Iterable[str]) -> frozenset[str]:
        """The items that say where one of ``symptoms`` is (``pain_location`` for any symptom,
        ``pain_sites`` for pain): the signed question asked first for a symptom still pending."""
        wanted = set(symptoms)
        return frozenset(
            r.item
            for r in self.fill_rules
            if r.item in self._location_items and (ANY in r.symptoms or wanted & r.symptoms)
        )

    def needs_side(self, code: str, items: Iterable[str]) -> bool:
        """Does a limb ``code`` need its side for one of ``items`` (a side map in its fill)?"""
        wanted = set(items)
        return any(
            isinstance(r.sites.get(self.fill_as.get(code, code)), Mapping)
            for r in self.fill_rules
            if r.item in wanted
        )

    def item_values(self, item_id: str, hits: Iterable[SiteHit], codes: Iterable[str]) -> list[str]:
        """The option codes of ``item_id`` the sites ``hits`` give (whatever the symptom), for reading a
        reply to that item's own question ("dizim" to "Ağrınız ya da şikâyetiniz tam olarak nerede?").
        Settled sites only; a limb gives its codes by side."""
        allowed = set(codes)
        out: list[str] = []
        for rule in self.fill_rules:
            if rule.item != item_id:
                continue
            for hit in hits:
                if not self.settled(hit):
                    continue
                target = rule.sites.get(self.fill_as.get(hit.code, hit.code))
                if isinstance(target, Mapping):
                    out += [str(target[x]) for x in _SIDES if x in hit.sides and x in target]
                elif target is not None:
                    out.append(str(target))
        out = [v for v in dict.fromkeys(out) if v in allowed]
        return [v for v in out if v not in _FALLBACK] or out

    def generic_fills(self, symptom: str, specs: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
        """``{item: value}`` a symptom fills with no site ("ağrım var" → ``pain_present`` yes)."""
        by_id = {
            str(c.get("item_id")): c for c in specs if not c.get("red_flag") and not c.get("derived_from")
        }
        return {
            item: value
            for item, symptoms, value in self.generic_rules
            if item in by_id and symptom in symptoms and by_id[item].get("kind") == "yes_no"
        }

    def item_sites(self, item_id: str, value: Any) -> frozenset[str]:
        """The site codes that would give ``value`` for ``item_id`` (any side), for the guard that drops
        a site item read from words naming no such site. Empty when the item names no site."""
        values = value if isinstance(value, list) else [value]
        out: set[str] = set()
        for rule in self.fill_rules:
            if rule.item != item_id:
                continue
            for site, target in rule.sites.items():
                targets = list(target.values()) if isinstance(target, Mapping) else [target]
                if any(str(t) in {str(v) for v in values} for t in targets):
                    out.add(site)
        return frozenset(out)


# --------------------------------------------------------------------------- loading


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f"body_sites: {message}")


def _words(raw: Any, what: str) -> list[str]:
    _require(raw is None or isinstance(raw, list), f"{what} must be a list")
    return [str(w).strip() for w in raw or [] if str(w).strip()]


def _matcher(entry: Mapping[str, Any], what: str) -> _Matcher:
    phrases = []
    for p in entry.get("phrases") or []:
        _require(isinstance(p, list) and len(p) >= 2, f"{what}: a phrase is a list of two or more words")
        phrases.append(tuple(str(w) for w in p))
    raw_not = entry.get("not") or []
    _require(isinstance(raw_not, list), f"{what}.not must be a list")
    nots = [tuple(str(x) for x in w) if isinstance(w, list) else tuple(str(w).split()) for w in raw_not]
    words = _words(entry.get("words"), f"{what}.words")
    stems = _words(entry.get("stems"), f"{what}.stems")
    for w in [*words, *stems]:
        if " " in w:
            phrases.append(tuple(w.split()))
    single = [w for w in words if " " not in w]
    stems = [s for s in stems if " " not in s]
    _require(bool(single or stems or phrases), f"{what}: no words")
    return _Matcher(frozenset(single), tuple(stems), tuple(phrases), tuple(nots))


@lru_cache(maxsize=4)
def _load(path: str) -> BodySites:
    raw = Path(path).read_bytes()
    data = yaml.safe_load(raw)
    _require(isinstance(data, Mapping) and data.get("schema") == _SCHEMA, f"schema must be {_SCHEMA}")
    status = data.get("status")
    _require(status in _STATUSES, f"status must be one of {_STATUSES}")
    signoff = data.get("signoff")
    _require((status == "signed") == (signoff is not None), "signoff is required exactly when signed")
    symptoms: dict[str, _Matcher] = {}
    for s in data.get("symptoms") or []:
        code = str(s.get("code") or "")
        _require(bool(code) and code not in symptoms, f"symptom code {code!r}")
        symptoms[code] = _matcher(s, f"symptom {code}")
    sites: dict[str, _Matcher] = {}
    labels: dict[str, str] = {}
    limbs: set[str] = set()
    applies: dict[str, frozenset[str]] = {}
    site_ask: dict[str, str] = {}
    fill_as: dict[str, str] = {}
    near: dict[str, frozenset[str]] = {}
    for s in data.get("sites") or []:
        code = str(s.get("code") or "")
        _require(bool(code) and code not in sites, f"site code {code!r}")
        _require(bool(str(s.get("label_tr") or "").strip()), f"site {code}: label_tr")
        near_words = _words(s.get("near"), f"site {code}.near")
        entry = {**s, "words": [*(s.get("words") or []), *near_words]}
        sites[code] = _matcher(entry, f"site {code}")
        labels[code] = str(s["label_tr"])
        near[code] = frozenset(near_words)
        letters = frozenset(str(x) for x in s.get("applies") or [])
        _require(letters <= set(_LETTER.values()), f"site {code}: applies is P, R, S or N")
        applies[code] = letters
        if s.get("limb"):
            limbs.add(code)
        if s.get("ask"):
            site_ask[code] = str(s["ask"])
        if s.get("fill_as"):
            fill_as[code] = str(s["fill_as"])
    _require(set(fill_as.values()) <= set(sites), "fill_as: unknown site")
    fills = []
    for f in data.get("fills") or []:
        item = str(f.get("item") or "")
        sym = frozenset(str(x) for x in f.get("symptoms") or [])
        _require(bool(item) and bool(sym), "a fill needs item and symptoms")
        _require(sym <= set(symptoms) | {ANY}, f"fill {item}: unknown symptom")
        mapping = dict(f.get("sites") or {})
        _require(set(mapping) <= set(sites), f"fill {item}: unknown site")
        for site, target in mapping.items():
            if isinstance(target, Mapping):
                _require(set(target) <= set(_SIDES), f"fill {item}.{site}: sides are sag/sol")
                _require(site in limbs, f"fill {item}.{site}: sides only for a limb")
        fills.append(_Fill(item, sym, mapping))
    generic = []
    for g in data.get("generic") or []:
        sym = frozenset(str(x) for x in g.get("symptoms") or [])
        _require(sym <= set(symptoms), "generic: unknown symptom")
        generic.append((str(g.get("item")), sym, g.get("value")))
    asks: dict[str, tuple[AskOption, ...]] = {}
    for key, options in (data.get("asks") or {}).items():
        opts = []
        for o in options or []:
            o_sites = tuple(str(x) for x in o.get("sites") or [])
            o_sides = tuple(str(x) for x in o.get("side") or [])
            _require(set(o_sites) <= set(sites), f"ask {key}: unknown site")
            _require(set(o_sides) <= set(_SIDES), f"ask {key}: sides are sag/sol")
            opts.append(AskOption(str(o.get("key")), o_sites, o_sides))
        _require(len({o.key for o in opts}) == len(opts) and bool(opts), f"ask {key}: option keys")
        asks[str(key)] = tuple(opts)
    _require(set(site_ask.values()) <= set(asks), "a site names an unknown ask")
    return BodySites(
        str(data.get("version")),
        str(status),
        hashlib.sha256(raw).hexdigest(),
        symptoms,
        sites,
        labels,
        frozenset(limbs),
        tuple(fills),
        tuple(generic),
        asks,
        applies,
        site_ask,
        fill_as,
        near,
        dict(signoff) if isinstance(signoff, Mapping) else None,
        frozenset(_words(data.get("unspoken"), "unspoken")),
    )


def load_body_sites(path: str | Path | None = None) -> BodySites:
    """The body-site table (default :func:`default_body_sites_path`), validated, cached."""
    return _load(str(Path(path) if path is not None else default_body_sites_path()))
