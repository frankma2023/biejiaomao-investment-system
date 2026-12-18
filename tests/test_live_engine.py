# -*- coding: utf-8 -*-
"""实盘组合引擎测试（纯合成数据，不联网、不读文件）。"""
from __future__ import annotations

import os
import sys

import pytest

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_DIR, 'src')
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from portfolio.live_engine import (  # noqa: E402
    NavSeries, build_snapshot, buy_fee_wan, in_quarter_end_window, redeem_rate, xirr,
)


def _cfg(**kw):
    cfg = {
        'meta': {'total_now_wan': 100.0},
        'targets': [
            {'id': 'a', 'name': 'A', 'fund': '000001', 'weight': 50.0},
            {'id': 'b', 'name': 'B', 'fund': '000002', 'weight': 50.0},
        ],
        'classes': [{'id': 'equity', 'name': '权益', 'targets': ['a', 'b']}],
        'phases': {'list': []},
        'rebalance': {'band_pp': 5, 'hard_band_pp': 8, 'min_order_wan': 1,
                      'single_index_cap_pct': 45},
    }
    cfg.update(kw)
    return cfg


def _nav(dates=('2026-01-01', '2026-01-05', '2026-01-10'), navs=(1.0, 1.0, 1.0)):
    return {
        '000001': {'date': list(dates), 'nav': list(navs)},
        '000002': {'date': list(dates), 'nav': list(navs)},
    }


def _snap(cfg=None, trades=None, cashflows=None, nav=None, div=None, fee=None,
          pe=None, today='2026-01-10', target_total=None):
    return build_snapshot(cfg=cfg or _cfg(), fixed_cfg={}, trades=trades or [],
                          cashflows=cashflows or [], nav=nav or _nav(),
                          div=div or {}, fee=fee or {}, pe=pe, today=today,
                          target_total=target_total)


def test_buy_shares_after_fee():
    fee = {'000001': {'buy': [{'max_wan': 200, 'rate': 0.001}], 'redeem': []}}
    s = _snap(trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                       'side': 'buy', 'amount_wan': 10.0}],
              cashflows=[{'date': '2026-01-01', 'amount_wan': 10.0}], fee=fee)
    f = next(r for r in s['funds'] if r['code'] == '000001')
    assert abs(f['shares_wan'] - 9.99 / 1.0) < 1e-6
    assert abs(f['cost_wan'] - 10.0) < 1e-6
    assert s['kpi']['cash_wan'] == 0.0


def test_dividend_reinvest_adds_shares_keeps_cost():
    div = {'000001': [{'ex_date': '2026-01-05', 'per10': 0.5}]}
    nav = {
        '000001': {'date': ['2026-01-01', '2026-01-05', '2026-01-10'], 'nav': [1.0, 0.95, 0.95]},
        '000002': {'date': ['2026-01-01', '2026-01-05', '2026-01-10'], 'nav': [1.0, 1.0, 1.0]},
    }
    s = _snap(trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                       'side': 'buy', 'amount_wan': 10.0}],
              cashflows=[{'date': '2026-01-01', 'amount_wan': 10.0}], nav=nav, div=div)
    f = next(r for r in s['funds'] if r['code'] == '000001')
    add = 10.0 * 0.05 / 0.95
    assert abs(f['shares_wan'] - (10.0 + add)) < 1e-4
    assert abs(f['cost_wan'] - 10.0) < 1e-6
    assert s['dividends'] and s['dividends'][0]['per10'] == 0.5


def test_sell_weighted_average_cost_realized():
    fee = {'000001': {'buy': [], 'redeem': [{'max_days': None, 'rate': 0.0}]}}
    s = _snap(trades=[
        {'id': 't1', 'date': '2026-01-01', 'code': '000001', 'side': 'buy', 'amount_wan': 10.0},
        {'id': 't2', 'date': '2026-01-05', 'code': '000001', 'side': 'buy', 'amount_wan': 10.0},
        {'id': 't3', 'date': '2026-01-10', 'code': '000001', 'side': 'sell', 'shares_wan': 10.0},
    ], cashflows=[{'date': '2026-01-01', 'amount_wan': 20.0}], fee=fee)
    f = next(r for r in s['funds'] if r['code'] == '000001')
    assert abs(f['shares_wan'] - 10.0) < 1e-6
    assert abs(f['cost_wan'] - 10.0) < 1e-6
    assert abs(f['realized_wan'] - 0.0) < 1e-6


