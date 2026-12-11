"""个股资金流向日更（东财，双通道）。

两条通道
--------
1. ``dc``（默认，轻量）
   ``https://datacenter-web.eastmoney.com/api/data/v1/get``
   ``reportName=RPT_DMSK_TS_STOCKNEW``，一次给**全市场当日**主力/超大单/大单净额。
   * 只保留最近一个交易日 —— 历史靠每天累积，不能回补旧日期（实测 12-09 查询返回空）。
   * 没有中单/小单，这两列写 NULL。
   * 全市场约 5,200 行、11 次请求、约 15 秒。

2. ``push2his``（重量，能回补历史）
   ``https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get``
   逐只 ``lmt=0`` 取全历史，五个资金档都有。
   * 必须带 ``ut`` 参数，缺了会被**直接断连**（RemoteDisconnected，不是 4xx）。
   * 高频请求会被整段封几分钟，且 quote 系域名（push2/push2his）比
     data/datacenter 域更容易被拦。
   * 5,600 只 × 1 请求，配 6 线程约 10~15 分钟。

落库
----
表 ``stock_fund_flow_daily``（主键 stock_code + date），与 ``data/lixinger.db`` 同库。
``source`` 列标明通道：``eastmoney_dc`` / ``eastmoney_push2his``。
幂等：INSERT OR REPLACE。后到的完整数据会覆盖先到的残缺行。

用法
----
    python scripts/fetch_stock_fund_flow.py                    # dc 通道，抓最近交易日
    python scripts/fetch_stock_fund_flow.py --codes 002648,600309
    python scripts/fetch_stock_fund_flow.py --source push2his --days 250   # 全池回补一年
    python scripts/fetch_stock_fund_flow.py --source push2his --codes 002648 --days 500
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

# 通道一：datacenter（全市场当日快照）
DC_API = "https://datacenter-web.eastmoney.com/api/data/v1/get"
# 通道二：push2his（逐只全历史）
API = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
UT = "fa5fd1943c7b386f172d6893dbfba10b"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Referer": "https://data.eastmoney.com/",
}

DDL = """
CREATE TABLE IF NOT EXISTS stock_fund_flow_daily (
    stock_code  TEXT NOT NULL,
    date        TEXT NOT NULL,
    main_net    REAL,   -- 主力净流入（元）= 超大单 + 大单
    main_pct    REAL,   -- 主力净占比（%），dc 通道取 RATIO×100
    super_net   REAL,   -- 超大单净流入（元）
    super_pct   REAL,
    large_net   REAL,   -- 大单
    large_pct   REAL,
    medium_net  REAL,   -- 中单（仅 push2his）
    medium_pct  REAL,
    small_net   REAL,   -- 小单（仅 push2his）
    small_pct   REAL,
    close       REAL,
    chg_pct     REAL,
    turnover    REAL,   -- 换手率（%）
    prime_cost  REAL,   -- 主力成本（dc 通道）
    source      TEXT,
    fetched_at  TEXT,
    PRIMARY KEY (stock_code, date)
);
CREATE INDEX IF NOT EXISTS idx_sff_date ON stock_fund_flow_daily(date);
"""

NEW_COLUMNS = {
    "close": "REAL", "chg_pct": "REAL", "turnover": "REAL",
    "prime_cost": "REAL", "source": "TEXT", "fetched_at": "TEXT",
}


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(DDL)
    have = {r[1] for r in conn.execute("PRAGMA table_info(stock_fund_flow_daily)")}
    for col, typ in NEW_COLUMNS.items():
        if col not in have:
            conn.execute(f"ALTER TABLE stock_fund_flow_daily ADD COLUMN {col} {typ}")
    conn.commit()


INSERT_COLS = ("stock_code", "date", "main_net", "main_pct", "super_net", "super_pct",
               "large_net", "large_pct", "medium_net", "medium_pct", "small_net",
               "small_pct", "close", "chg_pct", "turnover", "prime_cost",
               "source", "fetched_at")
INSERT = (f"INSERT OR REPLACE INTO stock_fund_flow_daily ({','.join(INSERT_COLS)}) "
          f"VALUES ({','.join('?' * len(INSERT_COLS))})")


# ---------------------------------------------------------------- 通道一：dc
def fetch_dc_day(date_hint: str | None, page_size: int = 500,
                 retries: int = 4) -> tuple[str | None, list[dict]]:
    """取一个交易日的全市场资金流快照。返回 (日期, 行列表)。"""
    flt = f"(TRADE_DATE='{date_hint}')" if date_hint else ""
    rows: list[dict] = []
    page = 1
    total_pages = 1
    day = date_hint
    while page <= total_pages:
        params = {
            "reportName": "RPT_DMSK_TS_STOCKNEW",
            "columns": "ALL",
            "pageNumber": page,
            "pageSize": page_size,
            "sortColumns": "PRIME_INFLOW",
            "sortTypes": -1,
            "filter": flt,
            "source": "WEB",
            "client": "WEB",
        }
        data = None
        for i in range(retries):
            try:
                r = requests.get(DC_API, params=params, timeout=20, headers=HEADERS)
                payload = r.json() or {}
                result = payload.get("result") or {}
                if not result.get("data"):
                    if page == 1:
                        print(f"[WARN] dc 通道无数据（filter={flt or '最新'}）："
                              f"{payload.get('message')}", flush=True)
                        return None, []
                    data = []
                    break
                data = result["data"]
                if page == 1:
                    total_pages = int(result.get("pages") or 1)
                break
            except Exception as exc:  # noqa: BLE001
                if i == retries - 1:
                    print(f"[FAIL] dc page{page}: {type(exc).__name__}: {exc}", flush=True)
                    return None, []
                time.sleep(min(2 ** i, 15) + random.random())
        if not data:
            break
        if day is None:
            day = data[0]["TRADE_DATE"][:10]
        rows.extend(data)
        page += 1
    return day, rows


def dc_row(item: dict, fetched_at: str) -> tuple:
    def f(key):
        v = item.get(key)
        return float(v) if isinstance(v, (int, float)) else None

    sup_in, sup_out = f("SUPERDEAL_INFLOW"), f("SUPERDEAL_OUTFLOW")
    big_in, big_out = f("BIGDEAL_INFLOW"), f("BIGDEAL_OUTFLOW")
    super_net = sup_in - sup_out if sup_in is not None and sup_out is not None else None
    large_net = big_in - big_out if big_in is not None and big_out is not None else None
    ratio = f("RATIO")
    return (
        item["SECURITY_CODE"], item["TRADE_DATE"][:10],
        f("PRIME_INFLOW"), ratio * 100 if ratio is not None else None,
        super_net, None,
        large_net, None,
        None, None,
        None, None,
        f("CLOSE_PRICE"), f("CHANGE_RATE"), f("TURNOVERRATE"), f("PRIME_COST"),
        "eastmoney_dc", fetched_at,
    )


def run_dc(conn: sqlite3.Connection, codes: list[str] | None, date_hint: str | None,
           limit: int = 0) -> int:
    t0 = time.time()
    day, items = fetch_dc_day(date_hint)
    if not items:
        return 3
    if codes:
        want = set(codes)
        items = [it for it in items if it["SECURITY_CODE"] in want]
    if limit:
        items = items[:limit]
    now = datetime.now().isoformat(timespec="seconds")
    conn.executemany(INSERT, [dc_row(it, now) for it in items])
    conn.commit()

    have = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM stock_fund_flow_daily "
                        "WHERE date=?", (day,)).fetchone()[0]
    kline_n = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM daily_kline "
                           "WHERE date=?", (day,)).fetchone()[0]
    print(f"[DONE] dc 通道：{day} 写入 {len(items):,} 行，耗时 {time.time() - t0:.0f}s；"
          f"表内当日覆盖 {have:,}/{kline_n:,}", flush=True)
    if not codes and kline_n and have < kline_n * 0.8:
        print(f"[FAIL] 覆盖率 {have / kline_n * 100:.1f}% < 80%", flush=True)
        return 1
    return 0


# ----------------------------------------------------------- 通道二：push2his
def market_of(code: str) -> int:
    """沪市（6 开头）为 1，深市与北交所为 0。"""
    return 1 if code.startswith("6") else 0


def fetch_one(code: str, retries: int = 6, timeout: int = 15) -> list[list[str]] | None:
    """取一只股票的全部资金流历史。失败返回 None。

    东财对高频请求会直接断连（RemoteDisconnected），不是 4xx。实测同一分钟内
    连续请求会整段失败、隔一段时间恢复，所以退避上限放到 30 秒。
    """
    params = {
        "lmt": 0,
        "klt": 101,
        "secid": f"{market_of(code)}.{code}",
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
        if len(k) < 11 or k[0] < cutoff:
            continue
        rows.append((
            code, k[0],
            to_float(k[1]), to_float(k[6]),
            to_float(k[5]), to_float(k[10]),
            to_float(k[4]), to_float(k[9]),
            to_float(k[3]), to_float(k[8]),
            to_float(k[2]), to_float(k[7]),
            None, None, None, None,
            "eastmoney_push2his", now,
        ))
    return rows


def pool_codes(conn: sqlite3.Connection, lookback_days: int = 10) -> list[str]:
    cutoff = conn.execute("SELECT MAX(date) FROM daily_kline").fetchone()[0]
    return [r[0] for r in conn.execute(
        """SELECT DISTINCT stock_code FROM daily_kline
           WHERE date > date(?, ?) AND stock_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'
           ORDER BY stock_code""",
        (cutoff, f"-{lookback_days} day"),
    )]


def run_push2his(conn: sqlite3.Connection, codes: list[str], days: int,
                 workers: int) -> int:
    max_date = conn.execute("SELECT MAX(date) FROM daily_kline").fetchone()[0]
    if not max_date:
        print("[FAIL] daily_kline 无数据，无法确定交易日", flush=True)
        return 2
    cutoff = conn.execute(
        "SELECT MIN(date) FROM (SELECT DISTINCT date FROM daily_kline "
        "WHERE date <= ? ORDER BY date DESC LIMIT ?)", (max_date, days),
    ).fetchone()[0]

    print(f"[INFO] push2his：池 {len(codes):,} 只，写入窗口 {cutoff} ~ {max_date}，"
          f"线程 {workers}", flush=True)

    probe_ok = False
    for code in codes[:2]:
        if fetch_one(code, retries=2) is not None:
            probe_ok = True
            break
    if not probe_ok:
        print("[FAIL] 预检失败：push2his 当前整段不可达。历史可回补，稍后重跑不丢数据；"
              "现在可用默认的 dc 通道先拿当日。", flush=True)
        return 3

    t0 = time.time()
    ok = empty = fail = total_rows = done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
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
                print(f"  {done:,}/{len(codes):,}  成功 {ok:,}  空 {empty:,}  "
                      f"失败 {fail:,}  行 {total_rows:,}  {rate:.1f} 只/秒", flush=True)
    conn.commit()
    print(f"[DONE] push2his：成功 {ok:,} / 失败 {fail:,} / 空 {empty:,}，"
          f"写入 {total_rows:,} 行，耗时 {time.time() - t0:.0f}s", flush=True)
    if fail > len(codes) * 0.2:
        print(f"[FAIL] 失败率 {fail / max(len(codes), 1) * 100:.1f}% 过高", flush=True)
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="个股资金流向日更")
    ap.add_argument("--source", choices=["auto", "dc", "push2his"], default="auto")
    ap.add_argument("--codes", help="逗号分隔的 6 位代码；给了就不跑全池")
    ap.add_argument("--all", action="store_true", help="全池（push2his 默认行为）")
    ap.add_argument("--days", type=int, default=10, help="push2his 只写最近 N 个交易日")
    ap.add_argument("--date", help="dc 通道指定交易日 YYYY-MM-DD（默认最新）")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="调试用：只跑前 N 只")
    args = ap.parse_args()

    conn = sqlite3.connect(DB)
    ensure_schema(conn)

    codes = [c.strip() for c in args.codes.split(",")] if args.codes else None
    if codes and args.limit:
        codes = codes[: args.limit]

    if args.source == "dc":
        return run_dc(conn, codes, args.date, args.limit)
    if args.source == "push2his":
        pool = codes or pool_codes(conn)
        return run_push2his(conn, pool, args.days, args.workers)

    # auto：先 dc（15 秒），不行再 push2his
    rc = run_dc(conn, codes, args.date, args.limit)
    if rc == 0:
        return 0
    print("[INFO] dc 通道失败，改走 push2his", flush=True)
    pool = codes or pool_codes(conn)
    return run_push2his(conn, pool, args.days, args.workers)


if __name__ == "__main__":
    sys.exit(main())
