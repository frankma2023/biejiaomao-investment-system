"""
口袋支点 V2 识别引擎 — 供 pattern-scan 实时使用

v3.3 (2027-01-02): 用户逐项定稿。
- 结构优先取 mw_signal_daily 的 H/L/C/B1/B2，无 MW 信号时用缠论笔兜底
- base / continuation / 10ma_bounce 三类按 PRD 各自判定
- 打开 SMA60 斜率检查（SMA60 高于 lookback 个交易日前）
- 下跌日 = close < open
- RPS 缺失跳过（RPS20>=80 或 RPS250>=80）
- 真实 B1/B2 日期参与判定，b1_overlap 可触发
"""
import sys, os, sqlite3, yaml
from datetime import datetime

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SRC_DIR))
if SRC_DIR not in sys.path: sys.path.insert(0, SRC_DIR)

DB_PATH = os.path.join(PROJECT_ROOT, "data", "lixinger.db")

ENGINE_META = {
    "name": "pocket_pivot_v2",
    "display_name": "口袋支点V2",
    "category": "breakout",
    "version": "3.3",
    "description": "多周期缠论H/L/C口袋支点检测，base/continuation/10ma_bounce"
}

DEFAULTS = {
    'sma_fast': 10, 'sma_slow': 60,
    'sma60_slope_enabled': True, 'sma60_slope_lookback': 10,
    'rps_threshold': 80,
    'base_min_gain_pct': 3.0, 'close_position_min': 0.50,
    'vol_lookback': 10, 'max_pct_from_ma10': 25.0,
    'ma10_touch_proximity': 0.02, 'min_days_from_l': 3,
    'b1_window_days': 20,
}


def load_params():
    cfg_path = os.path.join(PROJECT_ROOT, "config", "market", "pocket_pivot_v2.yaml")
    out = dict(DEFAULTS)
    if os.path.exists(cfg_path):
        with open(cfg_path, encoding='utf-8') as f:
            cfg = yaml.safe_load(f) or {}
        out.update(cfg.get('pocket_pivot_v2', {}))
    return out


def sma(values, n):
    clean = [v for v in values if v is not None]
    if len(clean) < n: return None
    return sum(clean[-n:]) / n


def _sma_series(klines, n):
    """滚动的 n 日均线（含当日），长度与 klines 一致。"""
    out = [None] * len(klines)
    s = 0.0
    for i, k in enumerate(klines):
        c = k.get('close')
        if c is None:
            continue
        s += c
        if i >= n:
            s -= klines[i - n]['close']
        if i >= n - 1:
            out[i] = s / n
    return out


def _get_mw_structures(code, dates):
    """mw_signal_daily 里的 H/L/C/B1/B2 结构；没有则返回空列表。"""
    try:
        db = sqlite3.connect(DB_PATH, timeout=30)
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT h_date, h_price, l_date, l_price, c_start, c_end, b1_date, b2_date, decline_pct "
            "FROM mw_signal_daily WHERE stock_code=? ORDER BY h_date", (code,)).fetchall()
        db.close()
    except sqlite3.Error:
        return []
    ds = set(dates)
    out = []
    for r in rows:
        if r['h_date'] not in ds or r['l_date'] not in ds:
            continue
        out.append({
            'h_date': r['h_date'], 'h_price': r['h_price'],
            'l_date': r['l_date'], 'l_price': r['l_price'],
            'c_start': r['c_start'], 'c_end': r['c_end'],
            'b1_date': r['b1_date'], 'b2_date': r['b2_date'],
            'decline_pct': r['decline_pct'],
        })
    return out


def _get_all_structures(code, klines):
    """优先 MW 的 H/L/C/B1/B2；无 MW 信号时退回缠论笔峰谷。"""
    dates = [k['date'] for k in klines]
    mw = _get_mw_structures(code, dates)
    if mw:
        return mw

    n = len(klines)
    structures = []
    try:
        from chanlun_structure import get_bi_list, get_bi_peaks
        bi_list = get_bi_list(code)
        if not bi_list:
            return []
        peaks = get_bi_peaks(bi_list)
        if len(peaks) < 2:
            return []
        for i in range(len(peaks) - 1):
            h_peak = peaks[i]
            if h_peak['date'] not in dates:
                continue
            h_idx = dates.index(h_peak['date'])
            if h_idx >= n - 3:
                continue
            l_idx = h_idx + 1
            l_price = klines[l_idx]['close']
            for j in range(h_idx + 1, min(h_idx + 120, n)):
                if klines[j]['close'] < l_price:
                    l_price = klines[j]['close']
                    l_idx = j
            c_end = min(l_idx + 60, n - 1)
            if i + 1 < len(peaks) and peaks[i + 1]['date'] in dates:
                next_h_idx = dates.index(peaks[i + 1]['date'])
                c_end = min(c_end, next_h_idx - 1)
            decline_pct = round((h_peak['price'] - l_price) / h_peak['price'] * 100, 2)
            structures.append({
                'h_date': h_peak['date'], 'h_price': h_peak['price'],
                'l_date': dates[l_idx], 'l_price': l_price,
                'c_start': dates[l_idx], 'c_end': dates[c_end],
                'b1_date': None, 'b2_date': None,
                'decline_pct': decline_pct,
            })
    except Exception:
        pass
    return structures