def test_sell_realized_gain_and_cash():
    nav = {
        '000001': {'date': ['2026-01-01', '2026-01-10'], 'nav': [1.0, 1.2]},
        '000002': {'date': ['2026-01-01', '2026-01-10'], 'nav': [1.0, 1.0]},
    }
    s = _snap(trades=[
        {'id': 't1', 'date': '2026-01-01', 'code': '000001', 'side': 'buy', 'amount_wan': 10.0},
        {'id': 't2', 'date': '2026-01-10', 'code': '000001', 'side': 'sell', 'shares_wan': 10.0},
    ], cashflows=[{'date': '2026-01-01', 'amount_wan': 10.0}], nav=nav)
    f = next(r for r in s['funds'] if r['code'] == '000001')
    assert abs(f['realized_wan'] - 2.0) < 1e-6
    assert abs(s['kpi']['cash_wan'] - 12.0) < 1e-6


def test_cash_equals_net_in_minus_cost_plus_proceeds():
    s = _snap(trades=[
        {'id': 't1', 'date': '2026-01-01', 'code': '000001', 'side': 'buy', 'amount_wan': 10.0},
        {'id': 't2', 'date': '2026-01-05', 'code': '000002', 'side': 'buy', 'amount_wan': 5.0},
    ], cashflows=[{'date': '2026-01-01', 'amount_wan': 20.0},
                  {'date': '2026-01-05', 'amount_wan': 5.0}])
    assert abs(s['kpi']['cash_wan'] - 10.0) < 1e-6
    assert abs(s['kpi']['net_in_wan'] - 25.0) < 1e-6
    assert abs(s['kpi']['value_wan'] - 25.0) < 1e-6


def test_xirr_simple():
    cfs = [{'date': '2025-01-01', 'amount_wan': 100.0}]
    r = xirr(cfs, 110.0, '2026-01-01')
    assert abs(r - 0.10) < 1e-3


def test_xirr_none_without_cashflows():
    assert xirr([], 0.0, '2026-01-01') is None


def test_phase_waiting_done_overdue_ready():
    cfg = _cfg()
    cfg['phases'] = {'list': [
        {'id': 'p1', 'name': '一期', 'due': '2026-01-01', 'targets': {'a': 10.0}},
        {'id': 'p2', 'name': '二期', 'due': '2026-06-01', 'targets': {'b': 10.0}},
        {'id': 'p3', 'name': '三期', 'due': '2026-06-01', 'pe_below': 70,
         'targets': {'b': 20.0}},
    ]}
    trades = [{'id': 't1', 'date': '2026-01-01', 'code': '000001',
               'side': 'buy', 'amount_wan': 10.0}]
    s = _snap(cfg=cfg, trades=trades, cashflows=[{'date': '2026-01-01', 'amount_wan': 20.0}],
              pe={'pct': 60.0})
    st = {p['id']: p['status'] for p in s['phases']}
    assert st['p1'] == 'done'
    assert st['p2'] == 'waiting'
    assert st['p3'] == 'ready'

    cfg2 = _cfg()
    cfg2['phases'] = {'list': [
        {'id': 'p1', 'name': '一期', 'due': '2025-12-01', 'targets': {'a': 10.0}},
    ]}
    s2 = _snap(cfg=cfg2, today='2026-01-10')
    assert s2['phases'][0]['status'] == 'overdue'


