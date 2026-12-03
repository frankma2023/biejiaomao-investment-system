# -*- coding: utf-8 -*-
"""微盘可投资载体：抓 ETF 与主动微盘基金的规模、费率、区间业绩。

输出 docs/report/微盘股指数研究报告/data/vehicles.json
用法：python scripts/fetch_micro_vehicles.py
数据源：天天基金排行（akshare fund_open_fund_rank_em）+ 基金档案页 fundf10（规模与费率）
       + ETF 日线（akshare fund_etf_hist_em）。东财实时表本轮多次断连，故不用它取规模。
"""
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime

import akshare as ak

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJECT, 'docs', 'report', '微盘股指数研究报告', 'data', 'vehicles.json')

ETF = {'159531': '中证2000ETF（南方）', '159532': '中证2000ETF（易方达）',
       '159552': '中证2000增强ETF（招商）', '563300': '中证2000ETF（华夏）'}
FUND = {'320016': '诺安多策略A', '165531': '中信保诚多策略A', '001917': '招商量化精选A',
        '005457': '景顺长城量化小盘A', '000006': '西部利得量化成长A'}


def num(x):
    try:
        v = float(x)
        return None if v != v else v
    except Exception:
        return None


def jbgk(code):
    """基金档案页：规模与费率。"""
    url = 'https://fundf10.eastmoney.com/jbgk_%s.html' % code
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        html = urllib.request.urlopen(req, timeout=12).read().decode('utf-8', 'ignore')
    except Exception:
        return {}
    out = {}
    m = re.search(r'管理费率</th><td[^>]*>\s*([0-9.]+%)', html)
    if m:
        out['fee_mgmt'] = m.group(1)
    m = re.search(r'托管费率</th><td[^>]*>\s*([0-9.]+%)', html)
    if m:
        out['fee_cust'] = m.group(1)
    m = re.search(r'资产规模</th><td[^>]*>\s*([0-9.]+)亿元', html)
    if m:
        out['scale_yi'] = float(m.group(1))
    m = re.search(r'基金全称</th><td[^>]*>([^<]{6,80})', html)
    if m:
        out['full_name'] = m.group(1).strip()
    m = re.search(r'跟踪标的</th><td[^>]*>([^<]{2,60})', html)
    if m:
        out['track'] = m.group(1).strip()
    return out


def etf_ret(code):
    """ETF 近 1 年涨幅（前复权日线）。"""
    try:
        df = ak.fund_etf_hist_em(symbol=code, period='daily',
                                 start_date='20200101', end_date='20261231', adjust='qfq')
    except Exception:
        return {}
    if df is None or df.empty:
        return {}
    df.columns = [str(c) for c in df.columns]
    close = [float(x) for x in df['收盘'].tolist() if x == x]
    dates = [str(x)[:10] for x in df['日期'].tolist()]
    if not close:
        return {}
    out = dict(listing=dates[0], days=len(close), last=round(close[-1], 3))
    for h, lab in ((243, 'd1y'), (486, 'd2y'), (729, 'd3y')):
        if len(close) > h:
            out[lab] = round((close[-1] / close[-1 - h] - 1) * 100, 2)
    return out


def etf_ret_db(code):
    """本地库兜底：index_daily_kline 里若已有该 ETF，用收盘价算区间收益。"""
    import sqlite3
    db = os.path.join(PROJECT, 'data', 'lixinger.db')
    try:
        con = sqlite3.connect(db)
        rows = con.execute(
            "SELECT date,close FROM index_daily_kline WHERE stock_code=? AND kline_type='normal' "
            "ORDER BY date", (code,)).fetchall()
        con.close()
    except Exception:
        return {}
    rows = [(d, float(c)) for d, c in rows if c]
    if not rows:
        return {}
    out = dict(listing=rows[0][0], days=len(rows), last=round(rows[-1][1], 3),
               src='local:index_daily_kline')
    close = [c for _, c in rows]
    for h, lab in ((243, 'd1y'), (486, 'd2y'), (729, 'd3y')):
        if len(close) > h:
            out[lab] = round((close[-1] / close[-1 - h] - 1) * 100, 2)
    return out


def main():
    out = dict(asof=datetime.now().strftime('%Y-%m-%d %H:%M'), source={}, etf=[], fund=[], notes=[])

    rank = None
    try:
        rank = ak.fund_open_fund_rank_em(symbol='全部')
        rank.columns = [str(c) for c in rank.columns]
        out['source']['fund'] = 'akshare fund_open_fund_rank_em（净值日期 %s）' % str(rank['日期'].iloc[0])
    except Exception as e:
        out['notes'].append('基金排行抓取失败：%s' % repr(e)[:80])

    out['source']['fees'] = 'fundf10.eastmoney.com/jbgk_<code>.html（规模与费率）'
    out['source']['etf'] = 'akshare fund_etf_hist_em（前复权）'

    for code, nm in ETF.items():
        item = dict(code=code, name=nm)
        item.update(jbgk(code))
        r = etf_ret(code)
        if not r:
            r = etf_ret_db(code)
        item.update(r)
        out['etf'].append(item)

    for code, nm in FUND.items():
        item = dict(code=code, name=nm)
        if rank is not None:
            row = rank[rank['基金代码'].astype(str) == code]
            if not row.empty:
                r = row.iloc[0]
                item.update(fund_name=str(r['基金简称']), d1y=num(r.get('近1年')),
                            d2y=num(r.get('近2年')), d3y=num(r.get('近3年')),
                            ytd=num(r.get('今年来')))
        item.update(jbgk(code))
        out['fund'].append(item)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False, indent=1))
    print('vehicles ->', OUT)
    print('etf', len(out['etf']), 'fund', len(out['fund']), 'notes', out['notes'])
    for it in out['etf'] + out['fund']:
        print(' ', it['code'], it.get('name'), it.get('scale_yi'), it.get('fee_mgmt'),
              it.get('fee_cust'), it.get('d1y'), it.get('d3y'), it.get('track'))


if __name__ == '__main__':
    main()
