"""个股资金流向日更（东财 push2his，逐只取全历史后增量入库）。

数据源
------
https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get
  secid=<market>.<code>   market: 沪市 1，深市/北交所 0
  fields2=f51..f61 依次为：
     日期, 主力净流入, 小单净流入, 中单净流入, 大单净流入, 超大单净流入,
     主力净占比, 小单占比, 中单占比, 大单占比, 超大单占比
  金额单位：元；占比单位：%

注：另一条批量接口 push2.eastmoney.com/api/qt/clist/get（fid=f62）在本机
经常 RemoteDisconnected，因此改为逐只走 push2his，配重试。

落库
----
表 stock_fund_flow_daily（主键 stock_code + date），与 data/lixinger.db 同库。
幂等：INSERT OR REPLACE；重复跑同一天不会产生重复行。

用法
----
    python scripts/fetch_stock_fund_flow.py                     # 全池，只写近 5 个交易日
    python scripts/fetch_stock_fund_flow.py --days 250          # 全池，写近一年
    python scripts/fetch_stock_fund_flow.py --codes 002648,600309 --days 120
    python scripts/fetch_stock_fund_flow.py --all --workers 8
"""
from __future__ import annotations

import argparse
import random
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import requests

PROJECT = Path(__file__).resolve().parent.parent
DB = PROJECT / "data" / "lixinger.db"

API = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
UT = "fa5fd1943c7b386f172d6893dbfba10b"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"),
    "Referer": "https://quote.eastmoney.com/",
}

DDL = """
CREATE TABLE IF NOT EXISTS stock_fund_flow_daily (
    stock_code  TEXT NOT NULL,
    date        TEXT NOT NULL,
    main_net    REAL,   -- 主力净流入（元）
    main_pct    REAL,   -- 主力净占比（%）
    super_net   REAL,   -- 超大单净流入（元）
    super_pct   REAL,
    large_net   REAL,   -- 大单
    large_pct   REAL,
    medium_net  REAL,   -- 中单
    medium_pct  REAL,
    small_net   REAL,   -- 小单
    small_pct   REAL,
    source      TEXT DEFAULT 'eastmoney',
    fetched_at  TEXT,
    PRIMARY KEY (stock_code, date)
);
CREATE INDEX IF NOT EXISTS idx_sff_date ON stock_fund_flow_daily(date);
"""


def market_of(code: str) -> int:
    """沪市（6 开头）为 1，深市与北交所为 0。"""
    return 1 if code.startswith("6") else 0


def fetch_one(code: str, retries: int = 6, timeout: int = 15) -> list[list[str]] | None:
    """取一只股票的全部资金流历史。返回 klines 列表，失败返回 None。

    东财对高频请求会直接断连（RemoteDisconnected），不是 4xx。实测同一分钟内
    连续请求会整段失败、隔一段时间恢复，所以退避上限放到 30 秒。
    """
    params = {
        "lmt": 0,
        "klt": 101,
        "secid": f"{market_of(code)}.{code}",
        # ut 是东财的客户端标识，缺了会被直接断连（RemoteDisconnected），
        # 表现为 ConnectionError 而不是 4xx，容易误判成网络问题。
        "ut": UT,
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
    }
    last = None
    for i in range(retries):
        try:
            r = requests.get(API, params=params, timeout=timeout, headers=HEADERS)
            if r.status_code != 200:
                last = f"HTTP {r.status_code}"
                time.sleep(min(2 ** i, 30) + random.random())
                continue
            data = (r.json() or {}).get("data") or {}
            klines = data.get("klines") or []
            if not klines:
                return []
            return [row.split(",") for row in klines]
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            time.sleep(min(2 ** i, 30) + random.random())
    print(f"  [FAIL] {code}: {last}", flush=True)
    return None


def to_float(x: str) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def build_rows(code: str, klines: list[list[str]], cutoff: str) -> list[tuple]:
    rows = []
    now = datetime.now().isoformat(timespec="seconds")
    for k in klines:
        if len(k) < 11:
            continue
        date = k[0]
        if date < cutoff:
            continue
        rows.append((
            code, date,
            to_float(k[1]), to_float(k[6]),
            to_float(k[5]), to_float(k[10]),
            to_float(k[4]), to_float(k[9]),
            to_float(k[3]), to_float(k[8]),
            to_float(k[2]), to_float(k[7]),
            "eastmoney", now,
        ))
    return rows


