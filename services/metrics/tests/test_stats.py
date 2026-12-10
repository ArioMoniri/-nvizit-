import math

import pytest

from onvizit_metrics import stats

WEEK = 7 * 24 * 3600


def test_median_and_mad():
    assert stats.median([3, 1, 2]) == 2
    assert stats.median([4, 1, 2, 3]) == 2.5
    assert stats.mad([1, 1, 2, 2, 4, 6, 9]) == 1


def test_median_of_empty_is_none():
    assert stats.median([]) is None
    assert stats.mad([]) is None


def test_anomaly_band_uses_same_hour_of_week_history():
    now_t = 10 * WEEK
    series = {now_t - w * WEEK: v for w, v in zip(range(1, 9), [10, 12, 11, 9, 10, 11, 10, 12], strict=True)}
    series[now_t] = 40.0
    points = stats.anomaly_band(series, [now_t], weeks=8, k=3.0)
    p = points[0]
    assert p["t"] == now_t
    assert p["value"] == 40.0
    assert p["expected"] == 10.5
    assert p["lower"] < 10.5 < p["upper"]
    assert p["outlier"] is True


def test_anomaly_band_without_history_marks_no_band():
    points = stats.anomaly_band({100: 5.0}, [100], weeks=8, k=3.0)
    assert points == [
        {"t": 100, "value": 5.0, "expected": None, "lower": None, "upper": None, "outlier": False}
    ]


def test_anomaly_band_missing_value_is_none():
    points = stats.anomaly_band({}, [100], weeks=2, k=3.0)
    assert points[0]["value"] is None


def test_anomaly_band_lower_never_negative():
    t = 3 * WEEK
    series = {t - WEEK: 0.0, t - 2 * WEEK: 1.0, t - 3 * WEEK: 9.0, t: 0.0}
    p = stats.anomaly_band(series, [t], weeks=3, k=3.0)[0]
    assert p["lower"] >= 0


def test_linear_forecast_band_widens():
    xs = [0, 1, 2, 3, 4, 5]
    ys = [1.0, 2.1, 2.9, 4.2, 5.0, 5.9]
    fc = stats.linear_forecast(xs, ys, [6, 12])
    assert 6.5 < fc[0]["value"] < 7.5
    assert fc[1]["upper"] - fc[1]["lower"] > fc[0]["upper"] - fc[0]["lower"]


def test_linear_forecast_needs_three_points():
    assert stats.linear_forecast([0, 1], [1.0, 2.0], [3]) == []
    assert stats.linear_forecast([1, 1, 1], [1.0, 2.0, 3.0], [3]) == []


def test_histogram_quantiles_match_prometheus_interpolation():
    buckets = [(0.5, 10.0), (1.0, 50.0), (2.0, 90.0), (math.inf, 100.0)]
    q = stats.histogram_quantiles(buckets, [0.4, 0.9, 0.99])
    assert q[0.4] == pytest.approx(0.875)
    assert q[0.9] == pytest.approx(2.0)
    assert q[0.99] == pytest.approx(2.0)


def test_histogram_quantiles_empty():
    assert stats.histogram_quantiles([], [0.5]) == {0.5: None}
    assert stats.histogram_quantiles([(1.0, 0.0), (math.inf, 0.0)], [0.5]) == {0.5: None}


def test_histogram_bins_from_cumulative():
    bins = stats.histogram_bins([(1.0, 3.0), (2.0, 5.0), (math.inf, 6.0)])
    assert bins == [
        {"lower": 0.0, "upper": 1.0, "count": 3.0},
        {"lower": 1.0, "upper": 2.0, "count": 2.0},
        {"lower": 2.0, "upper": None, "count": 1.0},
    ]


def test_ratio_handles_zero():
    assert stats.ratio(1, 0) is None
    assert stats.ratio(1, 4) == 0.25
