"""PackRegistry: loads, compiles and validates every pack in a directory."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from .answerer import (
    EMPTY_WORDINGS,
    OVERLAY_FILE,
    AnswererOverlay,
    AnswererWordings,
    OverlayError,
    active_wordings,
    load_overlay,
)
from .body_map_modes import MODES_FILE, BodyMapModesError, BodyMapModesFile, load_modes
from .compiler import ClipText, CompiledPack, PackCompileError, UnsignedValue, compile_pack, load_pack_file
from .dsl import PackSpec
from .i18n import (
    LANGUAGES,
    PENDING_PROXY_KEYS,
    TRANSLATED_LANGUAGES,
    LanguageStatus,
    LocalizedPack,
    PackTranslation,
    PendingProxy,
    load_pending_proxy,
    load_translation,
    localize,
    translation_problems,
)
from .localisation import LOCALISATION_FILE, LocalisationError, LocalisationFile, load_localisation
from .localisation_ddx import DDX_FILE, LocalisationDdxError, LocalisationDdxFile, load_ddx
from .open_prompts import (
    EMPTY_OPEN_PROMPTS,
    FOLLOW_PROMPTS_FILE,
    OPEN_PROMPTS_FILE,
    ActiveOpenPrompts,
    FollowPromptsFile,
    OpenPromptsError,
    OpenPromptsFile,
    active_open_prompts,
    load_follow_prompts,
    load_open_prompts,
)
from .overlay import Overlay, apply_overlays
from .revision import SignedRevision, applicable, revised_pack

__all__ = ["FALLBACK_DEPARTMENT", "DepartmentInfo", "PackRegistry"]

#: Department used when a session names a department that has no pack.
FALLBACK_DEPARTMENT = "genel"


_FOLD = str.maketrans("İIıÇçĞğÖöŞşÜüÂâÎîÛû", "iiiccggoossuuaaiiuu")


def _fold(name: str) -> str:
    """A department code or name as a pack code is spelled: lower case, plain letters, underscores."""
    return re.sub(r"[^a-z0-9]+", "_", name.translate(_FOLD).lower()).strip("_")


@dataclass(frozen=True)
class DepartmentInfo:
    code: str
    name_tr: str


class PackRegistry:
    """Immutable set of compiled department packs keyed by department code."""

    def __init__(
        self,
        packs: dict[str, CompiledPack],
        specs: dict[str, PackSpec] | None = None,
        translations: dict[str, dict[str, PackTranslation]] | None = None,
        pending_proxy: PendingProxy = frozenset(),
    ) -> None:
        self._packs = dict(sorted(packs.items()))
        #: The signed packs as loaded; ``_packs`` holds them with the signed structure revisions applied.
        self._signed_packs = dict(self._packs)
        self._revisions: dict[str, SignedRevision] = {}
        self._specs = dict(specs or {})
        found = translations or {}
        self._translations = {lang: dict(found.get(lang, {})) for lang in TRANSLATED_LANGUAGES}
        #: C-MED ruling (i): the relative's lines whose translation waits for sign-off
        #: (content/packs/i18n_drafts/proxy.yaml).
        self._pending_proxy = pending_proxy
        self._status = {lang: self._check_language(lang) for lang in LANGUAGES}
        self._signed_localized: dict[tuple[str, str], LocalizedPack] = {}
        self._localized: dict[tuple[str, str], LocalizedPack] = {}
        #: Approved wording overlays (``onvizit_protocols.overlay``); empty: the signed texts as they are.
        self._overlays: tuple[Overlay, ...] = ()
        #: Where the signed booth phrases live (``PackRegistry.load``: content/phrases); None: none.
        self.phrases_dir: Path | None = None
        #: RB-47: the parent and child wordings a session may use (approved overlay entries only).
        self.answerer_overlay: AnswererOverlay | None = None
        self.answerer_wordings: AnswererWordings = EMPTY_WORDINGS
        #: RB-22: the approved open prompts and ask-direct list (``use_open_prompts``).
        self.open_prompts: ActiveOpenPrompts = EMPTY_OPEN_PROMPTS
        #: RB-58/59/60: the localisation overlays as read (drafts until signed; see ``PackRegistry.load``).
        self.localisation: LocalisationFile | None = None
        self.localisation_ddx: LocalisationDdxFile | None = None
        #: RB-59b: Kramer's rule and the burned surface area (draft until signed).
        self.body_map_modes: BodyMapModesFile | None = None

    def use_answerer_overlay(self, overlay: AnswererOverlay | None) -> None:
        """Take ``overlay`` (``content/overlays``): nothing of it reaches a session unless it is approved
        with a sign-off record, and then only the entries that still match the signed texts."""
        self.answerer_overlay = overlay
        self.answerer_wordings = active_wordings(overlay, self._packs.values())

    def use_open_prompts(self, doc: OpenPromptsFile | None, follow: FollowPromptsFile | None = None) -> None:
        """Take the RB-22 files (``content/overlays``); None switches the open prompts, their follow prompts
        and the ask-direct list off. Nothing of them is used unless it is approved and signed
        (:func:`active_open_prompts`)."""
        self.open_prompts = active_open_prompts(doc, self._packs.values(), follow)
        self._localized = {}

    def ask_direct(self, department: str) -> frozenset[str]:
        """RB-22: items of ``department`` asked directly even when the story told them."""
        return self.open_prompts.ask_direct.get(department, frozenset())

    @classmethod
    def load(cls, directory: Path) -> PackRegistry:
        specs: dict[str, PackSpec] = {}
        for path in sorted(directory.glob("*.yaml")):
            try:
                spec = load_pack_file(path)
            except ValidationError as exc:
                raise PackCompileError(f"{path.name}: {exc}") from exc
            if spec.pack_id != path.stem:
                raise PackCompileError(f"{path.name}: pack_id '{spec.pack_id}' must match the file name")
            specs[spec.pack_id] = spec
        commons = {k: v for k, v in specs.items() if v.kind == "common"}
        packs: dict[str, CompiledPack] = {}
        for spec in specs.values():
            if spec.kind != "department":
                continue
            compiled = compile_pack(spec, commons)
            if compiled.department_code in packs:
                raise PackCompileError(
                    f"{spec.pack_id}: department '{compiled.department_code}' defined twice"
                )
            packs[compiled.department_code] = compiled
        if not packs:
            raise PackCompileError(f"{directory}: no department packs found")
        registry = cls(
            packs,
            specs,
            _load_translations(directory / "i18n"),
            load_pending_proxy(directory / "i18n_drafts" / "proxy.yaml"),
        )
        # content/phrases beside content/packs: the signed booth phrases (the told-confirm template).
        registry.phrases_dir = directory.parent / "phrases"
        # content/overlays beside content/packs: parent and child wordings, gated on their sign-off.
        try:
            registry.use_answerer_overlay(load_overlay(directory.parent / "overlays" / OVERLAY_FILE))
        except OverlayError as exc:
            raise PackCompileError(str(exc)) from exc
        try:
            overlays_dir = directory.parent / "overlays"
            registry.use_open_prompts(
                load_open_prompts(overlays_dir / OPEN_PROMPTS_FILE),
                load_follow_prompts(overlays_dir / FOLLOW_PROMPTS_FILE),
            )
        except OpenPromptsError as exc:
            raise PackCompileError(str(exc)) from exc
        try:
            # RB-58/59/60: the localisation drafts. Kept as read; nothing of them is used unless they are
            # switched on and signed (``localisation.active_localisation``, ``localisation_ddx.active``).
            registry.localisation = load_localisation(overlays_dir / LOCALISATION_FILE)
            registry.localisation_ddx = load_ddx(overlays_dir / DDX_FILE)
            registry.body_map_modes = load_modes(overlays_dir / MODES_FILE)
        except (LocalisationError, LocalisationDdxError, BodyMapModesError) as exc:
            raise PackCompileError(str(exc)) from exc
        return registry

    def departments(self) -> list[DepartmentInfo]:
        return [DepartmentInfo(code=p.department_code, name_tr=p.name_tr) for p in self._packs.values()]

    def has(self, department: str) -> bool:
        return department in self._packs

    def translation_pending(self, department: str, language: str, key: str) -> bool:
        """C-MED ruling (i): whether clip ``key`` (``item:<id>:proxy`` / ``item:<id>:told_proxy``) of
        ``department`` is a relative's line whose ``language`` translation waits for sign-off. Keyed by pack
        as strictly as the completeness check: only an entry listed under one of the packs ``department`` is
        built from (``source_pack_ids``: the department, ``common``, its ddx modules) counts. Such a key has
        no clip in that language; the session shows the signed patient wording instead."""
        parts = key.split(":")
        if len(parts) != 3 or parts[0] != "item" or parts[2] not in PENDING_PROXY_KEYS:
            return False
        sources = self._packs[department].source_pack_ids
        return any((language, pack_id, parts[1], parts[2]) in self._pending_proxy for pack_id in sources)

    def resolve(self, department: str) -> str | None:
        """The department code a session uses: the code itself, or the pack whose code or Turkish
        name is ``department`` in another spelling (capitals, spaces, Turkish letters), else the
        fallback pack, else None. The caller that falls back keeps the code it asked for
        (``_onvizit.pack.requested``), so the fallback is never silent in the record."""
        if department in self._packs:
            return department
        wanted = _fold(department)
        for code, pack in self._packs.items():
            if wanted and wanted in (code, _fold(pack.name_tr)):
                return code
        return FALLBACK_DEPARTMENT if FALLBACK_DEPARTMENT in self._packs else None

    def pack(self, department: str) -> CompiledPack:
        return self._packs[department]

    def pack_hash(self, department: str) -> str:
        return self._packs[department].hash

    def signed_pack(self, department: str) -> CompiledPack:
        """The signed pack of ``department`` with no structure revision (what SIGNOFF.md lists)."""
        return self._signed_packs[department]

    def signed_pack_hash(self, department: str) -> str:
        return self._signed_packs[department].hash

    def specs(self) -> dict[str, PackSpec]:
        """The pack sources by pack id (read-only use: a revision is checked against them)."""
        return dict(self._specs)

    def set_revisions(self, revisions: Iterable[SignedRevision]) -> None:
        """Replace the signed structure revisions (``onvizit_protocols.revision``). A revision is used only
        while it was signed for exactly its change set on the signed pack loaded now, and still compiles;
        anything else leaves that department on its signed pack. Wording overlays are not touched."""
        packs = dict(self._signed_packs)
        used: dict[str, SignedRevision] = {}
        for department, rev in applicable(revisions, self._signed_packs).items():
            if rev.changes.empty or self._signed_packs[department].pack_id not in self._specs:
                continue
            try:
                packs[department] = revised_pack(self._specs, self._signed_packs[department], rev.changes)
            except (PackCompileError, ValidationError, ValueError):
                continue
            used[department] = rev
        self._packs, self._revisions = packs, used
        self._signed_localized, self._localized = {}, {}

    def revision(self, department: str) -> SignedRevision | None:
        """The signed structure revision ``department`` runs on, or None (the signed pack)."""
        return self._revisions.get(department)

    def unsigned_values(self) -> list[UnsignedValue]:
        return [u for p in self._packs.values() for u in p.unsigned_values()]

    # ---------------------------------------------------------------- languages
    def _check_language(self, lang: str) -> LanguageStatus:
        if lang == "tr":
            return LanguageStatus(code="tr", complete=True, reviewed=True)
        found = self._translations.get(lang, {})
        problems: list[str] = []
        if not self._specs:
            problems.append(f"{lang}: no Turkish pack sources loaded")
        for pack_id, spec in sorted(self._specs.items()):
            tr = found.get(pack_id)
            if tr is None:
                problems.append(f"{lang}/{pack_id}: no translation")
            else:
                problems += translation_problems(spec, tr, self._pending_proxy)
        problems += [f"{lang}/{p}: no Turkish pack of that id" for p in sorted(set(found) - set(self._specs))]
        complete = not problems
        reviewed = complete and all(t.reviewed for t in found.values())
        return LanguageStatus(code=lang, complete=complete, reviewed=reviewed, problems=tuple(problems))

    def language_status(self, lang: str) -> LanguageStatus:
        """Completeness and review state of ``lang`` (unknown languages are never complete)."""
        return self._status.get(lang) or LanguageStatus(lang, False, False, (f"{lang}: not supported",))

    def languages(self) -> list[LanguageStatus]:
        return [self._status[lang] for lang in LANGUAGES]

    def signed_localized(self, department: str, lang: str) -> LocalizedPack:
        """The signed patient texts of ``department`` in ``lang``, with no overlay. KeyError if the
        language is incomplete."""
        key = (department, lang)
        if key not in self._signed_localized:
            if not self.language_status(lang).complete:
                raise KeyError(f"language '{lang}' has no complete translation")
            pack = self._packs[department]
            parts = [self._translations[lang][p] for p in pack.source_pack_ids] if lang != "tr" else []
            self._signed_localized[key] = localize(pack, parts, lang)
        return self._signed_localized[key]

    def localized(self, department: str, lang: str) -> LocalizedPack:
        """Patient texts of ``department`` in ``lang`` as shown and spoken: the signed texts with the
        approved overlays on top (wording only). KeyError if the language is incomplete."""
        key = (department, lang)
        if key not in self._localized:
            signed = self.signed_localized(department, lang)
            # RB-22 open prompts first: an approved admin-panel overlay of the same text wins.
            overlays = (*self.open_prompts.overlays(), *self._overlays)
            self._localized[key] = apply_overlays(self._packs[department], signed, overlays)
        return self._localized[key]

    def set_overlays(self, overlays: Iterable[Overlay]) -> None:
        """Replace the approved wording overlays. Compiled packs, hashes and rules are not touched."""
        self._overlays = tuple(overlays)
        self._localized = {}

    @property
    def overlays(self) -> tuple[Overlay, ...]:
        return self._overlays

    def clip_manifest(self) -> dict[str, ClipText]:
        """sha256 → clip text for every verbatim text across all packs (input for content/clips)."""
        return {c.sha256: c for p in self._packs.values() for c in p.clips.values()}


def _load_translations(root: Path) -> dict[str, dict[str, PackTranslation]]:
    """``<root>/<lang>/<pack_id>.yaml``. A malformed file stops the service; a stale or incomplete
    one only makes its language unavailable (see :meth:`PackRegistry.language_status`)."""
    out: dict[str, dict[str, PackTranslation]] = {}
    for lang in TRANSLATED_LANGUAGES:
        for path in sorted((root / lang).glob("*.yaml")):
            try:
                tr = load_translation(path)
            except ValidationError as exc:
                raise PackCompileError(f"i18n/{lang}/{path.name}: {exc}") from exc
            if tr.pack_id != path.stem or tr.language != lang:
                raise PackCompileError(f"i18n/{lang}/{path.name}: pack_id/language must match the path")
            out.setdefault(lang, {})[tr.pack_id] = tr
    return out
