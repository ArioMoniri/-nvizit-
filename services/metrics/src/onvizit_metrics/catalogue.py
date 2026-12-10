"""Loader for the versioned query catalogue (queries.yaml)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

import yaml

_METRIC = re.compile(r"\bonvizit_[a-z0-9_]+")


@dataclass(frozen=True)
class Catalogue:
    version: int
    targets: dict[str, float]
    focal_slo: str
    queries: dict[str, str]
    logs: dict[str, str]
    traces: dict[str, str]

    def expr(self, name: str, **params: str) -> str:
        text = self.queries[name]
        for key, value in params.items():
            text = text.replace("{" + key + "}", value)
        return text

    def metric_names(self) -> set[str]:
        return {m for q in self.queries.values() for m in _METRIC.findall(q)}


def parse(text: str) -> Catalogue:
    raw = yaml.safe_load(text)
    return Catalogue(
        version=int(raw["version"]),
        targets={k: float(v) for k, v in raw.get("targets", {}).items()},
        focal_slo=str(raw["focal_slo"]),
        queries={k: v["expr"] for k, v in raw.get("queries", {}).items()},
        logs=dict(raw.get("logs", {})),
        traces=dict(raw.get("traces", {})),
    )


@lru_cache(maxsize=1)
def load() -> Catalogue:
    return parse(resources.files("onvizit_metrics").joinpath("queries.yaml").read_text(encoding="utf-8"))
