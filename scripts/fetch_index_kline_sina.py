# -*- coding: utf-8 -*-
"""从新浪补拉指数日线到 index_daily_kline（K 线类型 normal）。

用途：理杏仁不定期停更部分指数（实测 399673 创业板50 停在 2026-04-16），
这些指数本地有历史但会逐渐过期。新浪 `stock_zh_index_daily` 覆盖完整。

用法：
    python scripts/fetch_index_kline_sina.py                 # 默认清单，增量为准
    python scripts/fetch_index_kline_sina.py --codes 399673
    python scripts/fetch_index_kline_sina.py --full          # 全量重写

注意：新浪返回的是**不复权**收盘，指数本身无复权问题，可直接入库。
"""
import argparse
import datetime as dt
import os
import sqlite3
import sys

import akshare as ak

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'data', 'lixinger.db')

# 理杏仁停更或未覆盖、但需要跟踪的指数（代码 -> 新浪 symbol）
# 399673 创业板50：理杏仁在 2026-04-16 之后不再更新，改用新浪续上。
DEFAULT_CODES = {
    '399673': 'sz399673',
    # 上证国债指数：股债再平衡的「债」腿基准（本地库无债券指数，理杏仁也不提供）
    '000012': 'sh000012',
}


def sina_symbol(code):
    if code in DEFAULT_CODES:
        return DEFAULT_CODES[code]
    if code.startswith(('000', '880', '999')):
        return 'sh' + code
    return 'sz' + code


def fetch(code):
    sym = sina_symbol(code)
    df = ak.stock_zh_index_daily(symbol=sym)
    rows = []
    for _, r in df.iterrows():
        d = r['date']
        d = d.strftime('%Y-%m-%d') if hasattr(d, 'strftime') else str(d)[:10]
        rows.append((d, float(r['open']), float(r['close']),
                     float(r['high']), float(r['low']), float(r['volume'])))
    rows.sort()
    return rows


def save(con, code, rows, full=False):
    last = con.execute("""SELECT MAX(date) FROM index_daily_kline
                          WHERE stock_code=? AND kline_type='normal'""", (code,)).fetchone()[0]
    prev_close = None
    if not full and last:
        prev = con.execute("""SELECT close FROM index_daily_kline
                              WHERE stock_code=? AND kline_type='normal'
                              ORDER BY date DESC LIMIT 1""", (code,)).fetchone()
        prev_close = prev[0] if prev else None
        rows = [r for r in rows if r[0] > last]
    n = 0
    for d, o, c, h, lo, v in rows:
        chg = None if not prev_close else round(c / prev_close - 1, 6)
        con.execute("""INSERT OR REPLACE INTO index_daily_kline
                       (stock_code, date, kline_type, open, close, high, low, volume, amount, change)
                       VALUES (?,?, 'normal', ?,?,?,?,?,?,?)""",
                    (code, d, o, c, h, lo, v, None, chg))
        prev_close = c
        n += 1
    con.commit()
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--codes', default='')
    ap.add_argument('--full', action='store_true')
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(',') if c.strip()] or list(DEFAULT_CODES)
    con = sqlite3.connect(DB)
    con.execute('PRAGMA journal_mode=WAL')
    for code in codes:
        try:
            rows = fetch(code)
        except Exception as e:  # noqa: BLE001
            print('[FAIL] %s %s: %s' % (code, type(e).__name__, str(e)[:100]))
            continue
        n = save(con, code, rows, full=args.full)
        mx = con.execute("""SELECT COUNT(*), MIN(date), MAX(date) FROM index_daily_kline
                            WHERE stock_code=? AND kline_type='normal'""", (code,)).fetchone()
        print('[OK] %s 抓取 %d 条，写入 %d 条；库内 %d 条 %s ~ %s'
              % (code, len(rows), n, mx[0], mx[1], mx[2]))
    con.close()
    return 0


if __name__ == '__main__':
    freeze = getattr(sys.modules['__main__'], '__file__', '')
    sys.exit(main())
