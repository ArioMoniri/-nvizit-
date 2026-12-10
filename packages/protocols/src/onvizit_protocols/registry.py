"""PackRegistry: loads, compiles and validates every pack in a directory."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from .compiler import ClipText, CompiledPack, PackCompileError, UnsignedValue, compile_pack, load_pack_file
from .dsl import PackSpec

__all__ = ["FALLBACK_DEPARTMENT", "DepartmentInfo", "PackRegistry"]

#: Department used when a session names a department that has no pack.
FALLBACK_DEPARTMENT = "genel"


@dataclass(frozen=True)
class DepartmentInfo:
    code: str
    name_tr: str


class PackRegistry:
    """Immutable set of compiled department packs keyed by department code."""

    def __init__(self, packs: dict[str, CompiledPack]) -> None:
        self._packs = dict(sorted(packs.items()))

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
        return cls(packs)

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

    def clip_manifest(self) -> dict[str, ClipText]:
        """sha256 → clip text for every verbatim text across all packs (input for content/clips)."""
        return {c.sha256: c for p in self._packs.values() for c in p.clips.values()}
