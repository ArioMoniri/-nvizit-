"""Evaluation metrics.

* span-exact F1: (item_id, start, end) triples must match exactly;
* span-overlap F1: a predicted span counts when it overlaps the gold span of the same item;
* item-level precision/recall/F1 on (item_id, value); free_text values match on item_id only;
* ranker: top-1 accuracy and the informative-set rate;
* invalid-output rate: share of calls whose output failed the schema/validator;
* latency p50/p95 (nearest-rank).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from onvizit_inference.lanes.catalogue import CatalogueItem

from .data import GoldFact


@dataclass(frozen=True)
class PRF:
    precision: float
    recall: float
    f1: float
    tp: int
    fp: int
    fn: int

    @classmethod
    def from_counts(cls, tp: int, fp: int, fn: int) -> PRF:
        p = tp / (tp + fp) if tp + fp else 1.0
        r = tp / (tp + fn) if tp + fn else 1.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        return cls(round(p, 4), round(r, 4), round(f, 4), tp, fp, fn)

    def as_dict(self) -> dict[str, float | int]:
        return self.__dict__.copy()


def _values_equal(gold: Any, pred: Any, kind: str) -> bool:
    if kind == "free_text":
        return True
    if kind in {"number", "scale"}:
        try:
            return math.isclose(float(gold), float(pred), rel_tol=1e-6)
        except (TypeError, ValueError):
            return False
    if kind == "multi_choice":
        as_set = lambda v: set(v) if isinstance(v, list) else {s.strip() for s in str(v).split(",")}  # noqa: E731
        return as_set(gold) == as_set(pred)
    return str(gold).strip().lower() == str(pred).strip().lower()


def item_counts(
    gold: list[GoldFact], pred: list[dict[str, Any]], kinds: dict[str, str]
) -> tuple[int, int, int]:
    gold_by = {g.item_id: g for g in gold}
    tp = fp = 0
    seen: set[str] = set()
    for p in pred:
        item_id = p.get("item_id")
        if item_id in seen:
            fp += 1
            continue
        seen.add(item_id)
        g = gold_by.get(item_id)
        if g is not None and _values_equal(g.value, p.get("value"), kinds.get(item_id, "yes_no")):
            tp += 1
        else:
            fp += 1
    fn = len(gold_by) - tp
    return tp, fp, fn


def _spans(pred: dict[str, Any]) -> list[tuple[int, int]]:
    return [(int(s["start"]), int(s["end"])) for s in pred.get("spans") or []]


def span_counts(gold: list[GoldFact], pred: list[dict[str, Any]], *, exact: bool) -> tuple[int, int, int]:
    gold_spans = {(g.item_id, g.start, g.end) for g in gold}
    matched: set[tuple[str, int, int]] = set()
    tp = fp = 0
    for p in pred:
        for start, end in _spans(p):
            hit = None
            for g in gold_spans - matched:
                if g[0] != p.get("item_id"):
                    continue
                if (exact and (g[1], g[2]) == (start, end)) or (not exact and start < g[2] and g[1] < end):
                    hit = g
                    break
            if hit is None:
                fp += 1
            else:
                matched.add(hit)
                tp += 1
    return tp, fp, len(gold_spans) - len(matched)


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return round(ordered[rank - 1], 2)


@dataclass
class ExtractionScore:
    item: PRF
    span_exact: PRF
    span_overlap: PRF
    invalid_rate: float
    latency_p50_ms: float
    latency_p95_ms: float
    n: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "item": self.item.as_dict(),
            "span_exact": self.span_exact.as_dict(),
            "span_overlap": self.span_overlap.as_dict(),
            "invalid_rate": self.invalid_rate,
            "latency_p50_ms": self.latency_p50_ms,
            "latency_p95_ms": self.latency_p95_ms,
        }


def score_extraction(
    results: list[tuple[list[GoldFact], list[dict[str, Any]], bool, float]],
    catalogue: list[CatalogueItem] | dict[str, list[CatalogueItem]],
) -> ExtractionScore:
    """results: (gold, predicted facts, schema_valid, latency_ms) per case."""
    items = catalogue if isinstance(catalogue, list) else [i for c in catalogue.values() for i in c]
    kinds = {i.item_id: i.kind for i in items}
    totals = {"item": [0, 0, 0], "exact": [0, 0, 0], "overlap": [0, 0, 0]}
    invalid = 0
    latencies = []
    for gold, pred, valid, latency in results:
        for key, counts in (
            ("item", item_counts(gold, pred, kinds)),
            ("exact", span_counts(gold, pred, exact=True)),
            ("overlap", span_counts(gold, pred, exact=False)),
        ):
            totals[key] = [a + b for a, b in zip(totals[key], counts, strict=True)]
        invalid += 0 if valid else 1
        latencies.append(latency)
    n = len(results)
    return ExtractionScore(
        PRF.from_counts(*totals["item"]),
        PRF.from_counts(*totals["exact"]),
        PRF.from_counts(*totals["overlap"]),
        round(invalid / n, 4) if n else 0.0,
        percentile(latencies, 50),
        percentile(latencies, 95),
        n,
    )


def score_ranker(
    results: list[tuple[tuple[str, ...], str | None, float]]
    | list[tuple[tuple[str, ...], str | None, float, tuple[str, ...]]],
) -> dict[str, Any]:
    """results: (acceptable ids, chosen id or None on error/timeout, latency_ms[, informative ids]).

    ``accuracy`` is top-1 (chosen in the acceptable set); ``informative_rate`` counts a choice in the
    wider gold informative set (defaults to the acceptable set)."""
    n = len(results)
    correct = informative = failed = 0
    lat = []
    for row in results:
        ok, chosen, latency = row[0], row[1], row[2]
        wider = row[3] if len(row) > 3 else ok
        correct += chosen in ok
        informative += chosen is not None and (chosen in ok or chosen in wider)
        failed += chosen is None
        lat.append(latency)
    return {
        "n": n,
        "accuracy": round(correct / n, 4) if n else 0.0,
        "informative_rate": round(informative / n, 4) if n else 0.0,
        "invalid_or_timeout_rate": round(failed / n, 4) if n else 0.0,
        "latency_p50_ms": percentile(lat, 50),
        "latency_p95_ms": percentile(lat, 95),
    }


def score_normalise(results: list[tuple[str, str, str, str]]) -> dict[str, Any]:
    """Turkish normaliser, results: (case id, text, expected, produced).

    ``word_accuracy``: words equal to the gold word at their position (a case whose word count differs
    scores 0 for its words); ``exact``: cases right as a whole; ``kept``: must-stay-unchanged cases
    (``expected == text``) left unchanged; ``wrong``: ids of the cases not right as a whole."""
    right = words = exact = kept = keep_cases = 0
    wrong: list[str] = []
    for case_id, text, expected, got in results:
        want, have = expected.split(), got.split()
        words += len(want)
        if len(want) == len(have):
            right += sum(w == h for w, h in zip(want, have, strict=True))
        exact += got == expected
        if got != expected:
            wrong.append(case_id)
        if text == expected:
            keep_cases += 1
            kept += got == text
    n = len(results)
    return {
        "n": n,
        "words": words,
        "word_accuracy": round(right / words, 4) if words else 0.0,
        "exact": round(exact / n, 4) if n else 0.0,
        "kept": round(kept / keep_cases, 4) if keep_cases else 1.0,
        "wrong": wrong,
    }


def _edits(want: list[str], have: list[str]) -> int:
    """Word-level Levenshtein distance (substitutions, deletions and insertions)."""
    row = list(range(len(have) + 1))
    for i, w in enumerate(want, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(have, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (w != h))
    return row[-1]


def transcript_wer(reference: str, heard: str, *, numbers: bool = True) -> float:
    """Word error rate of a transcript against what was said (the speech round trip: a signed line
    spoken by TTS, then transcribed by STT). With ``numbers`` (the default) both sides are read through
    ``onvizit_protocols.numbers_tr.canonical_numbers`` first, so "otuz dokuz" and "39" are one word:
    the endpoint writes digits where the line spells them, and that is not an error of hearing. Case
    and punctuation never count."""
    from onvizit_protocols.numbers_tr import canonical_numbers

    def words(text: str) -> list[str]:
        if numbers:
            return canonical_numbers(text).split()
        return re.findall(r"\d+(?:,\d+)?|[^\W\d_]+", text.replace("I", "ı").replace("İ", "i").lower())

    want, have = words(reference), words(heard)
    if not want:
        return 0.0 if not have else 1.0
    return round(_edits(want, have) / len(want), 4)


_FREQ_FIELDS = ("times", "per", "when", "food", "as_needed")


def _entry_fields(want: dict[str, Any], got: dict[str, Any]) -> list[str]:
    """The expected fields ``got`` does not have."""
    bad = []
    freq = got.get("frequency") or {}
    for k, v in want.items():
        have = freq.get(k) if k in _FREQ_FIELDS else got.get("drug_class" if k == "class" else k)
        if k == "when":
            have = list(have or [])
        if have != v:
            bad.append(k)
    return bad


def score_medicines(results: list[tuple[Any, list[dict[str, Any]]]]) -> dict[str, Any]:
    """Medicine and condition lists, results: (case, produced entries).

    ``entry_accuracy``: expected entries read with every given field right (matched in order);
    ``name_accuracy``: expected entries whose ingredient/code (or nameless status) is right;
    ``dose_accuracy`` / ``frequency_accuracy``: over the entries that give a dose / a frequency field;
    ``extra``: produced entries no expected entry accounts for; ``wrong_ok``: produced entries with
    status ``ok`` and the wrong ingredient or code (the safety gate: must be 0); ``as_told_accuracy``:
    cases with ``as_told`` whose unmatched parts (``medicines.unmatched_parts``, kept for staff as typed)
    are exactly those; ``wrong``: case ids."""
    from onvizit_protocols.medicines import unmatched_parts

    total = right = names = doses = dose_right = freqs = freq_right = extra = wrong_ok = 0
    told = told_right = 0
    wrong: list[str] = []
    for case, got in results:
        ok_case = len(got) == len(case.expected)
        if getattr(case, "as_told", None) is not None:
            told += 1
            same = tuple(unmatched_parts(case.text, got)) == tuple(case.as_told)
            told_right += same
            ok_case = ok_case and same
        extra += max(0, len(got) - len(case.expected))
        for n, want in enumerate(case.expected):
            total += 1
            have = got[n] if n < len(got) else None
            if have is None:
                ok_case = False
                continue
            bad = _entry_fields(want, have)
            right += not bad
            ok_case = ok_case and not bad
            key = "ingredient" if "ingredient" in want else "code" if "code" in want else None
            names += (key is None and have.get("name") is None) or (
                key is not None and have.get(key) == want[key]
            )
            if key is not None and have.get(key) != want[key] and have.get("status") == "ok":
                wrong_ok += 1
            if "dose" in want or "unit" in want:
                doses += 1
                dose_right += not ({"dose", "unit"} & set(bad))
            if set(_FREQ_FIELDS) & set(want):
                freqs += 1
                freq_right += not (set(_FREQ_FIELDS) & set(bad))
        if not ok_case:
            wrong.append(case.id)
    return {
        "n": len(results),
        "entries": total,
        "entry_accuracy": round(right / total, 4) if total else 1.0,
        "name_accuracy": round(names / total, 4) if total else 1.0,
        "dose_accuracy": round(dose_right / doses, 4) if doses else 1.0,
        "frequency_accuracy": round(freq_right / freqs, 4) if freqs else 1.0,
        "as_told_accuracy": round(told_right / told, 4) if told else 1.0,
        "extra": extra,
        "wrong_ok": wrong_ok,
        "wrong": wrong,
    }
