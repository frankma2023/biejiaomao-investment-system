# -*- coding: utf-8 -*-
"""100 万投资规划的十年收益测算（数字层）。

方法：用 2017-01 ~ 2026-12 共 120 个月的月度收益做「12 个月分块 bootstrap」，
每条路径 120 个月，按配置文件的档位规则逐月决定仓位，计入费率与摩擦，
统计十年终值、年化、回撤的分布，并与「一次性买入持有」「60/40」「货基」对照。

输出：evidence/plan-projection-<asOf>.json / .txt
运行：python scripts/plan_projection.py [--paths 10000] [--block 12] [--seed 20261213]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sqlite3
import sys
from datetime import datetime

import numpy as np
import yaml

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'data', 'lixinger.db')
CFG = os.path.join(PROJECT, 'config', 'portfolio', '200w_2026q4.yaml')
OUT_JSON = os.path.join(PROJECT, 'evidence', 'plan-projection-2026q4.json')
OUT_TXT = os.path.join(PROJECT, 'evidence', 'plan-projection-2026q4.txt')

# 月度窗口
START, END = '2017-01', '2026-12'
MONTHS = 120
HORIZON_YEARS = 10.0

# 价格序列口径补丁（单位：每年）。价格指数不含分红，含分红再投的序列不用补。
DIV_ADDON = {
    'microcap': 0.010,      # 等权微盘组合，股息率约 1.0%
    'small_enh': 0.009,     # 中证2000，股息率约 0.9%
    'growth': 0.004,        # 创业板指，股息率约 0.4%
}
FIXED = {
    'short_bond': {'ret': 0.024, 'vol': 0.006},
    'cash': {'ret': 0.015, 'vol': 0.0},
}
RATE_PROXY_2017 = 0.032      # 2017 年缺国债收益率数据，按 3.2% 处理
DURATION = 8.5               # 十年国债久期
OVERSEAS_WEIGHT = 0.15       # 海外债档位固定为当前值（0.15），不模拟美债收益率
SELL_FEE = 0.005
BASE_FLOOR = 0.0        # 权益底仓比例：0 = 纯档位制；0.6 = 六成底仓不动 + 四成做档位
ADJ = {}                     # 情景覆盖：micro_haircut / fee_extra / cash_rate


def connect():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def monthly_from_daily(rows, addon=0.0):
    """[(date, close)] → 月度末值序列（含股息补偿）。"""
    out = {}
    for d, v in rows:
        if v is None:
            continue
        out[d[:7]] = float(v)
    keys = sorted(out)
    if addon:
        base = keys[0]
        out = {k: out[k] * (1 + addon) ** ((i) / 12.0) for i, k in enumerate(keys)}
    return out


def load_series(conn):
    ser = {}

    rows = conn.execute("SELECT date, close FROM index_full_return_daily "
                        "WHERE stock_code='000300' ORDER BY date").fetchall()
    ser['broad'] = monthly_from_daily([(r['date'], r['close']) for r in rows])

    rows = conn.execute("SELECT date, close FROM index_full_return_daily "
                        "WHERE stock_code='000922' ORDER BY date").fetchall()
    ser['dividend'] = monthly_from_daily([(r['date'], r['close']) for r in rows])

    rows = conn.execute("SELECT date, close FROM index_full_return_daily "
                        "WHERE stock_code='980092' ORDER BY date").fetchall()
    ser['fcf'] = monthly_from_daily([(r['date'], r['close']) for r in rows])

    rows = conn.execute("SELECT date, point FROM microcap_index_daily "
                        "WHERE index_type='400' ORDER BY date").fetchall()
    ser['microcap'] = monthly_from_daily([(r['date'], r['point']) for r in rows],
                                         DIV_ADDON['microcap'])

    rows = conn.execute("SELECT date, close FROM index_daily_kline "
                        "WHERE stock_code='932000' AND kline_type='normal' ORDER BY date").fetchall()
    ser['small_enh'] = monthly_from_daily([(r['date'], r['close']) for r in rows],
                                          DIV_ADDON['small_enh'])

    rows = conn.execute("SELECT date, close FROM index_daily_kline "
                        "WHERE stock_code='399006' AND kline_type='normal' ORDER BY date").fetchall()
    ser['growth'] = monthly_from_daily([(r['date'], r['close']) for r in rows],
                                       DIV_ADDON['growth'])

    rows = conn.execute("SELECT date, close FROM gold_daily "
                        "WHERE source='sge' ORDER BY date").fetchall()
    ser['gold'] = monthly_from_daily([(r['date'], r['close']) for r in rows])

    rows = conn.execute("SELECT date, y10 FROM bond_yield_daily ORDER BY date").fetchall()
    ser['y10'] = {r['date'][:7]: float(r['y10']) for r in rows if r['y10'] is not None}

    rows = conn.execute("SELECT date, dyr FROM index_fundamental_daily "
                        "WHERE stock_code='000922' AND dyr IS NOT NULL ORDER BY date").fetchall()
    ser['div_yield'] = {r['date'][:7]: float(r['dyr']) for r in rows}
    return ser


def month_list():
    months = []
    y, m = int(START[:4]), int(START[5:])
    for _ in range(MONTHS):
        months.append('%04d-%02d' % (y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return months


def dividend_weight_by_yield(dyr, stages):
    """按绝对股息率选档。股息率越高，给得越多。dyr 是小数（0.0401）。"""
    for st in stages:
        if dyr >= float(st['min_yield']):
            return float(st['weight'])
    return float(stages[-1]['weight'])


def build_matrix(ser):
    """对齐到 120 个月，返回 {sleeve: np.array(120)} 的月度对数收益。

    固定收益用模型生成：短债与货基常数，海外债用十年国债久期模型。
    """
    months = month_list()

    mat, missing = {}, {}
    for key, s in ser.items():
        if key in ('y10', 'div_yield'):
            continue
        missing[key] = [mm for mm in months if mm not in s]
        vals = np.array([s[mm] for mm in months], dtype=float)
        mat[key] = np.diff(np.log(vals), prepend=np.log(vals[0]))

    rng = np.random.default_rng(7)
    mat['short_bond'] = rng.normal(FIXED['short_bond']['ret'] / 12,
                                   FIXED['short_bond']['vol'] / np.sqrt(12), MONTHS)
    mat['cash'] = np.full(MONTHS, np.log(1 + FIXED['cash']['ret']) / 12)

    # 海外债：r = y_prev/12 − D×Δy
    y10 = []
    prev = RATE_PROXY_2017
    for mm in months:
        v = ser['y10'].get(mm)
        if v is None:
            y10.append(prev)
            continue
        v = v / 100.0
        y10.append(v)
        prev = v
    y10 = np.array(y10)
    dy = np.diff(y10, prepend=y10[0])
    mat['overseas_bond'] = np.log1p(y10 / 12 - DURATION * dy)

    # 情景覆盖
    if ADJ.get('micro_haircut'):
        mat['microcap'] -= ADJ['micro_haircut'] / 12
    if ADJ.get('fee_extra'):
        for k in ('broad', 'microcap', 'small_enh', 'growth', 'dividend', 'fcf', 'gold',
                  'overseas_bond'):
            mat[k] -= ADJ['fee_extra'] / 12
    if ADJ.get('cash_rate') is not None:
        mat['cash'] = np.full(MONTHS, np.log(1 + ADJ['cash_rate']) / 12)
    return months, mat, missing


# ---------------------------------------------------------------- 规则模拟

def stage_weight(stages, dd):
    """dd 为负值（如 -0.22）。返回该档的 weight。"""
    for st in stages:
        if dd <= st['max_dd'] / 100.0:
            return float(st['weight'])
    return float(stages[-1]['weight'])


def sleeve_fee(s):
    """年费率与申购费：按 instruments 份额加权。"""
    insts = s.get('instruments') or []
    tot = sum(float(i.get('share') or 0) for i in insts) or 1.0
    mgmt = sum(float(i.get('share') or 0) * (float(i.get('mgmt') or 0) + float(i.get('cust') or 0))
               for i in insts) / tot
    buy = sum(float(i.get('share') or 0) * float(i.get('buy') or 0)
              for i in insts) / tot
    return mgmt / 100.0, buy / 100.0


def pct_weight(stages, pct):
    for st in stages:
        if pct < st['max_pct']:
            return float(st['weight'])
    return float(stages[-1]['weight'])


def latest_pct(conn, code, window=750):
    """近 window 个交易日的 PE 分位（%）。库内 pe_ttm_pct 是全历史分位，口径不同，不用它。"""
    rows = conn.execute("SELECT pe_ttm FROM index_fundamental_daily "
                        "WHERE stock_code=? AND pe_ttm IS NOT NULL "
                        "ORDER BY date DESC LIMIT ?", (code, window)).fetchall()
    vals = [float(r['pe_ttm']) for r in rows]
    if not vals:
        return None
    cur = vals[0]
    return 100.0 * sum(1 for v in vals if v <= cur) / len(vals)


def valuation_weight_now(cfg):
    """估值类档位（PE 分位）无法在 bootstrap 中生成，取当前分位对应的系数并固定。"""
    conn = connect()
    out = {}
    for s in cfg['sleeves']:
        r = s.get('rule') or {}
        if r.get('kind') == 'valuation':
            codes = s.get('val_codes') or [r.get('code')]
            ws = []
            for c in codes:
                p = latest_pct(conn, c)
                if p is not None:
                    ws.append(pct_weight(r['stages'], p))
            out[s['id']] = float(np.mean(ws)) if ws else 0.6
        if s.get('legs'):
            ws = []
            for lg in s['legs']:
                lr = lg['rule']
                if lr.get('kind') == 'yield_abs':
                    # 绝对股息率档位在模拟里逐月动态算，这里只给一个中性初值
                    ws.append((float(lg['share']), 0.7))
                    continue
                p = latest_pct(conn, lg['code'])
                if p is not None:
                    ws.append((float(lg['share']), pct_weight(lr['stages'], p)))
            out[s['id']] = sum(sh * w for sh, w in ws) if ws else 0.6
    conn.close()
    return out


def simulate_path(cfg, sleeves, mat, idx, rng, static_w, init_dd=None, dyr_arr=None):
    """单条路径：逐月按规则调仓。返回 (终值, 最大回撤, 平均权益仓位, 买入次数, 净值序列)。

    dyr_arr：模拟期内每个月的红利指数股息率（小数）。给了就按绝对股息率定红利权重，
    否则沿用 static_w。
    """
    init_dd = init_dd or {}
    caps = {s['id']: float(s['cap_wan']) for s in sleeves}
    fees = {s['id']: sleeve_fee(s)[0] for s in sleeves}
    buyfee = {s['id']: sleeve_fee(s)[1] for s in sleeves}
    rule = {s['id']: (s.get('rule') or {}) for s in sleeves}
    div_stages = None
    for s in sleeves:
        if s['id'] == 'dividend':
            for leg in s.get('legs') or []:
                if (leg.get('rule') or {}).get('kind') == 'yield_abs':
                    div_stages = leg['rule']['stages']
                    break
    risk_ids = [k for k in caps if k not in ('cash', 'short_bond')]
    risk_wan = float(cfg['meta'].get('risk_wan') or 0)

    cash = float(cfg['meta']['total_wan'])
    hold = {k: 0.0 for k in caps}
    price, peak, hist, prev_dd = {}, {}, {}, {}
    for k in caps:
        d0 = float(init_dd.get(k) or 0.0)
        price[k] = 1.0 + d0
        peak[k] = 1.0
        hist[k] = [1.0, 1.0 + d0]
        prev_dd[k] = d0
    pa, pb = 1.0, 1.0                        # 红利两条腿的价格
    hist_a, hist_b = [1.0], [1.0]
    prev_a, prev_b = 0.0, 0.0
    vals = []
    n_buy = 0
    eq_sum = 0.0

    for t in range(len(idx)):
        # 1) 价格推进（扣年费）
        for k in caps:
            if k == 'dividend':
                ra = mat['dividend'][idx[t]] - fees[k] / 12
                rb = mat['fcf'][idx[t]] - fees[k] / 12
                pa *= np.exp(ra)
                pb *= np.exp(rb)
                price[k] = 0.53 * pa + 0.47 * pb
                hist_a.append(pa)
                hist_b.append(pb)
                peak[k] = max(hist[k][-12:])
                hold[k] *= np.exp(0.53 * ra + 0.47 * rb)
                continue
            r = mat[k][idx[t]] - fees[k] / 12
            price[k] *= np.exp(r)
            hold[k] *= np.exp(r)
            hist[k].append(price[k])
            win = 60 if k == 'gold' else 12
            peak[k] = max(hist[k][-win:])

        # 2) 目标仓位
        cash *= np.exp(mat['cash'][idx[t]])      # 未投入现金按货基计息
        target = {}
        for s in sleeves:
            sid = s['id']
            if sid in ('cash', 'short_bond'):
                target[sid] = caps[sid]
                continue
            if sid == 'overseas_bond':
                target[sid] = caps[sid] * OVERSEAS_WEIGHT
                continue
            if sid == 'dividend':
                dy = None
                if dyr_arr is not None:
                    dy = float(dyr_arr[idx[t]])
                    if dy != dy:               # NaN
                        dy = None
                if dy is not None and div_stages:
                    w = dividend_weight_by_yield(dy, div_stages)
                else:
                    w = static_w.get('dividend', 0.6)
                target[sid] = caps[sid] * w
                continue
            k = rule[sid].get('kind')
            if k in ('drawdown', 'microcap', 'gold_drawdown'):
                dd = price[sid] / peak[sid] - 1
                w = stage_weight(rule[sid]['stages'], prev_dd[sid])
                if BASE_FLOOR > 0:
                    w = BASE_FLOOR + (1.0 - BASE_FLOOR) * w
                target[sid] = caps[sid] * w
                prev_dd[sid] = dd
            elif k == 'valuation':
                # 估值档位按当前分位固定，与红利同口径（保守：不含未来低位加仓）
                target[sid] = caps[sid] * static_w.get(sid, 0.6)
            else:
                target[sid] = caps[sid] * 0.5

        # 2b) 归一化：风险品种目标额之和固定为 risk_wan，系数只调相对分配
        if risk_wan > 0:
            raw_risk = sum(target.get(k, 0.0) for k in risk_ids)
            if raw_risk > 0:
                sc = risk_wan / raw_risk
                for k in risk_ids:
                    target[k] = target.get(k, 0.0) * sc

        # 3) 卖出：目标低于持仓 0.5 万以上时一次到位（对应「减仓一次到位」）
        for sid in caps:
            if sid == 'cash':
                continue
            gap = target.get(sid, 0) - hold[sid]
            if gap < -0.5:
                amt = -gap
                cash += amt * (1 - SELL_FEE)
                hold[sid] -= amt

        # 4) 买入：按资金顺序，单笔 ≤5 万，每月最多一笔
        order = cfg['meta'].get('funding_order') or []
        batch = float(cfg['buckets']['guard'].get('batch_split_wan') or 5)
        bought = False
        for sid in order:
            if bought:
                break
            gap = target.get(sid, 0) - hold[sid]
            if gap < 0.5 or cash < 0.5:
                continue
            amt = min(gap, batch, cash)
            cash -= amt * (1 + buyfee[sid])
            hold[sid] += amt
            n_buy += 1
            bought = True
        # 补到非 funding_order 的品种（红利/黄金/海外债/短债/现金）
        for sid in caps:
            if sid in order or sid == 'cash':
                continue
            gap = target.get(sid, 0) - hold[sid]
            if gap >= 0.5 and cash >= 0.5:
                amt = min(gap, batch, cash)
                cash -= amt * (1 + buyfee[sid])
                hold[sid] += amt
                n_buy += 1

        total = cash + sum(hold.values())
        vals.append(total)
        eq = sum(hold[k] for k in hold if k not in ('cash', 'short_bond', 'overseas_bond'))
        eq_sum += eq / max(total, 1e-9)

    arr = np.array(vals)
    peak_v = np.maximum.accumulate(arr)
    mdd = float((arr / peak_v - 1).min())
    return float(arr[-1]), mdd, float(eq_sum / len(arr)), n_buy, arr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--paths', type=int, default=10000)
    ap.add_argument('--block', type=int, default=12)
    ap.add_argument('--seed', type=int, default=20261213)
    ap.add_argument('--fee-extra', type=float, default=0.0)
    ap.add_argument('--micro-haircut', type=float, default=0.0)
    ap.add_argument('--cash-rate', type=float, default=None)
    ap.add_argument('--tag', default='base')
    ap.add_argument('--base-floor', type=float, default=0.0)
    ap.add_argument('--cfg', default=CFG)
    args = ap.parse_args()
    ADJ.update({'fee_extra': args.fee_extra, 'micro_haircut': args.micro_haircut,
                'cash_rate': args.cash_rate})

    with open(args.cfg, encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    sleeves = cfg['sleeves']

    conn = connect()
    ser = load_series(conn)
    conn.close()
    months, mat, missing = build_matrix(ser)

    # 模拟期每月的红利股息率（前向填充；缺失的月份用最近已知值）
    dy_series = [ser.get('div_yield', {}).get(mm) for mm in months]
    dyr_arr = []
    last = None
    for v in dy_series:
        if v is not None:
            last = v
        dyr_arr.append(last if last is not None else float('nan'))
    dyr_arr = np.array(dyr_arr, dtype=float)

    # 样本期内各 sleeve 的统计（供报告用）
    keys = [s['id'] for s in sleeves]
    desc = {}
    for k in keys:
        r = np.exp(mat[k]) - 1
        nav = np.exp(np.cumsum(mat[k]))
        dd = (nav / np.maximum.accumulate(nav) - 1).min()
        desc[k] = {'cagr': float(np.exp(mat[k].sum() / (MONTHS / 12)) - 1),
                   'vol': float(r.std(ddof=1) * np.sqrt(12)),
                   'mdd': float(dd),
                   'n_months': int(MONTHS)}

    global BASE_FLOOR
    BASE_FLOOR = float(args.base_floor or 0.0)
    rng = np.random.default_rng(args.seed)
    static_w = valuation_weight_now(cfg)
    # 今日真实回撤状态：路径从当前回撤起步，避免每条路径都从「0 回撤」重新开始
    init_dd = {}
    try:
        import portfolio_daily_check as _PDC
        _conn = _PDC.connect()
        for _s in sleeves:
            _r = _PDC.eval_sleeve(_conn, _s, '2026-12-11')
            _dd = (_r.get('evidence') or {}).get('dd')
            if _dd is not None:
                init_dd[_s['id']] = float(_dd)
        _conn.close()
    except Exception as e:
        print(f'[warn] 初始回撤状态读取失败，按 0 回撤起步：{e}')
    nb = MONTHS // args.block
    starts = np.arange(0, MONTHS - args.block + 1)
    results = []
    for _ in range(args.paths):
        idx = []
        for _b in range(nb):
            s0 = int(rng.choice(starts))
            idx.extend(range(s0, s0 + args.block))
        idx = np.array(idx[:MONTHS])
        results.append(simulate_path(cfg, sleeves, mat, idx, rng, static_w, init_dd, dyr_arr))

    tv = np.array([r[0] for r in results])
    mdd = np.array([r[1] for r in results])

    # ---------------- 对照：一次性买入持有 / 静态权重季度再平衡 / 60-40 / 货基
    caps = {s['id']: float(s['cap_wan']) for s in sleeves}
    import portfolio_daily_check as PDC
    conn2 = PDC.connect()
    today = {}
    for s in sleeves:
        r = PDC.eval_sleeve(conn2, s, '2026-12-11')
        today[s['id']] = float(r.get('target_wan') or 0)
    conn2.close()
    tgt = dict(today)
    tgt_nc = {k: v for k, v in tgt.items() if k != 'cash'}
    cash_w = float(cfg['meta']['total_wan']) - sum(tgt_nc.values())

    def bench_static(weights, rebal_every=3):
        # 每月各 sleeve 按权重增长，每 rebal_every 个月回到初始权重（总资产恒为 100）
        tot0 = float(sum(weights.values()) + cash_w)
        vals = {k: float(v) for k, v in weights.items()}
        cash_ = float(cash_w)
        for t in range(MONTHS):
            for k in vals:
                vals[k] *= float(np.exp(mat[k][t]))
            cash_ *= 1 + FIXED['cash']['ret'] / 12
            if (t + 1) % rebal_every == 0:
                total = sum(vals.values()) + cash_
                for k in vals:
                    vals[k] = total * weights[k] / tot0
                cash_ = total * cash_w / tot0
        return sum(vals.values()) + cash_

    BASE = float(cfg['meta']['total_wan'])          # 组合基准额，随配置变
    bh = bench_static(tgt_nc, rebal_every=MONTHS + 1)
    st = bench_static(tgt_nc, rebal_every=3)

    # 实际历史路径（不做 bootstrap）：规则组合 vs 买入持有，同区间同费率
    actual = simulate_path(cfg, sleeves, mat, np.arange(MONTHS), rng, static_w, init_dd, dyr_arr[:MONTHS])

    def bench_6040():
        val = BASE
        for t in range(MONTHS):
            val *= 1 + 0.6 * float(np.exp(mat['broad'][t]) - 1) + \
                0.4 * float(np.exp(mat['short_bond'][t]) - 1)
        return val

    cash_val = BASE * (1 + FIXED['cash']['ret']) ** HORIZON_YEARS

    def q(a, p):
        return float(np.percentile(a, p))

    summary = {
        'paths': args.paths, 'block_months': args.block, 'seed': args.seed,
        'window': [START, END], 'months': MONTHS,
        'terminal': {'p5': q(tv, 5), 'p25': q(tv, 25), 'p50': q(tv, 50),
                     'p75': q(tv, 75), 'p95': q(tv, 95), 'mean': float(tv.mean())},
        'cagr': {k: float((v / BASE) ** (1 / HORIZON_YEARS) - 1)
                 for k, v in [('p5', q(tv, 5)), ('p25', q(tv, 25)), ('p50', q(tv, 50)),
                              ('p75', q(tv, 75)), ('p95', q(tv, 95)), ('mean', float(tv.mean()))]},
        'prob_below_100': float((tv < BASE).mean()),
        'prob_below_cash': float((tv < BASE * (1 + FIXED['cash']['ret']) ** HORIZON_YEARS).mean()),
        'mdd': {'p5': q(mdd, 5), 'p50': q(mdd, 50), 'p95': q(mdd, 95)},
        'avg_equity': float(np.mean([r[2] for r in results])),
        'avg_buys': float(np.mean([r[3] for r in results])),
        'sleeves': desc,
        'static_weights': static_w,
        'target_wan': tgt,
        'cash_wan': cash_w,
        'deterministic': {
            'weighted_cagr': float(sum(tgt[k] / 100.0 * desc[k]['cagr'] for k in tgt)
                                   + cash_w / 100.0 * FIXED['cash']['ret']),
        },
        'bench': {
            'buy_hold': float(bh),
            'static_rebal_q': float(st),
            'sixty_forty': float(bench_6040()),
            'cash': float(cash_val),
            'plan_actual': float(actual[0]),
        },
        'actual': {'path': actual[4].round(1).tolist(),
                   'mdd': float(actual[1]),
                   'equity': float(actual[2])},
        'missing_months': {k: len(v) for k, v in missing.items() if v},
        'asof': datetime.now().strftime('%Y-%m-%d %H:%M'),
    }

    allv = np.array([r[4] for r in results])
    picks = list(range(0, MONTHS, 6)) + [MONTHS - 1]
    fan = {str(q): [round(float(np.percentile(allv[:, t], q)), 1) for t in picks]
           for q in (5, 25, 50, 75, 95)}
    fan['months'] = picks
    fan['mean'] = [round(float(allv[:, t].mean()), 1) for t in picks]
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    hist, edges = np.histogram(tv, bins=40)
    sample_idx = np.linspace(0, len(results) - 1, min(200, len(results))).astype(int)
    paths = [results[i][4].round(1).tolist() for i in sample_idx]
    out_json = os.path.join(os.path.dirname(OUT_JSON), 'plan-projection-%s.json' % args.tag)
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump({'summary': summary,
                   'fan': fan,
                   'terminal_sample': tv[:4000].round(1).tolist(),
                   'hist': {'edges': edges.round(1).tolist(), 'counts': hist.tolist()},
                   'paths': []}, f, ensure_ascii=False, indent=1)
    print(json.dumps({'tag': args.tag, 'terminal_p50': summary['terminal']['p50'],
                      'cagr_p50': summary['cagr']['p50'],
                      'plan_actual': summary['bench']['plan_actual'],
                      'bench': summary['bench']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
