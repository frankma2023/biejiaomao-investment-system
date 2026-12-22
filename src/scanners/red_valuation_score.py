# -*- coding: utf-8 -*-
"""红利指数综合估值分（含股债息差）。

纯计算，不访问数据库。输入为 /api/market-scan/dividend-advice 的 metrics 字典：
    metrics['pe'|'pb'|'dyr'|'spread'] = {'3y_pct': float|None, '10y_pct': float|None,
                                          'n': int, 'start': str, ...}

公式（PRD：docs/product/红利指数综合估值分_产品需求书.md）：
    V = 0.30*PE分位 + 0.30*PB分位 + 0.40*(100-股息率分位)
    S = 100 - 股债息差分位
    C = 0.60*V + 0.40*S
分档：0-20 低估 / 20-40 偏低 / 40-60 中性 / 60-80 偏高 / 80-100 高估。
V、S 先保留 1 位小数，C 由这两个已舍入的值计算后再保留 1 位小数。
分位必须落在 [0, 100]；缺失、非数值、非有限值都按缺值处理，不用 0 或 50 兜底。
"""
from __future__ import annotations

import math

WINDOW_LIMITS = {'10': 2440, '3': 750}
BANDS = ((20.0, '低估'), (40.0, '偏低'), (60.0, '中性'), (80.0, '偏高'))


def band_of(score):
    """按保留 1 位小数后的综合分返回分档；None 或非数值返回 None。"""
    if score is None:
        return None
    try:
        score = round(float(score), 1)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(score):
        return None
    for upper, name in BANDS:
        if score < upper:
            return name
    return '高估'


def _pct(metrics, key, suffix):
    """取 metrics[key][suffix]；缺失、非数值、非有限值或越界返回 None。"""
    m = (metrics or {}).get(key)
    if not isinstance(m, dict):
        return None
    v = m.get(suffix)
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v < 0.0 or v > 100.0:
        return None
    return v


def _effective_n(metrics, limit):
    ns = []
    for key in ('pe', 'pb', 'dyr', 'spread'):
        m = (metrics or {}).get(key)
        if not isinstance(m, dict) or m.get('n') is None:
            continue
        try:
            ns.append(min(limit, int(m['n'])))
        except (TypeError, ValueError):
            continue
    return min(ns) if ns else None


def _window(metrics, suffix):
    pe = _pct(metrics, 'pe', suffix)
    pb = _pct(metrics, 'pb', suffix)
    dyr = _pct(metrics, 'dyr', suffix)
    spread = _pct(metrics, 'spread', suffix)

    v = None
    if pe is not None and pb is not None and dyr is not None:
        v = round(0.30 * pe + 0.30 * pb + 0.40 * (100.0 - dyr), 1)
    s = None
    if spread is not None:
        s = round(100.0 - spread, 1)
    c = None
    if v is not None and s is not None:
        c = round(0.60 * v + 0.40 * s, 1)
    return v, s, c, band_of(c)


def compute_value_score(metrics):
    """返回 10 年与 3 年两个窗口的 V/S/C/分档及有效样本数。"""
    v10, s10, c10, b10 = _window(metrics, '10y_pct')
    v3, s3, c3, b3 = _window(metrics, '3y_pct')
    return {
        'v10': v10, 's10': s10, 'c10': c10, 'band10': b10,
        'v3': v3, 's3': s3, 'c3': c3, 'band3': b3,
        'n10': _effective_n(metrics, WINDOW_LIMITS['10']),
        'n3': _effective_n(metrics, WINDOW_LIMITS['3']),
    }
