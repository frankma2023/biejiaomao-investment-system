# -*- coding: utf-8 -*-
"""按国证 980092 编制方案，用本地库重建十年成分与估值序列。

编制方案原文（docs/analysis/980092成分股历史/编制方案-原文提取.md）：
  选样空间：非 ST/*ST；科创板/北交所上市 > 1 年，其他 > 6 个月
  第一步：剔除最近**半年**日均成交金额后 20%；剔除金融、房地产；剔除近 12 季度 ROE 稳定性后 10%
  第二步：近一年自由现金流、企业价值、近三年经营活动现金流均为正；
          剔除近一年**经营活动现金流占营业利润比例**排名后 30%
  第三步：按自由现金流率（自由现金流 / 企业价值）从高到低取前 100
  加权：自由现金流传导的派氏加权，单只上限 10%，每季调整
  调样：3/6/9/12 月第二个周五的下一个交易日

本地库近似（产出必须声明）：
  * 企业价值 = 总市值 + 有息负债 − 货币资金（cabb）
  * 自由现金流 = 总市值 / pcf_ttm；缺失时用年度 free_cash_flow
  * 营业利润用净利润代理（库内无营业利润科目）
  * ST 判定用当前名称（历史 ST 不可得 → 前视偏差）
  * 净资产 = 年度 total_assets - total_liabilities
"""
from __future__ import annotations

import calendar
import csv
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data' / 'lixinger.db'
OUT = ROOT / 'data' / 'analysis' / 'fcf980092'
OUT.mkdir(parents=True, exist_ok=True)

START, END = '2016-01-01', '2026-12-31'
TOP_N = 100
CAP = 0.10
METRICS = ('mc', 'pcf_ttm', 'pb', 'pe_ttm', 'dyr', 'ps_ttm')
EXCLUDE_INDUSTRY = {'银行', '证券', '保险', '多元金融', '房地产', '房地产开发',
                    '房地产服务', '房地产租赁', '房地产管理', '信托'}
# 申万一级代码：480000 银行 / 490000 非银金融 / 430000 房地产
SW_FIN_CODES = ('480000', '490000', '430000')


def log(msg: str) -> None:
    print(msg, flush=True)


def connect() -> sqlite3.Connection:
    return sqlite3.connect(f'file:{DB}?mode=ro', uri=True)


# ---------------------------------------------------------------- 交易日历
def load_calendar(con: sqlite3.Connection) -> list[str]:
    rows = con.execute("""SELECT DISTINCT date FROM index_daily_kline
                          WHERE stock_code='000300' AND kline_type='normal'
                            AND date >= '2014-01-01' ORDER BY date""").fetchall()
    return [r[0] for r in rows]


def next_trading_day(cal: list[str], day: str) -> str | None:
    for d in cal:
        if d > day:
            return d
    return None


def shift_months(day: str, months: int) -> str:
    y, m = int(day[:4]), int(day[5:7])
    m2 = m - months
    y2 = y
    while m2 <= 0:
        m2 += 12
        y2 -= 1
    d = min(int(day[8:10]), calendar.monthrange(y2, m2)[1])
    return f'{y2:04d}-{m2:02d}-{d:02d}'


def rebalance_dates(cal: list[str]) -> list[str]:
    out = []
    for y in range(2016, 2027):
        for m in (3, 6, 9, 12):
            fri = [d for d in calendar.Calendar().itermonthdates(y, m)
                   if d.month == m and d.weekday() == 4]
            if len(fri) < 2:
                continue
            nxt = next_trading_day(cal, fri[1].isoformat())
            if nxt and nxt <= END:
                out.append(min(nxt, END))
    return out


def month_end_dates(cal: list[str]) -> list[str]:
    by_month: dict[str, str] = {}
    for d in cal:
        if START <= d <= END:
            by_month[d[:7]] = d
    return sorted(by_month.values())


# ---------------------------------------------------------------- 静态表
def load_basic(con):
    ipo, name = {}, {}
    for code, nm, ip in con.execute('SELECT stock_code, name, ipo_date FROM stock_basic'):
        name[code] = nm or ''
        ipo[code] = ip or ''
    return ipo, name


