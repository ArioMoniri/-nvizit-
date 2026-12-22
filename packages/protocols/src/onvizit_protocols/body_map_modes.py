"""RB-59b: two body-map modes (``content/overlays/body_map_modes_tr.yaml``, draft until signed).

* **Kramer's rule** (a baby's jaundice spreads from the head downwards): the parent taps the lowest place the
  yellow colour reaches; the zone is the highest Kramer zone among the regions tapped (1 head and neck … 5
  palms and soles), recorded for the doctor with the approximate serum bilirubin range of that zone.
* **Burned body surface area** (% TBSA): the regions tapped, each a share of a Lund–Browder part; children by
  age band (Lund–Browder), adults (``adult_from_age`` and over) by the rule of nines.

Record only: nothing here is read by a triage rule, and the patient never sees a zone, a range or a
percentage. Pure: no I/O but the file, no clock, no model (text and codes only).
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .localisation import LANGUAGES, _spans, _tokens
from .open_prompts import RoleSignOff

__all__ = [
    "MODES_FILE",
    "BodyMapModesError",
    "BodyMapModesFile",
    "active",
    "approved_sha256",
    "burns_record",
    "kramer_record",
    "kramer_zone",
    "load_modes",
    "story_modes",
    "tbsa",
]

MODES_FILE = "body_map_modes_tr.yaml"


class BodyMapModesError(ValueError):
    """The file is malformed. A missing file is no error: there are no modes then."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Texts = dict[Literal["tr", "en", "ar", "ru"], Annotated[str, Field(min_length=1, max_length=240)]]
Words = tuple[tuple[str, ...], ...]


class KramerZone(_Strict):
    name: str
    bilirubin_mg_dl: str
    regions: tuple[str, ...]


class Kramer(_Strict):
    departments: tuple[str, ...]
    words: Words
    question: Texts
    read_back: Texts
    record: str
    zones: dict[int, KramerZone]

    @model_validator(mode="after")
    def _ok(self) -> Kramer:
        if sorted(self.zones) != [1, 2, 3, 4, 5]:
            raise ValueError("kramer: zones 1 to 5")
        for name in ("question", "read_back"):
            if set(getattr(self, name)) != set(LANGUAGES):
                raise ValueError(f"kramer.{name}: needs tr, en, ar and ru")
        codes = [c for z in self.zones.values() for c in z.regions]
        if len(codes) != len(set(codes)):
            raise ValueError("kramer: a region in two zones")
        return self


class Band(_Strict):
    from_age: int
    to_age: int
    percent: dict[str, float]


class Group(_Strict):
    name: str
    percent: float
    parts: tuple[str, ...]


class Nines(_Strict):
    groups: tuple[Group, ...]
    weights: dict[str, float]


class Burns(_Strict):
    words: Words
    question: Texts
    record: str
    method_names: dict[Literal["lund_browder", "rule_of_nines"], str]
    adult_from_age: int
    parts: dict[str, dict[str, float]]
    lund_browder: dict[str, Band]
    rule_of_nines: Nines

    @model_validator(mode="after")
    def _ok(self) -> Burns:
        if set(self.question) != set(LANGUAGES):
            raise ValueError("burns.question: needs tr, en, ar and ru")
        for part, shares in self.parts.items():
            if abs(sum(v for c, v in shares.items() if not _whole(c, shares)) - 1.0) > 0.002:
                raise ValueError(f"burns.parts.{part}: the shares must add up to 1")
        for name, band in self.lund_browder.items():
            if set(band.percent) != set(self.parts) or abs(sum(band.percent.values()) - 100) > 0.01:
                raise ValueError(f"burns.lund_browder.{name}: every part, 100 % in all")
        if abs(sum(g.percent for g in self.rule_of_nines.groups) - 100) > 0.01:
            raise ValueError("burns.rule_of_nines: 100 % in all")
        if sorted(p for g in self.rule_of_nines.groups for p in g.parts) != sorted(self.parts):
            raise ValueError("burns.rule_of_nines: every part in exactly one group")
        return self


def _whole(code: str, shares: Mapping[str, float]) -> bool:
    """A coarse region that is the whole part on its own ("el_sag" beside the hand's detail regions)."""
    return shares.get(code) == 1.0 and len(shares) > 1


class Switch(_Strict):
    enabled: bool = False


class BodyMapModesFile(_Strict):
    overlay_version: Literal[1]
    language: Literal["tr"]
    modes: Switch = Switch()
    approved: bool
    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    kramer: Kramer
    burns: Burns

    @model_validator(mode="after")
    def _ok(self) -> BodyMapModesFile:
        if self.approved != (self.signoff is not None and self.approved_sha256 is not None):
            raise ValueError("approved must be true exactly when signoff and approved_sha256 are present")
        return self


