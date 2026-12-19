"""
Fix V1 pocket pivot signals in pocket_pivot_daily.

Cause: V1 used "down day = close < open" while the rule is
"down day = close < previous close". This script recomputes every V1 row
with the corrected engine rule (phase 3 of detect()).

Usage:
    python scripts/fix_pocket_pivot_v1_history.py --dry-run
    python scripts/fix_pocket_pivot_v1_history.py --start 2016-01-05 --end 2026-09-11
    python scripts/fix_pocket_pivot_v1_history.py --apply
"""
import argparse
import os
import sqlite3
import sys
import time
from datetime import datetime

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT, 'src'))

from scanners.pocket_pivot import load_params  # noqa: E402

DB = os.path.join(PROJECT, 'data', 'lixinger.db')
ENGINE = 'V1'


def _prev_mean_nan(arr, w):
    """Mean of arr[i-w:i] with NaN excluded; 0 when i < w."""
    n = len(arr)
    out = np.zeros(n)
    if n <= w:
        return out
    valid = ~np.isnan(arr)
    x = np.where(valid, arr, 0.0)
    cs = np.concatenate(([0.0], np.cumsum(x)))
    cc = np.concatenate(([0], np.cumsum(valid)))
    idx = np.arange(w, n)
    s = cs[idx] - cs[idx - w]
    k = cc[idx] - cc[idx - w]
    out[idx] = np.where(k > 0, s / np.maximum(k, 1), 0.0)
    return out


def _rolling_nanstat(arr, w, fn):
    """fn(window, axis=1) over arr[k:k+w]; index k+i-w maps to i."""
    n = len(arr)
    if n < w:
        return None
    win = sliding_window_view(arr, w)
    return fn(win, axis=1)


