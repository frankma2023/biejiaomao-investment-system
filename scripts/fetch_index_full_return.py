# -*- coding: utf-8 -*-
"""
scripts/fetch_index_full_return.py — 红利指数全收益（total_return）拉取
=====================================================================
数据源：理杏仁 /index/candlestick type=total_return（全收益率点位）
实测 980092 全收益自 2012-12-31 起可得，首点 close=1000（基点）；此前注释误记为「2016 前无数据」
表：index_full_return_daily（stock_code=原指数代码，与价格指数 index_daily_kline 分表）

用法：
  python scripts/fetch_index_full_return.py            # 增量（各指数表内 MAX(date) 起）
  python scripts/fetch_index_full_return.py --lookback 5   # 增量 + 重拉最近 5 个交易日
  python scripts/fetch_index_full_return.py --full     # 全量（2012-12-31 起）

为什么需要 --lookback
--------------------
type=total_return 的发布晚于价格序列（2026-11 实测：11-20 夜里价格已有 380 个标的，
全收益 0 个；11-13 的行直到 11-17 才进库）。日更收盘后就跑，当天这根常常拿不到。
只从 MAX(date) 起拉，缺的那天要等下一次运行才补上，节假日前后会被拖很久。
--lookback N 把起点前移到「最近第 N 个交易日」，幂等重拉，代价很小（17 个标的）。
"""
import sys, os, io, sqlite3, argparse
from datetime import datetime

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from common import api_post

DB_PATH = os.path.join(os.path.dirname(SCRIPT_DIR), 'data', 'lixinger.db')

# 全收益指数池（理杏仁 total_return 支持的指数）
INDICES = [
    ('000922', '中证红利'),
    ('H30269', '红利低波'),
    ('930955', '红利低波100'),
    ('931468', '红利质量'),
    ('931052', '国信价值'),
    ('930914', '港股通高股息'),
    ('930839', '港股通高股息精选'),
    ('000015', '红利指数'),
    ('931848', '800红利低波'),
    ('980081', '价值100'),
    ('932305', '智选高股息'),
    ('980092', '国证自由现金流'),
    ('000510', '中证A500'),
    ('000300', '沪深300'),
    ('000905', '中证500'),
    ('000985', '中证全指'),
    ('399998', '中证煤炭'),
    ('399975', '证券公司'),
]

FULL_START = '2012-12-31'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--full', action='store_true', help='全量（2016 起），默认增量')
    ap.add_argument('--lookback', type=int, default=0, metavar='N',
                    help='增量时把起点前移到最近第 N 个交易日（幂等重拉，补供应侧延迟）。默认 0')
    args = ap.parse_args()

    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS index_full_return_daily (
        stock_code TEXT NOT NULL, date TEXT NOT NULL, close REAL,
        change_pct REAL, pe_ttm REAL,
        updated_at TEXT DEFAULT (datetime('now','localtime')),
        PRIMARY KEY (stock_code, date))""")

    # 最近第 N 个交易日（用 000922 的价格序列当交易日历；缺行时回退到日历日估算）
    lookback_date = None
    if args.lookback > 0:
        r = conn.execute("""
            SELECT MIN(date) d FROM (
                SELECT DISTINCT date FROM index_daily_kline
                WHERE stock_code='000922' AND kline_type='normal' AND date<=?
                ORDER BY date DESC LIMIT ?)
        """, (datetime.now().strftime('%Y-%m-%d'), args.lookback)).fetchone()
        lookback_date = r[0] if r and r[0] else None
        print(f'[INFO] --lookback {args.lookback} → 起点不晚于 {lookback_date}')

    for code, name in INDICES:
        if args.full:
            start = FULL_START
        else:
            r = conn.execute("SELECT MAX(date) FROM index_full_return_daily WHERE stock_code=?", (code,)).fetchone()
            start = r[0] if r and r[0] else FULL_START
            if lookback_date and lookback_date < start:
                start = lookback_date
        try:
            # 分 9 年窗口（理杏仁约束 ≤10 年；实测容忍但防御性分窗，与 fetch_shareholders_num 同款）
            from datetime import date as _d, timedelta as _td
            rows_all = []
            s = _d.fromisoformat(start)
            e = _d.fromisoformat(datetime.now().strftime('%Y-%m-%d'))
            cur = s
            while cur <= e:
                raw_end = _d(min(cur.year + 9, 2100), cur.month, cur.day)
                seg_end = min(e, raw_end - _td(days=1))
                if seg_end < cur:
                    seg_end = e
                data = api_post('/index/candlestick', {
                    'stockCode': code, 'type': 'total_return',
                    'startDate': cur.isoformat(), 'endDate': seg_end.isoformat(),
                })
                if data:
                    rows_all.extend(data)
                if seg_end >= e:
                    break
                cur = seg_end + _td(days=1)
            if not rows_all:
                print(f'[WARN] {code} {name}: 无数据')
                continue
            rows = [(code, d['date'][:10], d['close'], d.get('change'), None) for d in rows_all]
            conn.executemany(
                "INSERT OR REPLACE INTO index_full_return_daily (stock_code, date, close, change_pct, pe_ttm) VALUES (?,?,?,?,?)",
                rows)
            conn.commit()
            ds = sorted(r[1] for r in rows)
            print(f'[OK] {code} {name}: +{len(rows)} 条 ({ds[0]} ~ {ds[-1]})')
        except Exception as e:
            print(f'[FAIL] {code} {name}: {str(e)[:70]}')

    conn.close()
    print('完成')


if __name__ == '__main__':
    main()
