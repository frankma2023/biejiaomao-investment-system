# -*- coding: utf-8 -*-
"""主动基金 vs 微盘400：逐年收益对照、相关系数、1 元终值与「到手比例」。

用途：检验 14.2 的主动基金到底有没有在跟踪微盘，并把 15.2 的指数理论值折算成
可落地的量级。

输出 docs/report/微盘股指数研究报告/data/fund_vs_idx.json
   index_yearly : {年: 百分比}
   funds        : [{code,name,start,end,years,mult(1元终值),cagr,corr,
                    idx_mult,ratio,yearly:{年:[基金%,指数%]}}]

用法：python scripts/fetch_fund_vs_idx.py
"""
import io
import json
import os
import sqlite3
import sys

import akshare as ak

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(HERE, 'data', 'lixinger.db')
SNAP = os.path.join(HERE, 'docs', 'report', '微盘股指数研究报告', 'data', 'vehicles.json')
OUT = os.path.join(HERE, 'docs', 'report', '微盘股指数研究报告', 'data', 'fund_vs_idx.json')


def year_returns(series):
    """series=[(date, value)] → ({年: 百分比}, 末年部分年度也计入)"""
    by = {}
    for d, v in series:
        by.setdefault(d[:4], []).append(v)
    out, prev = {}, None
    for y in sorted(by):
        base = by[y][0] if prev is None else prev
        out[y] = (by[y][-1] / base - 1) * 100
        prev = by[y][-1]
    return out


def main():
    con = sqlite3.connect('file:%s?mode=ro' % DB.replace('\\', '/'), uri=True)
    idx = {d: p for d, p in con.execute(
        "SELECT date, point FROM microcap_index_daily WHERE index_type='400'")}
    if not idx:
        sys.exit('microcap_index_daily 无 400 序列')

    idx_by_year = {}
    for d in sorted(idx):
        idx_by_year.setdefault(d[:4], []).append((d, idx[d]))
    idx_yearly, prev = {}, None
    for y in sorted(idx_by_year):
        base = idx_by_year[y][0][1] if prev is None else prev
        idx_yearly[y] = (idx_by_year[y][-1][1] / base - 1) * 100
        prev = idx_by_year[y][-1][1]

    veh = json.load(io.open(SNAP, encoding='utf-8'))
    rows = []
    for f in veh.get('fund', []):
        code = f['code']
        name = f.get('fund_name') or f.get('name') or code
        try:
            df = ak.fund_open_fund_info_em(symbol=code, indicator='累计净值走势').dropna()
        except Exception as e:
            print('%s 抓取失败：%s' % (code, e))
            continue
        df.columns = ['date', 'cum']
        df['date'] = df['date'].astype(str)
        ser = sorted((r['date'], float(r['cum'])) for _, r in df.iterrows() if float(r['cum']) > 0)
        common = [(d, v) for d, v in ser if d in idx]
        if len(common) < 200:
            print('%s 共同交易日只有 %d，跳过' % (code, len(common)))
            continue
        d0, v0 = common[0]
        d1, v1 = common[-1]
        days = (int(d1[:4]) * 365 + int(d1[5:7]) * 30 + int(d1[8:10])) - \
               (int(d0[:4]) * 365 + int(d0[5:7]) * 30 + int(d0[8:10]))
        yrs = days / 365.25
        mult = v1 / v0
        cagr = (mult ** (1 / yrs) - 1) * 100
        fy = year_returns(common)
        ys = [y for y in fy if y in idx_yearly]
        xs, fv = [idx_yearly[y] for y in ys], [fy[y] for y in ys]
        n = len(xs)
        mx, my = sum(xs) / n, sum(fv) / n
        cov = sum((a - mx) * (b - my) for a, b in zip(xs, fv))
        vx = sum((a - mx) ** 2 for a in xs)
        vy = sum((b - my) ** 2 for b in fv)
        corr = cov / (vx ** 0.5 * vy ** 0.5) if vx and vy else 0.0
        imult = idx[d1] / idx[d0]
        rows.append({
            'code': code, 'name': name, 'start': d0, 'end': d1,
            'years': round(yrs, 2), 'mult': round(mult, 3), 'cagr': round(cagr, 2),
            'corr': round(corr, 3), 'idx_mult': round(imult, 3),
            'idx_cagr': round((imult ** (1 / yrs) - 1) * 100, 2),
            'ratio': round(mult / imult, 3),
            'yearly': {y: [round(fy[y], 2), round(idx_yearly[y], 2)] for y in ys},
        })
        print('%-7s %-20s %s~%s %6.2f 年 1元 %.3f 指数 %.3f 到手 %.0f%% 相关 %.2f' % (
            code, name[:20], d0, d1, yrs, mult, imult, mult / imult * 100, corr))

    json.dump({'generated_from': 'scripts/fetch_fund_vs_idx.py',
               'index_yearly': {y: round(v, 2) for y, v in sorted(idx_yearly.items())},
               'funds': rows},
              io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('-> %s（%d 只）' % (OUT, len(rows)))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    main()