def load_industry(con) -> set[str]:
    """金融、房地产剔除。

    优先用申万一级（`stock_sw_industry`，覆盖 5,500 只，代码 480000 银行 /
    490000 非银金融 / 430000 房地产）；`stock_industry` 只覆盖 17,141 行且
    大行缺失（601398 无记录），单用它会把银行留在池内。
    """
    bad = set()
    for code, in con.execute('SELECT stock_code FROM stock_sw_industry '
                             'WHERE industry_code IN (?, ?, ?)',
                             tuple(SW_FIN_CODES)):
        bad.add(code)
    for code, nm in con.execute('SELECT stock_code, industry_name FROM stock_industry'):
        if nm in EXCLUDE_INDUSTRY:
            bad.add(code)
    return bad


def load_annual(con):
    data = defaultdict(list)
    for row in con.execute("""SELECT stock_code, report_date, announce_date, revenue, net_profit,
                                     operating_cash_flow, free_cash_flow, total_assets,
                                     total_liabilities, interest_bearing_debt, cabb
                              FROM stock_financials_annual"""):
        code, rd, ad, rev, np_, ocf, fcf, ta, tl, ibd, cabb = row
        data[code].append((rd, ad or rd, rev, np_, ocf, fcf, ta, tl, ibd, cabb))
    for c in data:
        data[c].sort()
    return data


def load_quarterly_roe(con):
    data = defaultdict(list)
    for code, rd, ad, roe in con.execute("""SELECT stock_code, report_date, announce_date, roe_single
                                            FROM stock_financials_quarterly
                                            WHERE roe_single IS NOT NULL"""):
        data[code].append((rd, ad or rd, roe))
    for c in data:
        data[c].sort()
    return data


def load_quarterly_fin(con):
    """季度财务：free_cash_flow 为**年内累计**，net_profit_single 为单季"""
    data = defaultdict(list)
    for code, rd, ad, fcf, np_ in con.execute("""SELECT stock_code, report_date, announce_date,
                                                       free_cash_flow, net_profit_single
                                                FROM stock_financials_quarterly"""):
        data[code].append((rd, ad or rd, fcf, np_))
    for c in data:
        data[c].sort()
    return data


def ttm_fcf(qrows: list[tuple], date: str) -> float | None:
    """滚动 12 个月自由现金流：本期累计 + 上年年报 − 上年同期累计"""
    avail = [r for r in qrows if r[0] <= date and r[1] <= date and r[2] is not None]
    if not avail:
        return None
    rd, _, cur, _ = avail[-1]
    y, q = rd[:4], rd[5:7]
    by_key = {(r[0][:4], r[0][5:7]): r[2] for r in avail if r[2] is not None}
    prev_y = str(int(y) - 1)
    if q == '12':
        return cur
    prev_annual = by_key.get((prev_y, '12'))
    prev_same = by_key.get((prev_y, q))
    if prev_annual is None or prev_same is None:
        return cur            # 数据不足，退回年内累计（偏低估）
    return cur + prev_annual - prev_same


def ttm_np(qrows: list[tuple], date: str) -> float | None:
    """滚动 12 个月净利润：最近 4 个单季求和"""
    avail = [r[3] for r in qrows if r[0] <= date and r[1] <= date and r[3] is not None][-4:]
    if len(avail) < 4:
        return None
    return float(sum(avail))


def build_liquidity(con, reb: list[str], cal: list[str], path: Path) -> dict[str, dict[str, float]]:
    """每个调样日的「最近半年日均成交额」"""
    if path.exists():
        log(f'  · 复用流动性缓存 {path.name}')
        raw = json.loads(path.read_text(encoding='utf-8'))
        return {d: {c: float(v) for c, v in per.items()} for d, per in raw.items()}

    out: dict[str, dict[str, float]] = {}
    for i, d in enumerate(reb, 1):
        start = shift_months(d, 6)
        ndays = sum(1 for x in cal if start <= x <= d) or 122
        per = {}
        for code, tot in con.execute("""SELECT stock_code, SUM(amount) FROM daily_kline
                                        WHERE date>=? AND date<=? GROUP BY stock_code""",
                                     (start, d)):
            per[code] = (tot or 0.0) / ndays
        out[d] = per
        if i % 10 == 0 or i == len(reb):
            log(f'    流动性 {i}/{len(reb)} {d}  {len(per):,} 只（窗口 {start}~{d}，{ndays} 日）')
    path.write_text(json.dumps(out, ensure_ascii=False), encoding='utf-8')
    return out


