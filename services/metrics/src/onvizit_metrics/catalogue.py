"""Loader for the versioned query catalogue (queries.yaml)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any

import yaml


@dataclass(frozen=True)
class Catalogue:
    version: int
    targets: dict[str, float]
    slos: list[dict[str, Any]]
    queries: dict[str, dict[str, Any]]
    logs: dict[str, str]
    traces: dict[str, str]

    def expr(self, name: str, **params: str) -> str:
        text = self.queries[name]["expr"]
        for key, value in params.items():
            text = text.replace("{" + key + "}", value)
        return text

    def metric_names(self) -> set[str]:
        names = {m for q in self.queries.values() for m in q.get("metrics", [])}
        names |= {m for s in self.slos for m in s.get("metrics", [])}
        return names


def parse(text: str) -> Catalogue:
    raw = yaml.safe_load(text)
    return Catalogue(
        version=int(raw["version"]),
        targets={k: float(v) for k, v in raw.get("targets", {}).items()},
        slos=list(raw.get("slos", [])),
        queries=dict(raw.get("queries", {})),
        logs=dict(raw.get("logs", {})),
        traces=dict(raw.get("traces", {})),
    )


@lru_cache(maxsize=1)
def load() -> Catalogue:
    return parse(resources.files("onvizit_metrics").joinpath("queries.yaml").read_text(encoding="utf-8"))
