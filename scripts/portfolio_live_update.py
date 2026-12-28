# -*- coding: utf-8 -*-
"""实盘组合：抓净值 / 分红 / 费率 → 算快照 → 写 live.json 与 live.html。

用法：
  python scripts/portfolio_live_update.py            # 抓数据并重算
  python scripts/portfolio_live_update.py --no-fetch # 只用缓存重算
  python scripts/portfolio_live_update.py --no-html
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime

import yaml

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_DIR, 'src')
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from portfolio.live_engine import build_snapshot, resolve_funds  # noqa: E402

CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'offsite_320w.yaml')
FIXED_CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'fixed_plus.yaml')
TRADES_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'live_trades.yaml')
CASHFLOWS_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'live_cashflows.yaml')
TARGET_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live_target.json')
NAV_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live_nav.json')
DIV_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live_div.json')
FEE_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live_fee.json')
OUT_JSON = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live.json')
OUT_HIST = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live_history.jsonl')
OUT_HTML = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'live.html')
DB_PATH = os.path.join(PROJECT_DIR, 'data', 'lixinger.db')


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


# ── 抓取 ────────────────────────────────────────────────
def fetch_nav(codes, cache):
    """取基金单位净值。成功覆盖该基金，失败保留旧缓存。"""
    try:
        import akshare as ak
    except Exception as e:  # noqa: BLE001
        print('[WARN] akshare 不可用:', e)
        return cache
    for code in codes:
        try:
            df = ak.fund_open_fund_info_em(symbol=code, indicator='单位净值走势')
            if df is not None and len(df):
                cache[code] = {
                    'date': [str(x)[:10] for x in df['净值日期']],
                    'nav': [round(float(x), 4) for x in df['单位净值']],
                }
        except Exception as e:  # noqa: BLE001
            print(f'[WARN] 取净值失败 {code}: {type(e).__name__} {e}')
    return cache


def _parse_per10(val):
    m = re.search(r'([0-9]+(?:\.[0-9]+)?)', str(val))
    return float(m.group(1)) if m else 0.0


def fetch_div(codes, cache):
    try:
        import akshare as ak
    except Exception as e:  # noqa: BLE001
        print('[WARN] akshare 不可用:', e)
        return cache
    for code in codes:
        try:
            df = ak.fund_open_fund_info_em(symbol=code, indicator='分红送配详情')
            if df is None or not len(df):
                cache[code] = []
                continue
            rows = []
            for _, r in df.iterrows():
                ex = str(r.get('除息日') or '')[:10]
                if not ex or ex == 'nan':
                    continue
                rows.append({
                    'ex_date': ex,
                    'reg_date': str(r.get('权益登记日') or '')[:10],
                    'pay_date': str(r.get('分红发放日') or '')[:10],
                    'per10': _parse_per10(r.get('每10份分红')),
                })
            rows.sort(key=lambda x: x['ex_date'])
            cache[code] = rows
        except Exception as e:  # noqa: BLE001
            print(f'[WARN] 取分红失败 {code}: {type(e).__name__} {e}')
    return cache


def _max_wan(text):
    text = str(text)
    if text.strip() in ('---', 'nan', ''):
        return None
    nums = re.findall(r'([0-9]+(?:\.[0-9]+)?)\s*万元', text)
    if not nums:
        return None
    if '小于' in text:
        return float(nums[-1])
    if '大于等于' in text and '小于' not in text:
        return None
    return float(nums[-1])


def _max_days(text):
    text = str(text)
    if text.strip() in ('---', 'nan', ''):
        return None
    # 赎回费率表的段文本形如「大于等于7天，小于1年」。上限必须从「小于…」那一句取，
    # 不能取全文第一个「N 天」——否则会把下界 7 天当成上界（2026-12-27 修复）。
    m = re.search(r'小于(等于)?\s*([0-9]+(?:\.[0-9]+)?)\s*年', text)
    if m:
        n = int(round(float(m.group(2)) * 365))
        return n if m.group(1) else n - 1
    m = re.search(r'小于(等于)?\s*([0-9]+)\s*天', text)
    if m:
        n = int(m.group(2))
        return n if m.group(1) else n - 1
    if '大于等于' in text or '以上' in text:
        return None
    m = re.search(r'([0-9]+)\s*天', text)
    if not m:
        return None
    return int(m.group(1))


def _parse_rate(text):
    """返回 (rate, fixed_wan)。rate 为小数，如 0.001；fixed_wan 为万元。"""
    s = str(text)
    if '每笔' in s:
        m = re.search(r'([0-9]+(?:\.[0-9]+)?)\s*元', s)
        if m:
            return None, round(float(m.group(1)) / 10000.0, 4)
        return None, None
    parts = [p.strip() for p in s.split('|')]
    cell = parts[-1]
    m = re.search(r'([0-9]+(?:\.[0-9]+)?)\s*%', cell)
    if not m:
        return None, None
    return round(float(m.group(1)) / 100.0, 6), None


def fetch_fee(codes, cache):
    try:
        import requests
        import pandas as pd
        from bs4 import BeautifulSoup
        from io import StringIO
    except Exception as e:  # noqa: BLE001
        print('[WARN] 费率解析依赖不可用:', e)
        return cache
    today = date.today().isoformat()
    for code in codes:
        try:
            r = requests.get(f'https://fundf10.eastmoney.com/jjfl_{code}.html', timeout=20)
            r.encoding = 'utf-8'
            soup = BeautifulSoup(r.text, features='html.parser')
            tables = {}
            for h in soup.find_all(name='h4', class_='t'):
                title = re.sub(r'\s+', ' ', h.get_text(strip=True))
                nt = h.find_next('table')
                if nt is None:
                    continue
                try:
                    tables[title] = pd.read_html(StringIO(str(nt)))[0]
                except Exception:  # noqa: BLE001
                    pass

            buy = []
            dfb = tables.get('申购费率')
            if dfb is not None:
                for _, row in dfb.iterrows():
                    cells = [str(x) for x in list(row.values)]
                    if len(cells) < 2:
                        continue
                    mw = _max_wan(cells[0])
                    rate, fixed = _parse_rate(cells[-1])
                    if rate is None and fixed is None:
                        continue
                    t = {'max_wan': mw}
                    if fixed is not None:
                        t['fixed_wan'] = fixed
                    else:
                        t['rate'] = rate
                    buy.append(t)
            buy.sort(key=lambda t: (t['max_wan'] is None, t['max_wan'] or 0))

            redeem = []
            dfr = tables.get('赎回费率')
            if dfr is not None:
                for _, row in dfr.iterrows():
                    cells = [str(x) for x in list(row.values)]
                    if len(cells) < 2:
                        continue
                    md = _max_days(cells[0])
                    rate, _ = _parse_rate(cells[-1])
                    if rate is None:
                        continue
                    redeem.append({'max_days': md, 'rate': rate})
            redeem.sort(key=lambda t: (t['max_days'] is None, t['max_days'] or 0))

            if buy or redeem:
                cache[code] = {'buy': buy, 'redeem': redeem, 'asof': today,
                               'source': f'https://fundf10.eastmoney.com/jjfl_{code}.html'}
        except Exception as e:  # noqa: BLE001
            print(f'[WARN] 取费率失败 {code}: {type(e).__name__} {e}')
    return cache


# ── PE 分位 ─────────────────────────────────────────────
def load_pe(cfg):
    ph = cfg.get('phases') or {}
    idx = str(ph.get('pe_index') or '000922')
    start = str(ph.get('pe_start') or '2016-01-04')
    if not os.path.exists(DB_PATH):
        return None
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            'select date, pe_ttm from index_fundamental_daily '
            'where stock_code=? and date>=? and pe_ttm is not null order by date',
            (idx, start)).fetchall()
        conn.close()
    except Exception as e:  # noqa: BLE001
        print('[WARN] 读 PE 失败:', e)
        return None
    if not rows:
        return None
    last_date, last_pe = rows[-1]
    pct = sum(1 for _, v in rows if v <= last_pe) / len(rows) * 100.0
    name = next((t.get('name') for t in (cfg.get('targets') or [])
                 if str(t.get('series')) == idx), f'指数 {idx}')
    return {'index': idx, 'name': name, 'date': str(last_date)[:10],
            'pct': round(pct, 2), 'n': len(rows),
            'pe': round(float(last_pe), 2), 'start': start}


# ── 主流程 ──────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-fetch', action='store_true', help='不抓取，只用缓存')
    ap.add_argument('--no-html', action='store_true')
    args = ap.parse_args()

    cfg = _load_yaml(CFG_PATH)
    fixed_cfg = _load_yaml(FIXED_CFG_PATH)
    trades = (_load_yaml(TRADES_PATH, {}) or {}).get('trades') or []
    cashflows = (_load_yaml(CASHFLOWS_PATH, {}) or {}).get('cashflows') or []

    funds, _, _ = resolve_funds(cfg, fixed_cfg)
    codes = []
    for f in funds:
        if f['code'] and f['code'] not in codes:
            codes.append(f['code'])
    cash_target = next((t for t in (cfg.get('targets') or [])
                        if t.get('id') == 'cash' or t.get('kind') == 'cash'), {})
    cash_code = str(cash_target.get('fund') or '')
    if cash_code and cash_code not in codes:
        codes.append(cash_code)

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

    pe = load_pe(cfg)
    tcfg = _load_json(TARGET_PATH, {})
    target_total = tcfg.get('total_wan') or (cfg.get('meta') or {}).get('total_now_wan') or 220.0

    snap = build_snapshot(cfg=cfg, fixed_cfg=fixed_cfg, trades=trades, cashflows=cashflows,
                          nav=nav, div=div, fee=fee, pe=pe, today=date.today(),
                          target_total=target_total)
    snap['updated'] = datetime.now().strftime('%Y-%m-%d %H:%M')
    # 页头显示方案口径（总投入），不显示权重基数（现值）
    meta = cfg.get('meta') or {}
    plan_total = meta.get('total_wan')
    if plan_total:
        snap['page_title'] = f'实盘组合 · {plan_total:g} 万'
        snap['page_sub'] = (f'场外 {plan_total:g} 万 · 数据 {snap["asof"]} · '
                            f'刷新 {snap["updated"]}')
        base_total = meta.get('total_now_wan')
        if base_total:
            snap['goal_text'] = (
                f'方案：{meta.get("name") or "—"}。总投入 {plan_total:g} 万；'
                f'目标金额按 {meta.get("asof") or snap["asof"]} 现值 {base_total:g} 万 × 目标权重计（ADR-0005）。')
        snap['target_total_note'] = f'按现值基数 {target_total:g} 万'
    snap['data_sources'] = {
        'nav_file': 'data/portfolio/live_nav.json',
        'div_file': 'data/portfolio/live_div.json',
        'fee_file': 'data/portfolio/live_fee.json',
        'fee_asof': next((v.get('asof') for v in fee.values() if isinstance(v, dict)), ''),
    }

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
    print(f"[live] {snap['asof']} 市值 {k['value_wan']:.2f} 万 · 累计投入 {k['net_in_wan']:.2f} 万 · "
          f"盈亏 {k['pnl_wan']:+.2f} 万 ({k['pnl_pct']:+.2f}%) · "
          f"XIRR {k['xirr_pct'] if k['xirr_pct'] is not None else '—'}% · "
          f"达成 {k['progress_pct']}%")
    print(f"[live] 模式 {snap['mode']} · 订单 {len(snap['rebalance']['orders'])} 条 · 告警 {len(snap['warnings'])} 条")
    return 0


if __name__ == '__main__':
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ('utf-8', 'utf8'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.exit(main())
