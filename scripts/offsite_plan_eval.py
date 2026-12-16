# -*- coding: utf-8 -*-
"""场外 220 万方案 —— 证据层。

读 config/portfolio/offsite_220w.yaml，写 evidence/offsite-plan-2026q4.json：
  1. 标的样本期统计
  2. 推荐方案与对照方案（日频、月初权重、月末再平衡、扣费）
  3. 滚动 10 年窗口：方案 vs 中证红利
  4. 十年路径：月度块自助法（块长 6，1000 条）
  5. 前瞻收益三要素拆分

用法：python scripts/offsite_plan_eval.py
"""
import hashlib
import io
import json
import os
import sqlite3
import sys

import numpy as np
import pandas as pd
import yaml

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
DB = os.path.join(PROJECT, 'data', 'lixinger.db')
CFG = os.path.join(PROJECT, 'config', 'portfolio', 'offsite_220w.yaml')
OUT = os.path.join(PROJECT, 'evidence', 'offsite-plan-2026q4.json')
END = '2026-12-15'
W_MAIN = '2017-03-15'
# 长窗口起点受 930914（港股通高股息）全收益序列起点 2014-11-14 限制
W_LONG = '2014-12-01'
BOND_CONST = 0.035
CASH_RATE = 0.015
DAYS = 252

COLS = ['980092', '931468', '000922', '930914', 'bond', '000510', 'gold']


def load_series(conn):
    codes = ['000922', '980092', '931468', '930914', '000510']
    q = ("SELECT date, stock_code, close FROM index_full_return_daily "
         "WHERE stock_code IN (%s) ORDER BY date" % ','.join('?' * len(codes)))
    df = pd.read_sql(q, conn, params=codes)
    df['date'] = pd.to_datetime(df['date'])
    out = {c: df[df['stock_code'] == c].set_index('date')['close'].astype(float) for c in codes}
    gold = pd.read_sql("SELECT date, close FROM gold_daily WHERE source='sge' ORDER BY date", conn)
    gold['date'] = pd.to_datetime(gold['date'])
    out['gold'] = gold.set_index('date')['close'].astype(float)
    nav = json.load(io.open(os.path.join(PROJECT, 'data', 'portfolio', 'nav_hist_cum.json'), encoding='utf-8'))['004042']
    out['bond'] = pd.Series(nav['nav'], index=pd.to_datetime(nav['date'])).sort_index().astype(float)
    return out


def daily_rets(ser, start, end, bond_const=None):
    idx = pd.DatetimeIndex(sorted(set().union(*[set(s.index) for s in ser.values()])))
    idx = idx[(idx >= pd.Timestamp(start)) & (idx <= pd.Timestamp(end))]
    r = {}
    for k, s in ser.items():
        r[k] = s.reindex(idx).ffill().pct_change().fillna(0.0)
    out = pd.DataFrame(r, index=idx)
    if bond_const is not None:
        out['bond'] = bond_const / DAYS
    return out


def plan_path(r, w, fee, start, end):
    """月初按目标权重持有，月末重置。返回日频净值。"""
    cols = [c for c in w if c != 'cash']
    sub = r.loc[start:end, cols].copy()
    for c in cols:
        sub[c] = sub[c] - fee.get(c, 0.0) / DAYS
    sub = sub.fillna(0.0)
    wser = pd.Series({c: w[c] for c in cols})
    cash_w = w.get('cash', 0.0)
    out = []
    nav = 1.0
    for per, g in sub.groupby(sub.index.to_period('M')):
        ret = (g * wser).sum(axis=1) + cash_w * (CASH_RATE / DAYS)
        seg = (1 + ret).cumprod()
        nav = nav * float(seg.iloc[-1])
        vals = nav / float(seg.iloc[-1]) * seg
        out.append(vals)
    return pd.concat(out).sort_index()


