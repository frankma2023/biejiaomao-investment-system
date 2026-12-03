# -*- coding: utf-8 -*-
"""补齐 vehicles.json 的「成立以来」业绩与同期指数对标。

数据来源：
  基金 —— akshare fund_open_fund_info_em(symbol=code, indicator='累计净值走势')
  指数 —— 本地库 microcap_index_daily（自建 400 微盘）与 index_daily_kline（中证2000）

用法：
  python scripts/fetch_fund_since.py                # 更新 vehicles.json 里的 since 字段
  python scripts/fetch_fund_since.py --dry-run      # 只打印，不写文件

说明：成立以来用累计净值现算，首个净值日归一。累计净值已含分红再投，属税前毛口径。
自建 400 微盘序列自 2016-01-04 起，成立更早的基金只能取这段交集。
"""
import argparse
import io
import json
import os
import sqlite3
import sys

import akshare as ak

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(HERE, 'docs', 'report', '微盘股指数研究报告', 'data', 'vehicles.json')
DB = os.path.join(HERE, 'data', 'lixinger.db')


def fund_series(code):
    df = ak.fund_open_fund_info_em(symbol=code, indicator='累计净值走势').dropna()
    df.columns = ['date', 'cum']
    df['date'] = df['date'].astype(str)
    df = df[df['cum'] > 0].sort_values('date')
    return [(r['date'], float(r['cum'])) for _, r in df.iterrows()]


def perf(rows):
    if len(rows) < 30:
        return None
    d0, v0 = rows[0]
    d1, v1 = rows[-1]
    days = (int(d1[:4]) * 365 + int(d1[5:7]) * 30 + int(d1[8:10])) - \
           (int(d0[:4]) * 365 + int(d0[5:7]) * 30 + int(d0[8:10]))
    years = days / 365.25
    if years <= 0:
        return None
    peak, mdd, mdd_d = v0, 0.0, None
    for d, v in rows:
        peak = max(peak, v)
        dd = v / peak - 1
        if dd < mdd:
            mdd, mdd_d = dd, d
    yr = {}
    for d, v in rows:
        yr[d[:4]] = v
    ks = sorted(yr)
    annual = {}
    for i, y in enumerate(ks):
        prev = yr[ks[i - 1]] if i > 0 else v0
        annual[y] = round((yr[y] / prev - 1) * 100, 2)
    return {'start': d0, 'end': d1, 'n': len(rows), 'years': round(years, 2),
            'tot': round((v1 / v0 - 1) * 100, 2),
            'cagr': round(((v1 / v0) ** (1 / years) - 1) * 100, 2),
            'mdd': round(mdd * 100, 2), 'mdd_date': mdd_d, 'annual': annual}


def index_series(rows, start, end):
    v = [(d, x) for d, x in rows if start <= d <= end and x]
    return perf(v) if len(v) >= 30 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    veh = json.load(io.open(SNAP, encoding='utf-8'))
    con = sqlite3.connect('file:%s?mode=ro' % DB.replace('\\', '/'), uri=True)
    m400 = [(r[0], r[1]) for r in con.execute(
        "SELECT date, point FROM microcap_index_daily WHERE index_type='400' ORDER BY date")]
    c2000 = [(r[0], r[1]) for r in con.execute(
        "SELECT date, close FROM index_daily_kline WHERE stock_code='932000' AND kline_type='normal' ORDER BY date")]

    updated = 0
    for f in veh.get('fund', []):
        code = f['code']
        try:
            rows = fund_series(code)
        except Exception as e:
            print('%s 抓取失败：%s: %s' % (code, type(e).__name__, e))
            continue
        s = perf(rows)
        if not s:
            print('%s 净值序列过短，跳过' % code)
            continue
        b4 = index_series(m400, s['start'], s['end'])
        b2 = index_series(c2000, s['start'], s['end'])
        s['bench_m400_cagr'] = b4['cagr'] if b4 else None
        s['bench_m400_tot'] = b4['tot'] if b4 else None
        s['bench_m400_from'] = b4['start'] if b4 else None
        s['bench_c2000_cagr'] = b2['cagr'] if b2 else None
        f['since'] = s
        updated += 1
        print('%-7s %s  %6.2f 年  累计 %+8.2f%%  年化 %+7.2f%%  回撤 %6.2f%%  同期指数 %s' % (
            code, s['start'], s['years'], s['tot'], s['cagr'], s['mdd'],
            ('%+.2f%%' % s['bench_m400_cagr']) if s['bench_m400_cagr'] is not None else '—'))

    veh.setdefault('source', {})['since'] = (
        'akshare fund_open_fund_info_em（累计净值走势）；指数对标取本地库 '
        'microcap_index_daily 与 index_daily_kline 同窗口')
    if args.dry_run:
        print('[dry-run] 更新 %d 只，不写文件' % updated)
    else:
        json.dump(veh, io.open(SNAP, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('-> %s（%d 只）' % (SNAP, updated))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    main()
