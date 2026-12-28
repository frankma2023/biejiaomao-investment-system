#!/usr/bin/env python
"""Build data/index_registry.db from the local Lixinger index tables.

The registry is a *screening* database: it classifies every index that has a
name in stock_index, joins valuation/full-return coverage, and computes the
same 10-year/3-year valuation percentiles that the portfolio-designer skill
requires. It does not select a portfolio.

Run:
    python scripts/build_index_registry.py
    python scripts/build_index_registry.py --summary

Only reads data/lixinger.db. Writes data/index_registry.db and
data/index_registry.csv (both are runtime data, not committed).
"""
from __future__ import annotations

import argparse
import csv
import math
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC_DB = ROOT / "data" / "lixinger.db"
OUT_DB = ROOT / "data" / "index_registry.db"
OUT_CSV = ROOT / "data" / "index_registry.csv"
SCORE_VERSION = "registry-v2.1-2026-12-28"

# Publication date (or latest methodology revision effective date).
# Sources: csindex.com.cn index-detail pages, cnindex.com.cn revisions, and
# exchange / fund prospectuses. 980092 and 980081 use the effective date of
# their 2024 methodology revision (backfilled history before it is not real).
# H00922 is an alias of 000922 and inherits its date at query time.
PUBLISH_DATES = {
    "000015": "2005-01-04",   # 上证红利指数
    "000300": "2005-04-08",   # 沪深300
    "000905": "2007-01-15",   # 中证500
    "000922": "2008-05-26",   # 中证红利
    "000985": "2011-08-02",   # 中证全指
    "399006": "2010-06-01",   # 创业板指
    "399975": "2013-07-15",   # 中证全指证券公司
    "399998": "2015-02-13",   # 中证煤炭
    "H30269": "2013-12-19",   # 中证红利低波动
    "930914": "2016-11-25",   # 中证港股通高股息
    "930839": "2016-06-08",   # 中证港股通高股息精选
    "930955": "2017-05-26",   # 中证红利低波动100
    "931052": "2017-12-08",   # 中证国信价值
    "931468": "2020-05-21",   # 中证红利质量
    "931848": "2024-05-21",   # 中证800红利低波动
    "980081": "2024-10-29",   # 国证价值100，2024 年修订实施日
    "980092": "2024-08-15",   # 国证自由现金流，2024 年修订实施日
    "000510": "2024-09-23",   # 中证A500
    "000688": "2020-07-23",   # 科创50
    "932305": "2024-09-30",   # 中证智选高股息
}

# 用户特批的可投池（2026-12-28）：估值窗口不足 3 年，用户明确点名允许投资。
# 特批只改变「能不能投」，不补估值分：val_3y 仍按数据算（当前 0），估值分与
# 排序分仍是 NULL。估值数据满 750 天后 val_3y=1，自动转为正常评分。
USER_ADMITTED = {
    "000510": "中证A500",
    "931848": "中证800红利低波",
    "980081": "国证价值100",
    "980092": "国证自由现金流",
}
USER_ADMITTED_DATE = "2026-12-28"

# Names are present for 444 codes in stock_index. The 45 codes below appear
# only in index_fundamental_daily / index_full_return_daily; names were
# cross-checked against docs/product/*指数清单*.md and index studies.
NAME_OVERRIDES = {
    "000151": "上国红利",
    "000909": "300材料",
    "399809": "保险主题",
    "399965": "800地产",
    "399983": "地产等权",
    "399997": "中证白酒",
    "930604": "中国互联网30",
    "930709": "香港证券",
    "930746": "港中小企",
    "930792": "HK银行",
    "930794": "中美互联网",
    "930796": "全球中国互联网",
    "930839": "国证港股通高股息精选",
    "930903": "中证A股",
    "930910": "农牧渔",
    "930914": "国证港股通高股息",
    "930931": "港股通50",
    "930957": "港股通中国100",
    "930965": "HKC医药C",
    "931024": "港股通非银",
    "931025": "港股通地产",
    "931027": "港股通大消费",
    "931233": "港股通央企红利",
    "931239": "港股通汽车",
    "931250": "港股通创新药",
    "931371": "品牌消费100",
    "931454": "港股通消费",
    "931573": "HKC科技",
    "931574": "港股科技",
    "931637": "港股通互联网",
    "931722": "国新港股通央企红利",
    "931787": "港股创新药",
    "932069": "港股通医疗主题",
    "932152": "港股通成长策略",
    "932153": "港股通价值策略",
    "932450": "香港现金流",
    "932457": "港股通现金流",
    "932596": "港股通红利低波",
    "950161": "科创新药",
    "H11059": "工业有色",
    "H11136": "中国互联网",
    "H11140": "香港红利",
    "H11146": "港股通内地金融",
    "H30106": "H300金融服务",
    "H30533": "中国互联网50",
    "H00922": "中证红利全收益",
}

