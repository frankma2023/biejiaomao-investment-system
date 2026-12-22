# -*- coding: utf-8 -*-
"""红利指数综合估值分（含股债息差）单测。

基准值对应 000922 在 2026-12-21 的 metrics 输入：
10 年分位 PE 83.6 / PB 56.3 / 股息率 19.6 / 息差 53.0；
3 年分位 PE 93.6 / PB 91.1 / 股息率 7.5 / 息差 26.1。
"""
from __future__ import annotations

import os
import sys

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_DIR, 'src')
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from scanners.red_valuation_score import compute_value_score, band_of  # noqa: E402


def _metrics(**overrides):
    m = {
        'pe': {'10y_pct': 83.6, '3y_pct': 93.6, 'n': 4515},
        'pb': {'10y_pct': 56.3, '3y_pct': 91.1, 'n': 2264},
        'dyr': {'10y_pct': 19.6, '3y_pct': 7.5, 'n': 4515},
        'spread': {'10y_pct': 53.0, '3y_pct': 26.1, 'n': 2176},
    }
    for k, v in overrides.items():
        if v is None:
            m.pop(k, None)
        else:
            m[k] = v
    return m


def test_000922_baseline_10y_and_3y():
    r = compute_value_score(_metrics())
    assert r['v10'] == 74.1
    assert r['s10'] == 47.0
    assert r['c10'] == 63.3
    assert r['band10'] == '偏高'
    assert r['v3'] == 92.4
    assert r['s3'] == 73.9
    assert r['c3'] == 85.0
    assert r['band3'] == '高估'


def test_band_boundaries():
    assert band_of(19.9) == '低估'
    assert band_of(20.0) == '偏低'
    assert band_of(39.9) == '偏低'
    assert band_of(40.0) == '中性'
    assert band_of(59.9) == '中性'
    assert band_of(60.0) == '偏高'
    assert band_of(79.9) == '偏高'
    assert band_of(80.0) == '高估'
    assert band_of(100.0) == '高估'
    assert band_of(None) is None


def test_band_uses_rounded_score():
    assert band_of(19.96) == '偏低'
    assert band_of(39.96) == '中性'


def test_missing_spread_nulls_score_only():
    r = compute_value_score(_metrics(spread=None))
    assert r['v10'] == 74.1
    assert r['s10'] is None
    assert r['c10'] is None
    assert r['band10'] is None


def test_missing_pe_nulls_value_only():
    r = compute_value_score(_metrics(pe=None))
    assert r['v10'] is None
    assert r['s10'] == 47.0
    assert r['c10'] is None
    assert r['band10'] is None


def test_no_metrics_returns_all_null():
    r = compute_value_score({})
    for k in ('v10', 's10', 'c10', 'band10', 'v3', 's3', 'c3', 'band3'):
        assert r[k] is None
    assert r['n10'] is None
    assert r['n3'] is None


def test_c_uses_rounded_v_and_s():
    # 000015 的 10 年输入：V 由 81.46 舍入为 81.5，S = 48.9；
    # C 必须用已舍入的 81.5 计算（68.46 → 68.5），而不是 81.46（68.436 → 68.4）。
    m = {
        'pe': {'10y_pct': 96.9, '3y_pct': 94.3, 'n': 2440},
        'pb': {'10y_pct': 67.3, '3y_pct': 93.2, 'n': 2264},
        'dyr': {'10y_pct': 19.5, '3y_pct': 21.6, 'n': 2440},
        'spread': {'10y_pct': 51.1, '3y_pct': 40.5, 'n': 2176},
    }
    r = compute_value_score(m)
    assert r['v10'] == 81.5
    assert r['s10'] == 48.9
    assert r['c10'] == 68.5


def test_effective_n_uses_smallest_available():
    r = compute_value_score(_metrics(spread={'10y_pct': 53.0, '3y_pct': 26.1, 'n': 100}))
    assert r['n10'] == 100
    assert r['n3'] == 100


def test_effective_n_capped_by_window_limit():
    # 窗口上限 10 年 2440 日、3 年 750 日；各分项 n 取最小后是 2176，3 年封顶 750。
    r = compute_value_score(_metrics())
    assert r['n10'] == 2176
    assert r['n3'] == 750


def test_missing_pb_or_dyr_nulls_value():
    for key in ('pb', 'dyr'):
        r = compute_value_score(_metrics(**{key: None}))
        assert r['v10'] is None
        assert r['s10'] == 47.0
        assert r['c10'] is None
        assert r['band10'] is None


def test_invalid_percentile_treated_as_missing():
    for bad in (120.0, -1.0, float('nan'), float('inf'), 'abc'):
        r = compute_value_score(_metrics(pe={'10y_pct': bad, '3y_pct': 50.0, 'n': 100}))
        assert r['v10'] is None
        assert r['v3'] is not None


def test_band_of_non_numeric_returns_none():
    assert band_of('abc') is None
    assert band_of(float('nan')) is None
    assert band_of(float('inf')) is None
