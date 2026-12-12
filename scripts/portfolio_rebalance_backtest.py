# -*- coding: utf-8 -*-
"""股债现金三桶再平衡：阈值扫描与历史回测。

目的：给「100 万配置计划」的再平衡规则提供可复现的证据，不靠直觉定阈值。

口径（写进页面与报告，不得省略）：
  区间     2015-01-05 ~ 最近交易日（约 11 年）
  股腿     沪深300 全收益指数（000300，index_full_return_daily）
  债腿     上证国债指数（000012，全价指数，票息体现在价格里，无票息再投）
  现金     固定年化 2.0%，按 244 交易日折算日收益（不模拟货基实际波动）
  目标权重 股 52% / 债 33% / 现金 15%（与 100 万计划的满仓结构一致）
  调仓时点 每季度最后一个交易日检查；偏离超过阈值才调回目标
  成本     单边 0.10%（基金申赎与买卖价差的中性估计），双边计
  比较项   不再平衡 / 年度再平衡 / 季度带阈值（5、8、10、15pp）/ 每日再平衡

输出：data/portfolio/rebalance_backtest.json
"""
import json
import os
import sqlite3

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'data', 'lixinger.db')
OUT = os.path.join(PROJECT, 'data', 'portfolio', 'rebalance_backtest.json')

START = '2015-01-05'
W_STOCK, W_BOND, W_CASH = 0.52, 0.33, 0.15
CASH_ANNUAL = 0.02
COST_ONE_WAY = 0.001   # 单边 0.10%
DAYS_PER_YEAR = 244.0


def load_series(con):
    stock = dict(con.execute(
        """SELECT date, close FROM index_full_return_daily
           WHERE stock_code='000300' AND date >= ?""", (START,)).fetchall())
    bond = dict(con.execute(
        """SELECT date, close FROM index_daily_kline
           WHERE stock_code='000012' AND kline_type='normal' AND date >= ?""", (START,)).fetchall())
    dates = sorted(set(stock) & set(bond))
    return dates, stock, bond


def quarter_ends(dates):
    """每季度最后一个交易日"""
    out = set()
    for i, d in enumerate(dates):
        y, m = d[:4], int(d[5:7])
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        if nxt is None:
            out.add(d)
            continue
        if (nxt[:4], int(nxt[5:7])) != (y, m) and m in (3, 6, 9, 12):
            out.add(d)
    return out


def year_ends(dates):
    out = set()
    for i, d in enumerate(dates):
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        if nxt is None or nxt[:4] != d[:4]:
            out.add(d)
    return out


def simulate(dates, stock, bond, band_pp=None, freq='quarter', verbose=False):
    """band_pp=None 且 freq='none' → 不再平衡。返回净值序列与统计。"""
    chk = set()
    if freq == 'quarter':
        chk = quarter_ends(dates)
    elif freq == 'month':
        for i, d in enumerate(dates):
            nxt = dates[i + 1] if i + 1 < len(dates) else None
            if nxt is None or (nxt[:4], int(nxt[5:7])) != (d[:4], int(d[5:7])):
                chk.add(d)
    elif freq == 'half':
        for i, d in enumerate(dates):
            nxt = dates[i + 1] if i + 1 < len(dates) else None
            if int(d[5:7]) in (6, 12) and (nxt is None or (nxt[:4], int(nxt[5:7])) != (d[:4], int(d[5:7]))):
                chk.add(d)
    elif freq == 'year':
        chk = year_ends(dates)
    elif freq == 'day':
        chk = set(dates)

    s = 100.0 * W_STOCK
    b = 100.0 * W_BOND
    c = 100.0 * W_CASH
    nav0 = s + b + c
    cash_daily = (1 + CASH_ANNUAL) ** (1 / DAYS_PER_YEAR) - 1

    curve = []
    trades = []          # (date, kind, amount)
    prev_s, prev_b = stock[dates[0]], bond[dates[0]]
    for i, d in enumerate(dates):
        if i > 0:
            s *= stock[d] / prev_s
            b *= bond[d] / prev_b
            prev_s, prev_b = stock[d], bond[d]
        c *= (1 + cash_daily)
        total = s + b + c
        if d in chk:
            ws, wb = s / total, b / total
            dev = abs(ws - W_STOCK) * 100
            need = band_pp is None or dev > band_pp
            if need:
                t_s, t_b, t_c = total * W_STOCK, total * W_BOND, total * W_CASH
                d_s, d_b, d_c = t_s - s, t_b - b, t_c - c
                traded = abs(d_s) + abs(d_b) + abs(d_c)
                cost = traded * COST_ONE_WAY / 2      # 双边总量的一半记一次成本
                total -= cost
                s, b, c = t_s, t_b, t_c
                if abs(d_s) > 0.5:
                    trades.append((d, 'stock_sell' if d_s < 0 else 'stock_buy', abs(d_s)))
                if abs(d_b) > 0.5:
                    trades.append((d, 'bond_sell' if d_b < 0 else 'bond_buy', abs(d_b)))
                if verbose:
                    print(f'  {d} 触发 偏离{dev:5.1f}pp 调仓 {d_s:+8.1f}股 {d_b:+8.1f}债 成本{cost:5.2f}')
        curve.append((d, s + b + c, s, b, c, s / (s + b + c)))
    return curve, trades