ALIASES = {"H00922": "000922"}

BROAD_NAMES = {
    "上证指数", "上证180", "上证380", "上证50", "上证中小", "上证中盘",
    "沪深300", "中证500", "中证1000", "中证2000", "中证A500", "中证A50",
    "中证A100", "中证800", "中证700", "中证200", "中证100", "中证全指",
    "中证A股", "深证成指", "深证100", "深证300", "深证50", "深证综指",
    "中小板指", "中小综指", "创业板指", "创业板50", "创业板200", "创业板大盘",
    "创业板小盘", "科创50", "科创100", "科创200", "科创综指", "北证50",
    "国证1000", "国证2000", "国证A50", "国证A指", "巨潮100", "巨潮大盘",
    "巨潮中盘", "巨潮小盘", "中创100", "中创400", "中创500", "中小300",
    "创业200", "创业大盘", "创业小盘", "深创100", "深证F60", "深证F120",
    "基本面50", "50基本", "500等权", "800等权", "等权90", "A股全指",
    "上海A股", "深圳A股", "创业板全指", "科创板全指", "A股非金融",
    "上海非金融A股", "中小板全指", "A股通50", "科创创业50", "沪港深300",
    "沪港深500", "沪港深F100", "港股通50", "港股通中国100", "港中小企",
    "50AH优选",
}

# Ordered: first match wins. The first groups are narrower styles; sector
# themes are only consulted after the style categories have been ruled out.
THEME_RULES = [
    ("医药医疗", ["医药", "医疗", "生科", "生物", "健康", "疫苗", "药", "医疗器械", "养老", "精准医"]),
    ("新能源", ["新能源", "光伏", "电池", "储能", "风电", "低碳", "碳中和", "环保", "绿色", "新能车", "电网"]),
    ("消费", ["消费", "食品", "饮料", "酒", "家电", "旅游", "酒店", "教育", "零售", "美容"]),
    ("金融地产", ["银行", "证券", "保险", "金融", "地产", "房地产"]),
    ("周期资源", ["有色", "稀土", "钢铁", "煤炭", "化工", "油气", "石油", "石化", "资源", "矿业", "材料", "建材"]),
    ("军工制造", ["军工", "国防", "航空", "航天", "机械", "高端制造", "装备", "工程机械", "船舶", "汽车", "智能车", "驾驶", "零部件"]),
    ("农业", ["农业", "畜牧", "养殖", "生猪", "粮食", "农牧渔"]),
    ("传媒", ["传媒", "游戏", "动漫", "影视", "娱乐", "体育"]),
    ("公用基建", ["公用", "电力", "基建", "高铁", "运输", "物流"]),
    ("科技", ["半导体", "芯片", "集成电路", "电子", "计算机", "软件", "人工智能", "AI", "算力", "云计算", "数据", "通信", "电信", "5G", "信创", "互联网", "科技", "机器人", "智能", "卫星", "北斗", "空天", "数字"]),
    ("国企央企", ["国企", "央企"]),
    ("区域", ["大湾区", "长三角", "一带一路", "自贸", "西部", "东北", "海南", "粤港澳"]),
    ("ESG", ["ESG", "责任", "可持续发展"]),
    ("产业链", ["上游", "中游", "下游", "周期", "非周"]),
]


