# -*- coding: utf-8 -*-
"""微盘收益来源分解 v2：选样 / 换池 / 再平衡 / 每日调仓。

引擎与 scripts/build_microcap_index.py 完全一致（月末定池、次日生效、
以月末复权价为基准，因此换池当刻无跳空）；在此之上只改三处开关：
  pool : monthly | daily | static
  weight: equal | cap
  rebal: daily（每日回到目标权重） | drift（权重漂移）
验证：meq400（monthly + equal + daily）应复现线上 400 序列（约 +567%，年化 19.0%）。
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from bisect import bisect_right
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'data', 'lixinger.db')
OUT = os.path.join(PROJECT, '.scratch', 'micro_decomp.json')
START = '2016-01-01'
BASE = 1000.0
NEW_DAYS = 60

SPECS = {
    # name        : (pool,       weight, rebal,  n)
    'static400':    ('static',  'equal', 'drift', 400),
    'static100':    ('static',  'equal', 'drift', 100),
    'daily400':     ('daily',   'equal', 'daily', 400),
    'daily100':     ('daily',   'equal', 'daily', 100),
    'mdrift400':    ('monthly', 'equal', 'drift', 400),
    'meq400':       ('monthly', 'equal', 'daily', 400),
    'mcap400':      ('monthly', 'cap',   'daily', 400),
    'dec1':         ('monthly', 'equal', 'daily', None),
    'dec2':         ('monthly', 'equal', 'daily', None),
    'dec3':         ('monthly', 'equal', 'daily', None),
    'dec4':         ('monthly', 'equal', 'daily', None),
    'dec5':         ('monthly', 'equal', 'daily', None),
    'dec6':         ('monthly', 'equal', 'daily', None),
    'dec7':         ('monthly', 'equal', 'daily', None),
    'dec8':         ('monthly', 'equal', 'daily', None),
    'dec9':         ('monthly', 'equal', 'daily', None),
    'dec10':        ('monthly', 'equal', 'daily', None),
}


def valid_code(code):
    return bool(code) and code.isdigit() and code[0] in ('0', '3', '6') and not code.startswith(('4', '8', '92'))


def perf(points, d0=None, d1=None):
    pts = [(d, p) for d, p in points if (d0 is None or d >= d0) and (d1 is None or d <= d1)]
    if len(pts) < 2:
        return None
    a, b = pts[0][1], pts[-1][1]
    y = (datetime.strptime(pts[-1][0], '%Y-%m-%d') - datetime.strptime(pts[0][0], '%Y-%m-%d')).days / 365.25
    peak, mdd, mdd_d = 0.0, 0.0, None
    for d, p in pts:
        peak = max(peak, p)
        dd = p / peak - 1
        if dd < mdd:
            mdd, mdd_d = dd, d
    return {'start': pts[0][0], 'end': pts[-1][0], 'n': len(pts),
            'years': round(y, 2), 'first': round(a, 2), 'last': round(b, 2),
            'tot': round((b / a - 1) * 100, 2),
            'cagr': round(((b / a) ** (1 / y) - 1) * 100, 2) if y > 0 else None,
            'mdd': round(mdd * 100, 2), 'mdd_date': mdd_d}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default=START)
    args = ap.parse_args()
    t0 = time.time()
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    dates = [r[0] for r in conn.execute(
        "SELECT DISTINCT date FROM daily_kline WHERE date >= ? ORDER BY date", (args.start,))]
    print('dates', len(dates), dates[0], dates[-1], flush=True)

    basic = {}
    for r in conn.execute("SELECT stock_code, ipo_date FROM stock_basic"):
        c = r['stock_code']
        if valid_code(c):
            basic[c] = (r['ipo_date'] or '9999-12-31')[:10]

    eq = {}
    for r in conn.execute("""SELECT stock_code, change_date, capitalization FROM stock_equity_change
                             WHERE capitalization IS NOT NULL AND capitalization > 0"""):
        eq.setdefault(r['stock_code'], []).append((r['change_date'], r['capitalization']))
    for c in eq:
        eq[c].sort()
    eq_ds = {c: [x[0] for x in v] for c, v in eq.items()}
    eq_cs = {c: [x[1] for x in v] for c, v in eq.items()}

    def cap_at(code, d):
        ds = eq_ds.get(code)
        if not ds:
            return None
        i = bisect_right(ds, d) - 1
        return eq_cs[code][max(i, 0)]

    last_of_month = {}
    first_of_month = {}
    for i, d in enumerate(dates):
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        last_of_month[d] = (nxt is not None and nxt[:7] != d[:7])
        first_of_month[d] = (i == 0 or dates[i - 1][:7] != d[:7])

    klines = {}
    for r in conn.execute("""SELECT stock_code, date,
            COALESCE(ex_close, lxr_fc_close) AS close,
            COALESCE(lxr_fc_close, ex_close) AS adj
          FROM daily_kline WHERE date >= ? ORDER BY date""", (dates[0],)):
        klines.setdefault(r['date'], {})[r['stock_code']] = (r['close'], r['adj'])
    print('preloaded %.1fs' % (time.time() - t0), flush=True)

    names = list(SPECS)
    point = {s: None for s in names}
    pool = {s: None for s in names}
    w = {s: {} for s in names}
    prev = {s: {} for s in names}     # 上一交易日复权价（换池时用月末价做基准）
    pending = {s: None for s in names}
    rows = {s: [] for s in names}

    def rank(d, kmap):
        cand = []
        d0 = datetime.strptime(d, '%Y-%m-%d')
        for c, ipo in basic.items():
            if ipo > d:
                continue
            if (d0 - datetime.strptime(ipo, '%Y-%m-%d')).days < NEW_DAYS:
                continue
            kl = kmap.get(c)
            cap = cap_at(c, d)
            if not kl or not kl[0] or not cap:
                continue
            cand.append((c, cap * kl[0]))
        cand.sort(key=lambda x: x[1])
        return cand

    def make_pool(s, codes, d, kmap):
        spec_pool, spec_w, _rebal, _n = SPECS[s]
        if spec_w == 'cap':
            caps = {}
            for c in codes:
                kl, cp = kmap.get(c), cap_at(c, d)
                if kl and kl[0] and cp:
                    caps[c] = cp * kl[0]
            tot = sum(caps.values()) or 1.0
            wt = {c: caps.get(c, 0.0) / tot for c in codes}
        else:
            wt = {c: 1.0 / len(codes) for c in codes}
        snap = {c: (kmap[c][1] if kmap.get(c) and kmap[c][1] is not None else kmap[c][0])
                for c in codes if kmap.get(c)}
        pending[s] = (codes, wt, snap)

    def apply_pending(s, d, kmap):
        """在换池生效日把 pending 落地：权重按目标，基准价用上一交易日的快照。"""
        p = pending[s]
        if not p:
            return
        codes, wt, snap = p
        pool[s] = codes
        if SPECS[s][2] == 'daily' or True:
            w[s] = dict(wt)
        prev[s] = dict(snap)
        pending[s] = None

    for di, d in enumerate(dates):
        kmap = klines.get(d) or {}
        if not kmap:
            continue

        # 首日：建立静态池与月频池（当日无收益，基准价取当日）
        if point[names[0]] is None:
            rk = rank(d, kmap)
            for s in names:
                n = SPECS[s][3]
                if n is None:
                    continue
                if SPECS[s][0] == 'daily':
                    continue
                codes = [x[0] for x in rk[:n]]
                make_pool(s, codes, d, kmap)
                apply_pending(s, d, kmap)
            n_all = len(rk)
            size = max(1, n_all // 10)
            for k in range(10):
                s = 'dec%d' % (k + 1)
                codes = ([x[0] for x in rk[k * size:(k + 1) * size]] if k < 9
                         else [x[0] for x in rk[9 * size:]])
                make_pool(s, codes, d, kmap)
                apply_pending(s, d, kmap)
            # 静态池首日买入价
            for s in ('static400', 'static100'):
                prev[s] = {c: (kmap[c][1] if kmap[c][1] is not None else kmap[c][0]) for c in pool[s] if c in kmap}
            # 当日无收益
            for s in names:
                if pool[s]:
                    point[s] = BASE
                    rows[s].append([d, BASE])
            continue

        # 换池生效（次日）
        for s in names:
            if pending[s]:
                apply_pending(s, d, kmap)

        for s in names:
            p = pool[s]
            if not p:
                continue
            ws = w[s]
            pa = prev[s]
            rebal = SPECS[s][2]
            port = 0.0
            neww = {}
            for c in p:
                kl = kmap.get(c)
                wi = ws.get(c, 0.0)
                r = 0.0
                if kl:
                    adj = kl[1] if kl[1] is not None else kl[0]
                    p0 = pa.get(c)
                    if p0 and p0 > 0 and adj and adj > 0:
                        r = adj / p0 - 1
                    pa[c] = adj
                port += wi * r
                neww[c] = wi * (1 + r)
            if rebal == 'drift':
                if 1 + port > 0:
                    for c in neww:
                        neww[c] /= (1 + port)
                w[s] = neww
            # daily：权重保持目标值（等于每日再平衡）
            pt = (point[s] if point[s] is not None else BASE) * (1 + port)
            point[s] = pt
            rows[s].append([d, round(pt, 2)])

        # 收盘后定池，次日生效
        rk_day = rank(d, kmap)
        for s in names:
            spec_pool, _w, _r, n = SPECS[s]
            if spec_pool == 'daily':
                make_pool(s, [x[0] for x in rk_day[:n]], d, kmap)
            elif spec_pool == 'monthly' and last_of_month[d]:
                if n is None:
                    n_all = len(rk_day)
                    size = max(1, n_all // 10)
                    k = int(s[3:]) - 1
                    codes = ([x[0] for x in rk_day[k * size:(k + 1) * size]] if k < 9
                             else [x[0] for x in rk_day[9 * size:]])
                else:
                    codes = [x[0] for x in rk_day[:n]]
                make_pool(s, codes, d, kmap)

    print('built %.1fs' % (time.time() - t0), flush=True)
    res = {}
    for s in names:
        pts = rows[s]
        res[s] = {'full': perf(pts), 'y10': perf(pts, '2016-12-01'),
                  'y5': perf(pts, '2021-12-01'),
                  'weekly': [pts[i] for i in range(0, len(pts), 5)]}
    meta = {'start': dates[0], 'end': dates[-1], 'days': len(dates),
            'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M')}
    json.dump({'meta': meta, 'series': res}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
    print('->', OUT, os.path.getsize(OUT))
    for s in names:
        f = res[s]['full']
        if not f:
            print('%-10s EMPTY' % s)
            continue
        print('%-10s tot %9.2f%%  cagr %6.2f%%  mdd %7.2f%%' % (s, f['tot'], f['cagr'], f['mdd']))


if __name__ == '__main__':
    main()