def metrics(curve, trades, label):
    import math
    nav = [x[1] for x in curve]
    dates = [x[0] for x in curve]
    n_days = len(nav)
    years = n_days / DAYS_PER_YEAR
    cagr = (nav[-1] / nav[0]) ** (1 / years) - 1
    rets = [nav[i] / nav[i - 1] - 1 for i in range(1, n_days)]
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)) * math.sqrt(DAYS_PER_YEAR)
    peak, mdd, mdd_at = nav[0], 0.0, dates[0]
    for d, v in zip(dates, nav):
        peak = max(peak, v)
        dd = v / peak - 1
        if dd < mdd:
            mdd, mdd_at = dd, d
    # 年度收益
    yearly = {}
    for i in range(1, n_days):
        if dates[i][:4] != dates[i - 1][:4]:
            yearly[dates[i - 1][:4]] = nav[i - 1]
    yearly[dates[-1][:4]] = nav[-1]
    years_list = sorted(yearly)
    yr = {}
    for j in range(1, len(years_list)):
        yr[years_list[j]] = yearly[years_list[j]] / yearly[years_list[j - 1]] - 1
    # 换手
    turnover = sum(t[2] for t in trades) / (sum(nav) / n_days) / years
    sells_stock = sum(1 for t in trades if t[1] == 'stock_sell')
    buys_stock = sum(1 for t in trades if t[1] == 'stock_buy')
    return {
        'label': label,
        'cagr': round(cagr, 4),
        'vol': round(vol, 4),
        'mdd': round(mdd, 4),
        'mdd_date': mdd_at,
        'final': round(nav[-1], 1),
        'years': round(years, 2),
        'start': dates[0], 'end': dates[-1], 'days': n_days,
        'n_trades': len(trades),
        'per_year': round(len(trades) / years, 2),
        'turnover': round(turnover, 2),
        'stock_sell_events': sells_stock,
        'stock_buy_events': buys_stock,
        'yearly': {k: round(v, 4) for k, v in yr.items()},
    }


def main():
    con = sqlite3.connect(DB)
    dates, stock, bond = load_series(con)
    con.close()
    print(f'区间 {dates[0]} ~ {dates[-1]}，{len(dates)} 个交易日')

    out = {'config': {
        'start': dates[0], 'end': dates[-1], 'days': len(dates),
        'weights': {'stock': W_STOCK, 'bond': W_BOND, 'cash': W_CASH},
        'cash_annual': CASH_ANNUAL, 'cost_one_way': COST_ONE_WAY,
        'stock_leg': '000300 沪深300 全收益',
        'bond_leg': '000012 上证国债指数（全价）',
        'freq': 'quarter', 'days_per_year': DAYS_PER_YEAR,
    }, 'variants': [], 'daily_dev': {}}

    # 日度偏离分布：说明「只在季末看」会漏掉多少盘中偏离
    curve, _ = simulate(dates, stock, bond, band_pp=None, freq='none')
    devs = sorted(abs(x[5] - W_STOCK) * 100 for x in curve)
    out['daily_dev'] = {
        'max': round(devs[-1], 2),
        'p99': round(devs[int(len(devs) * 0.99)], 2),
        'p95': round(devs[int(len(devs) * 0.95)], 2),
        'median': round(devs[len(devs) // 2], 2),
        'share_over_5': round(sum(1 for d in devs if d > 5) / len(devs), 4),
        'share_over_8': round(sum(1 for d in devs if d > 8) / len(devs), 4),
    }

    curve, trades = simulate(dates, stock, bond, band_pp=None, freq='none')
    out['variants'].append(metrics(curve, trades, '不再平衡（买入后不动）'))
    print('不再平衡 完成')

    for band in (3, 4, 5, 6, 8):
        curve, trades = simulate(dates, stock, bond, band_pp=band, freq='quarter')
        m = metrics(curve, trades, f'季末检查 · 偏离 {band}pp 触发')
        out['variants'].append(m)
        print(f'季末 {band}pp：触发 {m["n_trades"]:3d} 次 / 年 {m["per_year"]:.2f}  '
              f'CAGR {m["cagr"]*100:.2f}%  卖股 {m["stock_sell_events"]} 买股 {m["stock_buy_events"]}')

    for freq, label in (('month', '月末检查 · 偏离 5pp 触发'),
                        ('half', '半年检查 · 偏离 5pp 触发')):
        curve, trades = simulate(dates, stock, bond, band_pp=5, freq=freq)
        out['variants'].append(metrics(curve, trades, label))
        print(label, '完成')

    curve, trades = simulate(dates, stock, bond, band_pp=0, freq='year')
    out['variants'].append(metrics(curve, trades, '年度再平衡（每年强制一次）'))
    print('年度 完成')

    curve, trades = simulate(dates, stock, bond, band_pp=0, freq='day')
    out['variants'].append(metrics(curve, trades, '每日再平衡（理论上限）'))
    print('每日 完成')

    # 当前偏离示例：8pp 规则下，下一次季度检查的触发边界
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('写入', OUT)
    for v in out['variants']:
        print(f'{v["label"]:24} CAGR {v["cagr"]*100:6.2f}%  回撤 {v["mdd"]*100:7.2f}%  '
              f'波动 {v["vol"]*100:5.2f}%  触发 {v["n_trades"]:3d} ({v["per_year"]:.2f}/年)  '
              f'换手 {v["turnover"]*100:5.1f}%')


if __name__ == '__main__':
    main()