def classify(code: str, name: str) -> tuple[str, str, str]:
    """Return (category, theme, reason)."""
    if code == "H50040" or name == "上红低波":
        return "红利", "", "manual: 上红低波 = 上证红利低波"
    if name == "绿色价值100":
        return "行业主题", "新能源", "manual: 绿色主题，不按'价值'风格"
    if name == "中证龙头":
        return "质量", "", "manual: 行业龙头质量组合"
    if name == "50基本":
        return "宽基", "", "manual: 上证50基本面加权"
    if "现金流" in name:
        return "现金流", "", "name contains 现金流"
    if "红利" in name or "股息" in name or name == "上国红利":
        return "红利", "", "name contains 红利/股息"
    if "质量" in name or "核心竞争力" in name:
        return "质量", "", "name contains 质量/核心竞争力"
    if "价值" in name:
        return "价值", "", "name contains 价值"
    if "成长" in name:
        return "成长", "", "name contains 成长"
    if "低波" in name or "SNLV" in name:
        return "低波", "", "name contains 低波/SNLV"
    if name in BROAD_NAMES:
        return "宽基", "", "explicit broad-index name list"
    for theme, words in THEME_RULES:
        if any(w in name for w in words):
            return "行业主题", theme, f"theme keyword: {theme}"
    return "行业主题", "其他主题", "default: non-style, non-broad"


def region_of(name: str) -> str:
    cues = ["港股通", "港股", "香港", "HKC", "沪港深", "SHS", "50AH", "港中小企",
            "中美互联网", "全球中国互联网", "中国互联网30", "中国互联网50",
            "中国互联网", "沪深港"]
    return "跨境" if any(c in name for c in cues) else "A股"


EVAL = {
    "红利": "cash_return",
    "价值": "cash_return",
    "现金流": "cash_return",
    "宽基": "broad",
    "成长": "growth",
    "质量": "quality",
    "低波": "low_vol",
    "行业主题": "sector",
}


def pct_rank(values: list[float], latest: float) -> float | None:
    """Percentile of latest among window; high = high raw value."""
    if latest is None or not values:
        return None
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 30:
        return None
    return float(((arr <= latest).sum() + 0.5 * (arr == latest).sum()) / len(arr) * 100.0)


def last_y10_map(con: sqlite3.Connection) -> tuple[list[str], list[float]]:
    rows = con.execute("SELECT date, y10 FROM bond_yield_daily WHERE y10 IS NOT NULL ORDER BY date").fetchall()
    return [r[0] for r in rows], [float(r[1]) for r in rows]


def y10_for(date: str, dates: list[str], values: list[float]) -> float | None:
    import bisect
    i = bisect.bisect_right(dates, date) - 1
    return values[i] if i >= 0 else None


def full_return_stats(con: sqlite3.Connection, publish_dates: dict[str, str] | None = None) -> dict[str, dict]:
    publish_dates = publish_dates or {}
    out: dict[str, dict] = {}
    for code, in con.execute("SELECT DISTINCT stock_code FROM index_full_return_daily"):
        rows = con.execute(
            "SELECT date, close FROM index_full_return_daily WHERE stock_code=? AND close IS NOT NULL ORDER BY date",
            (code,),
        ).fetchall()
        if len(rows) < 2:
            continue
        dates = [r[0] for r in rows]
        closes = np.asarray([float(r[1]) for r in rows], dtype=float)
        rets = closes[1:] / closes[:-1] - 1.0
        n = len(closes)
        cagr = (closes[-1] / closes[0]) ** (244.0 / (n - 1)) - 1.0 if closes[0] > 0 else None
        vol = float(np.std(rets, ddof=1) * math.sqrt(244)) if len(rets) > 1 else None
        peak = np.maximum.accumulate(closes)
        mdd = float((closes / peak - 1.0).min())
        pub = publish_dates.get(code)
        live_start = live_days = live_cagr = live_vol = live_mdd = None
        if pub:
            i0 = next((i for i, d in enumerate(dates) if d >= pub), None)
            if i0 is not None and len(dates) - i0 >= 2:
                lc = closes[i0:]
                lr = lc[1:] / lc[:-1] - 1.0
                live_start = dates[i0]
                live_days = len(lc)
                live_cagr = (lc[-1] / lc[0]) ** (244.0 / (len(lc) - 1)) - 1.0 if lc[0] > 0 else None
                live_vol = float(np.std(lr, ddof=1) * math.sqrt(244)) if len(lr) > 1 else None
                lpeak = np.maximum.accumulate(lc)
                live_mdd = float((lc / lpeak - 1.0).min())
        out[code] = {
            "start_date": dates[0], "end_date": dates[-1], "days": n,
            "cagr": cagr, "vol": vol, "max_drawdown": mdd,
            "publish_date": pub, "live_start": live_start, "live_days": live_days,
            "live_cagr": live_cagr, "live_vol": live_vol, "live_mdd": live_mdd,
        }
    return out


