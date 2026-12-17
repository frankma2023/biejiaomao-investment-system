# -*- coding: utf-8 -*-
"""scripts/fetch_spclhcp.py — 标普中国A股大盘红利低波50指数（SPCLLHCP）日线

数据源：南方基金「红利温度计」接口（唯一可用的免费日线源）
    POST https://wap.southernfund.com/nffund/nfEStationNewWechat/OC065
    body: type=5&index_code=SPCLLHCP.SPI&function=OC065&pn=bonusThermometer/Index
    请求带 reqtoken（页面 JS 生成），故用 Playwright 打开页面并点击「全部」，
    从 response 的 historyTemperature 取 index_num 与 trade_date。

口径：
  - index_num 是**价格指数点位**（不含股息），不是全收益 SPCLLHCT。
  - 返回区间受源站限制：type=5「全部」自 2020-01-02 起。
  - 该接口对 index_code=SPCLLHCT.SPI 返回 0 行，全收益序列暂无可用源。

表：index_daily_kline（stock_code='SPCLLHCP', kline_type='normal'）
    只写 close；open/high/low 同 close，volume/amount 为空。
    change 记为小数（c/prev-1），与 fetch_index_kline_sina.py 一致。

用法：
    python scripts/fetch_spclhcp.py            # 增量（按 MAX(date) 续）
    python scripts/fetch_spclhcp.py --full     # 全量重写
"""
import argparse
import json
import os
import sqlite3
import sys
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'data', 'lixinger.db')
PAGE = 'https://wap.southernfund.com/new/#/micro/bonusThermometer/index'
CODE = 'SPCLLHCP'


def fetch_rows():
    """返回 [(date, close)]，按日期升序。"""
    from playwright.sync_api import sync_playwright

    captured = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/124.0 Safari/537.36')
        pg = ctx.new_page()

        def on_resp(r):
            if 'OC065' in r.url:
                try:
                    captured.append(json.loads(r.text()))
                except Exception:  # noqa: BLE001
                    pass
        pg.on('response', on_resp)
        pg.goto(PAGE, timeout=90000, wait_until='domcontentloaded')
        pg.wait_for_timeout(5000)
        # 点「全部」（type=5）。点不到就退回默认的近5年。
        pg.evaluate("""() => {
            for (const el of document.querySelectorAll('*')) {
                if (el.children.length === 0 && el.textContent.trim() === '全部') { el.click(); }
            }
        }""")
        for _ in range(40):
            pg.wait_for_timeout(500)
            if any(len(j.get('historyTemperature') or []) > 1300 for j in captured):
                break
        pg.wait_for_timeout(1500)
        b.close()

    best = []
    for j in captured:
        h = j.get('historyTemperature') or []
        if len(h) > len(best):
            best = h
    rows = []
    for h in best:
        d = str(h.get('trade_date') or '')
        v = h.get('index_num')
        if len(d) == 8 and v not in (None, ''):
            rows.append((d[:4] + '-' + d[4:6] + '-' + d[6:8], float(v)))
    rows.sort()
    return rows


def save(con, rows, full=False):
    last = con.execute("""SELECT MAX(date) FROM index_daily_kline
                          WHERE stock_code=? AND kline_type='normal'""", (CODE,)).fetchone()[0]
    prev_close = None
    if not full and last:
        prev = con.execute("""SELECT close FROM index_daily_kline
                              WHERE stock_code=? AND kline_type='normal'
                              ORDER BY date DESC LIMIT 1""", (CODE,)).fetchone()
        prev_close = prev[0] if prev else None
        rows = [r for r in rows if r[0] > last]
    elif last:
        # 全量重写时，首日的前收盘取库内最早一条之前没有，留空
        prev_close = None
    n = 0
    for d, c in rows:
        chg = None if prev_close in (None, 0) else round(c / prev_close - 1, 6)
        con.execute("""INSERT OR REPLACE INTO index_daily_kline
                       (stock_code, date, kline_type, open, close, high, low, volume, amount, change)
                       VALUES (?,?,'normal',?,?,?,?,?,?,?)""",
                    (CODE, d, c, c, c, c, None, None, chg))
        prev_close = c
        n += 1
    con.commit()
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--full', action='store_true')
    args = ap.parse_args()
    rows = fetch_rows()
    if not rows:
        print('[FAIL] 未取到 SPCLLHCP 数据（源站改版或接口不可用）')
        return 2
    con = sqlite3.connect(DB)
    con.execute('PRAGMA journal_mode=WAL')
    n = save(con, rows, full=args.full)
    mx = con.execute("""SELECT COUNT(*), MIN(date), MAX(date) FROM index_daily_kline
                        WHERE stock_code=? AND kline_type='normal'""", (CODE,)).fetchone()
    print('[OK] %s 抓取 %d 条，写入 %d 条；库内 %d 条 %s ~ %s'
          % (CODE, len(rows), n, mx[0], mx[1], mx[2]))
    con.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
