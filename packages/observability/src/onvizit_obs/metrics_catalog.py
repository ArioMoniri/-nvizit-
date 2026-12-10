"""Loader for the root ``metrics_catalog.yaml`` and a runtime check against a Prometheus registry."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from prometheus_client import REGISTRY, CollectorRegistry

CATALOG_FILE = "metrics_catalog.yaml"
ENV_VAR = "ONVIZIT_METRICS_CATALOG"


class CatalogError(ValueError):
    """The catalogue is malformed or a registered metric is missing from it."""


def _names(entries: Iterable[Any]) -> set[str]:
    out: set[str] = set()
    for entry in entries:
        if isinstance(entry, str):
            out.add(entry)
        elif isinstance(entry, dict) and isinstance(entry.get("name"), str):
            out.add(entry["name"])
        else:
            raise CatalogError("catalogue entry has no metric name")
    return out


def load_catalog(path: Path) -> set[str]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    metrics: Any = data.get("metrics", []) if isinstance(data, dict) else data
    if metrics is None:
        return set()
    if isinstance(metrics, dict):
        return {str(k) for k in metrics}
    if isinstance(metrics, list):
        return _names(metrics)
    raise CatalogError("catalogue must be a list or a mapping of metrics")


def find_catalog(start: Path | None = None) -> Path | None:
    env = os.environ.get(ENV_VAR)
    if env:
        p = Path(env)
        return p if p.is_file() else None
    here = (start or Path.cwd()).resolve()
    for d in (here, *here.parents):
        candidate = d / CATALOG_FILE
        if candidate.is_file():
            return candidate
    return None


def registered_metric_names(registry: CollectorRegistry = REGISTRY, prefix: str = "onvizit_") -> set[str]:
    names: set[str] = set()
    for family in registry.collect():
        if not family.name.startswith(prefix):
            continue
        names.add(f"{family.name}_total" if family.type == "counter" else family.name)
    return names


def uncatalogued_metrics(
    registry: CollectorRegistry, catalog: set[str], prefix: str = "onvizit_"
) -> list[str]:
    missing = []
    for name in registered_metric_names(registry, prefix):
        base = name.removesuffix("_total")
        if name not in catalog and base not in catalog:
            missing.append(name)
    return sorted(missing)


def assert_catalogued(registry: CollectorRegistry = REGISTRY, catalog_path: Path | None = None) -> None:
    path = catalog_path or find_catalog()
    if path is None:
        raise CatalogError("metrics_catalog.yaml not found")
    missing = uncatalogued_metrics(registry, load_catalog(path))
    if missing:
        raise CatalogError("metrics missing from catalogue: " + ", ".join(missing))