def build() -> dict:
    con = sqlite3.connect(f"file:{SRC_DB}?mode=ro", uri=True)
    cur = con.cursor()

    # One common as_of for every valuation score: the earliest of each
    # index's last fundamental date.  Rows after that date are ignored so
    # the ranking never compares 2026-12-25 with 2026-12-24.
    as_of = cur.execute(
        "SELECT MIN(m) FROM (SELECT MAX(date) m FROM index_fundamental_daily GROUP BY stock_code)"
    ).fetchone()[0]

    names = dict(cur.execute(
        "SELECT index_code, MIN(index_name) FROM stock_index GROUP BY index_code"
    ).fetchall())
    for code, name in NAME_OVERRIDES.items():
        names.setdefault(code, name)

    codes = set(names)
    codes.update(r[0] for r in cur.execute("SELECT DISTINCT stock_code FROM index_fundamental_daily"))
    codes.update(r[0] for r in cur.execute("SELECT DISTINCT stock_code FROM index_full_return_daily"))

    # coverage / latest valuation
    fund = {}
    for code, n, first, last, latest in cur.execute(
        """SELECT stock_code, COUNT(*), MIN(date), MAX(date), MAX(date)
           FROM index_fundamental_daily GROUP BY stock_code"""
    ):
        fund[code] = {"rows": n, "first": first, "last": last}
    latest = {}
    for row in cur.execute(
        """SELECT f.stock_code, f.date, f.pe_ttm, f.pb, f.dyr
           FROM index_fundamental_daily f
           JOIN (SELECT stock_code, MAX(date) d FROM index_fundamental_daily GROUP BY stock_code) m
             ON f.stock_code=m.stock_code AND f.date=m.d"""
    ):
        latest[row[0]] = row

    full = {}
    for code, n, first, last in cur.execute(
        "SELECT stock_code, COUNT(*), MIN(date), MAX(date) FROM index_full_return_daily GROUP BY stock_code"
    ):
        full[code] = {"rows": n, "first": first, "last": last}

    y10dates, y10vals = last_y10_map(con)

    # Build index rows and score rows.
    registry_rows = []
    score_rows = []
    for code in sorted(codes):
        name = names.get(code, f"未命名-{code}")
        category, theme, reason = classify(code, name)
        if code in ALIASES:
            reason = f"收益口径别名：{ALIASES[code]} 的全收益版本；排名时按 alias_of 去重"
        region = region_of(name)
        peer = f"{region}-{category}" + (f"-{theme}" if theme else "")
        eval_profile = EVAL.get(category, "unclassified")
        f = fund.get(code)
        fr = full.get(code)
        data_quality = (
            "full+valuation" if f and fr else "full_return_only" if fr else
            "valuation_only" if f else "name_only"
        )
        registry_rows.append({
            "index_code": code, "index_name": name, "aliases": ALIASES.get(code, ""),
            "alias_of": ALIASES.get(code, ""),
            "region": region, "category": category, "theme": theme,
            "peer_group": peer, "eval_profile": eval_profile,
            "category_reason": reason, "data_quality": data_quality,
            "first_full_date": fr["first"] if fr else None,
            "last_full_date": fr["last"] if fr else None,
            "full_days": fr["rows"] if fr else 0,
            "first_fund_date": f["first"] if f else None,
            "last_fund_date": f["last"] if f else None,
            "fund_days": f["rows"] if f else 0,
            "latest_fund_date": None, "latest_pe": None, "latest_pb": None, "latest_dyr": None,
            "publish_date": PUBLISH_DATES.get(code, PUBLISH_DATES.get(ALIASES.get(code, ""), None)),
            "return_years": round(fr["rows"] / 244.0, 1) if fr else 0.0,
            "valuation_years": round(f["rows"] / 244.0, 1) if f else 0.0,
            "core_eligible": int(bool(fr and fr["rows"] >= 2440 and code not in ALIASES)),
            "val_10y": 0, "val_3y": 0,
            "user_admitted": int(code in USER_ADMITTED),
            "user_admitted_date": USER_ADMITTED_DATE if code in USER_ADMITTED else None,
        })

        if not f:
            continue
        srows = cur.execute(
            "SELECT date, pe_ttm, pb, dyr FROM index_fundamental_daily WHERE stock_code=? AND date<=? ORDER BY date",
            (code, as_of),
        ).fetchall()
        if not srows:
            continue

        # set latest raw values
        last_date, last_pe, last_pb, last_dyr = srows[-1]
        registry_rows[-1].update({
            "latest_fund_date": last_date,
            "latest_pe": last_pe, "latest_pb": last_pb, "latest_dyr": last_dyr,
            "val_10y": int(len(srows) >= 2440), "val_3y": int(len(srows) >= 750),
        })

        def score_window(label: str, rows: list[tuple]) -> None:
            dates = [r[0] for r in rows]
            pe_vals = [float(r[1]) for r in rows if r[1] is not None and float(r[1]) > 0]
            pb_vals = [float(r[2]) for r in rows if r[2] is not None and float(r[2]) > 0]
            dyr_vals = [float(r[3]) for r in rows if r[3] is not None]
            d, pe, pb, dyr = rows[-1]
            y10 = y10_for(d, y10dates, y10vals)

            pe_pct = pct_rank(pe_vals, float(pe)) if pe is not None and float(pe) > 0 else None
            pb_pct = pct_rank(pb_vals, float(pb)) if pb is not None and float(pb) > 0 else None
            dyr_pct = pct_rank(dyr_vals, float(dyr)) if dyr is not None else None

            # Each historical observation must use its own 10Y bond yield;
            # using today's yield for the whole window would distort spread
            # percentiles.
            y_by_date = {r[0]: y10_for(r[0], y10dates, y10vals) for r in rows}
            spread_val = None
            spread_vals: list[float] = []
            for d0, p, _b, dy in rows:
                y0 = y_by_date[d0]
                if dy is not None and y0 is not None:
                    spread_vals.append(float(dy) * 100.0 - y0)
            if dyr is not None and y10 is not None:
                spread_val = float(dyr) * 100.0 - y10
            spread_pct = pct_rank(spread_vals, spread_val) if spread_val is not None else None

            ey_vals = []
            ey_spread_vals = []
            for d0, p, _b, _dy in rows:
                y0 = y_by_date[d0]
                if p is not None and float(p) > 0 and y0 is not None:
                    ey0 = 100.0 / float(p)
                    ey_vals.append(ey0)
                    ey_spread_vals.append(ey0 - y0)
            ey = 100.0 / float(pe) if pe is not None and float(pe) > 0 else None
            ey_spread = ey - y10 if ey is not None and y10 is not None else None
            ey_spread_pct = pct_rank(ey_spread_vals, ey_spread) if ey_spread is not None else None
            ey_pct = pct_rank(ey_vals, ey) if ey is not None else None

            v = s = c = b = None
            c_status = b_status = "missing"
            if None not in (pe_pct, pb_pct, dyr_pct, spread_pct):
                v = 0.30 * pe_pct + 0.30 * pb_pct + 0.40 * (100.0 - dyr_pct)
                s = 100.0 - spread_pct
                c = 0.60 * v + 0.40 * s
                c_status = "ok"
            if None not in (pe_pct, pb_pct, ey_spread_pct):
                b = 0.35 * pe_pct + 0.25 * pb_pct + 0.40 * (100.0 - ey_spread_pct)
                b_status = "ok"
            score_rows.append({
                "index_code": code, "as_of": d, "window": label,
                "window_start": dates[0], "n_days": len(rows),
                "n_pe": len(pe_vals), "n_pb": len(pb_vals),
                "n_dyr": len(dyr_vals), "n_spread": len(spread_vals),
                "n_ey": len(ey_vals),
                "pe_pct": pe_pct, "pb_pct": pb_pct, "dyr_pct": dyr_pct,
                "spread_pct": spread_pct, "ey_pct": ey_pct, "ey_spread_pct": ey_spread_pct,
                "v_score": v, "s_score": s, "c_score": c, "b_score": b,
                "c_status": c_status, "b_status": b_status,
                "score_version": SCORE_VERSION,
            })

        n = len(srows)
        if n >= 2440:
            score_window("10y", srows[-2440:])
            score_window("3y", srows[-750:])
        elif n >= 750:
            score_window("3y", srows[-750:])
            score_window("inception", srows)
        else:
            score_window("inception", srows)

    full_stats = full_return_stats(con, PUBLISH_DATES)
    con.close()

    # ---- write output ----
    if OUT_DB.exists():
        OUT_DB.unlink()
    out = sqlite3.connect(OUT_DB)
    out.executescript(
        """
        CREATE TABLE index_registry (
            index_code TEXT PRIMARY KEY,
            index_name TEXT NOT NULL,
            aliases TEXT,
            alias_of TEXT,
            region TEXT NOT NULL,
            category TEXT NOT NULL,
            theme TEXT,
            peer_group TEXT NOT NULL,
            eval_profile TEXT NOT NULL,
            category_reason TEXT,
            data_quality TEXT NOT NULL,
            first_full_date TEXT, last_full_date TEXT, full_days INTEGER DEFAULT 0,
            first_fund_date TEXT, last_fund_date TEXT, fund_days INTEGER DEFAULT 0,
            latest_fund_date TEXT, latest_pe REAL, latest_pb REAL, latest_dyr REAL,
            publish_date TEXT,
            return_years REAL DEFAULT 0, valuation_years REAL DEFAULT 0,
            core_eligible INTEGER DEFAULT 0,
            val_10y INTEGER DEFAULT 0, val_3y INTEGER DEFAULT 0,
            user_admitted INTEGER DEFAULT 0, user_admitted_date TEXT
        );
        CREATE TABLE index_valuation_score (
            index_code TEXT NOT NULL,
            as_of TEXT NOT NULL,
            window TEXT NOT NULL,
            window_start TEXT, n_days INTEGER,
            n_pe INTEGER, n_pb INTEGER, n_dyr INTEGER, n_spread INTEGER, n_ey INTEGER,
            pe_pct REAL, pb_pct REAL, dyr_pct REAL, spread_pct REAL,
            ey_pct REAL, ey_spread_pct REAL,
            v_score REAL, s_score REAL, c_score REAL, b_score REAL,
            c_status TEXT, b_status TEXT,
            score_version TEXT,
            PRIMARY KEY (index_code, window)
        );
        CREATE TABLE index_full_return_stats (
            index_code TEXT PRIMARY KEY,
            start_date TEXT, end_date TEXT, days INTEGER,
            cagr REAL, vol REAL, max_drawdown REAL,
            publish_date TEXT, live_start TEXT, live_days INTEGER,
            live_cagr REAL, live_vol REAL, live_mdd REAL
        );
        CREATE TABLE registry_meta (
            key TEXT PRIMARY KEY, value TEXT
        );
        """
    )
    cols = list(registry_rows[0])
    out.executemany(
        f"INSERT INTO index_registry ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
        [[r[c] for c in cols] for r in registry_rows],
    )
    out.executemany(
        f"INSERT INTO index_valuation_score ({','.join(score_rows[0])}) VALUES ({','.join('?' for _ in score_rows[0])})",
        [[r[c] for c in score_rows[0]] for r in score_rows],
    )
    out.executemany(
        "INSERT INTO index_full_return_stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [[code, v["start_date"], v["end_date"], v["days"], v["cagr"], v["vol"], v["max_drawdown"],
          v["publish_date"], v["live_start"], v["live_days"], v["live_cagr"], v["live_vol"], v["live_mdd"]]
         for code, v in sorted(full_stats.items())],
    )
    out.executemany("INSERT INTO registry_meta VALUES (?,?)", [
        ("schema_version", "2.1"),
        ("score_version", SCORE_VERSION),
        ("source_db", str(SRC_DB)),
        ("as_of", as_of),
        ("row_count", str(len(registry_rows))),
        ("score_row_count", str(len(score_rows))),
        ("core_eligible_count", str(sum(r["core_eligible"] for r in registry_rows))),
        ("user_admitted_count", str(sum(r["user_admitted"] for r in registry_rows))),
        ("user_admitted_date", USER_ADMITTED_DATE),
        ("user_admitted_note",
         "用户特批可投池（2026-12-28）：000510 中证A500、931848 中证800红利低波、980081 国证价值100、980092 国证自由现金流。"
         "准入不补估值分：val_3y 仍为 0，估值分与排序分为 NULL，直到估值数据满 750 天。"),
        ("note", "C/B scores are 0-100 and higher = more expensive. C is only for cash_return profiles; B is valuation-only for broad and peers. core_eligible uses full-return history only (return_years>=10); valuation windows have their own 3-year minimum (val_3y). publish_date is the index launch date or latest methodology revision effective date. See docs/DATABASE_SCHEMA.md."),
    ])
    out.commit()

    with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(registry_rows)
    out.close()
    return {"registry": registry_rows, "scores": score_rows, "full_stats": full_stats}