def detect_vec(dates, o, h, l, c, v, rs_dates, rs20, rs250, p):
    """
    Vectorised port of pocket_pivot.detect() with the corrected down-day rule.
    Returns list of dicts with the same fields as detect(), limited to input rows.
    """
    n = len(c)
    if n < 120:
        return []
    SMA10_EN = p.get('sma10_check', True)
    SMA50_EN = p.get('sma50_check', True)
    SMA50_SLOPE = p.get('sma50_slope_10d', 0.002)
    SMA50_SLOPE_EN = p.get('sma50_slope_enabled', True)
    CLOSE_POS = p.get('close_position_min', 0.50)
    GREEN = p.get('require_green', True)
    VOL_LB = p.get('vol_down_lookback', 10)
    VOL_FB = p.get('vol_fallback_enabled', True)
    EXT_LB = p.get('extension_lookback', 65)
    EXT_MAX = p.get('extension_max_pct', 0.50)
    RS_THR = p.get('rs_threshold', 80)
    RS_DUAL = p.get('rs_dual_require', False)
    MA10_PROX = p.get('ma10_bounce_proximity', 0.02)
    BELOW_65H = p.get('below_65d_high', True)
    EXCL_UP = p.get('exclude_limit_up', True)

    idx = np.arange(n)
    sma10 = _prev_mean_nan(c, 10)
    sma50 = _prev_mean_nan(c, 50)

    ok = idx >= 65
    if SMA50_EN:
        ok &= (sma50 > 0) & (c > sma50)
        if SMA50_SLOPE_EN:
            prev50 = np.full(n, np.nan)
            prev50[10:] = sma50[:-10]
            with np.errstate(invalid='ignore', divide='ignore'):
                ratio = (sma50 - prev50) / prev50
            bad = (idx >= 10) & (prev50 > 0) & (ratio < SMA50_SLOPE)
            ok &= ~bad
    if SMA10_EN:
        ok &= ~((sma10 > 0) & (c <= sma10))

    with np.errstate(invalid='ignore', divide='ignore'):
        pos = np.where(h != l, (c - l) / (h - l), 1.0)
    ok &= pos >= CLOSE_POS
    if GREEN:
        ok &= ~(c <= o)
    if EXCL_UP:
        ok &= ~((h == l) & (c >= o))

    # phase 3: volume vs max volume of down days in previous VOL_LB days
    # down day = close < previous close (fixed rule)
    prev_c = np.full(n, np.nan)
    prev_c[1:] = c[:-1]
    with np.errstate(invalid='ignore'):
        down = (c < prev_c) & ~np.isnan(c) & ~np.isnan(prev_c)
    down_vol = np.where(down, v, 0.0)
    has_down = np.zeros(n, bool)
    max_down_vol = np.zeros(n)
    if VOL_LB > 0 and n > VOL_LB:
        wv = sliding_window_view(down_vol, VOL_LB)
        wd = sliding_window_view(down, VOL_LB)
        # for i >= 65, i - VOL_LB >= 0 and window k = i - VOL_LB
        kk = idx[65:] - VOL_LB
        has_down[65:] = wd[kk].any(axis=1)
        max_down_vol[65:] = wv[kk].max(axis=1)

    use_down = has_down & (max_down_vol > 0)
    vol_ok = np.zeros(n, bool)
    vol_ratio = np.zeros(n)
    with np.errstate(invalid='ignore', divide='ignore'):
        vol_ok[use_down] = v[use_down] > max_down_vol[use_down]
        vol_ratio[use_down] = v[use_down] / max_down_vol[use_down]
    rest = ~use_down
    if VOL_FB:
        ma50v = _prev_mean_nan(v, 50)
        with np.errstate(invalid='ignore', divide='ignore'):
            fb_fail = rest & (idx >= 50) & (ma50v > 0) & (v <= ma50v * 1.5)
        vol_ok |= rest & ~fb_fail
        with np.errstate(invalid='ignore', divide='ignore'):
            vol_ratio[rest] = np.where(ma50v[rest] > 0, v[rest] / ma50v[rest], 0.0)
    else:
        vol_ok |= rest
    ok &= vol_ok

    # phase 4: extension zone
    if EXT_LB > 0 and n > EXT_LB:
        wc = sliding_window_view(c, EXT_LB)
        kk = idx[65:] - EXT_LB
        valid = ~np.isnan(wc[kk])
        any_valid = valid.any(axis=1)
        lo = np.nanmin(np.where(valid, wc[kk], np.nan), axis=1)
        hi = np.nanmax(np.where(valid, wc[kk], np.nan), axis=1)
        fail = np.zeros(n, bool)
        with np.errstate(invalid='ignore', divide='ignore'):
            fail[65:] |= any_valid & (lo > 0) & (c[65:] > lo * (1 + EXT_MAX))
        if BELOW_65H:
            fail[65:] |= any_valid & (c[65:] > hi)
        ok &= ~fail

    # phase 5: RS filter (rs_info semantics: latest row with date <= signal date)
    rs_dates = np.asarray(rs_dates, dtype=np.int64)
    rs20 = np.asarray(rs20, dtype=float)
    rs250 = np.asarray(rs250, dtype=float)
    cand = np.where(ok)[0]
    d_int = np.array([int(str(d).replace('-', '')) for d in dates], dtype=np.int64)
    if len(cand) and len(rs_dates):
        pos_rs = np.searchsorted(rs_dates, d_int[cand], side='right') - 1
        has_rs = pos_rs >= 0
        r20 = np.where(has_rs, rs20[np.maximum(pos_rs, 0)], 0.0)
        r250 = np.where(has_rs, rs250[np.maximum(pos_rs, 0)], 0.0)
        if RS_DUAL:
            keep = (~has_rs) | (r20 >= RS_THR) & (r250 >= RS_THR)
        else:
            keep = (~has_rs) | (r20 >= RS_THR) | (r250 >= RS_THR)
        cand = cand[keep]
        r20 = r20[keep]
        r250 = r250[keep]
        has_rs = has_rs[keep]
    else:
        r20 = np.zeros(len(cand))
        r250 = np.zeros(len(cand))
        has_rs = np.zeros(len(cand), bool)

    out = []
    prev_c_ok = True
    if len(cand):
        cand_dates = d_int[cand]
        for j, i in enumerate(cand):
            ptype = 'continuation'
            if sma10[i] > 0 and l[i] <= sma10[i] * (1 + MA10_PROX) and i > 0:
                yc = c[i - 1] if i - 1 >= 0 else np.nan
                if prev_c_ok and not np.isnan(yc) and yc and c[i] > yc:
                    ptype = '10ma_bounce'
            out.append({
                'date': dates[i],
                'close': float(c[i]),
                'volume': float(v[i]),
                'close_position': round(float(pos[i]), 2),
                'vol_ratio': round(float(vol_ratio[i]), 2) if vol_ratio[i] else 0,
                'sma50': round(float(sma50[i]), 2),
                'sma10': round(float(sma10[i]), 2),
                'rs_20': int(r20[j]) if has_rs[j] else 0,
                'rs_250': int(r250[j]) if has_rs[j] else 0,
                'pivot_type': ptype,
            })
    return out