def test_rebalance_band_quarter_vs_off_quarter():
    cfg = _cfg()
    cfg['phases'] = {'list': []}
    nav = {
        '000001': {'date': ['2026-01-01', '2026-03-30'], 'nav': [1.0, 1.0]},
        '000002': {'date': ['2026-01-01', '2026-03-30'], 'nav': [1.0, 1.0]},
    }
    trades = [{'id': 't1', 'date': '2026-01-01', 'code': '000001',
               'side': 'buy', 'amount_wan': 60.0}]
    # 非季末：偏离 10pp > 8 → 触发
    s = _snap(cfg=cfg, trades=trades, nav=nav,
              cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}], today='2026-02-10')
    assert s['mode'] == 'rebalance'
    assert s['rebalance']['orders']
    # 季末窗口：3-30 含在月末最后 5 天 → band 5pp
    s2 = _snap(cfg=cfg, trades=trades, nav=nav,
               cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}], today='2026-03-30')
    assert s2['rebalance']['quarter_window'] is True
    assert s2['rebalance']['band_pp'] == 5.0


def test_rebalance_min_order_filter():
    cfg = _cfg()
    cfg['rebalance'] = {'band_pp': 5, 'hard_band_pp': 8, 'min_order_wan': 100,
                        'single_index_cap_pct': 45}
    nav = {
        '000001': {'date': ['2026-01-01', '2026-02-10'], 'nav': [1.0, 1.0]},
        '000002': {'date': ['2026-01-01', '2026-02-10'], 'nav': [1.0, 1.0]},
    }
    s = _snap(cfg=cfg, trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                                'side': 'buy', 'amount_wan': 60.0}],
              nav=nav, cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}],
              today='2026-02-10')
    assert s['rebalance']['orders'] == []


def test_single_index_cap_note_but_no_forced_sell():
    cfg = _cfg()
    cfg['targets'] = [
        {'id': 'a', 'name': 'A', 'fund': '000001', 'weight': 90.0},
        {'id': 'b', 'name': 'B', 'fund': '000002', 'weight': 10.0},
    ]
    cfg['phases'] = {'list': [
        {'id': 'p1', 'name': '一期', 'due': '2026-12-31', 'targets': {'b': 10.0}},
    ]}
    nav = {
        '000001': {'date': ['2026-01-01', '2026-02-10'], 'nav': [1.0, 1.0]},
        '000002': {'date': ['2026-01-01', '2026-02-10'], 'nav': [1.0, 1.0]},
    }
    s = _snap(cfg=cfg, trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                                'side': 'buy', 'amount_wan': 80.0}],
              nav=nav, cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}],
              today='2026-02-10')
    assert s['mode'] == 'build'
    assert any('单一指数上限' in n for n in s['rebalance']['notes'])


def test_cash_row_has_no_drift():
    cfg = _cfg()
    cfg['targets'].append({'id': 'cash', 'name': '现金', 'fund': '014430', 'weight': 0.0})
    cfg['classes'].append({'id': 'cash', 'name': '现金', 'targets': ['cash']})
    s = _snap(cfg=cfg, trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                                'side': 'buy', 'amount_wan': 50.0}],
              cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}])
    cash = next(r for r in s['targets'] if r['id'] == 'cash')
    assert cash['drift_pp'] is None
    assert cash['progress_pct'] is None
    cash_cls = next(c for c in s['classes'] if c['id'] == 'cash')
    assert cash_cls['drift_pp'] is None


def test_fee_helpers():
    fee = {'000001': {'buy': [{'max_wan': 100, 'rate': 0.001},
                              {'max_wan': None, 'fixed_wan': 0.1}],
                      'redeem': [{'max_days': 6, 'rate': 0.015},
                                 {'max_days': None, 'rate': 0.0}]}}
    assert abs(buy_fee_wan('000001', 50.0, fee) - 0.05) < 1e-9
    assert abs(buy_fee_wan('000001', 200.0, fee) - 0.1) < 1e-9
    assert abs(redeem_rate('000001', 3, fee) - 0.015) < 1e-9
    assert abs(redeem_rate('000001', 7, fee) - 0.0) < 1e-9


def test_nav_series():
    rec = {'date': ['2026-01-01', '2026-01-05'], 'nav': [1.0, 1.1]}
    ns = NavSeries(rec)
    assert ns.asof('2026-01-03') == ('2026-01-01', 1.0)
    assert ns.on_or_after('2026-01-03') == ('2026-01-05', 1.1)
    assert ns.on_or_after('2026-02-01') == (None, None)