def summary() -> None:
    con = sqlite3.connect(OUT_DB)
    cur = con.cursor()
    print("rows:", cur.execute("SELECT COUNT(*) FROM index_registry").fetchone()[0])
    print("categories:")
    for r in cur.execute("SELECT category, COUNT(*) FROM index_registry GROUP BY category ORDER BY 2 DESC"):
        print(" ", r[0], r[1])
    print("eval profiles:")
    for r in cur.execute("SELECT eval_profile, COUNT(*) FROM index_registry GROUP BY eval_profile ORDER BY 2 DESC"):
        print(" ", r[0], r[1])
    print("quality:")
    for r in cur.execute("SELECT data_quality, COUNT(*) FROM index_registry GROUP BY data_quality ORDER BY 2 DESC"):
        print(" ", r[0], r[1])
    print("scores:")
    for r in cur.execute("SELECT window, c_status, COUNT(*) FROM index_valuation_score GROUP BY window, c_status ORDER BY 1,2"):
        print(" ", r)
    print("full stats rows:", cur.execute("SELECT COUNT(*) FROM index_full_return_stats").fetchone()[0])
    print("cash_return 10y top cheap (C ascending):")
    for r in cur.execute("""
        SELECT r.index_name, r.index_code, printf('%.1f', s.c_score)
        FROM index_registry r JOIN index_valuation_score s
          ON r.index_code=s.index_code AND s.window='10y'
        WHERE r.eval_profile='cash_return' AND s.c_score IS NOT NULL
        ORDER BY s.c_score ASC LIMIT 10
    """):
        print(" ", r)
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true", help="only print summary of existing registry")
    args = ap.parse_args()
    if args.summary:
        summary()
    else:
        build()
        summary()
