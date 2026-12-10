"""Loaders for the authored evaluation fixtures in evals/datasets (not patient data, not shipped)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from onvizit_inference.lanes.catalogue import CatalogueItem

DATASETS = Path(__file__).resolve().parents[1] / "datasets"


@dataclass(frozen=True)
class GoldFact:
    item_id: str
    value: Any
    quote: str
    start: int
    end: int


@dataclass(frozen=True)
class ExtractionCase:
    id: str
    department: str
    text: str
    expected: tuple[GoldFact, ...]
    identifiers: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class RankerCase:
    id: str
    department: str
    context: dict[str, Any]
    eligible: tuple[str, ...]
    acceptable: tuple[str, ...]


@dataclass(frozen=True)
class SummaryCase:
    id: str
    facts: tuple[dict[str, str], ...] = field(default_factory=tuple)


class FixtureError(ValueError):
    """An eval dataset file is malformed."""


def load_catalogues(path: Path = DATASETS / "catalogues.yaml") -> dict[str, list[CatalogueItem]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {dept: [CatalogueItem(**item) for item in items] for dept, items in raw.items()}


def load_extraction(path: Path = DATASETS / "extraction_tr.yaml") -> list[ExtractionCase]:
    cases = []
    for raw in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        text = raw["text"]
        facts = []
        for f in raw.get("expected") or []:
            start = text.find(f["quote"])
            if start < 0:
                raise FixtureError(f"{raw['id']}: quote not in text: {f['quote']!r}")
            facts.append(GoldFact(f["item_id"], f["value"], f["quote"], start, start + len(f["quote"])))
        cases.append(
            ExtractionCase(
                raw["id"],
                raw["department"],
                text,
                tuple(facts),
                tuple(raw.get("identifiers") or ()),
                tuple(raw.get("tags") or ()),
            )
        )
    return cases


def load_ranker(path: Path = DATASETS / "ranker_tr.yaml") -> list[RankerCase]:
    return [
        RankerCase(r["id"], r["department"], r["context"], tuple(r["eligible"]), tuple(r["acceptable"]))
        for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]
    ]


def load_summary(path: Path = DATASETS / "summary_tr.yaml") -> list[SummaryCase]:
    return [
        SummaryCase(r["id"], tuple(r["facts"]))
        for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]
    ]


def split(ids: list[str], val_fraction: float = 0.4) -> tuple[set[str], set[str]]:
    """Deterministic train/validation split by hashed id."""
    train, val = set(), set()
    for case_id in ids:
        bucket = int(hashlib.sha256(case_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        (val if bucket < val_fraction else train).add(case_id)
    return train, val