def test_quarter_window():
    from datetime import date
    assert in_quarter_end_window(date(2026, 3, 30)) is True
    assert in_quarter_end_window(date(2026, 3, 20)) is False
    assert in_quarter_end_window(date(2026, 2, 26)) is False


def test_progress_status_and_cap_blocks_buy():
    cfg = _cfg()
    cfg['phases'] = {'list': [
        {'id': 'p1', 'name': '一期', 'due': '2026-12-31', 'targets': {'a': 90.0, 'b': 10.0}},
        {'id': 'p2', 'name': '二期', 'due': '2026-12-31', 'targets': {'a': 20.0}},
    ]}
    s = _snap(cfg=cfg, trades=[{'id': 't1', 'date': '2026-01-01', 'code': '000001',
                                'side': 'buy', 'amount_wan': 80.0}],
              cashflows=[{'date': '2026-01-01', 'amount_wan': 100.0}], today='2026-02-10')
    assert s['mode'] == 'build'
    assert s['phases'][0]['status'] == 'progress'
    # a 权重 80% > 45%，不再给 a 生成买单；b 仍需 10 万
    assert [o['target'] for o in s['rebalance']['orders']] == ['b']
    assert any('单一指数上限' in n for n in s['rebalance']['notes'])


def test_trade_rows_show_executed_shares_fee_nav():
    fee = {'000001': {'buy': [{'max_wan': 200, 'rate': 0.001}],
                      'redeem': [{'max_days': None, 'rate': 0.0}]}}
    s = _snap(trades=[
        {'id': 't1', 'date': '2026-01-01', 'code': '000001', 'side': 'buy', 'amount_wan': 10.0},
        {'id': 't2', 'date': '2026-01-05', 'code': '000001', 'side': 'sell', 'shares_wan': 2.0},
    ], cashflows=[{'date': '2026-01-01', 'amount_wan': 10.0}], fee=fee)
    rows = {r['id']: r for r in s['trades']}
    assert abs(rows['t1']['shares_wan'] - 9.99) < 1e-6
    assert abs(rows['t1']['fee_wan'] - 0.01) < 1e-6
    assert rows['t1']['nav'] == 1.0 and rows['t1']['nav_date'] == '2026-01-01'
    assert abs(rows['t2']['shares_wan'] - 2.0) < 1e-6
    assert rows['t2']['nav'] == 1.0


def test_buy_without_day_nav_uses_last_nav():
    nav = {
        '000001': {'date': ['2026-01-01', '2026-01-05'], 'nav': [1.0, 1.0]},
        '000002': {'date': ['2026-01-01', '2026-01-05'], 'nav': [1.0, 1.0]},
    }
    s = _snap(trades=[{'id': 't1', 'date': '2026-01-10', 'code': '000001',
                       'side': 'buy', 'amount_wan': 10.0}],
              cashflows=[{'date': '2026-01-10', 'amount_wan': 10.0}], nav=nav)
    f = next(r for r in s['funds'] if r['code'] == '000001')
    assert abs(f['shares_wan'] - 10.0) < 1e-6
    assert any('待确认' in w for w in s['warnings'])


def test_fixed_plus_expands_to_subfunds():
    cfg = _cfg()
    cfg['targets'] = [{'id': 'fixed_plus', 'name': '固收+', 'fund': 'FIXED_PLUS',
                       'weight': 100.0}]
    cfg['classes'] = [{'id': 'fixed', 'name': '固收', 'targets': ['fixed_plus']}]
    fixed_cfg = {'instruments': [
        {'code': '004042', 'name': '华夏鼎茂债券A', 'target_pct': 40},
        {'code': '006645', 'name': '银华安丰中短债A', 'target_pct': 60},
    ]}
    s = build_snapshot(cfg=cfg, fixed_cfg=fixed_cfg, trades=[], cashflows=[],
                       nav={}, div={}, fee={}, pe=None, today='2026-01-10')
    codes = {f['code'] for f in s['funds']}
    assert codes == {'004042', '006645'}
    assert abs(sum(f['weight_target'] for f in s['funds']) - 100.0) < 1e-6


if __name__ == '__main__':
    sys.exit(pytest.main([__file__, '-q']))