def load_stocks(conn, start, end):
    """Stocks with at least one daily_kline_adj row in range."""
    rows = conn.execute(
        "SELECT DISTINCT stock_code FROM daily_kline WHERE date>=? AND date<=? ORDER BY stock_code",
        (start, end)).fetchall()
    return [r[0] for r in rows]


def load_names(conn):
    return {r[0]: (r[1] or '') for r in conn.execute("SELECT stock_code, name FROM stock_basic")}


def load_rs(conn, code, end):
    rows = conn.execute(
        "SELECT date, rps_20, rps_250 FROM stock_rs_daily WHERE stock_code=? AND date<=? "
        "ORDER BY date", (code, end)).fetchall()
    dates = [int(str(r[0]).replace('-', '')) for r in rows]
    rs20 = [r[1] or 0 for r in rows]
    rs250 = [r[2] or 0 for r in rows]
    return dates, rs20, rs250


def fetch_v1_rows(conn, start, end):
    rows = conn.execute(
        "SELECT date, stock_code, pivot_type, vol_ratio, close_position, rps_20, rps_250, "
        "sma10, sma60, pct_from_ma10, gain_pct, b1_overlap, close, volume, stock_name "
        "FROM pocket_pivot_daily WHERE engine_version=? AND date>=? AND date<=?",
        (ENGINE, start, end)).fetchall()
    return rows


def diff_stats(old_rows, new_rows):
    old = {(r[0], r[1]): r for r in old_rows}
    new = {(r['date'], r['stock_code']): r for r in new_rows}
    removed = [k for k in old if k not in new]
    added = [k for k in new if k not in old]
    changed = []
    for k in old:
        if k in new:
            o = old[k]
            nr = new[k]
            if (o[2] or '') != nr['pivot_type'] or (o[3] or 0) != nr['vol_ratio'] or (o[4] or 0) != nr['close_position']:
                changed.append(k)
    return len(old), len(new), len(removed), len(added), len(changed)