# ---------------------------------------------------------------- 估值横截面缓存
def cache_fundamentals(con, dates: list[str], path: Path) -> dict[str, dict[str, dict[str, float]]]:
    if path.exists():
        log(f'  · 复用估值缓存 {path.name}')
        raw = json.loads(path.read_text(encoding='utf-8'))
        return raw
    out: dict[str, dict[str, dict[str, float]]] = {}
    for i, d in enumerate(dates, 1):
        per: dict[str, dict[str, float]] = defaultdict(dict)
        for code, metric, value in con.execute(
                f"""SELECT stock_code, metric_code, value FROM fundamental_indicator
                    WHERE date=? AND metric_code IN ({','.join('?' * len(METRICS))})""",
                (d, *METRICS)):
            if value is not None:
                per[code][metric] = float(value)
        out[d] = dict(per)
        if i % 20 == 0 or i == len(dates):
            log(f'    估值 {i}/{len(dates)} {d}  {len(per):,} 只')
    path.write_text(json.dumps(out, ensure_ascii=False), encoding='utf-8')
    return out


# ---------------------------------------------------------------- 单期选样
def pick_constituents(date: str, fund: dict, liq: dict, ipo: dict, names: dict,
                      bad_ind: set, annual: dict, qroe: dict, qfin: dict) -> list[dict]:
    pool = []
    for code, m in fund.items():
        if 'ST' in names.get(code, '').upper() or not m.get('mc'):
            continue
        ip = ipo.get(code, '')
        if not ip or ip > date:
            continue
        months = (int(date[:4]) - int(ip[:4])) * 12 + int(date[5:7]) - int(ip[5:7])
        need = 12 if code.startswith(('688', '8', '4', '300', '301')) else 6
        if months < need:
            continue
        if code in bad_ind:
            continue
        pool.append({'code': code, 'mc': m['mc'], 'pcf': m.get('pcf_ttm'),
                     'adv': liq.get(code, 0.0), 'm': m})
    if len(pool) < 200:
        return []

    # ① 最近半年日均成交额后 20%
    cut = np.nanquantile(np.array([p['adv'] for p in pool]), 0.20)
    pool = [p for p in pool if p['adv'] > cut]

    # ② ROE 稳定性（近 12 季度变异系数）后 10%
    scored = []
    for p in pool:
        q = [r for r in qroe.get(p['code'], []) if r[0] <= date and r[1] <= date][-12:]
        if len(q) < 8:
            if date < '2017-01-01':      # 库内季报起步于 2016，早期豁免
                p['cv'] = 0.0
                p['ok_roe'] = True
            else:
                p['ok_roe'] = False
            scored.append(p)
            continue
        vals = np.array([r[2] for r in q], dtype=float)
        mean = vals.mean()
        p['cv'] = float(vals.std() / abs(mean)) if abs(mean) > 1e-9 else 9.99
        p['ok_roe'] = True
        scored.append(p)
    have = [p for p in scored if p.get('ok_roe')]
    if have:
        cv_cut = np.nanquantile(np.array([p['cv'] for p in have]), 0.90)
        scored = [p for p in scored if not p.get('ok_roe') or p['cv'] <= cv_cut]

    # ③ 现金流三项为正 + 经营现金流/营业利润（净利润代理）不在后 30%
    rows = []
    for p in scored:
        code = p['code']
        hist = [r for r in annual.get(code, []) if r[0] <= date and r[1] <= date]
        if len(hist) < 3:
            continue
        rd, ad, rev, np_, ocf, fcf_a, ta, tl, ibd, cabb = hist[-1]
        if any((r[4] or 0) <= 0 for r in hist[-3:]):     # 近三年经营现金流均正
            continue
        q = qfin.get(code, [])
        fcf = ttm_fcf(q, date)
        if fcf is None or fcf <= 0:
            fcf = fcf_a
        np_ttm = ttm_np(q, date) or np_
        ev = p['mc'] + (ibd or 0.0) - (cabb or 0.0)
        if not fcf or fcf <= 0 or ev <= 0:
            continue
        ratio = (ocf / np_ttm) if (ocf is not None and np_ttm and np_ttm > 0) else -9.99
        rows.append({'code': code, 'fcf_rate': fcf / ev, 'fcf': fcf, 'ev': ev,
                     'mc': p['mc'], 'np': np_ttm, 'ocf': ocf, 'ratio': ratio,
                     'eq': (ta - tl) if (ta is not None and tl is not None) else None,
                     'rev': rev, 'dyr': p['m'].get('dyr')})
    if len(rows) < TOP_N:
        return []
    rcut = np.nanquantile(np.array([r['ratio'] for r in rows]), 0.30)
    rows = [r for r in rows if r['ratio'] >= rcut]

    rows.sort(key=lambda r: -r['fcf_rate'])
    return rows[:TOP_N]


