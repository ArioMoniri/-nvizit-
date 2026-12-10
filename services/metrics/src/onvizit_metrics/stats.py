"""Pure statistics used by the ops endpoints. No I/O, no invented values."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence

WEEK_S = 7 * 24 * 3600
MAD_SCALE = 1.4826


def median(values: Iterable[float]) -> float | None:
    xs = sorted(values)
    n = len(xs)
    if n == 0:
        return None
    mid = n // 2
    return xs[mid] if n % 2 else (xs[mid - 1] + xs[mid]) / 2


def mad(values: Iterable[float]) -> float | None:
    xs = list(values)
    m = median(xs)
    if m is None:
        return None
    return median(abs(x - m) for x in xs)


def anomaly_band(
    series: Mapping[int, float], timestamps: Sequence[int], *, weeks: int, k: float
) -> list[dict]:
    """Expected band per timestamp from the same hour-of-week over the last ``weeks`` weeks.

    band = median ± k · 1.4826 · MAD of the historical values. Timestamps without history get no band.
    """
    out: list[dict] = []
    for t in timestamps:
        history = [series[t - w * WEEK_S] for w in range(1, weeks + 1) if (t - w * WEEK_S) in series]
        value = series.get(t)
        point: dict = {
            "t": t,
            "value": value,
            "expected": None,
            "lower": None,
            "upper": None,
            "outlier": False,
        }
        if history:
            m = median(history)
            spread = k * MAD_SCALE * (mad(history) or 0.0)
            point["expected"] = m
            point["lower"] = max(0.0, m - spread)
            point["upper"] = m + spread
            point["outlier"] = value is not None and not (point["lower"] <= value <= point["upper"])
        out.append(point)
    return out


def linear_forecast(
    xs: Sequence[float], ys: Sequence[float], future: Sequence[float], z: float = 1.96
) -> list[dict]:
    """Ordinary least squares with a prediction interval. Returns [] when the fit is undefined."""
    n = len(xs)
    if n < 3 or n != len(ys):
        return []
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return []
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx
    intercept = my - slope * mx
    resid = [y - (intercept + slope * x) for x, y in zip(xs, ys, strict=True)]
    sigma = math.sqrt(sum(r * r for r in resid) / (n - 2))
    out = []
    for x in future:
        se = sigma * math.sqrt(1 + 1 / n + (x - mx) ** 2 / sxx)
        y = intercept + slope * x
        out.append({"t": x, "value": y, "lower": y - z * se, "upper": y + z * se})
    return out


def histogram_quantiles(
    buckets: Sequence[tuple[float, float]], qs: Sequence[float]
) -> dict[float, float | None]:
    """Quantiles from cumulative (le, count) buckets, interpolated as Prometheus' histogram_quantile."""
    bs = sorted(buckets, key=lambda b: b[0])
    total = bs[-1][1] if bs else 0.0
    result: dict[float, float | None] = {}
    for q in qs:
        if total <= 0:
            result[q] = None
            continue
        rank = q * total
        prev_le, prev_count = 0.0, 0.0
        value: float | None = None
        for i, (le, count) in enumerate(bs):
            if count >= rank:
                if math.isinf(le):
                    value = bs[i - 1][0] if i > 0 else None
                elif count == prev_count:
                    value = le
                else:
                    value = prev_le + (le - prev_le) * (rank - prev_count) / (count - prev_count)
                break
            prev_le, prev_count = le, count
        result[q] = value
    return result


def histogram_bins(buckets: Sequence[tuple[float, float]]) -> list[dict]:
    bs = sorted(buckets, key=lambda b: b[0])
    out = []
    prev_le, prev_count = 0.0, 0.0
    for le, count in bs:
        out.append({"lower": prev_le, "upper": None if math.isinf(le) else le, "count": count - prev_count})
        prev_le, prev_count = le, count
    return out


def ratio(num: float | None, den: float | None) -> float | None:
    if num is None or not den:
        return None
    return num / den
