# -*- coding: utf-8 -*-
"""新浪 ETF 日线 → index_daily_kline（kline_type='normal'）

来源：akshare.fund_etf_hist_sina（新浪，不复权，日线）。
覆盖：config/index_style.yaml 的 categories.etf 全部代码。

2026-12-23 起替代 fetch_tdx_kline.py（通达信本地 .day 文件）：
  1. 通达信只在本机打开客户端并做盘后下载时才更新。2026-12-15 后本地 .day
     文件一直停在 12-15（mtime 12-15 22:54），日更第 4 步照旧读旧文件并报 OK。
  2. 通达信 ETF 的 .day 价格是 0.001 元单位（×1000），旧脚本按股票 ÷100 入库，
     21 只 ETF 的价格全部放大 10 倍，change 也差 100 倍。
     新浪 close 与通达信 ÷1000 一致（159934 2026-12-15：7.901 vs 79.01）。

用法：
    python scripts/fetch_etf_daily.py
    python scripts/fetch_etf_daily.py --codes 159934
"""
import argparse
import os
import sqlite3
import sys

import akshare as ak
import yaml

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'data', 'lixinger.db')
CFG = os.path.join(PROJECT, 'config', 'index_style.yaml')

UPSERT = """INSERT OR REPLACE INTO index_daily_kline
    (stock_code, date, kline_type, open, close, high, low, volume, amount, change)
    VALUES (?, ?, 'normal', ?, ?, ?, ?, ?, ?, ?)"""


def load_etf_codes():
    cfg = yaml.safe_load(open(CFG, encoding='utf-8'))
    out = {}
    for it in cfg.get('categories', {}).get('etf', []):
        if isinstance(it, dict) and it.get('code'):
            out[str(it['code']).zfill(6)] = it.get('name', '')
    return out


def sina_symbol(code):
    return ('sh' if code.startswith(('5', '6', '9')) else 'sz') + code


def fetch(code):
    """返回按日期升序的 (date, open, high, low, close, volume, amount)"""
    df = ak.fund_etf_hist_sina(symbol=sina_symbol(code))
    rows = []
    for _, r in df.iterrows():
        d = r['date']
        d = d.strftime('%Y-%m-%d') if hasattr(d, 'strftime') else str(d)[:10]
        rows.append((d, float(r['open']), float(r['high']), float(r['low']),
                     float(r['close']), float(r['volume']) if r['volume'] == r['volume'] else None,
                     float(r['amount']) if r['amount'] == r['amount'] else None))
    rows.sort()
    return rows


def save(con, code, rows):
    """全量 upsert 该 ETF（历史覆盖 TDX 的错量纲数据）。change 用小数（与理杏仁一致）。"""
    prev = None
    n = 0
    for d, o, h, l, c, v, amt in rows:
        chg = round(c / prev - 1, 6) if prev else None
        con.execute(UPSERT, (code, d, o, c, h, l, v, amt, chg))
        prev = c
        n += 1
    con.commit()
    return n


def prune(con, code, keep_dates):
    """删掉新浪没有、库里残留的幽灵行（如 510170 的 2022-07-08：通达信旧文件里有、成交量为 0）。"""
    db_dates = {r[0] for r in con.execute(
        "SELECT date FROM index_daily_kline WHERE stock_code=? AND kline_type='normal'", (code,))}
    extra = sorted(db_dates - set(keep_dates))
    if extra:
        con.executemany("DELETE FROM index_daily_kline WHERE stock_code=? AND kline_type='normal' AND date=?",
                        [(code, d) for d in extra])
        con.commit()
    return extra


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--codes', default='')
    args = ap.parse_args()

    etfs = load_etf_codes()
    codes = [c.strip() for c in args.codes.split(',') if c.strip()] or list(etfs)

    con = sqlite3.connect(DB, timeout=60)
    con.execute('PRAGMA journal_mode=WAL')
    latest_market = con.execute(
        "SELECT MAX(date) FROM index_daily_kline WHERE stock_code='000300' AND kline_type='normal'").fetchone()[0]

    ok = fail = 0
    last_dates = []
    for code in codes:
        try:
            rows = fetch(code)
        except Exception as e:  # noqa: BLE001
            fail += 1
            print('[FAIL] %s %s: %s' % (code, etfs.get(code, ''), type(e).__name__), flush=True)
            continue
        if not rows:
            fail += 1
            print('[FAIL] %s %s: 新浪返回空' % (code, etfs.get(code, '')), flush=True)
            continue
        n = save(con, code, rows)
        extra = prune(con, code, [r[0] for r in rows])
        ok += 1
        cnt, mn, mx = con.execute(
            "SELECT COUNT(*), MIN(date), MAX(date) FROM index_daily_kline WHERE stock_code=? AND kline_type='normal'",
            (code,)).fetchone()
        last_dates.append(mx)
        flag = '' if mx == latest_market else '  ⚠落后于 %s' % latest_market
        print('[OK] %s %s 抓取 %d 条，写入 %d 条，清幽灵行 %d；库内 %d 条 %s ~ %s%s'
              % (code, etfs.get(code, ''), len(rows), n, len(extra), cnt, mn, mx, flag), flush=True)

    con.close()
    if ok == 0 or fail > max(1, len(codes) // 5):
        print('[ERR] 失败 %d / %d 只' % (fail, len(codes)))
        return 1
    print('完成：%d 只成功，%d 只失败；最新到 %s' % (ok, fail, max(last_dates) if last_dates else '-'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