def apply_cap(picks: list[dict]) -> None:
    total = sum(p['fcf_rate'] for p in picks)
    for p in picks:
        p['w'] = p['fcf_rate'] / total
    for _ in range(30):
        over = [p for p in picks if p['w'] > CAP + 1e-12]
        if not over:
            break
        frozen = 0.0
        for p in over:
            frozen += p['w'] - CAP
            p['w'] = CAP
        free = [p for p in picks if 1e-12 < p['w'] < CAP - 1e-12]
        base = sum(p['w'] for p in free)
        if base <= 0:
            break
        for p in free:
            p['w'] += frozen * p['w'] / base
    s = sum(p['w'] for p in picks)
    for p in picks:
        p['w'] /= s


def load_snapshots(path: Path) -> dict[str, set[str]]:
    snap: dict[str, set[str]] = defaultdict(set)
    if not path.exists():
        return snap
    with path.open(encoding='utf-8-sig') as fh:
        for row in csv.DictReader(fh):
            code = (row.get('stock_code') or '').strip()
            if code:
                snap[row['date']].add(code)
    return snap


def main() -> int:
    con = connect()
    log('[1] 载入静态表')
    cal = load_calendar(con)
    reb = rebalance_dates(cal)
    mends = month_end_dates(cal)
    log(f'  · 调样日 {len(reb)} 个（{reb[0]} ~ {reb[-1]}），月末 {len(mends)} 个')

    ipo, names = load_basic(con)
    bad_ind = load_industry(con)
    log(f'  · 剔除金融地产股票 {len(bad_ind):,} 只')
    annual, qroe = load_annual(con), load_quarterly_roe(con)
    qfin = load_quarterly_fin(con)
    liq = build_liquidity(con, reb, cal, OUT / 'liquidity.json')

    log('[2] 估值横截面缓存')
    fund = cache_fundamentals(con, sorted(set(reb) | set(mends)), OUT / 'fundamentals.json')

    log('[3] 逐季选样')
    all_picks: dict[str, list[dict]] = {}
    for d in reb:
        picks = pick_constituents(d, fund.get(d, {}), liq.get(d, {}), ipo, names,
                                  bad_ind, annual, qroe, qfin)
        if not picks:
            log(f'  ! {d} 候选不足 100，跳过')
            continue
        apply_cap(picks)
        all_picks[d] = picks
        log(f'  {d}  {len(picks)} 只  最大权重 {max(p["w"] for p in picks)*100:.2f}%')

    log('[4] 逐月估值')
    series = []
    reb_sorted = sorted(all_picks)
    for d in mends:
        cur = None
        for r in reb_sorted:
            if r <= d:
                cur = r
        if not cur:
            continue
        picks = all_picks[cur]
        per = fund.get(d, {})
        wsum = mc_w = np_w = eq_w = rev_w = div_w = 0.0
        n = 0
        for p in picks:
            m = per.get(p['code'], {})
            mc = m.get('mc')
            if not mc or mc <= 0:
                continue
            w = p['w']
            n += 1
            wsum += w
            mc_w += w * mc
            # 单只异常值不参与聚合：留用 PE 在 0~500、PB 在 0.1~50、
            # 股息率在 0~25% 的观测。2022—2023 有少数股票净利润一次性冲高，
            # 不截断会把百只组合的聚合 PE 压到 3 倍。
            npv = p.get('np')
            if npv and npv > 0 and 2 < mc / npv < 500:
                np_w += w * npv
            # 净资产取「总市值 / 个股 PB」反推（归母口径）。直接用年报
            # total_assets − total_liabilities 得到的是含少数股东权益的合计，
            # 联通这类少数股东占比高的公司会偏大 2 倍以上，聚合 PB 被压到 0.78。
            pbv = m.get('pb')
            if pbv and 0.1 < pbv < 50:
                eq_w += w * (mc / pbv)
            elif p['eq'] and p['eq'] > 0:
                eq_w += w * p['eq']
            if p['rev'] and p['rev'] > 0:
                rev_w += w * p['rev']
            # 股息率指标本身是小数（0.04 = 4%），不是百分数
            dyr = m.get('dyr')
            if dyr and 0 < dyr <= 0.12:
                div_w += w * mc * dyr
        if wsum <= 0 or n < 50:
            continue
        series.append({'date': d, 'rebalance': cur, 'n': n, 'mc_eff': mc_w / wsum,
                       'pe': mc_w / np_w if np_w > 0 else None,
                       'pb': mc_w / eq_w if eq_w > 0 else None,
                       'ps': mc_w / rev_w if rev_w > 0 else None,
                       'dyr': div_w / mc_w if mc_w else None})
    log(f'  · 月度估值 {len(series)} 期（{series[0]["date"]} ~ {series[-1]["date"]}）')

    with (OUT / 'constituents.csv').open('w', encoding='utf-8', newline='') as fh:
        fh.write('date,stock_code,fcf_rate,weight,fcf,ev\n')
        for d, picks in sorted(all_picks.items()):
            for p in picks:
                fh.write(f'{d},{p["code"]},{p["fcf_rate"]:.6f},{p["w"]:.6f},'
                         f'{p["fcf"]:.0f},{p["ev"]:.0f}\n')
    with (OUT / 'valuation_monthly.csv').open('w', encoding='utf-8', newline='') as fh:
        fh.write('date,rebalance,n,mc_eff,pe,pb,ps,dyr\n')
        for s in series:
            fmt = lambda v: '' if v is None else f'{v:.6f}'
            fh.write(f'{s["date"]},{s["rebalance"]},{s["n"]},{fmt(s["mc_eff"])},{fmt(s["pe"])},'
                     f'{fmt(s["pb"])},{fmt(s["ps"])},{fmt(s["dyr"])}\n')

    log('[5] 保真度校验')
    snap = load_snapshots(ROOT / 'docs' / 'analysis' / '980092成分股历史' / '980092-constituents.csv')
    per_date = []
    for d, actual in sorted(snap.items()):
        cur = None
        for r in reb_sorted:
            if r <= d:
                cur = r
        mine = {p['code'] for p in all_picks.get(cur, [])}
        if not mine:
            continue
        inter = actual & mine
        per_date.append({'snapshot': d, 'my_rebalance': cur, 'overlap': len(inter),
                         'n_actual': len(actual), 'n_mine': len(mine),
                         'recall': round(len(inter) / len(actual), 4)})
        log(f'  {d}（我的 {cur}）重合 {len(inter)}/{len(actual)}')
    report = {'per_date': per_date,
              'mean_overlap': round(float(np.mean([x['overlap'] for x in per_date])), 2)
              if per_date else 0}
    (OUT / 'validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                         encoding='utf-8')
    log('[done] ' + str(OUT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