def _down_vol_max(klines, idx, lookback):
    """前 lookback 日的最大下跌量。下跌日 = 收盘 < 开盘（书稿 L1127 口径）。"""
    vals = []
    for i in range(max(0, idx - lookback), idx):
        k = klines[i]
        if k['close'] < k['open']:
            vals.append(k['volume'])
    return max(vals) if vals else None


def _evaluate(klines, idx, structure, rps20, rps250, params, sma10, sma60, sma60_prev, dates):
    today = klines[idx]
    o, h, l, c, v = today['open'], today['high'], today['low'], today['close'], today['volume']
    if c <= 0 or v <= 0: return None
    if sma10 is None or sma60 is None: return None

    # ── 全局趋势闸门（PRD §4 步骤2）──
    if not (c > sma60 and c > sma10): return None
    if params['sma60_slope_enabled']:
        if sma60_prev is None or sma60 <= sma60_prev: return None

    # ── RPS（缺数据跳过）──
    if rps20 is None or rps250 is None: return None
    if not (rps20 >= params['rps_threshold'] or rps250 >= params['rps_threshold']): return None

    l_i = dates.index(structure['l_date'])
    b1 = structure.get('b1_date')
    b2 = structure.get('b2_date')
    b1_i = dates.index(b1) if b1 in dates else None
    b2_i = dates.index(b2) if b2 in dates else None
    c_end = structure.get('c_end')
    c_end_i = dates.index(c_end) if c_end in dates else None

    if idx < l_i: return None

    # ── 位置分区 ──
    if b1_i is not None:
        if idx <= b1_i:
            zone = 'base'
        elif idx <= (b2_i - 1 if b2_i is not None else b1_i + params['b1_window_days']):
            zone = 'continuation'
        else:
            zone = '10ma_bounce'
    else:
        if idx <= (c_end_i if c_end_i is not None else min(l_i + 30, len(klines) - 1)):
            zone = 'base'
        else:
            zone = '10ma_bounce'

    days_from_l = idx - l_i
    if days_from_l < params['min_days_from_l']: return None

    # ── 量：今日量 > 前 10 日最大下跌量 ──
    dv = _down_vol_max(klines, idx, params['vol_lookback'])
    if dv is not None and v <= dv: return None

    gain_pct = (c - klines[idx - 1]['close']) / klines[idx - 1]['close'] * 100 if idx > 0 else 0.0
    close_pos = (c - l) / (h - l) if h > l else 1.0
    pivot_type = None
    b1_overlap = False

    if zone == 'base':
        if gain_pct < params['base_min_gain_pct']: return None
        if close_pos < params['close_position_min']: return None
        if c <= o: return None
        pct_ma10 = (c - sma10) / sma10 * 100
        if pct_ma10 > params['max_pct_from_ma10']: return None
        prev_highs = [klines[i]['high'] for i in range(max(0, idx - 10), idx)]
        if prev_highs and h < max(prev_highs): return None
        pivot_type = 'base'
        b1_overlap = (b1_i == idx)

    elif zone == 'continuation':
        if l > sma10 * (1 + params['ma10_touch_proximity']): return None
        if c <= o: return None
        pivot_type = 'continuation'

    else:  # 10ma_bounce
        if not (sma60 > sma10): return None
        if l > sma10 * (1 + params['ma10_touch_proximity']): return None
        if not (c > klines[idx - 1]['close']): return None
        pivot_type = '10ma_bounce'

    base_depth = structure.get('decline_pct') or 0
    type_cn = {'base': '基部', 'continuation': '延续', '10ma_bounce': '10日反弹'}[pivot_type]
    desc = type_cn + (' ★B1重合' if b1_overlap else '') + ' | 涨' + str(round(gain_pct, 1)) + '% | 盘整' + str(days_from_l) + '天'
    return {
        'type': 'bullish',
        'date': today['date'],
        'pivot_type': pivot_type,
        'b1_overlap': b1_overlap,
        'gain_pct': round(gain_pct, 2),
        'close_position': round(close_pos, 2),
        'details': {
            'signal_type': f'PP-{pivot_type}' + ('+B1' if b1_overlap else ''),
            'description': desc,
            'h_date': structure.get('h_date'), 'l_date': structure.get('l_date'),
            'c_days': days_from_l, 'base_depth': base_depth,
            'rps_20': rps20, 'rps_250': rps250,
        }
    }


