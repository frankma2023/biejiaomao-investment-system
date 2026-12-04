# -*- coding: utf-8 -*-
"""基金 vs 微盘400 的归因：beta、捕获率、成本敏感性。"""
import io
import json
import math
import sqlite3

import akshare as ak
import numpy as np
import pandas as pd

ROOT = r'D:\hanako\investment-system'
DB = ROOT + r'\data\lixinger.db'
CODES = [('320016', '诺安多策略A'), ('165531', '中信保诚多策略A'),
         ('001917', '招商量化精选A'), ('005457', '景顺长城量化小盘A'),
         ('000006', '西部利得量化成长A')]
START = '2016-01-04'

con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row


def series_index(kind, code):
    rows = con.execute(
        "SELECT date, point FROM microcap_index_daily WHERE index_type=? AND date>=? ORDER BY date",
        (kind, START)).fetchall()
    return pd.Series({r['date']: r['point'] for r in rows}, dtype=float)


def series_idx_kline(code):
    rows = con.execute(
        "SELECT date, close FROM index_daily_kline WHERE stock_code=? AND kline_type='normal' AND date>=? ORDER BY date",
        (code, START)).fetchall()
    return pd.Series({r['date']: r['close'] for r in rows if r['close']}, dtype=float)


i400 = series_index('400', None)
i100 = series_index('100', None)
c2000 = series_idx_kline('932000')
hs300 = series_idx_kline('000300')
print('index rows', len(i400), len(i100), len(c2000), len(hs300))
print('400 last', i400.index[-1], i400.iloc[-1])

# 当前读数
peak = i400.cummax()
dd = i400 / peak - 1.0
cur_dd = dd.iloc[-1]
pctile = float((dd <= cur_dd).mean() * 100)
peak_date = dd.idxmin() if False else i400.idxmax()
print('400 peak', peak.iloc[-1], i400.idxmax(), 'dd', round(cur_dd * 100, 2), 'pctile', round(pctile, 1))

# 基金净值
funds = {}
for code, name in CODES:
    try:
        df = ak.fund_open_fund_info_em(symbol=code, indicator='累计净值走势').dropna()
        df.columns = ['date', 'nav']
        df['date'] = pd.to_datetime(df['date']).dt.strftime('%Y-%m-%d')
        s = df.set_index('date')['nav'].astype(float)
        funds[code] = (name, s)
        print(code, name, len(s), s.index[0], s.index[-1], round(s.iloc[-1] / s.iloc[0], 4))
    except Exception as e:
        print('FAIL', code, type(e).__name__, e)

out = {'asof': str(i400.index[-1]), 'current': {'point': float(i400.iloc[-1]), 'peak': float(peak.iloc[-1]),
                                                'peak_date': str(i400.idxmax()), 'dd': cur_dd * 100,
                                                'dd_pctile': pctile},
       'funds': {}}

# 归因（日收益，三因子：400 / 2000 / 300）
def daily_ret(s):
    return s.pct_change().dropna()


r400 = daily_ret(i400)
r2000 = daily_ret(c2000)
r300 = daily_ret(hs300)

for code, (name, nav) in funds.items():
    rf = daily_ret(nav)
    df = pd.concat([rf.rename('f'), r400.rename('m'), r2000.rename('s'), r300.rename('b')], axis=1,
                   join='inner').dropna()
    if len(df) < 250:
        continue
    # 单因子 400
    X = np.column_stack([np.ones(len(df)), df['m'].values])
    y = df['f'].values
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    ss_res = float((resid ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot
    # 三因子
    X3 = np.column_stack([np.ones(len(df)), df['m'].values, df['s'].values, df['b'].values])
    b3, *_ = np.linalg.lstsq(X3, y, rcond=None)
    resid3 = y - X3 @ b3
    ss_res3 = float((resid3 ** 2).sum())
    r2_3 = 1 - ss_res3 / ss_tot
    alpha_ann = float(beta[0]) * 243 * 100
    alpha3_ann = float(b3[0]) * 243 * 100
    # 月度上下行捕获
    mf = nav.resample('ME').last().pct_change().dropna() if False else None
    # 用日收益按月聚合
    tmp = pd.concat([nav.rename('f'), i400.rename('m')], axis=1, join='inner').dropna()
    mon = tmp.groupby(pd.to_datetime(tmp.index).to_period('M')).agg(lambda x: x.iloc[-1] / x.iloc[0] - 1)
    up = mon[mon['m'] > 0]
    dn = mon[mon['m'] < 0]
    up_cap = float(up['f'].mean() / up['m'].mean()) if len(up) else None
    dn_cap = float(dn['f'].mean() / dn['m'].mean()) if len(dn) else None
    rec = {
        'name': name,
        'n': int(len(df)),
        'beta400': float(beta[1]), 'r2_400': float(r2), 'alpha_ann_vs400': alpha_ann,
        'beta400_3f': float(b3[1]), 'beta2000_3f': float(b3[2]), 'beta300_3f': float(b3[3]),
        'r2_3f': float(r2_3), 'alpha_ann_3f': alpha3_ann,
        'months': int(len(mon)), 'up_months': int(len(up)), 'dn_months': int(len(dn)),
        'up_capture': up_cap, 'dn_capture': dn_cap,
        'mult': float(nav.iloc[-1] / nav.iloc[0]),
        'idx_mult': float(i400.iloc[-1] / i400.iloc[0]),
        'years': (pd.to_datetime(nav.index[-1]) - pd.to_datetime(nav.index[0])).days / 365.25,
    }
    iw = i400.reindex(df.index).dropna()
    fw = nav.reindex(df.index).dropna()
    idx_win = float(iw.iloc[-1] / iw.iloc[0])
    f_win = float(fw.iloc[-1] / fw.iloc[0])
    rec['idx_mult_win'] = idx_win
    rec['mult_win'] = f_win
    rec['ratio'] = f_win / idx_win * 100
    out['funds'][code] = rec
    print(code, name, 'b400=%.2f r2=%.2f a=%.1f%% | b400=%.2f b2000=%.2f b300=%.2f r2=%.3f a3=%.1f%% | up=%.2f dn=%.2f' % (
        rec['beta400'], rec['r2_400'], rec['alpha_ann_vs400'],
        rec['beta400_3f'], rec['beta2000_3f'], rec['beta300_3f'], rec['r2_3f'], rec['alpha_ann_3f'],
        rec['up_capture'], rec['dn_capture']))

# 成本敏感性：年换手 × 单边成本
turn = {'daily': 705.0, 'monthly': 37.0}
cost = {}
for k, t in turn.items():
    cost[k] = {str(c): round(t * c / 100, 2) for c in (0.2, 0.3, 0.5, 1.0)}
out['cost'] = {'turnover_pct': turn, 'drag_pp': cost}
print('cost', json.dumps(cost, ensure_ascii=False))

# 微盘400 的容量：单只日均成交额中位数（最近 20 日）
amt = con.execute(
    "SELECT stock_code, AVG(amount) a FROM daily_kline WHERE date>=? GROUP BY stock_code", ('2026-11-01',)).fetchall()
print('sample amount rows', len(amt))

io.open(ROOT + r'\docs\report\微盘股指数研究报告\data\fund_attrib.json', 'w', encoding='utf-8').write(
    json.dumps(out, ensure_ascii=False, indent=1))
print('saved')
