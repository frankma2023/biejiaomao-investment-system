# -*- coding: utf-8 -*-
"""生成微盘股买点诊断数据：web/index-scan/microcap-advice.json

口径：
- 序列：自建微盘（microcap_index_daily），2016-01-04 起，前复权等权
- 回撤：锚定口径，波段最高点被突破即更新
- 分档前瞻：按天口径，每个交易日各算一次，持有 60/120/250 个交易日
- RSI：Wilder 平滑
- 估值：中证 2000（932000）以 index_fundamental_daily 为源，仅 2023-08-11 起
"""
import io
import json
import sqlite3

import pandas as pd

DB = 'data/lixinger.db'
OUT = 'web/index-scan/microcap-advice.json'


def rsi(vals, n):
    out = [None] * len(vals)
    up = down = 0.0
    for i in range(1, len(vals)):
        ch = vals[i] - vals[i - 1]
        up = (up * (n - 1) + max(ch, 0)) / n
        down = (down * (n - 1) + max(-ch, 0)) / n
        if i > n:
            out[i] = 100.0 if down == 0 else 100 - 100 / (1 + up / down)
    return out


def pctile(s, v):
    s = pd.Series(s).dropna()
    if not len(s) or v is None:
        return None
    return round(float((s <= v).mean() * 100), 1)


c = sqlite3.connect(DB)
out = {'generated_from': DB}

for t in ('400', '100'):
    d = pd.read_sql(f"SELECT date, point, pct_change, avg_mkt_cap FROM microcap_index_daily "
                    f"WHERE index_type='{t}' ORDER BY date", c)
    d['peak'] = d['point'].cummax()
    d['dd'] = (d['point'] / d['peak'] - 1) * 100
    for n in (6, 14, 20):
        d[f'rsi{n}'] = rsi(d['point'].tolist(), n)

    last = d.iloc[-1]
    pk = d.loc[d['point'].idxmax()]

    buckets = []
    for lo, hi, label in ((-100, -30, '−30% 以下'), (-30, -20, '−30~−20%'),
                          (-20, -10, '−20~−10%'), (-10, 0.001, '−10% 以内')):
        m = (d['dd'] > lo) & (d['dd'] <= hi)
        row = {'label': label, 'lo': lo, 'hi': hi, 'n': int(m.sum())}
        ok = False
        for h in (60, 120, 250):
            fwd = d['point'].shift(-h) / d['point'] - 1
            s = (fwd[m] * 100).dropna()
            if len(s) > 3:
                row[f'h{h}'] = {'mean': round(float(s.mean()), 2),
                                'win': round(float((s > 0).mean() * 100), 1),
                                'n': int(len(s))}
                ok = True
        if ok:
            buckets.append(row)

    # 图表序列：抽样到 <=900 点，保留末点
    step = max(1, len(d) // 900)
    ds = d.iloc[::step]
    if ds.index[-1] != d.index[-1]:
        ds = pd.concat([ds, d.iloc[[-1]]])

    out[t] = {
        'date': last['date'],
        'point': round(float(last['point']), 2),
        'pct_change': round(float(last['pct_change'] or 0), 2),
        'peak': round(float(pk['point']), 2),
        'peak_date': pk['date'],
        'dd': round(float(last['dd']), 2),
        'dd_pctile': pctile(d['dd'], last['dd']),
        'dd_dist': {str(k): round(float(v), 2) for k, v in
                    d['dd'].quantile([.1, .25, .5, .75, .9]).items()},
        'rsi': {str(n): {'v': round(float(last[f'rsi{n}']), 1),
                         'pctile': pctile(d[f'rsi{n}'], last[f'rsi{n}']),
                         'p90': round(float(d[f'rsi{n}'].quantile(.9)), 1),
                         'p10': round(float(d[f'rsi{n}'].quantile(.1)), 1)}
                for n in (6, 14, 20)},
        'buckets': buckets,
        'n_days': int(len(d)),
        'first': d['date'].iloc[0],
        'levels': {str(k): round(float(pk['point'] * (1 + k / 100)), 0)
                   for k in (-10, -20, -30, -45)},
        'series': {'date': ds['date'].tolist(),
                   'point': [round(float(x), 1) for x in ds['point']],
                   'dd': [round(float(x), 2) for x in ds['dd']],
                   'rsi20': [None if pd.isna(x) else round(float(x), 1) for x in ds['rsi20']]},
    }

# 估值：中证2000
v = pd.read_sql("SELECT date, pe_ttm, pb, dyr FROM index_fundamental_daily "
                "WHERE stock_code='932000' ORDER BY date", c)
if len(v):
    lv = v.iloc[-1]
    out['valuation'] = {
        'code': '932000', 'name': '中证2000',
        'date': lv['date'], 'first': v['date'].iloc[0], 'n': int(len(v)),
        'pe': round(float(lv['pe_ttm']), 2) if pd.notna(lv['pe_ttm']) else None,
        'pb': round(float(lv['pb']), 3) if pd.notna(lv['pb']) else None,
        'dyr': round(float(lv['dyr']) * 100, 2) if pd.notna(lv['dyr']) else None,
        'pe_pct': pctile(v['pe_ttm'], lv['pe_ttm']),
        'pb_pct': pctile(v['pb'], lv['pb']),
        'dyr_pct': pctile(v['dyr'], lv['dyr']),
        'pe_min': round(float(v['pe_ttm'].min()), 2),
        'pe_max': round(float(v['pe_ttm'].max()), 2),
        'pb_min': round(float(v['pb'].min()), 3),
        'pb_max': round(float(v['pb'].max()), 3),
    }

out['note'] = ('回撤为锚定口径；分档前瞻按天口径、每日各计一次；'
               '中证2000 估值自 2023-08-11 起，只能称「近三年分位」；'
               '微盘 PE 因成分亏损面大而失真，仅作披露。')
io.open(OUT, 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False, indent=1))
print('written', OUT)
for t in ('400', '100'):
    o = out[t]
    print(t, o['date'], o['point'], f"dd={o['dd']}%", 'peak', o['peak'], o['peak_date'],
          'rsi20', o['rsi']['20'], 'levels', o['levels'])
print('valuation', out.get('valuation'))
