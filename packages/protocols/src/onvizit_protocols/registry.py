"""PackRegistry: loads, compiles and validates every pack in a directory."""

from __future__ import annotations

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
from .compiler import ClipText, CompiledPack, PackCompileError, UnsignedValue, compile_pack, load_pack_file
from .dsl import PackSpec
from .i18n import (
    LANGUAGES,
    TRANSLATED_LANGUAGES,
    LanguageStatus,
    LocalizedPack,
    PackTranslation,
    load_translation,
    localize,
    translation_problems,
)

__all__ = ["FALLBACK_DEPARTMENT", "DepartmentInfo", "PackRegistry"]

#: Department used when a session names a department that has no pack.
FALLBACK_DEPARTMENT = "genel"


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
    ) -> None:
        self._packs = dict(sorted(packs.items()))
        self._specs = dict(specs or {})
        found = translations or {}
        self._translations = {lang: dict(found.get(lang, {})) for lang in TRANSLATED_LANGUAGES}
        self._status = {lang: self._check_language(lang) for lang in LANGUAGES}
        self._localized: dict[tuple[str, str], LocalizedPack] = {}
        #: Where the signed booth phrases live (``PackRegistry.load``: content/phrases); None: none.
        self.phrases_dir: Path | None = None
        #: RB-47: the parent and child wordings a session may use (approved overlay entries only).
        self.answerer_overlay: AnswererOverlay | None = None
        self.answerer_wordings: AnswererWordings = EMPTY_WORDINGS

    def use_answerer_overlay(self, overlay: AnswererOverlay | None) -> None:
        """Take ``overlay`` (``content/overlays``): nothing of it reaches a session unless it is approved
        with a sign-off record, and then only the entries that still match the signed texts."""
        self.answerer_overlay = overlay
        self.answerer_wordings = active_wordings(overlay, self._packs.values())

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
        registry = cls(packs, specs, _load_translations(directory / "i18n"))
        # content/phrases beside content/packs: the signed booth phrases (the told-confirm template).
        registry.phrases_dir = directory.parent / "phrases"
        # content/overlays beside content/packs: parent and child wordings, gated on their sign-off.
        try:
            registry.use_answerer_overlay(load_overlay(directory.parent / "overlays" / OVERLAY_FILE))
        except OverlayError as exc:
            raise PackCompileError(str(exc)) from exc
        return registry

    def departments(self) -> list[DepartmentInfo]:
        return [DepartmentInfo(code=p.department_code, name_tr=p.name_tr) for p in self._packs.values()]

    def has(self, department: str) -> bool:
        return department in self._packs

    def resolve(self, department: str) -> str | None:
        """The department code a session uses: the code itself, else the fallback pack, else None."""
        if department in self._packs:
            return department
        return FALLBACK_DEPARTMENT if FALLBACK_DEPARTMENT in self._packs else None

    def pack(self, department: str) -> CompiledPack:
        return self._packs[department]

    def pack_hash(self, department: str) -> str:
        return self._packs[department].hash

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
                problems += translation_problems(spec, tr)
        problems += [f"{lang}/{p}: no Turkish pack of that id" for p in sorted(set(found) - set(self._specs))]
        complete = not problems
        reviewed = complete and all(t.reviewed for t in found.values())
        return LanguageStatus(code=lang, complete=complete, reviewed=reviewed, problems=tuple(problems))

    def language_status(self, lang: str) -> LanguageStatus:
        """Completeness and review state of ``lang`` (unknown languages are never complete)."""
        return self._status.get(lang) or LanguageStatus(lang, False, False, (f"{lang}: not supported",))

    def languages(self) -> list[LanguageStatus]:
        return [self._status[lang] for lang in LANGUAGES]

    def localized(self, department: str, lang: str) -> LocalizedPack:
        """Patient texts of ``department`` in ``lang``. KeyError if the language is incomplete."""
        key = (department, lang)
        if key not in self._localized:
            if not self.language_status(lang).complete:
                raise KeyError(f"language '{lang}' has no complete translation")
            pack = self._packs[department]
            parts = [self._translations[lang][p] for p in pack.source_pack_ids] if lang != "tr" else []
            self._localized[key] = localize(pack, parts, lang)
        return self._localized[key]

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