def main():
    ap = argparse.ArgumentParser(description='Fix V1 pocket pivot history')
    ap.add_argument('--start', default=None)
    ap.add_argument('--end', default=None)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()

    conn = sqlite3.connect(DB, timeout=60)
    conn.row_factory = sqlite3.Row
    rng = conn.execute(
        "SELECT MIN(date), MAX(date) FROM pocket_pivot_daily WHERE engine_version=?", (ENGINE,)).fetchone()
    if rng is None or rng[0] is None:
        print('[fix-pp] no V1 rows')
        return
    start = args.start or rng[0]
    end = args.end or rng[1]
    print(f'[fix-pp] range {start} .. {end}  params=' +
          str({k: load_params().get(k) for k in ['sma10_check', 'sma50_check', 'sma50_slope_enabled',
                                                 'rs_threshold', 'vol_fallback_enabled', 'below_65d_high']}))

    names = load_names(conn)
    stocks = load_stocks(conn, start, end)
    print(f'[fix-pp] stocks with bars in range: {len(stocks)}')

    t0 = time.time()
    new_rows = []
    p = load_params()
    for si, code in enumerate(stocks, 1):
        rows = conn.execute(
            "SELECT date, open, high, low, close, volume FROM daily_kline_adj "
            "WHERE stock_code=? AND date<=? ORDER BY date", (code, end)).fetchall()
        if len(rows) < 120:
            continue
        dates = [r[0] for r in rows]
        o = np.array([np.nan if r[1] is None else float(r[1]) for r in rows])
        h = np.array([np.nan if r[2] is None else float(r[2]) for r in rows])
        l = np.array([np.nan if r[3] is None else float(r[3]) for r in rows])
        c = np.array([np.nan if r[4] is None else float(r[4]) for r in rows])
        v = np.array([np.nan if r[5] is None else float(r[5]) for r in rows])
        rs_dates, rs20, rs250 = load_rs(conn, code, end)
        sigs = detect_vec(dates, o, h, l, c, v, rs_dates, rs20, rs250, p)
        name = names.get(code, '')
        for s in sigs:
            if s['date'] < start or s['date'] > end:
                continue
            new_rows.append({
                'date': s['date'], 'stock_code': code, 'stock_name': name,
                'pivot_type': s['pivot_type'], 'vol_ratio': s['vol_ratio'],
                'close_position': s['close_position'],
                'rps_20': s['rs_20'], 'rps_250': s['rs_250'],
                'sma10': s['sma10'], 'sma60': None, 'pct_from_ma10': None,
                'gain_pct': None, 'b1_overlap': 0,
                'close': s['close'], 'volume': s['volume'],
            })
        if si % 1000 == 0:
            print(f'[fix-pp] {si}/{len(stocks)} stocks  {len(new_rows)} signals  '
                  f'{time.time()-t0:.0f}s', flush=True)

    old_rows = fetch_v1_rows(conn, start, end)
    old_n, new_n, removed_n, added_n, changed_n = diff_stats(old_rows, new_rows)
    print(f'[fix-pp] old={old_n} new={new_n} removed={removed_n} added={added_n} changed={changed_n} '
          f'({time.time()-t0:.0f}s)')
    if args.dry_run and not args.apply:
        print('[fix-pp] dry-run: no writes')
        conn.close()
        return

    old_by_key = {(r[0], r[1]): r for r in old_rows}
    new_by_key = {(r['date'], r['stock_code']): r for r in new_rows}
    # show a few examples
    shown = 0
    for k in list(old_by_key)[:200000]:
        if k not in new_by_key and shown < 5:
            r = old_by_key[k]
            print(f'[fix-pp] REMOVED {k[0]} {k[1]} {r[2]} vr={r[3]}')
            shown += 1
    shown = 0
    for k in list(new_by_key)[:200000]:
        if k not in old_by_key and shown < 5:
            r = new_by_key[k]
            print(f'[fix-pp] ADDED   {k[0]} {k[1]} {r["pivot_type"]} vr={r["vol_ratio"]}')
            shown += 1

    sql = ("INSERT OR REPLACE INTO pocket_pivot_daily "
           "(date,stock_code,stock_name,engine_version,pivot_type,b1_overlap,gain_pct,"
           "vol_ratio,close_position,rps_20,rps_250,sma10,sma60,pct_from_ma10,close,volume) "
           "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    cur = conn.cursor()
    cur.execute("DELETE FROM pocket_pivot_daily WHERE engine_version=? AND date>=? AND date<=?",
                (ENGINE, start, end))
    batch = []
    for r in new_rows:
        batch.append((r['date'], r['stock_code'], r['stock_name'], ENGINE, r['pivot_type'],
                      int(r['b1_overlap']), r['gain_pct'], r['vol_ratio'], r['close_position'],
                      r['rps_20'], r['rps_250'], r['sma10'], r['sma60'], r['pct_from_ma10'],
                      r['close'], r['volume']))
        if len(batch) >= 5000:
            cur.executemany(sql, batch)
            batch = []
    if batch:
        cur.executemany(sql, batch)
    conn.commit()
    print(f'[fix-pp] wrote {new_n} rows  {time.time()-t0:.0f}s')
    conn.close()


if __name__ == '__main__':
    main()