def pool_codes(conn: sqlite3.Connection, lookback_days: int = 10) -> list[str]:
    cutoff = conn.execute("SELECT MAX(date) FROM daily_kline").fetchone()[0]
    codes = [r[0] for r in conn.execute(
        """SELECT DISTINCT stock_code FROM daily_kline
           WHERE date > date(?, ?) AND stock_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'
           ORDER BY stock_code""",
        (cutoff, f"-{lookback_days} day"),
    )]
    return codes


INSERT = """INSERT OR REPLACE INTO stock_fund_flow_daily
    (stock_code, date, main_net, main_pct, super_net, super_pct,
     large_net, large_pct, medium_net, medium_pct, small_net, small_pct,
     source, fetched_at)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""


def main() -> int:
    ap = argparse.ArgumentParser(description="个股资金流向日更")
    ap.add_argument("--codes", help="逗号分隔的 6 位代码；给了就不跑全池")
    ap.add_argument("--all", action="store_true", help="全池（默认行为）")
    ap.add_argument("--days", type=int, default=10, help="只写最近 N 个交易日（默认 10）")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="调试用：只跑前 N 只")
    args = ap.parse_args()

    conn = sqlite3.connect(DB)
    conn.executescript(DDL)
    conn.commit()

    if args.codes:
        codes = [c.strip() for c in args.codes.split(",") if c.strip()]
    else:
        codes = pool_codes(conn)
    if args.limit:
        codes = codes[: args.limit]

    max_date = conn.execute("SELECT MAX(date) FROM daily_kline").fetchone()[0]
    if not max_date:
        print("[FAIL] daily_kline 无数据，无法确定交易日", flush=True)
        return 2
    cutoff = conn.execute(
        "SELECT MIN(date) FROM (SELECT DISTINCT date FROM daily_kline "
        "WHERE date <= ? ORDER BY date DESC LIMIT ?)", (max_date, args.days),
    ).fetchone()[0]

    print(f"[INFO] 池 {len(codes):,} 只，写入窗口 {cutoff} ~ {max_date}，线程 {args.workers}",
          flush=True)

    # 预检：东财整段阻断时，逐只重试会把 30 分钟耗在重试上。先试 2 只再决定。
    probe_ok = False
    for code in codes[:2]:
        if fetch_one(code, retries=2) is not None:
            probe_ok = True
            break
    if not probe_ok:
        print("[FAIL] 预检失败：东财资金流接口当前不可达（整段断连）。"
              "历史可回补（lmt=0 返回全历史），稍后重跑即可，不丢数据。", flush=True)
        conn.close()
        return 3

    t0 = time.time()
    ok = empty = fail = 0
    total_rows = 0
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(fetch_one, code): code for code in codes}
        for fut in as_completed(futures):
            code = futures[fut]
            done += 1
            klines = fut.result()
            if klines is None:
                fail += 1
            elif not klines:
                empty += 1
            else:
                rows = build_rows(code, klines, cutoff)
                if rows:
                    conn.executemany(INSERT, rows)
                    total_rows += len(rows)
                    ok += 1
                else:
                    empty += 1
            if done % 200 == 0:
                conn.commit()
                rate = done / max(time.time() - t0, 1e-9)
                print(f"  {done:,}/{len(codes):,}  成功 {ok:,}  空 {empty:,}  失败 {fail:,}  "
                      f"行 {total_rows:,}  {rate:.1f} 只/秒", flush=True)
    conn.commit()

    # 当日覆盖率自检：与当天有 K 线的股票数对比
    have = conn.execute(
        "SELECT COUNT(DISTINCT stock_code) FROM stock_fund_flow_daily WHERE date=?",
        (max_date,),
    ).fetchone()[0]
    kline_n = conn.execute(
        "SELECT COUNT(DISTINCT stock_code) FROM daily_kline WHERE date=?", (max_date,)
    ).fetchone()[0]
    span = conn.execute(
        "SELECT MIN(date), MAX(date), COUNT(*) FROM stock_fund_flow_daily"
    ).fetchone()
    conn.close()

    print(f"[DONE] 成功 {ok:,} 只 / 失败 {fail:,} / 空 {empty:,}，写入 {total_rows:,} 行，"
          f"耗时 {time.time() - t0:.0f}s", flush=True)
    print(f"[CHECK] {max_date} 覆盖 {have:,}/{kline_n:,} "
          f"({have / max(kline_n, 1) * 100:.1f}%)；全表 {span[0]}~{span[1]} 共 {span[2]:,} 行",
          flush=True)

    if fail > len(codes) * 0.2:
        print(f"[FAIL] 失败率 {(fail / max(len(codes), 1) * 100):.1f}% 过高", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