def stats(nav):
    years = (nav.index[-1] - nav.index[0]).days / 365.25
    cagr = float(nav.iloc[-1] ** (1 / years) - 1)
    mdd = float((nav / nav.cummax() - 1).min())
    rets = nav.pct_change().dropna()
    vol = float(rets.std() * np.sqrt(DAYS)) if len(rets) > 2 else 0.0
    rets_m = nav.resample('ME').last().pct_change().dropna()
    share_up = float((rets_m > 0).mean()) if len(rets_m) else None
    return dict(cagr=cagr, mdd=mdd, vol=vol, years=years, share_up=share_up,
                terminal=float(nav.iloc[-1]))


def _scale_equity(w, target):
    """把组合的权益总权重缩到 target，差额转入债券。"""
    eq_keys = ['980092', '000922', '930914', '000510']
    e = sum(w.get(k, 0.0) for k in eq_keys)
    if e <= 0:
        return dict(w)
    f = target / e
    out = dict(w)
    for k in eq_keys:
        out[k] = w.get(k, 0.0) * f
    out['bond'] = out.get('bond', 0.0) + (e - target)
    return out


def main():
    conn = sqlite3.connect(DB)
    ser = load_series(conn)
    cfg = yaml.safe_load(io.open(CFG, encoding='utf-8'))

    w, fee = {}, {}
    for t in cfg['targets']:
        key = t['series']
        wt = t['weight'] / 100.0
        f = t.get('fee', 0.0) / 100.0
        if key == 'fixed_plus':
            w['bond'] = w.get('bond', 0.0) + wt * 0.90
            w['000510'] = w.get('000510', 0.0) + wt * 0.10
            fee['bond'] = fee.get('bond', 0.0) + f * 0.90
            fee['000510'] = fee.get('000510', 0.0) + 0.002
        elif key == 'cash':
            w['cash'] = w.get('cash', 0.0) + wt
        else:
            w[key] = w.get(key, 0.0) + wt
            fee[key] = fee.get(key, 0.0) + f
    tot = sum(w.values())
    w = {k: v / tot for k, v in w.items()}
    base_wan = float(cfg['meta'].get('total_now_wan') or cfg['meta'].get('total_wan') or 200)

    r_main = daily_rets(ser, W_MAIN, END)

    plans = {
        'new': dict(w),
        'new_nogold': None,  # 长窗口用：黄金折现金
        'bench_div': {'000922': 1.0},
        'bench_6040': {'000922': .60, 'bond': .40},
        'all_cash': {'cash': 1.0},
    }
    plans['w50'] = _scale_equity(plans['new'], 0.50)
    plans['w65'] = _scale_equity(plans['new'], 0.65)
    ng = {k: v for k, v in w.items() if k != 'gold'}
    ng['cash'] = ng.get('cash', 0.0) + w.get('gold', 0.0)
    plans['new_nogold'] = ng

    results = {}
    for name, ww in plans.items():
        nav = plan_path(r_main, ww, fee, W_MAIN, END)
        st = stats(nav)
        results[name] = st

    # 长窗口（不含黄金，债券用 3.5% 常数）
    r_long = daily_rets({k: v for k, v in ser.items() if k != 'gold'}, W_LONG, END, bond_const=BOND_CONST)
    long_res = {}
    for name in ['new_nogold', 'bench_div', 'bench_6040']:
        nav = plan_path(r_long, plans[name], fee, W_LONG, END)
        st = stats(nav)
        st['terminal'] = float(nav.iloc[-1])
        long_res[name] = st

    # 滚动 10 年
    nav_new = plan_path(r_long, plans['new_nogold'], fee, W_LONG, END)
    nav_div = plan_path(r_long, {'000922': 1.0}, fee, W_LONG, END)
    roll = []
    for s0 in pd.date_range(W_LONG, '2016-12-01', freq='ME'):
        e0 = s0 + pd.DateOffset(years=10)
        a = nav_new[(nav_new.index >= s0) & (nav_new.index <= e0)]
        b = nav_div[(nav_div.index >= s0) & (nav_div.index <= e0)]
        if len(a) < 500 or len(b) < 500:
            continue
        ra = float((a.iloc[-1] / a.iloc[0]) ** 0.1 - 1)
        rb = float((b.iloc[-1] / b.iloc[0]) ** 0.1 - 1)
        roll.append(dict(start=str(s0.date()), end=str(e0.date()), new=ra, div=rb))

    # 十年路径：月度块自助
    m = plan_path(r_main, plans['new'], fee, W_MAIN, END).resample('ME').last().pct_change().dropna()
    arr = m.values
    n = len(arr)
    rng = np.random.default_rng(20261216)
    block, paths, horizon = 6, 1000, 120
    terms, mdds = [], []
    fan_years = {y: [] for y in range(1, 11)}
    for _ in range(paths):
        idx = []
        while len(idx) < horizon:
            st = int(rng.integers(0, n - block + 1))
            idx.extend(range(st, st + block))
        rr = arr[idx[:horizon]]
        navp = np.cumprod(1 + rr)
        peak = np.maximum.accumulate(navp)
        terms.append(navp[-1])
        mdds.append(float((navp / peak - 1).min()))
        for y in range(1, 11):
            fan_years[y].append(float(navp[y * 12 - 1]))
    terms = np.array(terms)
    mdds = np.array(mdds)

    fan = {}
    for y in range(1, 11):
        a = np.array(fan_years[y])
        fan[str(y)] = {'p5': float(np.percentile(a, 5) * base_wan), 'p50': float(np.percentile(a, 50) * base_wan),
                       'p95': float(np.percentile(a, 95) * base_wan)}

    # 净值曲线（月频，用于报告图）
    nav_paths = {}
    for nm in ['new', 'bench_div', 'bench_6040']:
        nv = plan_path(r_main, plans[nm], fee, W_MAIN, END).resample('ME').last()
        nv = nv / nv.iloc[0]
        nav_paths[nm] = {'dates': [str(d.date()) for d in nv.index],
                         'values': [round(float(v), 6) for v in nv.values]}

    # 估值与前瞻
    vals = {}
    for code in ['000922', '931468', '930955', 'H30269', '930914']:
        d = pd.read_sql(
            "SELECT date, pe_ttm, pb, dyr FROM index_fundamental_daily WHERE stock_code=? ORDER BY date",
            conn, params=(code,))
        if d.empty:
            continue
        d['date'] = pd.to_datetime(d['date'])
        last = d.iloc[-1]
        sub = d[d['date'] >= '2016-01-01'].dropna(subset=['pe_ttm'])
        vals[code] = {
            'date': str(last['date'].date()),
            'pe': float(last['pe_ttm']) if last['pe_ttm'] is not None else None,
            'pb': float(last['pb']) if last['pb'] is not None else None,
            'dyr': float(last['dyr']) if last['dyr'] is not None else None,
            'pe_med': float(sub['pe_ttm'].median()),
            'pe_pct': float((sub['pe_ttm'] < last['pe_ttm']).mean() * 100) if last['pe_ttm'] else None,
            'dyr_med': float(sub['dyr'].median()),
            'dyr_pct': float((sub['dyr'] < last['dyr']).mean() * 100) if last['dyr'] else None,
            'n': int(len(sub)),
        }

    # 前瞻：股息率 + 盈利增速 + 估值回归（十年摊薄）
    vcsv = pd.read_csv(os.path.join(PROJECT, 'data', 'analysis', 'fcf980092', 'valuation_monthly.csv'))
    vcsv = vcsv.dropna(subset=['pe'])
    vcsv['date'] = pd.to_datetime(vcsv['date'])
    vals['980092'] = {
        'date': str(vcsv['date'].iloc[-1].date()),
        'pe': float(vcsv['pe'].iloc[-1]),
        'pb': float(vcsv['pb'].iloc[-1]),
        'dyr': float(vcsv['dyr'].iloc[-1]),
        'pe_med': float(vcsv['pe'].median()),
        'pe_pct': float((vcsv['pe'] < vcsv['pe'].iloc[-1]).mean() * 100),
        'dyr_med': float(vcsv['dyr'].median()),
        'dyr_pct': float((vcsv['dyr'] < vcsv['dyr'].iloc[-1]).mean() * 100),
        'n': int(len(vcsv)),
        'source': '自建十年序列（scripts/build_fcf_index_history.py）',
    }
    d = pd.read_sql("SELECT date, pe_ttm, dyr FROM index_fundamental_daily WHERE stock_code='000510' ORDER BY date", conn)
    if not d.empty:
        d['date'] = pd.to_datetime(d['date'])
        sub = d.dropna(subset=['pe_ttm'])
        vals['000510'] = {
            'date': str(d['date'].iloc[-1].date()),
            'pe': float(d['pe_ttm'].iloc[-1]),
            'pe_med': float(sub['pe_ttm'].median()),
            'pe_pct': float((sub['pe_ttm'] < d['pe_ttm'].iloc[-1]).mean() * 100),
            'dyr': float(d['dyr'].iloc[-1]),
            'n': int(len(sub)),
        }

    g_lo, g_hi = 0.03, 0.045
    def scen(v, g):
        pe, med, dyr = v['pe'], v['pe_med'], v['dyr']
        revert = (med / pe) ** 0.1 - 1 if pe and med else 0.0
        return {'none': dyr + g, 'median': dyr + g + revert}

    fwd = {}
    for code in ['980092', '931468', '000922', '000510', '930914']:
        v = vals.get(code)
        if not v:
            continue
        fwd[code] = {
            'g3': scen(v, g_lo), 'g45': scen(v, g_hi),
            'pe': v['pe'], 'pe_med': v['pe_med'], 'dyr': v['dyr'],
        }
    # 组合前瞻（权重已含固收+ 拆解）
    def port_fwd(g_key, sc):
        tot = 0.0
        for k, r in fwd.items():
            tot += w.get(k, 0.0) * r[g_key][sc]
        return tot + w.get('bond', 0) * 0.025 + w.get('gold', 0) * 0.0 + w.get('cash', 0) * CASH_RATE

    fwd_port = {
        'g3_none': port_fwd('g3', 'none'), 'g3_median': port_fwd('g3', 'median'),
        'g45_none': port_fwd('g45', 'none'), 'g45_median': port_fwd('g45', 'median'),
    }

    # 单标的历史统计
    idx_stats = {}
    for k in ['980092', '931468', '000922', '930914', '000510', 'gold', 'bond']:
        if k not in r_main.columns:
            continue
        nv = (1 + (r_main[k] - fee.get(k, 0.0) / DAYS)).cumprod()
        idx_stats[k] = stats(nv)
    idx_long = {}
    for k in ['980092', '931468', '000922', '930914', '000510', 'bond']:
        if k not in r_long.columns:
            continue
        nv = (1 + (r_long[k] - fee.get(k, 0.0) / DAYS)).cumprod()
        idx_long[k] = stats(nv)

    # 历史 EPS 增速（价值口径：指数点位 / PE）
    eps = {}
    for code in ['000922', '931468', '000510', '930914']:
        f_ = pd.read_sql(
            "SELECT date, pe_ttm FROM index_fundamental_daily WHERE stock_code=? ORDER BY date",
            conn, params=(code,))
        k_ = pd.read_sql(
            "SELECT date, close FROM index_daily_kline WHERE stock_code=? AND kline_type='normal' ORDER BY date",
            conn, params=(code,))
        if f_.empty or k_.empty:
            continue
        f_['date'] = pd.to_datetime(f_['date'])
        k_['date'] = pd.to_datetime(k_['date'])
        m_ = f_.merge(k_, on='date').dropna()
        m_ = m_[m_['pe_ttm'] > 0]
        if len(m_) < 200:
            continue
        e_ = m_['close'] / m_['pe_ttm']
        yrs = (m_['date'].iloc[-1] - m_['date'].iloc[0]).days / 365.25
        eps[code] = {'eps_cagr': float((e_.iloc[-1] / e_.iloc[0]) ** (1 / yrs) - 1),
                     'years': float(yrs), 'n': int(len(m_)),
                     'start': str(m_['date'].iloc[0].date()), 'end': str(m_['date'].iloc[-1].date())}
    # 980092 用自建估值
    k_ = pd.read_sql(
        "SELECT date, close FROM index_daily_kline WHERE stock_code='980092' AND kline_type='normal' ORDER BY date", conn)
    k_['date'] = pd.to_datetime(k_['date'])
    mm = vcsv.merge(k_, on='date').dropna(subset=['pe', 'close'])
    e_ = mm['close'] / mm['pe']
    yrs = (mm['date'].iloc[-1] - mm['date'].iloc[0]).days / 365.25
    eps['980092'] = {'eps_cagr': float((e_.iloc[-1] / e_.iloc[0]) ** (1 / yrs) - 1),
                     'years': float(yrs), 'n': int(len(mm)),
                     'start': str(mm['date'].iloc[0].date()), 'end': str(mm['date'].iloc[-1].date())}

    # 终值分布直方图（按路径范围自适应，每格 25 万）
    tv = terms * base_wan
    lo_, hi_ = float(np.floor(tv.min() / 25) * 25), float(np.ceil(tv.max() / 25) * 25)
    hist_bins = np.arange(lo_, hi_ + 25, 25)
    counts, edges = np.histogram(tv, bins=hist_bins)

    summary = {
        'asof': END,
        'base_wan': base_wan,
        'weights': {k: round(v * 100, 2) for k, v in w.items()},
        'fee_annual': {k: round(v * 100, 3) for k, v in fee.items()},
        'main': {'window': [W_MAIN, END], 'results': results},
        'long': {'window': [W_LONG, END], 'results': long_res, 'note': '黄金按现金处理；债券用 3.5% 常数'},
        'rolling10': roll,
        'rolling10_win_rate': (sum(1 for x in roll if x['new'] >= x['div']) / len(roll)) if roll else None,
        'mc': {
            'paths': paths, 'horizon_months': horizon, 'block': block,
            'terminal_wan': {k: float(np.percentile(terms, q) * base_wan) for k, q in
                             [('p5', 5), ('p25', 25), ('p50', 50), ('p75', 75), ('p95', 95)]},
            'cagr_p50': float(np.median(terms) ** (1 / 10) - 1),
            'prob_loss': float((terms < 1).mean()),
            'mdd_p50': float(np.median(mdds)),
            'mdd_p5': float(np.percentile(mdds, 5)),
        },
        'valuation': vals,
        'idx_stats': idx_stats,
        'idx_long': idx_long,
        'forward': fwd,
        'fwd_port': fwd_port,
        'eps_growth': eps,
        'hist': {'edges': [float(x) for x in edges], 'counts': [int(x) for x in counts]},
        'fan': fan,
        'nav_paths': nav_paths,
        'snapshot_sha': hashlib.sha1(json.dumps(cfg, ensure_ascii=False).encode('utf-8')).hexdigest()[:16],
    }
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(summary, ensure_ascii=False, indent=2))

    print('weights', summary['weights'])
    for k, v in results.items():
        print('%-12s cagr %6.2f%% mdd %7.2f%% vol %5.2f%% term %.3f' % (
            k, v['cagr'] * 100, v['mdd'] * 100, v['vol'] * 100, v['terminal']))
    print('-- long --')
    for k, v in long_res.items():
        print('%-12s cagr %6.2f%% mdd %7.2f%% vol %5.2f%%' % (k, v['cagr'] * 100, v['mdd'] * 100, v['vol'] * 100))
    print('rolling n', len(roll), 'win', summary['rolling10_win_rate'])
    print('mc', json.dumps(summary['mc'], ensure_ascii=False))
    print('val', json.dumps(vals, ensure_ascii=False))


if __name__ == '__main__':
    main()
