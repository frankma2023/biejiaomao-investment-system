# -*- coding: utf-8 -*-
"""实盘操作 2 · 稳中求进 100 万：抓净值 / 分红 / 费率 → 算快照 → 写 live2.json 与 live2.html。

数据：
  config/portfolio/100w_attack_2026q4.yaml   目标权重、建仓批次、再平衡规则（v4）
  config/portfolio/live2_trades.yaml          交易记录（页面录入）
  config/portfolio/live2_cashflows.yaml       资金流水（页面录入）
输出：
  data/portfolio/live2.json、live2_history.jsonl
  web/portfolio/live2.html

用法：
  python scripts/portfolio_live2_update.py            # 抓数据并重算
  python scripts/portfolio_live2_update.py --no-fetch # 只用缓存重算
  python scripts/portfolio_live2_update.py --no-html
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from datetime import date, datetime

import yaml

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_DIR, 'src')
SCRIPTS_DIR = os.path.join(PROJECT_DIR, 'scripts')
for _p in (SRC_DIR, SCRIPTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from portfolio.live_engine import build_snapshot, resolve_funds  # noqa: E402
from portfolio_live_update import fetch_nav, fetch_div, fetch_fee  # noqa: E402

CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', '100w_attack_2026q4.yaml')
TRADES_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'live2_trades.yaml')
CASHFLOWS_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'live2_cashflows.yaml')
TARGET_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2_target.json')
NAV_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2_nav.json')
DIV_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2_div.json')
FEE_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2_fee.json')
OUT_JSON = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2.json')
OUT_HIST = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2_history.jsonl')
OUT_HTML = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'live2.html')


def _load_yaml(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else {}
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f) or (default if default is not None else {})


def _load_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else {}
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default if default is not None else {}


def _save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def _due_date(v):
    """'2027-01-28 后首个交易日' → '2027-01-28'。"""
    m = re.search(r'\d{4}-\d{2}-\d{2}', str(v or ''))
    return m.group(0) if m else str(v or '')[:10]


def engine_cfg(v4):
    """把 100w_attack_2026q4.yaml（allocations 结构）转成 live_engine.build_snapshot 的 cfg。

    - allocations → targets（weight 即百分比权重；fund → 基金代码）
    - build.batches → phases：每批需要的「累计成本」= 权重% × 累计批次金额
    - rebalance → check='annual_last'：只在每年 12 月最后一个工作日触发；
      任一指数偏离 ±band → 全部调回目标权重（full_rebalance_on_trigger）
    """
    meta = v4.get('meta') or {}
    total = float(meta.get('total_wan') or 100.0)
    allocs = v4.get('allocations') or []
    targets, ids = [], []
    for a in allocs:
        tid = str(a.get('id') or '')
        if not tid:
            continue
        code = str(a.get('code') or '')
        ids.append(tid)
        targets.append({
            'id': tid,
            'name': f"{a.get('name', '')}（{code}）" if code else str(a.get('name', '')),
            'fund': str(a.get('fund') or ''),
            'fund_name': str(a.get('fund_name') or a.get('name') or ''),
            'series': code,
            'weight': float(a.get('weight') or 0),
            'amount_wan': float(a.get('amount_wan') or 0),
        })
    batches = (v4.get('build') or {}).get('batches') or []
    phases = []
    cum = 0.0
    for i, b in enumerate(batches, 1):
        amt = float(b.get('amount_wan') or 0)
        cum += amt
        need = {t['id']: round(t['weight'] / 100.0 * cum, 4) for t in targets}
        phases.append({
            'id': f'b{i}',
            'name': f"第 {i} 批 {amt:g} 万",
            'due': _due_date(b.get('date')),
            'targets': need,
        })
    rb = v4.get('rebalance') or {}
    caps = v4.get('caps') or {}
    return {
        'meta': {
            'name': str(meta.get('name') or '稳中求进 100 万组合'),
            'version': str(meta.get('version') or ''),
            'total_wan': total,
            'total_now_wan': total,
            'asof': str(meta.get('asof') or ''),
        },
        'targets': targets,
        'classes': [{'id': 'equity', 'name': '权益指数基金', 'targets': ids}],
        'phases': {'pe_index': None, 'pe_start': None, 'list': phases},
        'rebalance': {
            'check': 'annual_last',
            'band_pp': float(rb.get('band_pp') or 3),
            'hard_band_pp': float(rb.get('band_pp') or 3),
            'band_rel_pct': float(rb.get('band_rel_pct') or 25),
            'hard_cap_pct': float(rb.get('hard_cap_pct') or 35),
            'min_order_wan': 1.0,
            'single_index_cap_pct': float(caps.get('single_index_pct') or 30),
            'full_rebalance_on_trigger': True,
            'note': str(rb.get('note') or ''),
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-fetch', action='store_true', help='不抓取，只用缓存')
    ap.add_argument('--no-html', action='store_true')
    args = ap.parse_args()

    v4 = _load_yaml(CFG_PATH) or {}
    cfg = engine_cfg(v4)
    trades = (_load_yaml(TRADES_PATH, {}) or {}).get('trades') or []
    cashflows = (_load_yaml(CASHFLOWS_PATH, {}) or {}).get('cashflows') or []

    funds, _, _ = resolve_funds(cfg, {})
    codes = []
    for f in funds:
        if f['code'] and f['code'] not in codes:
            codes.append(f['code'])

    nav = _load_json(NAV_PATH, {})
    div = _load_json(DIV_PATH, {})
    fee = _load_json(FEE_PATH, {})
    if not args.no_fetch:
        nav = fetch_nav(codes, nav)
        div = fetch_div(codes, div)
        fee = fetch_fee(codes, fee)
        _save_json(NAV_PATH, nav)
        _save_json(DIV_PATH, div)
        _save_json(FEE_PATH, fee)

    tcfg = _load_json(TARGET_PATH, {})
    target_total = tcfg.get('total_wan') or (v4.get('meta') or {}).get('total_wan') or 100.0
    snap = build_snapshot(cfg=cfg, fixed_cfg={}, trades=trades, cashflows=cashflows,
                          nav=nav, div=div, fee=fee, pe=None, today=date.today(),
                          target_total=target_total)
    meta = v4.get('meta') or {}
    snap['updated'] = datetime.now().strftime('%Y-%m-%d %H:%M')
    snap['data_sources'] = {
        'nav_file': 'data/portfolio/live2_nav.json',
        'div_file': 'data/portfolio/live2_div.json',
        'fee_file': 'data/portfolio/live2_fee.json',
        'fee_asof': next((v.get('asof') for v in fee.values() if isinstance(v, dict)), ''),
    }
    # 页面文案（live_page.render 的可选字段；220 万页不传，保持原样）
    snap['page_title'] = '实盘操作 2 · 长期进取 100 万'
    snap['page_h1'] = '实盘操作 2'
    snap['page_sub'] = (f"长期进取 100 万 · 数据 {snap['asof']} · 刷新 {snap['updated']}")
    snap['nav_brand'] = '实盘操作 2'
    snap['nav_page'] = 'portfolio2'
    snap['api_base'] = '/api/portfolio/live2'
    snap['generator'] = 'scripts/portfolio_live2_update.py'
    snap['json_path'] = 'data/portfolio/live2.json'
    snap['hist_path'] = 'data/portfolio/live2_history.jsonl'
    snap['config_path'] = 'config/portfolio/100w_attack_2026q4.yaml（v5，2026-12-27）'
    snap['goal_text'] = (f"目标：10 年 100 万 → 220 万（年化 8.20%，税前，复利）。"
                         f"配置版本 {meta.get('version', '')}，100% 权益，六只指数基金。"
                         "目标优先：接受 2015 年式 −45% 回撤，回本期可到 2.6 年。"
                         "价值/红利/现金流族上限 80%（含 220 万方案）。")
    w = '/'.join(f"{t['weight']:g}%" for t in cfg['targets'])
    snap['holdings_hint'] = (
        '按目标权重 ' + ' / '.join(f"{t['name']} {t['weight']:g}%" for t in cfg['targets'])
        + '。金额单位万元，份额万份，净值元。')
    batches = (v4.get('build') or {}).get('batches') or []
    bt = ' → '.join(f"{_due_date(b.get('date'))} 买 {float(b.get('amount_wan') or 0):g} 万"
                    for b in batches)
    snap['phase_hint'] = (
        f"建仓 {len(batches)} 批：{bt}。每批按目标权重同比例买 6 只基金。"
        "任一持仓指数收盘较 2026-12-25 再跌 ≥10% → 次日一次买完剩余批次。")

    _save_json(OUT_JSON, snap)

    # 历史快照：同日覆盖
    hist = []
    if os.path.exists(OUT_HIST):
        with open(OUT_HIST, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    h = json.loads(line)
                except Exception:  # noqa: BLE001
                    continue
                if h.get('date') != snap['asof']:
                    hist.append(h)
    hist.append({
        'date': snap['asof'],
        'value_wan': snap['kpi']['value_wan'],
        'net_in_wan': snap['kpi']['net_in_wan'],
        'pnl_wan': snap['kpi']['pnl_wan'],
    })
    hist.sort(key=lambda x: x['date'])
    with open(OUT_HIST, 'w', encoding='utf-8') as f:
        for h in hist:
            f.write(json.dumps(h, ensure_ascii=False) + '\n')

    if not args.no_html:
        from portfolio.live_page import render  # noqa: E402
        html = render(snap)
        os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
        with open(OUT_HTML, 'w', encoding='utf-8') as f:
            f.write(html)

    k = snap['kpi']
    print(f"[live2] {snap['asof']} 市值 {k['value_wan']:.2f} 万 · 累计投入 {k['net_in_wan']:.2f} 万 · "
          f"盈亏 {k['pnl_wan']:+.2f} 万 ({k['pnl_pct']:+.2f}%) · "
          f"XIRR {k['xirr_pct'] if k['xirr_pct'] is not None else '—'}% · "
          f"达成 {k['progress_pct']}%")
    print(f"[live2] 模式 {snap['mode']} · 订单 {len(snap['rebalance']['orders'])} 条 · "
          f"告警 {len(snap['warnings'])} 条")
    return 0


if __name__ == '__main__':
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ('utf-8', 'utf8'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.exit(main())