def detect(klines, params=None):
    """多周期扫描所有历史 bi 峰谷对中的口袋支点"""
    code = None
    for k in klines:
        if k.get('stock_code'):
            code = k['stock_code']
            break
    if not code: return []
    if params is None: params = load_params()

    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    rps20_map, rps250_map = {}, {}
    try:
        for r in db.execute("SELECT date, rps_20, rps_250 FROM stock_rs_daily WHERE stock_code=?", (code,)):
            rps20_map[r['date']] = r['rps_20']
            rps250_map[r['date']] = r['rps_250']
    except sqlite3.OperationalError:
        pass
    db.close()

    structures = _get_all_structures(code, klines)

    dates = [k['date'] for k in klines]
    sma10s = _sma_series(klines, params['sma_fast'])
    sma60s = _sma_series(klines, params['sma_slow'])
    lb = params['sma60_slope_lookback']

    # 每个结构预先算出有效日期范围（供快速跳过）
    ex = []
    for s in structures:
        if s['l_date'] not in dates: continue
        l_i = dates.index(s['l_date'])
        b1_i = dates.index(s['b1_date']) if s.get('b1_date') in dates else None
        b2_i = dates.index(s['b2_date']) if s.get('b2_date') in dates else None
        if b1_i is not None:
            end_i = b2_i - 1 if b2_i is not None else b1_i + params['b1_window_days']
        else:
            end_i = dates.index(s['c_end']) if s.get('c_end') in dates else min(l_i + 30, len(klines) - 1)
        end_i = min(end_i, len(klines) - 1)
        ex.append((l_i, end_i, s))

    signals = []
    for idx in range(len(klines)):
        if klines[idx].get('close') is None or klines[idx].get('volume') is None:
            continue
        d = klines[idx]['date']
        rps20 = rps20_map.get(d); rps250 = rps250_map.get(d)
        if rps20 is None or rps250 is None: continue
        if not (rps20 >= params['rps_threshold'] or rps250 >= params['rps_threshold']): continue
        prev = sma60s[idx - lb] if idx >= lb else None
        hit = False
        for l_i, end_i, s in ex:
            if l_i <= idx <= end_i:
                r = _evaluate(klines, idx, s, rps20, rps250, params,
                              sma10s[idx], sma60s[idx], prev, dates)
                if r:
                    signals.append(r)
                    hit = True
                    break
                # 同一 idx 继续看下一个结构（若存在重叠）
        if not hit:
            r = _evaluate_bounce(klines, idx, rps20, rps250, params,
                                 sma10s[idx], sma60s[idx], prev)
            if r:
                signals.append(r)
    return signals


def _evaluate_bounce(klines, idx, rps20, rps250, params, sma10, sma60, sma60_prev):
    """10 日线反弹：上升趋势中，不限于 C/P 区间（PRD §4.3）。"""
    today = klines[idx]
    o, h, l, c, v = today['open'], today['high'], today['low'], today['close'], today['volume']
    if c is None or v is None or c <= 0 or v <= 0:
        return None
    if sma10 is None or sma60 is None:
        return None
    if not (c > sma60 and c > sma10):
        return None
    if params['sma60_slope_enabled'] and (sma60_prev is None or sma60 <= sma60_prev):
        return None
    if rps20 is None or rps250 is None:
        return None
    if not (rps20 >= params['rps_threshold'] or rps250 >= params['rps_threshold']):
        return None
    if not (sma60 > sma10):
        return None
    if l > sma10 * (1 + params['ma10_touch_proximity']):
        return None
    if idx == 0 or not (c > klines[idx - 1]['close']):
        return None
    dv = _down_vol_max(klines, idx, params['vol_lookback'])
    if dv is not None and v <= dv:
        return None
    prev_c = klines[idx - 1]['close']
    gain_pct = (c - prev_c) / prev_c * 100 if prev_c else 0.0
    close_pos = (c - l) / (h - l) if h > l else 1.0
    desc = '10日反弹 | 涨' + str(round(gain_pct, 1)) + '% | 回踩MA10'
    return {
        'type': 'bullish',
        'date': today['date'],
        'pivot_type': '10ma_bounce',
        'b1_overlap': False,
        'gain_pct': round(gain_pct, 2),
        'close_position': round(close_pos, 2),
        'details': {
            'signal_type': 'PP-10ma_bounce',
            'description': desc,
            'c_days': None, 'base_depth': None,
            'rps_20': rps20, 'rps_250': rps250,
        },
    }