def approved_sha256(doc: BodyMapModesFile) -> str:
    body = doc.model_dump(mode="json", exclude={"modes", "approved", "signoff", "approved_sha256"})
    canon = unicodedata.normalize("NFC", json.dumps(body, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load_modes(path: Path) -> BodyMapModesFile | None:
    if not path.is_file():
        return None
    try:
        return BodyMapModesFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValueError, yaml.YAMLError) as exc:
        raise BodyMapModesError(f"{path.name}: {exc}") from exc


def active(doc: BodyMapModesFile | None) -> BodyMapModesFile | None:
    """``doc`` only when switched on, approved with a sign-off and signed over exactly its words."""
    if doc is None or not doc.modes.enabled or not doc.approved or doc.signoff is None:
        return None
    return doc if doc.approved_sha256 == approved_sha256(doc) else None


# ── Kramer ────────────────────────────────────────────────────────────────────────────────────────────


def kramer_zone(doc: BodyMapModesFile, codes: Iterable[str]) -> int | None:
    """The highest zone among the regions tapped (the yellow colour reaches it, and so every zone above)."""
    zone_of = {c: z for z, spec in doc.kramer.zones.items() for c in spec.regions}
    zones = [zone_of[c] for c in codes if c in zone_of]
    return max(zones) if zones else None


def kramer_record(doc: BodyMapModesFile, zone: int) -> str:
    spec = doc.kramer.zones[zone]
    return doc.kramer.record.format(zone=zone, zone_name=spec.name.lower(), range=spec.bilirubin_mg_dl)


# ── burns ─────────────────────────────────────────────────────────────────────────────────────────────


def _band(doc: BodyMapModesFile, age: float) -> str | None:
    for name, band in doc.burns.lund_browder.items():
        if band.from_age <= age < band.to_age + 1:
            return name
    return None


def _part_fractions(doc: BodyMapModesFile, codes: Iterable[str]) -> dict[str, float]:
    chosen = set(codes)
    out: dict[str, float] = {}
    for part, shares in doc.burns.parts.items():
        if any(_whole(c, shares) for c in chosen & set(shares)):
            out[part] = 1.0
            continue
        got = sum(v for c, v in shares.items() if c in chosen)
        if got:
            out[part] = min(1.0, got)
    return out


def tbsa(doc: BodyMapModesFile, codes: Iterable[str], age: float | None) -> tuple[float, str, str | None]:
    """``(percent, method, band)``: the burned % of the body surface for the regions tapped, by Lund–Browder
    for a child's age band, by the rule of nines from ``adult_from_age`` (and when the age is unknown),
    rounded to half a per cent. "tum_vucut" is the whole body."""
    codes = list(codes)
    if "tum_vucut" in codes:
        return (
            100.0,
            "rule_of_nines" if age is None or age >= doc.burns.adult_from_age else "lund_browder",
            None,
        )
    frac = _part_fractions(doc, codes)
    band = _band(doc, age) if age is not None and age < doc.burns.adult_from_age else None
    if band is not None:
        table = doc.burns.lund_browder[band].percent
        pct = sum(table[p] * f for p, f in frac.items())
        method = "lund_browder"
    else:
        nines = doc.burns.rule_of_nines
        pct = 0.0
        for g in nines.groups:
            weight = sum(nines.weights[p] for p in g.parts)
            pct += g.percent * sum(nines.weights[p] * frac.get(p, 0.0) for p in g.parts) / weight
        method = "rule_of_nines"
    return round(pct * 2) / 2, method, band


def burns_record(doc: BodyMapModesFile, percent: float, method: str, band: str | None) -> str:
    name = doc.burns.method_names[method]  # type: ignore[index]
    if band is not None:
        spec = doc.burns.lund_browder[band]
        name = name.format(band=f"{spec.from_age}–{spec.to_age}")
    shown = f"{percent:g}".replace(".", ",")
    return doc.burns.record.format(percent=shown, method=name)


def story_modes(doc: BodyMapModesFile, text: str, department: str) -> dict[str, bool]:
    """Which mode the story asks for: jaundice words in a children's department, burn words anywhere."""
    tokens = _tokens(text)
    return {
        "kramer": department in doc.kramer.departments and bool(_spans(tokens, doc.kramer.words)),
        "burns": bool(_spans(tokens, doc.burns.words)),
    }
