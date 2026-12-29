"""Patient-language translations of the Turkish packs.

Turkish packs are the source of truth: rules, red flags and triage read item ids and answer codes
only, never text, so a session behaves the same in every language. A translation file maps ids to
text for one exact Turkish pack (``source_sha256``); any edit to that pack makes it stale.

Files: ``content/packs/i18n/<lang>/<pack_id>.yaml``. A translation is a draft (``draft: true``,
``signoff: null``) until a native-speaking clinician signs it (``signoff: {by, role, at}``).
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import Field, model_validator

from .compiler import CompiledPack, clip_sha256
from .dsl import Ident, PackSpec, SignOff, TriageTexts, _Strict
from .spoken_i18n import to_spoken

__all__ = [
    "LANGUAGES",
    "RED_OPENING",
    "RED_SCRIPT_OPENING",
    "TRANSLATED_LANGUAGES",
    "ItemTranslation",
    "LanguageStatus",
    "LocalClip",
    "LocalizedPack",
    "PackTranslation",
    "PENDING_PROXY_KEYS",
    "PendingProxy",
    "load_pending_proxy",
    "load_translation",
    "localize",
    "localized_clip",
    "source_sha256",
    "translation_problems",
]

LANGUAGES = ("tr", "en", "ar", "ru")
TRANSLATED_LANGUAGES = ("en", "ar", "ru")
#: Fixed opening of every RED triage text, one phrase per language (until pack revision 13 also of every
#: RED script).
RED_OPENING = {
    "tr": "Lütfen hemen görevliye haber verin",
    "en": "Please tell a staff member right away",
    "ar": "يُرجى إبلاغ أحد الموظفين فورًا",
    "ru": "Пожалуйста, сразу сообщите сотруднику",
}
#: Pack revision 13 (sim review r12 M10; owner decision 2026-12-13): the booth alerts the staff itself, so
#: every RED script says the staff have been told, one fixed sentence per language.
RED_SCRIPT_OPENING = {
    "tr": "Görevliye haber verildi.",
    "en": "A staff member has been informed.",
    "ar": "تم إبلاغ أحد الموظفين.",
    "ru": "Сотруднику уже сообщили.",
}

Text = Annotated[str, Field(min_length=1, max_length=600)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class ItemTranslation(_Strict):
    label: Text
    text: Text
    help: Text | None = None
    why: Text | None = None
    clarify: Text | None = None
    options: dict[str, Text] = Field(default_factory=dict)
    unit: Text | None = None
    #: Pack revision 15: the plain-language wording (``text_simple_tr``) and the conditional wordings
    #: (``text_variants``, same order as the Turkish pack).
    simple: Text | None = None
    variants: list[Text] | None = None
    #: Pack revision 19 (sign-off item 7): the relative's (third-person) wording (``text_proxy_tr``).
    proxy: Text | None = None
    #: Pack revision 33 (owner decision 152, signed in decision 160): the confirmation of a told "yes"
    #: (``text_told_tr``) and the relative's (``text_told_proxy_tr``).
    told: Text | None = None
    told_proxy: Text | None = None
    #: Finding 13: the check of a told duration part (``text_told_duration_tr``) and the relative's.
    told_duration: Text | None = None
    told_proxy_duration: Text | None = None
    #: Finding 12: the check of a stated "no" answer (``text_told_restated_tr``) and the relative's.
    told_restated: Text | None = None
    told_proxy_restated: Text | None = None


class PageTranslation(_Strict):
    """Pack revision 41 (owner decision 214): the line over a page's numbers, each number's label and the
    line under them."""

    text: Text
    labels: dict[str, Text]
    help: Text | None = None
    #: A relative's-session line where a language needs one; none is signed (owner decision 214: off).
    proxy: Text | None = None


class PackTranslation(_Strict):
    translation_version: Literal[1]
    pack_id: Ident
    language: Literal["en", "ar", "ru"]
    source_sha256: Sha256
    draft: bool
    signoff: SignOff | None = None
    department_name: Text | None = None
    triage_texts: TriageTexts | None = None
    sections: dict[str, Text] = Field(default_factory=dict)
    groups: dict[str, Text] = Field(default_factory=dict)
    #: Pack revision 41 (owner decision 214): the one-screen pages (:class:`onvizit_protocols.dsl.Page`) by
    #: page id.
    pages: dict[str, PageTranslation] = Field(default_factory=dict)
    modules: dict[str, Text] = Field(default_factory=dict)
    items: dict[str, ItemTranslation] = Field(default_factory=dict)
    red_scripts: dict[str, Text] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _draft_iff_unsigned(self) -> Self:
        if self.draft != (self.signoff is None):
            raise ValueError("an unsigned translation must say draft: true; a signed one draft: false")
        return self

    @property
    def reviewed(self) -> bool:
        return self.signoff is not None


def source_sha256(spec: PackSpec) -> str:
    """sha256 of the canonical Turkish pack a translation is valid for (any edit changes it)."""
    body = spec.model_dump(mode="json", by_alias=True, exclude_none=True)
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_translation(path: Path) -> PackTranslation:
    return PackTranslation.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


#: C-MED ruling (i), 2026-12-29: the relative's lines whose translation may be missing while its draft
#: waits for the owner's sign-off (a relative's session shows the signed patient wording instead, as in
#: v1.0.0). Only these keys, and only for the (language, pack, item) entries listed in
#: ``content/packs/i18n_pending/proxy_drafts.yaml``.
PENDING_PROXY_KEYS = ("proxy", "told_proxy")
#: (language, pack_id, item_id, key) of each pending relative's line.
PendingProxy = frozenset[tuple[str, str, str, str]]


def load_pending_proxy(path: Path) -> PendingProxy:
    """The (language, pack_id, item_id, key) entries of ``content/packs/i18n_pending/proxy_drafts.yaml``
    (empty when absent). Only the keys are read: the draft texts there are never shown."""
    if not path.is_file():
        return frozenset()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: set[tuple[str, str, str, str]] = set()
    for lang, packs in (raw.get("languages") or {}).items():
        for pack_id, items in packs.items():
            for item_id, keys in items.items():
                for key in keys:
                    if lang not in TRANSLATED_LANGUAGES or key not in PENDING_PROXY_KEYS:
                        raise ValueError(
                            f"pending_proxy: {lang}/{pack_id}/{item_id}/{key} is not a relative's line"
                        )
                    out.add((lang, pack_id, item_id, key))
    return frozenset(out)


def _diff(where: str, want: Iterable[str], have: Iterable[str]) -> list[str]:
    want_s, have_s = set(want), set(have)
    out = [f"{where}: missing '{k}'" for k in sorted(want_s - have_s)]
    return out + [f"{where}: unknown '{k}'" for k in sorted(have_s - want_s)]


def translation_problems(
    spec: PackSpec, tr: PackTranslation, pending: PendingProxy = frozenset()
) -> list[str]:
    """Why ``tr`` is not a complete, current translation of ``spec`` (empty when it is). A relative's line
    listed in ``pending`` (:func:`load_pending_proxy`) may be missing; nothing else may."""
    where = f"{tr.language}/{tr.pack_id}"
    problems: list[str] = []
    if tr.pack_id != spec.pack_id:
        problems.append(f"{where}: translates '{tr.pack_id}', not '{spec.pack_id}'")
    if tr.source_sha256 != source_sha256(spec):
        problems.append(f"{where}: stale (the Turkish pack changed since it was translated)")
    if spec.kind == "department":
        if tr.department_name is None:
            problems.append(f"{where}: missing department_name")
        if tr.triage_texts is None:
            problems.append(f"{where}: missing triage_texts")
    elif tr.department_name is not None or tr.triage_texts is not None:
        problems.append(f"{where}: a common pack has no department_name or triage_texts")
    problems += _diff(f"{where} sections", (s.id for s in spec.sections), tr.sections)
    problems += _diff(f"{where} groups", (g.id for g in spec.groups), tr.groups)
    problems += _diff(f"{where} pages", (pg.id for pg in spec.pages or ()), tr.pages)
    for pg in spec.pages or ():
        if pg.id in tr.pages:
            problems += _diff(f"{where} page {pg.id} labels", pg.items, tr.pages[pg.id].labels)
            if (pg.help_tr is None) != (tr.pages[pg.id].help is None):
                problems.append(f"{where}: page '{pg.id}' help does not match the Turkish pack")
    problems += _diff(f"{where} modules", (m.id for m in spec.modules), tr.modules)
    problems += _diff(f"{where} items", (i.id for i in spec.items), tr.items)
    problems += _diff(f"{where} red_scripts", (s.id for s in spec.red_scripts), tr.red_scripts)
    clarified = {c.item_id for c in spec.clarify_templates}
    for item in spec.items:
        t = tr.items.get(item.id)
        if t is None:
            continue
        iw = f"{where} item '{item.id}'"
        problems += _diff(f"{iw} options", (o.code for o in item.options), t.options)
        for name, has_tr, has_t in (
            ("help", item.help_tr is not None, t.help is not None),
            ("why", item.why_tr is not None, t.why is not None),
            ("unit", item.unit is not None, t.unit is not None),
            ("clarify", item.id in clarified, t.clarify is not None),
            ("simple", item.text_simple_tr is not None, t.simple is not None),
            ("proxy", item.text_proxy_tr is not None, t.proxy is not None),
            ("told", item.text_told_tr is not None, t.told is not None),
            ("told_proxy", item.text_told_proxy_tr is not None, t.told_proxy is not None),
            ("told_duration", item.text_told_duration_tr is not None, t.told_duration is not None),
            (
                "told_proxy_duration",
                item.text_told_duration_proxy_tr is not None,
                t.told_proxy_duration is not None,
            ),
            ("told_restated", item.text_told_restated_tr is not None, t.told_restated is not None),
            (
                "told_proxy_restated",
                item.text_told_restated_proxy_tr is not None,
                t.told_proxy_restated is not None,
            ),
        ):
            if has_tr and not has_t and (tr.language, tr.pack_id, item.id, name) in pending:
                continue  # C-MED ruling (i): the relative's line waits; the patient wording shows
            if has_tr != has_t:
                problems.append(f"{iw}: {name} {'missing' if has_tr else 'not in the Turkish pack'}")
        if len(item.text_variants or ()) != len(t.variants or ()):
            problems.append(f"{iw}: variants do not match the Turkish pack")
    return problems


@dataclass(frozen=True)
class LanguageStatus:
    """Whether a language can be offered: every pack has a complete, current translation."""

    code: str
    complete: bool
    reviewed: bool
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class LocalClip:
    """Patient text in one language and the key of its TTS clip (language is part of the key)."""

    text: str
    spoken: str
    sha256: str
    language: str


def localized_clip(text: str, language: str) -> LocalClip:
    spoken = " ".join(to_spoken(unicodedata.normalize("NFC", text), language).split())
    return LocalClip(text=text, spoken=spoken, sha256=clip_sha256(spoken, language), language=language)


@dataclass(frozen=True)
class LocalizedPack:
    """Every patient-facing text of one compiled department pack in one language."""

    language: str
    reviewed: bool
    department_name: str
    triage_texts: Mapping[str, str]
    sections: Mapping[str, str]
    groups: Mapping[str, str]
    modules: Mapping[str, str]
    labels: Mapping[str, str]
    help: Mapping[str, str]
    units: Mapping[str, str]
    options: Mapping[str, Mapping[str, str]]
    red_scripts: Mapping[str, str]
    clips: Mapping[str, LocalClip] = field(repr=False)
    why: Mapping[str, str] = field(default_factory=dict)


def _turkish(pack: CompiledPack) -> LocalizedPack:
    clips = {
        k: LocalClip(text=c.text_tr, spoken=c.spoken_tr, sha256=c.sha256, language="tr")
        for k, c in pack.clips.items()
    }
    items = pack.items.values()
    return LocalizedPack(
        language="tr",
        reviewed=True,
        department_name=pack.name_tr,
        triage_texts=pack.triage_texts.model_dump(),
        sections={s.id: s.title_tr for s in pack.sections},
        groups={k: g.title_tr for k, g in pack.groups.items()},
        modules={k: m.title_tr for k, m in pack.modules.items()},
        labels={i.id: i.label_tr for i in items},
        help={i.id: i.help_tr for i in items if i.help_tr},
        units={i.id: i.unit.text_tr for i in items if i.unit},
        options={i.id: {o.code: o.text_tr for o in i.options} for i in items},
        red_scripts=dict(pack.red_scripts),
        clips=clips,
        why={i.id: i.why_tr for i in items if i.why_tr},
    )


def localize(pack: CompiledPack, translations: list[PackTranslation], language: str) -> LocalizedPack:
    """The localized view of ``pack``; ``translations`` cover the pack and every include."""
    if language == "tr":
        return _turkish(pack)
    sections: dict[str, str] = {}
    groups: dict[str, str] = {}
    pages: dict[str, PageTranslation] = {}
    modules: dict[str, str] = {}
    all_items: dict[str, ItemTranslation] = {}
    scripts: dict[str, str] = {}
    triage: TriageTexts | None = None
    department_name = None
    for t in translations:
        sections.update(t.sections)
        groups.update(t.groups)
        pages.update(t.pages)
        modules.update(t.modules)
        all_items.update(t.items)
        scripts.update(t.red_scripts)
        if t.triage_texts is not None:
            triage, department_name = t.triage_texts, t.department_name
    if triage is None or department_name is None:
        raise KeyError(f"{pack.pack_id}: no department translation for '{language}'")
    items = {i: all_items[i] for i in pack.item_order}
    clips: dict[str, LocalClip] = {}
    for item_id, t in items.items():
        clips[f"item:{item_id}:text"] = localized_clip(t.text, language)
        if t.help:
            clips[f"item:{item_id}:help"] = localized_clip(t.help, language)
        if t.why:
            clips[f"item:{item_id}:why"] = localized_clip(t.why, language)
        if t.simple:
            clips[f"item:{item_id}:simple"] = localized_clip(t.simple, language)
        for n, variant in enumerate(t.variants or ()):
            clips[f"item:{item_id}:variant:{n}"] = localized_clip(variant, language)
        if t.proxy:
            clips[f"item:{item_id}:proxy"] = localized_clip(t.proxy, language)
        if t.told:
            clips[f"item:{item_id}:told"] = localized_clip(t.told, language)
        if t.told_proxy:
            clips[f"item:{item_id}:told_proxy"] = localized_clip(t.told_proxy, language)
        if t.told_duration:
            clips[f"item:{item_id}:told_duration"] = localized_clip(t.told_duration, language)
        if t.told_proxy_duration:
            clips[f"item:{item_id}:told_proxy_duration"] = localized_clip(t.told_proxy_duration, language)
        if t.told_restated:
            clips[f"item:{item_id}:told_restated"] = localized_clip(t.told_restated, language)
        if t.told_proxy_restated:
            clips[f"item:{item_id}:told_proxy_restated"] = localized_clip(t.told_proxy_restated, language)
        for code in (o.code for o in pack.items[item_id].options):
            clips[f"item:{item_id}:option:{code}"] = localized_clip(t.options[code], language)
        if t.clarify:
            clips[f"clarify:{item_id}"] = localized_clip(t.clarify, language)
    for pg in pack.pages.values():
        pt = pages[pg.id]
        clips[f"page:{pg.id}:text"] = localized_clip(pt.text, language)
        if pt.proxy:
            clips[f"page:{pg.id}:proxy"] = localized_clip(pt.proxy, language)
        for i in pg.items:
            clips[f"page:{pg.id}:label:{i}"] = localized_clip(pt.labels[i], language)
        if pt.help:
            clips[f"page:{pg.id}:help"] = localized_clip(pt.help, language)
    red = {sid: scripts[sid] for sid in pack.red_scripts}
    for sid, text in red.items():
        clips[f"red:{sid}"] = localized_clip(text, language)
    return LocalizedPack(
        language=language,
        reviewed=all(t.reviewed for t in translations),
        department_name=department_name,
        triage_texts=triage.model_dump(),
        sections={s.id: sections[s.id] for s in pack.sections},
        groups={g: groups[g] for g in pack.groups},
        modules={m: modules[m] for m in pack.modules},
        labels={i: t.label for i, t in items.items()},
        help={i: t.help for i, t in items.items() if t.help},
        units={i: t.unit for i, t in items.items() if t.unit},
        options={i: dict(t.options) for i, t in items.items()},
        red_scripts=red,
        clips=clips,
        why={i: t.why for i, t in items.items() if t.why},
    )
