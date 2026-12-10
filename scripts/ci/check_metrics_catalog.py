#!/usr/bin/env python3
"""Every metric emitted or queried must be in metrics_catalog.yaml.

Checks
  1. Catalogue sanity: unique names, counters end in _total, label keys are on the OTel Collector
     redaction allow-list (otherwise the label would be dropped from OTLP metrics).
  2. services/*/metrics_used.yaml, apps/*/metrics_used.yaml, packages/*/metrics_used.yaml: every name
     listed is catalogued.
  3. PromQL in docs/slo/*.yaml, infra/observability/prometheus/rules/*.yml, Grafana dashboards and
     infra/k8s/**/*.yaml PrometheusRules: every metric selector is catalogued (recording rules
     produced in the same files are allowed).
  4. Source scan (Python + TS/JS outside tests/): metric registrations with onvizit_ names
     (prometheus_client Counter/Histogram/Gauge/Summary, prom-client `new Counter({name: ...})`,
     OTel meter create_counter/createCounter/...) are catalogued.

Exit 1 with one line per problem.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "metrics_catalog.yaml"
OTEL_CONFIG = ROOT / "infra" / "observability" / "otel-collector" / "config.yaml"

PROMQL_FUNCS = {
    "abs",
    "absent",
    "absent_over_time",
    "avg",
    "avg_over_time",
    "bottomk",
    "ceil",
    "changes",
    "clamp",
    "clamp_max",
    "clamp_min",
    "count",
    "count_over_time",
    "count_values",
    "day_of_month",
    "day_of_week",
    "delta",
    "deriv",
    "exp",
    "floor",
    "group",
    "histogram_avg",
    "histogram_count",
    "histogram_fraction",
    "histogram_quantile",
    "histogram_sum",
    "holt_winters",
    "hour",
    "idelta",
    "increase",
    "irate",
    "label_join",
    "label_replace",
    "last_over_time",
    "ln",
    "log10",
    "log2",
    "max",
    "max_over_time",
    "min",
    "min_over_time",
    "minute",
    "month",
    "predict_linear",
    "present_over_time",
    "quantile",
    "quantile_over_time",
    "rate",
    "resets",
    "round",
    "scalar",
    "sgn",
    "sort",
    "sort_desc",
    "sqrt",
    "stddev",
    "stddev_over_time",
    "stdvar",
    "stdvar_over_time",
    "sum",
    "sum_over_time",
    "time",
    "timestamp",
    "topk",
    "vector",
    "year",
    "limitk",
    "limit_ratio",
    "double_exponential_smoothing",
}
PROMQL_KEYWORDS = {
    "by",
    "without",
    "on",
    "ignoring",
    "group_left",
    "group_right",
    "and",
    "or",
    "unless",
    "bool",
    "offset",
    "atan2",
    "inf",
    "nan",
    "e",
}
GRAFANA_VARS = re.compile(r"\$\{?__?[a-zA-Z_]+\}?|\$[a-zA-Z_]+")

REG_PATTERN = re.compile(
    r"\b(?:Counter|Histogram|Gauge|Summary|Info|Enum"
    r"|create_counter|create_histogram|create_up_down_counter|create_gauge"
    r"|create_observable_counter|create_observable_gauge|create_observable_up_down_counter"
    r"|createCounter|createHistogram|createUpDownCounter|createGauge"
    r"|createObservableCounter|createObservableGauge|createObservableUpDownCounter)"
    r"\s*\(\s*(?:\{\s*name\s*:\s*)?(?:name\s*=\s*)?[\"'`]([A-Za-z_:][\w:]*)[\"'`]"
)
SOURCE_EXCLUDE = re.compile(
    r"(^|/)(tests?|__tests__|node_modules|\.next|dist|build|coverage|\.venv)(/|$)"
    r"|\.(test|spec|stories)\.[jt]sx?$"
)


def load_catalog() -> tuple[dict, set[str], list[str]]:
    data = yaml.safe_load(CATALOG.read_text())
    problems: list[str] = []
    metrics = {}
    for m in data.get("metrics", []):
        name = m["name"]
        if name in metrics:
            problems.append(f"catalogue: duplicate metric {name}")
        if m["type"] == "counter" and not name.endswith("_total"):
            problems.append(f"catalogue: counter {name} must end in _total")
        if not name.startswith("onvizit_"):
            problems.append(
                f"catalogue: {name} must start with onvizit_ (third-party metrics go under external)"
            )
        metrics[name] = m
    accepted: set[str] = set()
    for name, m in metrics.items():
        accepted.add(name)
        if m["type"] == "histogram":
            accepted |= {f"{name}_bucket", f"{name}_count", f"{name}_sum"}
        if m["type"] == "counter":
            accepted.add(name.removesuffix("_total"))
            accepted.add(name.removesuffix("_total") + "_created")
    for ext in data.get("external", []):
        accepted.add(ext["name"])
    return metrics, accepted, problems


def otel_allowed_keys() -> set[str]:
    cfg = yaml.safe_load(OTEL_CONFIG.read_text())
    return set(cfg["processors"]["redaction"]["allowed_keys"])


def check_labels(metrics: dict) -> list[str]:
    allowed = otel_allowed_keys()
    return [
        f"catalogue: {n}: label '{lbl}' is not on the OTel redaction allow-list"
        for n, m in metrics.items()
        for lbl in m.get("labels", [])
        if lbl not in allowed
    ]


def promql_metric_names(expr: str) -> set[str]:
    s = GRAFANA_VARS.sub("x", expr)
    s = re.sub(r'"(?:\\.|[^"\\])*"', '""', s)
    s = re.sub(r"'(?:\\.|[^'\\])*'", "''", s)
    s = re.sub(r"\{[^}]*\}", "", s)
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = re.sub(r"\b(?:by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)", " ", s)
    names = set()
    for m in re.finditer(r"(?<![\w.])([A-Za-z_:][\w:]*)(\s*\()?", s):
        tok, call = m.group(1), m.group(2)
        if call or tok in PROMQL_FUNCS or tok in PROMQL_KEYWORDS:
            continue
        if re.fullmatch(r"\d+[smhdwy]", tok):
            continue
        names.add(tok)
    return names


def rule_files() -> list[Path]:
    files = sorted((ROOT / "infra" / "observability" / "prometheus" / "rules").glob("*.y*ml"))
    files += [
        p for p in sorted((ROOT / "infra" / "k8s").rglob("*.yaml")) if "PrometheusRule" in p.read_text()
    ]
    return files


def exprs_from_rule_file(path: Path) -> tuple[list[str], set[str]]:
    exprs, records = [], set()
    for doc in yaml.safe_load_all(path.read_text()):
        if not isinstance(doc, dict):
            continue
        groups = doc.get("groups") or (doc.get("spec") or {}).get("groups") or []
        for g in groups:
            for r in g.get("rules", []):
                exprs.append(str(r["expr"]))
                if "record" in r:
                    records.add(r["record"])
    return exprs, records


def exprs_from_slo_docs() -> list[str]:
    out = []
    for p in sorted((ROOT / "docs" / "slo").glob("*.yaml")):
        doc = yaml.safe_load(p.read_text())
        for slo in doc.get("slos", []):
            out += [
                slo["sli"]["errors"].replace("$window", "5m"),
                slo["sli"]["total"].replace("$window", "5m"),
            ]
            out += [m["expr"] for m in slo.get("monitors", []) or []]
    return out


def exprs_from_dashboards() -> list[str]:
    out = []
    for p in sorted((ROOT / "infra" / "observability" / "grafana" / "dashboards").rglob("*.json")):
        d = json.loads(p.read_text())
        stack = list(d.get("panels", []))
        while stack:
            panel = stack.pop()
            stack += panel.get("panels", [])
            out += [t["expr"] for t in panel.get("targets", []) if t.get("expr")]
    return out


def used_files() -> list[Path]:
    return sorted(
        p
        for pat in (
            "services/*/metrics_used.yaml",
            "apps/*/metrics_used.yaml",
            "packages/*/metrics_used.yaml",
        )
        for p in ROOT.glob(pat)
    )


def names_from_used(path: Path) -> list[str]:
    data = yaml.safe_load(path.read_text())
    items = data.get("metrics", []) if isinstance(data, dict) else data or []
    return [i["name"] if isinstance(i, dict) else str(i) for i in items]


def source_registrations() -> list[tuple[str, int, str]]:
    hits = []
    roots = [ROOT / d for d in ("services", "apps", "packages")]
    for base in roots:
        if not base.exists():
            continue
        for p in base.rglob("*"):
            rel = p.relative_to(ROOT).as_posix()
            if not p.is_file() or p.suffix not in {".py", ".ts", ".tsx", ".js", ".mjs", ".cjs"}:
                continue
            if SOURCE_EXCLUDE.search(rel):
                continue
            text = p.read_text(errors="ignore")
            for m in REG_PATTERN.finditer(text):
                if m.group(1).startswith("onvizit_"):
                    hits.append((rel, text.count("\n", 0, m.start(1)) + 1, m.group(1)))
    return hits


def main() -> int:
    metrics, accepted, problems = load_catalog()
    problems += check_labels(metrics)

    for path in used_files():
        for n in names_from_used(path):
            if n not in accepted:
                problems.append(f"{path.relative_to(ROOT)}: {n} not in metrics_catalog.yaml")

    records: set[str] = set()
    query_sources: list[tuple[str, str]] = []
    for path in rule_files():
        exprs, recs = exprs_from_rule_file(path)
        records |= recs
        query_sources += [(str(path.relative_to(ROOT)), e) for e in exprs]
    query_sources += [("docs/slo", e) for e in exprs_from_slo_docs()]
    query_sources += [("grafana dashboards", e) for e in exprs_from_dashboards()]
    for src, expr in query_sources:
        for n in sorted(promql_metric_names(expr)):
            if n not in accepted and n not in records:
                problems.append(f"{src}: query uses {n}, not in metrics_catalog.yaml")

    regs = source_registrations()
    for rel, line, n in regs:
        if n not in accepted:
            problems.append(f"{rel}:{line}: registers {n}, not in metrics_catalog.yaml")

    for p in sorted(set(problems)):
        print(f"metrics_catalog: {p}")
    if problems:
        print("metrics_catalog: FAIL")
        return 1
    print(
        f"metrics_catalog: OK ({len(metrics)} metrics, {len(query_sources)} queries, "
        f"{len(used_files())} metrics_used files, {len(regs)} source registrations)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
