# -*- coding: utf-8 -*-
"""实盘操作 2（长期进取 100 万，v5）配置适配与年度再平衡测试。"""
from __future__ import annotations

import importlib.util
import os
import sys

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_DIR, 'src')
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from portfolio.live_engine import (  # noqa: E402
    build_snapshot, in_annual_last_window, xirr,
)

_script = os.path.join(PROJECT_DIR, 'scripts', 'portfolio_live2_update.py')
_spec = importlib.util.spec_from_file_location('portfolio_live2_update', _script)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def _v4_cfg():
    return m.engine_cfg(m._load_yaml(m.CFG_PATH) or {})


def test_engine_cfg_maps_v4_weights_phases():
    cfg = _v4_cfg()
    ws = {t['id']: t['weight'] for t in cfg['targets']}
    assert ws == {'fcf': 20.0, 'hk_high_dividend': 16.0, 'value100': 15.0,
                  'dividend': 10.0, 'a500': 26.0, 'chinext': 13.0}
    assert abs(sum(ws.values()) - 100.0) < 1e-9
    assert len(cfg['phases']['list']) == 3
    p1 = cfg['phases']['list'][0]
    assert p1['due'] == '2026-12-28'
    assert p1['name'].startswith('第 1 批')
    # 第 1 批 50 万 × 20% = 10.0 万；第 3 批累计 100 万
    assert abs(p1['targets']['fcf'] - 10.0) < 1e-6
    assert abs(cfg['phases']['list'][2]['targets']['fcf'] - 20.0) < 1e-6
    assert cfg['rebalance']['check'] == 'annual_last'
    assert cfg['rebalance']['full_rebalance_on_trigger'] is True
    assert cfg['rebalance']['band_rel_pct'] == 25.0
    assert cfg['rebalance']['hard_cap_pct'] == 35.0


def test_build_mode_orders_first_batch():
    cfg = _v4_cfg()
    s = build_snapshot(cfg=cfg, fixed_cfg={}, trades=[], div={}, fee={}, pe=None,
                       cashflows=[{'id': 'c1', 'date': '2026-12-27',
                                   'amount_wan': 100.0}],
                       nav={}, today='2026-12-27', target_total=100.0)
    assert s['mode'] == 'build'
    assert all(p['status'] == 'waiting' for p in s['phases'])
    orders = s['rebalance']['orders']
    assert len(orders) == 6
    assert abs(sum(o['amount_wan'] for o in orders) - 50.0) < 1e-6
    fcf = next(o for o in orders if o['target'] == 'fcf')
    assert abs(fcf['amount_wan'] - 10.0) < 1e-6
    assert s['kpi']['xirr_pct'] == 0.0
    assert s['kpi']['progress_pct'] == 0.0


def test_xirr_zero_gain_same_day():
    cfs = [{'date': '2026-12-27', 'amount_wan': 100.0}]
    assert xirr(cfs, 100.0, '2026-12-27') == 0.0


def test_annual_last_window():
    assert in_annual_last_window(__import__('datetime').date(2026, 12, 31)) is True
    assert in_annual_last_window(__import__('datetime').date(2026, 12, 30)) is False
    assert in_annual_last_window(__import__('datetime').date(2026, 12, 27)) is False


def _rb_cfg():
    return {
        'targets': [
            {'id': 'a', 'name': 'A', 'fund': '000001', 'weight': 50.0},
            {'id': 'b', 'name': 'B', 'fund': '000002', 'weight': 50.0},
        ],
        'classes': [], 'phases': {'list': []},
        'rebalance': {'check': 'annual_last', 'band_pp': 10, 'hard_band_pp': 10,
                      'min_order_wan': 1, 'single_index_cap_pct': 30,
                      'full_rebalance_on_trigger': True},
    }


def _rb_snap(today):
    nav = {
        '000001': {'date': ['2026-01-01', today], 'nav': [1.0, 1.0]},
        '000002': {'date': ['2026-01-01', today], 'nav': [1.0, 1.0]},
    }
    return build_snapshot(cfg=_rb_cfg(), fixed_cfg={}, div={}, fee={}, pe=None,
                          trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                                   'side': 'buy', 'amount_wan': 60.0}],
                          cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}],
                          nav=nav, today=today, target_total=100.0)


def test_annual_rebalance_only_in_december_last_weekday():
    mid = _rb_snap('2026-06-10')
    assert mid['mode'] == 'rebalance'
    assert mid['rebalance']['orders'] == []
    assert '年度再平衡窗口' in ' '.join(mid['rebalance']['notes'])

    dec = _rb_snap('2026-12-31')
    assert dec['rebalance']['window_now'] is True
    orders = dec['rebalance']['orders']
    # 触发后用全部非现金目标做完整再平衡：卖超配的 A、买欠配的 B
    sides = {o['target']: o['side'] for o in orders}
    assert sides == {'a': 'sell', 'b': 'buy'}
    sell = next(o for o in orders if o['target'] == 'a')
    assert abs(sell['amount_wan'] - 10.0) < 1e-6


def _rb_snap_nav(today, nav_a, nav_b, extra=None):
    cfg = _rb_cfg()
    if extra:
        cfg['rebalance'].update(extra)
    nav = {
        '000001': {'date': ['2026-01-01', today], 'nav': [1.0, nav_a]},
        '000002': {'date': ['2026-01-01', today], 'nav': [1.0, nav_b]},
    }
    return build_snapshot(cfg=cfg, fixed_cfg={}, div={}, fee={}, pe=None,
                          trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                                   'side': 'buy', 'amount_wan': 50.0},
                                  {'id': 't2', 'date': '2026-01-01', 'code': '000002',
                                   'side': 'buy', 'amount_wan': 50.0}],
                          cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}],
                          nav=nav, today=today, target_total=100.0)


def test_v5_relative_band_blocks_10pp_drift_on_50pct_weight():
    """50% 权重：带宽 max(3pp, 25%×50%)=12.5pp。漂移 12.26pp 不触发，12.5pp 触发。"""
    cfg = {'band_pp': 3, 'hard_band_pp': 3, 'band_rel_pct': 25, 'hard_cap_pct': 0,
           'single_index_cap_pct': 100}
    s1 = _rb_snap_nav('2026-12-31', 1.65, 1.0, cfg)  # a 82.5 / b 50 → 62.26%，漂移 12.26pp
    assert s1['rebalance']['window_now'] is True
    assert s1['rebalance']['orders'] == []
    assert 'max(3pp, 25%×目标)' in ' '.join(s1['rebalance']['notes'])
    s2 = _rb_snap_nav('2026-12-31', 1.67, 1.0, cfg)  # a 83.5 / b 50 → 62.55%，漂移 12.55pp
    assert any(o['target'] == 'a' and o['side'] == 'sell' for o in s2['rebalance']['orders'])


def test_v5_hard_cap_forces_full_rebalance():
    """带宽设到 50pp 不触发，但单指数 70% > 35% 硬上限必须触发。"""
    cfg = _rb_cfg()
    cfg['rebalance'].update({'band_pp': 50, 'hard_band_pp': 50, 'band_rel_pct': 0,
                             'hard_cap_pct': 35})
    s = build_snapshot(cfg=cfg, fixed_cfg={}, div={}, fee={}, pe=None,
                       trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                                'side': 'buy', 'amount_wan': 70.0}],
                       cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}],
                       nav={}, today='2026-12-31', target_total=100.0)
    assert s['rebalance']['window_now'] is True
    assert {o['target'] for o in s['rebalance']['orders']} == {'a', 'b'}
