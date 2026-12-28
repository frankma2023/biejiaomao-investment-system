#!/usr/bin/env python
"""Candidate rank score for the core index pool (UNcalibrated).

The portfolio-designer skill's four-part score was previously not computable
because only valuation data existed.  This script adds the three missing parts
from local data:

  估值 (35%)  100 - 估值分 (C for cash_return profiles, B otherwise,
              preferred window 10y then 3y)
  质量 (20%)  median ROE of the last 5 annual reports (index_financials_annual)
  风险收益 (25%) Calmar since the publication (or revision) date:
              live_cagr / |live_mdd|
  可投资性 (20%) count of open-purchase funds whose name matches the index
              (data/fund_purchase_snapshot.csv, downloaded 2026-12-26)

Each component is a cross-sectional percentile (0-100, higher = better) inside
the 18-index core pool.  The composite is named 候选排序分（未校准）: the
weights are expert defaults and have NOT been validated by IC or bucket tests.
It is a screening order, not a return forecast.

Run:  python scripts/build_index_ranking.py
Writes data/index_registry.db::index_candidate_rank and data/index_ranking.csv.
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG_DB = ROOT / "data" / "index_registry.db"
SRC_DB = ROOT / "data" / "lixinger.db"
OUT_CSV = ROOT / "data" / "index_ranking.csv"
FUND_CSV = ROOT / "data" / "fund_purchase_snapshot.csv"
RANK_VERSION = "candidate-rank-v0.2-2026-12-28"
WEIGHTS = {"valuation": 0.35, "quality": 0.20, "risk": 0.25, "investability": 0.20}

# Fund-name keywords per index code: (must contain one of, must not contain).
# These are a coarse name match, not a fund-to-index mapping from a registry.
FUND_KEYWORDS = {
    "000015": (["上证红利"], []),
    "000300": (["沪深300"], []),
    "000905": (["中证500"], ["增强", "低波", "等权"]),
    "000985": (["中证全指"], ["证券", "银行", "保险", "地产", "医药", "食品", "白酒"]),
    "399006": (["创业板"], ["50", "100", "200", "300", "精选", "成长", "综指", "小盘", "大盘", "中盘"]),
    "399975": (["证券公司"], []),
    "399998": (["煤炭"], []),
    "931052": (["国信价值"], []),
    "980081": (["价值100"], []),
    "980092": (["自由现金流"], []),
    "000922": (["中证红利"], ["低波", "低波动", "质量", "等权", "潜力"]),
    "930914": (["港股通高股息"], ["精选"]),
    "930839": (["港股通高股息精选"], []),
    "930955": (["红利低波100"], []),
    "931468": (["红利质量"], []),
    "931848": (["800红利低波"], []),
    "H30269": (["红利低波"], ["100", "800"]),
    "000510": (["A500"], []),
    "000688": (["科创50"], []),
    "932305": (["智选高股息"], []),
}


def midrank(values: list[float], x: float) -> float:
    """0-100 percentile with mid-ranks; higher input -> higher output."""
    n = len(values)
    if n == 0:
        return None
    le = sum(1 for v in values if v <= x)
    eq = sum(1 for v in values if v == x)
    return (le - 0.5 * eq) / n * 100.0


def load_funds() -> list[dict]:
    with FUND_CSV.open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def fund_counts(code: str, funds: list[dict]) -> tuple[int, int]:
    pos, neg = FUND_KEYWORDS.get(code, ([], []))
    hit = [f for f in funds
           if any(k in f["基金简称"] for k in pos) and not any(k in f["基金简称"] for k in neg)]
    opened = [f for f in hit if f.get("申购状态") in ("开放申购", "限大额")]
    return len(hit), len(opened)


def collect(funds: list[dict]) -> list[dict]:
    con = sqlite3.connect(REG_DB)
    con.row_factory = sqlite3.Row
    src = sqlite3.connect(f"file:{SRC_DB}?mode=ro", uri=True)
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM index_registry WHERE core_eligible=1 AND COALESCE(alias_of,'')='' ORDER BY index_code")]
    out = []
    for r in rows:
        code = r["index_code"]
        # ---- valuation: cheapness = 100 - expensiveness score
        prof = r["eval_profile"]
        key = "c_score" if prof == "cash_return" else "b_score"
        val = window = None
        for w in ("10y", "3y"):
            x = con.execute(
                "SELECT window, c_score, b_score, c_status, b_status FROM index_valuation_score "
                "WHERE index_code=? AND window=?", (code, w)).fetchone()
            if x and x[key] is not None:
                val = 100.0 - float(x[key])
                window = w
                break
        # ---- quality: median ROE of last 5 annual reports
        roes = [float(v) for (v,) in src.execute(
            "SELECT roe FROM index_financials_annual WHERE stock_code=? AND roe IS NOT NULL ORDER BY date", (code,))]
        roe5 = statistics.median(roes[-5:]) if roes else None
        # ---- risk-return: Calmar since publication
        fs = con.execute(
            "SELECT live_start, live_days, live_cagr, live_mdd FROM index_full_return_stats WHERE index_code=?",
            (code,)).fetchone()
        calmar = None
        if fs and fs["live_cagr"] is not None and fs["live_mdd"]:
            calmar = fs["live_cagr"] / abs(fs["live_mdd"])
        # ---- investability
        n_fund, n_open = fund_counts(code, funds)
        out.append({
            "index_code": code, "index_name": r["index_name"], "category": r["category"],
            "eval_profile": prof, "return_years": r["return_years"],
            "publish_date": r["publish_date"],
            "valuation_window": window, "valuation_cheap": val,
            "roe_med5": roe5, "quality_raw_roe_med5": roe5,
            "live_start": fs["live_start"] if fs else None,
            "live_days": fs["live_days"] if fs else None,
            "live_cagr": fs["live_cagr"] if fs else None,
            "live_mdd": fs["live_mdd"] if fs else None,
            "calmar": calmar,
            "fund_matches": n_fund, "fund_open": n_open,
            "user_admitted": r.get("user_admitted", 0),
            "user_admitted_date": r.get("user_admitted_date"),
        })
    con.close()
    src.close()

    # cross-sectional percentiles (only over available values)
    def pcol(key: str) -> str:
        return {"valuation": "valuation_cheap", "quality": "roe_med5",
                "risk": "calmar", "investability": "fund_open"}[key]

    for comp in ("valuation", "quality", "risk", "investability"):
        vals = [r[pcol(comp)] for r in out if r.get(pcol(comp)) is not None]
        for r in out:
            x = r.get(pcol(comp))
            r[f"{comp}_score"] = midrank(vals, x) if x is not None else None
    for r in out:
        parts = [r[f"{c}_score"] for c in ("valuation", "quality", "risk", "investability")]
        missing = [c for c, s in zip(("valuation", "quality", "risk", "investability"), parts) if s is None]
        r["missing"] = ",".join(missing)
        if missing:
            r["rank_score"] = None
        else:
            r["rank_score"] = sum(WEIGHTS[c] * r[f"{c}_score"]
                                  for c in ("valuation", "quality", "risk", "investability"))
        # 可投池：核心池中，估值窗口达标或用户特批（2026-12-28）的指数。
        # 特批只改「能不能投」，不补分：rank_score 仍为 NULL。
        if r["rank_score"] is not None:
            r["pool_status"] = "scored"
        elif r.get("user_admitted"):
            r["pool_status"] = "user_admitted_unscored"
        else:
            r["pool_status"] = "insufficient_data"
    out.sort(key=lambda x: (x["rank_score"] is None, -(x["rank_score"] or 0)))
    return out


def write(rows: list[dict], as_of: str) -> None:
    cols = ["index_code", "index_name", "category", "eval_profile", "return_years", "publish_date",
            "valuation_window", "valuation_cheap", "valuation_score",
            "roe_med5", "quality_score", "live_start", "live_days", "live_cagr", "live_mdd",
            "calmar", "risk_score", "fund_matches", "fund_open", "investability_score",
            "rank_score", "missing", "user_admitted", "user_admitted_date", "pool_status"]
    con = sqlite3.connect(REG_DB)
    con.execute("DROP TABLE IF EXISTS index_candidate_rank")
    sql_cols = ", ".join(f'"{c}" ' + ("INTEGER" if c in ("live_days", "fund_matches", "fund_open", "user_admitted") else
                                       "TEXT" if c in ("index_code", "index_name", "category", "eval_profile",
                                                       "publish_date", "valuation_window", "live_start", "missing",
                                                       "user_admitted_date", "pool_status")
                                       else "REAL")
                         for c in cols)
    con.execute(f"CREATE TABLE index_candidate_rank ({sql_cols}, PRIMARY KEY (index_code))")
    con.executemany(
        f"INSERT INTO index_candidate_rank ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
        [[r.get(c) for c in cols] for r in rows])
    con.executemany("INSERT OR REPLACE INTO registry_meta VALUES (?,?)", [
        ("ranking_version", RANK_VERSION), ("ranking_as_of", as_of),
        ("ranking_weights", "valuation 0.35 / quality 0.20 / risk 0.25 / investability 0.20"),
        ("ranking_note", "候选排序分（未校准）。横截面分位，仅 18 只核心池；权重为经验默认，未做 IC 或分组检验。"
                         "质量=近5年 ROE 中位数；风险收益=发布后 live_cagr/|live_mdd|；可投资性=名称匹配的开放申购基金数。"
                         "pool_status: scored=有排序分；user_admitted_unscored=用户 2026-12-28 特批入可投池但估值窗口不足，"
                         "估值分与排序分为 NULL；insufficient_data=未入可投池。"),
    ])
    con.commit()
    con.close()
    with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows([{c: r.get(c) for c in cols} for r in rows])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args()
    funds = load_funds()
    rows = collect(funds)
    con = sqlite3.connect(REG_DB)
    as_of = con.execute("SELECT value FROM registry_meta WHERE key='as_of'").fetchone()[0]
    con.close()
    write(rows, as_of)
    print(f"{RANK_VERSION}  as_of={as_of}  n={len(rows)}")
    print(f"{'代码':<8}{'名称':<14}{'估值':>6}{'质量':>6}{'风险':>6}{'可投':>6}{'候选排序分':>10}  missing")
    for r in rows:
        f = lambda v: "  —  " if v is None else f"{v:5.1f}"
        print(f"{r['index_code']:<8}{r['index_name']:<14}{f(r['valuation_score'])}{f(r['quality_score'])}"
              f"{f(r['risk_score'])}{f(r['investability_score'])}{f(r['rank_score'])}  {r['missing']}")


if __name__ == "__main__":
    main()
