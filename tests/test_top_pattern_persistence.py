# -*- coding: utf-8 -*-
"""头部形态信号持久化单测（PRD §2.4 / top-5）。"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.scanners.top_pattern import _judge_confirmation, _aggr_weekly, load_params

P = load_params()
NECK = 100.0
PEAK = 120.0


def _dates(start, days):
    return [(start + timedelta(days=i)).strftime('%Y-%m-%d') for i in range(days)]


def _series(n=260, conf=5):
    """conf 日起收盘跌破颈线 10%；盘中低点 89 此后不再刷新。"""
    dates = _dates(date(2026, 1, 1), n)
    closes = [105.0] * n
    lows = [104.0] * n
    for i in range(conf, n):
        closes[i] = 90.0
        lows[i] = 89.0
    return closes, lows, dates


def test_no_dates_keeps_stateless_behavior():
    closes, lows, dates = _series()
    status, level = _judge_confirmation(closes, NECK, PEAK, 30, P)
    assert (status, level) == ('strong_confirmed', 'strong_sell')


def test_fresh_confirmation_is_strong():
    closes, lows, dates = _series()
    status, level = _judge_confirmation(
        closes, NECK, PEAK, 5, P, dates=dates, lows=lows, right_peak_idx=0)
    assert (status, level) == ('strong_confirmed', 'strong_sell')


def test_decay_after_eight_weeks_without_new_low():
    closes, lows, dates = _series()
    conf_idx = 5
    # 60 天后：强确认降为弱确认
    status, level = _judge_confirmation(
        closes, NECK, PEAK, conf_idx + 60, P,
        dates=dates, lows=lows, right_peak_idx=0)
    assert (status, level) == ('weak_confirmed', 'moderate_sell')
    # 再过 56 天（115 天）：降为观察中
    status, level = _judge_confirmation(
        closes, NECK, PEAK, conf_idx + 115, P,
        dates=dates, lows=lows, right_peak_idx=0)
    assert (status, level) == ('dormant', 'warning')


def test_new_low_resets_decay_clock():
    closes, lows, dates = _series()
    conf_idx = 5
    lows[conf_idx + 30] = 85.0  # 确认后第 30 天创新低
    status, level = _judge_confirmation(
        closes, NECK, PEAK, conf_idx + 60, P,
        dates=dates, lows=lows, right_peak_idx=0)
    assert (status, level) == ('strong_confirmed', 'strong_sell')
    # 新低后 57 天仍无新低 → 降级
    status, level = _judge_confirmation(
        closes, NECK, PEAK, conf_idx + 87, P,
        dates=dates, lows=lows, right_peak_idx=0)
    assert (status, level) == ('weak_confirmed', 'moderate_sell')


def test_expires_after_max_valid_days():
    closes, lows, dates = _series()
    status, level = _judge_confirmation(
        closes, NECK, PEAK, 5 + P['sig_max_valid_days'] + 1, P,
        dates=dates, lows=lows, right_peak_idx=0)
    assert status == 'expired' and level is None


def test_break_right_peak_fails():
    closes, lows, dates = _series()
    closes[50] = 121.0
    status, level = _judge_confirmation(
        closes, NECK, PEAK, 50, P, dates=dates, lows=lows, right_peak_idx=0)
    assert (status, level) == ('failed', None)


def test_weekly_date_is_last_trading_day():
    rows = []
    weekdays = ['2026-01-05', '2026-01-06', '2026-01-07', '2026-01-08', '2026-01-09',
                '2026-01-12', '2026-01-13', '2026-01-14', '2026-01-15']
    for d in weekdays:
        rows.append({'date': d, 'open': 10, 'high': 11, 'low': 9,
                     'close': 10.5, 'volume': 100})
    weeks = _aggr_weekly(rows)
    assert len(weeks) == 2
    assert weeks[0]['date'] == '2026-01-09'
    assert weeks[0]['week_start'] == '2026-01-05'
    assert weeks[1]['date'] == '2026-01-15'
    assert weeks[1]['week_start'] == '2026-01-12'
