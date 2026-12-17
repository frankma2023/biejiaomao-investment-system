# -*- coding: utf-8 -*-
"""100 万配置计划：盘后逐品种评估「该加还是该减，目标仓位多少」。

规则全部来自 config/portfolio/100w_2026Q4.yaml（价格档位，不含日历）。
输出：
  data/portfolio/latest.json      当日结果
  data/portfolio/history.jsonl    追加记录（每日一行）
  web/portfolio/index.html        看板

用法：
  python scripts/portfolio_daily_check.py
  python scripts/portfolio_daily_check.py --date 2026-12-11
  python scripts/portfolio_daily_check.py --no-html
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import date

import yaml

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(PROJECT_DIR, 'data', 'lixinger.db')
CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', '200w_2026q4.yaml')
HOLD_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'holdings.yaml')
OUT_JSON = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'latest.json')
OUT_HTML = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'index.html')
OUT_ADVICE = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'advice.html')
OUT_PLAN = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'plan-200w.html')
CACHE_US10Y = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'us10y_cache.json')

C = {
    'up': '#ef4444', 'down': '#10b981', 'add': '#10b981', 'cut': '#ef4444',
    'hold': '#94a3b8', 'ink': '#e8edf5', 'mute': '#8b98ab',
}


# ---------------------------------------------------------------- 数据层
def connect():
    return sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True)


def index_closes(conn, code, end_date, limit=1400):
    rows = conn.execute(
        "SELECT date, close FROM index_daily_kline WHERE stock_code=? AND kline_type='normal' "
        "AND date<=? AND close IS NOT NULL ORDER BY date DESC LIMIT ?",
        (code, end_date, limit)).fetchall()
    rows.reverse()
    return [(d, float(v)) for d, v in rows]


def microcap_closes(conn, index_type, end_date, limit=1400):
    rows = conn.execute(
        "SELECT date, point FROM microcap_index_daily WHERE index_type=? AND date<=? "
        "AND point IS NOT NULL ORDER BY date DESC LIMIT ?",
        (index_type, end_date, limit)).fetchall()
    rows.reverse()
    return [(d, float(v)) for d, v in rows]


def gold_closes(conn, source, end_date, limit=1600):
    rows = conn.execute(
        "SELECT date, close FROM gold_daily WHERE source=? AND date<=? AND close IS NOT NULL "
        "ORDER BY date DESC LIMIT ?", (source, end_date, limit)).fetchall()
    rows.reverse()
    return [(d, float(v)) for d, v in rows]


def turnover_series(conn, codes, end_date, limit=40):
    ph = ','.join('?' * len(codes))
    rows = conn.execute(
        f"SELECT date, SUM(amount) FROM index_daily_kline WHERE stock_code IN ({ph}) "
        f"AND kline_type='normal' AND date<=? GROUP BY date ORDER BY date DESC LIMIT ?",
        (*codes, end_date, limit)).fetchall()
    out = [(d, float(v) / 1e8) for d, v in rows if v]
    out.reverse()
    return out           # 亿元


def pe_series(conn, code, end_date, limit=800):
    rows = conn.execute(
        "SELECT date, pe_ttm FROM index_fundamental_daily WHERE stock_code=? AND date<=? "
        "AND pe_ttm IS NOT NULL AND pe_ttm>0 ORDER BY date DESC LIMIT ?",
        (code, end_date, limit)).fetchall()
    rows.reverse()
    return [(d, float(v)) for d, v in rows]


def metric_series(conn, code, col, end_date, limit):
    """取某个估值列的历史序列。PE/PB 只保留正值（负值来自整体亏损，不可比）。"""
    sql = (f"SELECT date, {col} FROM index_fundamental_daily WHERE stock_code=? "
           f"AND date<=? AND {col} IS NOT NULL")
    if col in ('pe_ttm', 'pb'):
        sql += f" AND {col}>0"
    sql += " ORDER BY date DESC LIMIT ?"
    rows = conn.execute(sql, (code, end_date, limit)).fetchall()
    rows.reverse()
    return [(d, float(v)) for d, v in rows]


def val_block(conn, code, end_date, window_days=750):
    """一只指数的估值读数：绝对值 + 3 年分位 + 全历史分位。

    分位口径：窗口内「不高于当日值」的样本占比。PE/PB 越高越贵，分位越高越贵；
    股息率相反——分位越低表示越贵（收益率被价格压低）。
    """
    out = {'code': code, 'window_days': window_days}
    for col, key in (('pe_ttm', 'pe'), ('pb', 'pb'), ('dyr', 'dyr')):
        ser = metric_series(conn, code, col, end_date, 3400)
        if len(ser) < 60:
            out[key] = None
            continue
        cur = ser[-1][1]
        p3 = pctile(ser, window_days)
        allv = [v for _, v in ser]
        fpct = sum(1 for v in allv if v <= cur) / len(allv) * 100
        scale = 100.0 if key == 'dyr' else 1.0     # 股息率存的是小数，展示用百分数
        out[key] = {'value': cur * scale,
                    'pct3': round(p3['pct'], 1) if p3 else None,
                    'med3': p3['med'] * scale if p3 else None,
                    'n_win': p3['n'] if p3 else None,
                    'start_win': p3['start'] if p3 else None,
                    'pct_all': round(fpct, 1), 'n_all': len(allv),
                    'start_all': ser[0][0], 'date': ser[-1][0]}
    return out


def cn_yield_block(conn, end_date):
    """中国国债收益率（%）：1 年与 10 年，附 3 年分位。"""
    rows = conn.execute(
        "SELECT date, y2, y10 FROM bond_yield_daily WHERE date<=? ORDER BY date DESC LIMIT 800",
        (end_date,)).fetchall()
    if not rows:
        return None
    rows.reverse()
    s10 = [(r[0], float(r[2])) for r in rows if r[2] is not None]
    s2 = [(r[0], float(r[1])) for r in rows if r[1] is not None]
    p10 = pctile(s10, 750) if len(s10) >= 60 else None
    p2 = pctile(s2, 750) if len(s2) >= 60 else None
    return {'date': rows[-1][0],
            'y10': s10[-1][1] if s10 else None,
            'y10_pct3': round(p10['pct'], 1) if p10 else None,
            'y2': s2[-1][1] if s2 else None,
            'y2_pct3': round(p2['pct'], 1) if p2 else None}


def us10y_latest(conn, end_date):
    """美国 10 年期国债收益率（%）。akshare 为主，缓存兜底。"""
    cached = None
    if os.path.exists(CACHE_US10Y):
        try:
            with open(CACHE_US10Y, encoding='utf-8') as f:
                cached = json.load(f)
        except Exception:
            cached = None
    try:
        import akshare as ak
        start = end_date.replace('-', '')
        start = str(int(start[:4]) - 2) + start[4:]   # 取两年，供画图与相对位置判断
        df = ak.bond_zh_us_rate(start_date=start)
        col = [c for c in df.columns if '美国国债收益率10年' in c][0]
        dcol = df.columns[0]
        rows = [(str(r[dcol])[:10], r[col]) for _, r in df.iterrows()]
        rows = [(d, float(v)) for d, v in rows if v == v and v is not None]
        rows = [r for r in rows if r[0] <= end_date]
        if rows:
            d, v = rows[-1]
            path = [[d_, round(v_, 4)] for d_, v_ in rows[-500:]]
            try:                       # 缓存写失败不能丢掉已取到的值
                os.makedirs(os.path.dirname(CACHE_US10Y), exist_ok=True)
                with open(CACHE_US10Y, 'w', encoding='utf-8') as f:
                    json.dump({'date': d, 'value': v, 'path': path}, f)
            except Exception:          # noqa: BLE001
                pass
            return {'value': v, 'date': d, 'source': 'akshare bond_zh_us_rate', 'path': path}
    except Exception as e:                     # noqa: BLE001
        note = f'{type(e).__name__}: {e}'
    else:
        note = 'akshare 返回空'
    if cached:
        return {'value': cached['value'], 'date': cached['date'],
                'source': f'缓存（{note}）', 'path': cached.get('path')}
    return {'value': None, 'date': None, 'source': f'不可用（{note}）'}


# ---------------------------------------------------------------- 规则层
def dd_from_peak(series, peak_days):
    win = series[-peak_days:]
    if not win:
        return None
    peak = max(v for _, v in win)
    peak_date = max(win, key=lambda x: x[1])[0]
    last = series[-1][1]
    return {'last': last, 'peak': peak, 'peak_date': peak_date,
            'dd': last / peak - 1.0, 'n': len(win)}


def dd_path(series, peak_days):
    """回撤路径（百分数），用于找档位穿越日。"""
    win = series[-peak_days:]
    peak = None
    out = []
    for d, v in win:
        peak = v if peak is None else max(peak, v)
        out.append((d, (v / peak - 1.0) * 100))
    return out


def days_since_cross(path, thr):
    """最近一次「从上方跌破 thr」距今多少个交易日；窗口内从未跌破返回 None。"""
    idx = None
    for i in range(1, len(path)):
        if path[i - 1][1] > thr >= path[i][1]:
            idx = i
    if idx is None:
        return None
    return len(path) - 1 - idx


def apply_dd_stages(rule, ser):
    """按回撤深度选档，并做「持续时间确认」：刚跌破的档位要等 confirm_days 才生效。"""
    d = dd_from_peak(ser, rule['peak_days'])
    path = dd_path(ser, rule['peak_days'])
    confirm = int(rule.get('confirm_days', 0) or 0)
    stages = rule['stages']
    cur = d['dd'] * 100

    hit = None
    for i, s in enumerate(stages):
        if cur <= s['max_dd']:
            hit = i
            break
    if hit is None:
        hit = len(stages) - 1

    pending = None
    weight = float(stages[hit]['weight'])
    why = stages[hit]['why']
    thr = stages[hit]['max_dd']
    if confirm and thr != 0:
        since = days_since_cross(path, thr)
        if since is not None and since < confirm:
            pending = {'thr': thr, 'days': since, 'need': confirm,
                       'prev_weight': float(stages[hit + 1]['weight']) if hit + 1 < len(stages) else float(stages[hit]['weight']),
                       'next_weight': float(stages[hit]['weight']),
                       'label': f'跌破 {thr:g}% 仅 {since} 个交易日，需满 {confirm} 日'}
            nxt = hit + 1 if hit + 1 < len(stages) else hit
            weight = float(stages[nxt]['weight'])

    d.update({'cur': cur, 'stage_thr': thr, 'pending': pending, 'path': path})
    return weight, why, d


def pctile(series, window_days):
    win = series[-window_days:]
    if len(win) < 60:
        return None
    vals = [v for _, v in win]
    cur = vals[-1]
    pct = sum(1 for v in vals if v <= cur) / len(vals) * 100
    return {'value': cur, 'pct': pct, 'n': len(vals), 'start': win[0][0], 'end': win[-1][0],
            'min': min(vals), 'max': max(vals), 'med': sorted(vals)[len(vals) // 2],
            'series': [[d, round(v, 4)] for d, v in win]}


def pick_stage(stages, key, value, mode):
    """stages 按顺序匹配，命中第一条。mode: 'le'（value<=阈值）或 'ge'（value>=阈值）。"""
    for s in stages:
        thr = s.get(key)
        if thr is None:
            continue
        if (mode == 'le' and value <= thr) or (mode == 'ge' and value >= thr):
            return s
    return stages[-1]


def eval_legs(conn, s, end_date):
    """按腿分别打分：每条腿有自己的估值规则与份额，权重按份额加权。

    两条腿的规则可以不同口径：
      kind=valuation  按 PE 分位（越低越便宜）
      kind=yield_abs  按绝对股息率（越高越便宜），用于「盯股息率不看分位」的场景
    """
    legs, tw = [], 0.0
    for leg in s['legs']:
        rule = leg['rule']
        code = leg.get('code') or rule.get('code')
        kind = rule.get('kind', 'valuation')
        if kind == 'yield_abs':
            ser = metric_series(conn, code, 'dyr', end_date, 3400)
            if len(ser) < 60:
                return None
            vals = [v for _, v in ser]
            p = {'value': vals[-1], 'pct': None, 'n': len(vals), 'start': ser[0][0],
                 'med': sorted(vals)[len(vals) // 2]}
            st = pick_stage(rule['stages'], 'min_yield', p['value'], 'ge')
            metric = 'dyr'
        else:
            p = pctile(pe_series(conn, code, end_date, rule['window_days'] + 10),
                       rule['window_days'])
            if not p:
                return None
            st = pick_stage(rule['stages'], 'max_pct', p['pct'], 'le')
            metric = 'pe'
        w = float(st['weight'])
        tw += float(leg['share']) * w
        vb = val_block(conn, code, end_date, rule.get('window_days', 750))
        if metric == 'dyr':
            why_txt = '股息率 %.2f%%（配 %.2f）' % (p['value'] * 100, w)
        else:
            why_txt = 'PE %.0f%% 分位（配 %.2f）' % (p['pct'], w)
        legs.append({'id': leg['id'], 'name': leg['name'], 'code': code,
                     'share': float(leg['share']), 'weight': round(w, 3),
                     'target_wan': round(s['cap_wan'] * float(leg['share']) * w, 1),
                     'why': st['why'], 'metric': metric,
                     'mval': round(p['value'], 6), 'mpct': None if p['pct'] is None else round(p['pct'], 1),
                     'pe_pct': None if p['pct'] is None else round(p['pct'], 1),
                     'n': p['n'], 'start': p['start'], 'med': p['med'], 'val': vb,
                     'why_txt': why_txt})
    weight = tw
    why = '；'.join(l['why_txt'] for l in legs)
    target = round(s['cap_wan'] * weight, 1)
    return {'id': s['id'], 'name': s['name'], 'role': s['role'], 'cap_wan': s['cap_wan'],
            'weight': round(weight, 3), 'target_wan': target, 'why': why,
            'evidence': {'date': end_date, 'legs': legs}, 'legs': legs,
            'instruments': s['instruments']}


def eval_sleeve(conn, s, end_date):
    if s.get('legs'):
        return eval_legs(conn, s, end_date)
    rule = s['rule']
    kind = rule['kind']
    ev, weight, why = {}, 1.0, ''

    if kind == 'fixed':
        weight, why = float(rule['weight']), rule['why']
        if 'cn_yield' in (rule.get('metrics') or []):
            cn = cn_yield_block(conn, end_date)
            if cn:
                ev['cn_yield'] = cn

    elif kind == 'microcap':
        ser = microcap_closes(conn, str(rule['index_type']), end_date)
        if len(ser) < 60:
            return None
        weight, why, d = apply_dd_stages(rule, ser)
        t = turnover_series(conn, rule['turnover_index'], end_date, 30)
        last_turn = t[-1][1] if t else None
        turn20 = sum(v for _, v in t[-20:]) / max(1, len(t[-20:]))
        ev = {'date': ser[-1][0], 'point': d['last'], 'peak': d['peak'],
              'peak_date': d['peak_date'], 'dd': d['dd'], 'cur': d['cur'],
              'pending': d['pending'], 'path': d['path'], 'stage_thr': d.get('stage_thr'),
              'turnover': last_turn, 'turnover20': turn20}
        for cap in rule.get('caps', []):
            cond = cap['when']
            if 'turnover20_below' in cond and turn20 < cond['turnover20_below']:
                if float(cap['max_weight']) < weight:
                    weight, why = float(cap['max_weight']), cap['why']
        ev['stage'] = why

    elif kind == 'drawdown':
        ser = index_closes(conn, rule['code'], end_date)
        if len(ser) < 60:
            return None
        weight, why, d = apply_dd_stages(rule, ser)
        ev = {'date': ser[-1][0], 'close': d['last'], 'peak': d['peak'],
              'peak_date': d['peak_date'], 'dd': d['dd'], 'cur': d['cur'],
              'pending': d['pending'], 'path': d['path'], 'stage_thr': d.get('stage_thr')}
        for cap in rule.get('caps', []):
            if 'pe_pct_3y_above' in cap['when']:
                p = pctile(pe_series(conn, rule['code'], end_date, 760), 750)
                ev['pe_pct'] = p['pct'] if p else None
                if p and p['pct'] > cap['when']['pe_pct_3y_above'] and float(cap['max_weight']) < weight:
                    weight, why = float(cap['max_weight']), cap['why']

    elif kind == 'valuation':
        p = pctile(pe_series(conn, rule['code'], end_date, rule['window_days'] + 10), rule['window_days'])
        if not p:
            return None
        ev = {'date': p['end'], 'pe': p['value'], 'pct': p['pct'], 'n': p['n'],
              'start': p['start'], 'med': p['med'], 'min': p['min'], 'max': p['max'],
              'series': p['series']}
        st = pick_stage(rule['stages'], 'max_pct', p['pct'], 'le')
        weight, why = float(st['weight']), st['why']

    elif kind == 'gold_drawdown':
        ser = gold_closes(conn, rule['source'], end_date, 2600)
        if len(ser) < 250:
            return None
        weight, why, d = apply_dd_stages(rule, ser)
        ev = {'date': ser[-1][0], 'price': d['last'], 'peak': d['peak'],
              'peak_date': d['peak_date'], 'dd': d['dd'], 'cur': d['cur'],
              'pending': d['pending'], 'path': d['path'], 'stage_thr': d.get('stage_thr')}

    elif kind == 'rate':
        u = us10y_latest(conn, end_date)
        if u['value'] is None:
            return None
        ev = dict(u)
        st = pick_stage(rule['stages'], 'min_value', u['value'], 'ge')
        weight, why = float(st['weight']), st['why']

    else:
        raise ValueError(f'未知规则 {kind}')

    # 附加估值读数（只展示，不参与打分，除非 caps 用到）
    if rule.get('val_codes'):
        ev['vals'] = {code: val_block(conn, code, end_date, rule.get('window_days', 750))
                      for code in rule['val_codes']}

    target = round(s['cap_wan'] * weight, 1)
    return {'id': s['id'], 'name': s['name'], 'role': s['role'], 'cap_wan': s['cap_wan'],
            'weight': round(weight, 3), 'target_wan': target, 'why': why, 'evidence': ev,
            'instruments': s['instruments']}


# ---------------------------------------------------------------- 输出层
def load_holdings(sleeves):
    if not os.path.exists(HOLD_PATH):
        return {s['id']: 0.0 for s in sleeves}, None
    with open(HOLD_PATH, encoding='utf-8') as f:
        raw = yaml.safe_load(f) or {}
    hold = raw.get('holdings') or {}
    return {s['id']: float(hold.get(s['id'], 0.0)) for s in sleeves}, raw.get('asof')


def fmt_wan(v):
    return f'{v:,.1f} 万'


def build_html(doc, cfg):
    rows = doc['sleeves']
    total = doc['total_wan']
    tot_target = sum(r['target_wan'] for r in rows)
    tot_hold = sum(r['hold_wan'] for r in rows)
    acts = [r for r in rows if abs(r['target_wan'] - r['hold_wan']) >= 0.5]
    acts.sort(key=lambda r: -abs(r['target_wan'] - r['hold_wan']))

    def act_of(r):
        delta = r['target_wan'] - r['hold_wan']
        if delta >= 0.5:
            return ('加仓', C['add'], f"+{delta:.1f} 万")
        if delta <= -0.5:
            return ('减仓', C['cut'], f"{delta:.1f} 万")
        return ('不动', C['hold'], '0.0 万')

    cards = []
    for r in rows:
        a, color, dtxt = act_of(r)
        e = r['evidence']
        evbits = []
        if 'dd' in e and e.get('dd') is not None:
            evbits.append(f"回撤 {e['dd']*100:.2f}%（峰值 {e['peak']:,.2f} / {e['peak_date']}）")
        if 'turnover20' in e and e['turnover20']:
            evbits.append(f"成交额 20 日均 {e['turnover20']/10000:.2f} 万亿，当日 {e['turnover']/10000:.2f} 万亿")
        if 'pct' in e:
            evbits.append(f"PE {e['pe']:.2f}，近 {e['n']} 日分位 {e['pct']:.1f}%（中位 {e['med']:.2f}）")
        if 'value' in e and r['id'] == 'overseas_bond':
            evbits.append(f"美国 10Y {e['value']:.3f}%（{e['date']}）")
        inst = '　'.join(f"{i['name']}（{i['code']}）{i['share']*100:.0f}%"
                         for i in r['instruments'])
        cards.append(f"""
    <div class="card">
      <div class="card-h"><span class="tag" style="background:{color}22;color:{color};border-color:{color}55">{a}</span>
        <b>{r['name']}</b><span class="spacer"></span>
        <span class="num">{r['target_wan']:.1f}<small> · 占比 {r['target_wan']/doc['total_wan']*100:.0f}%</small></span></div>
      <div class="card-b">
        <div class="kv"><span>当前持有</span><b>{r['hold_wan']:.1f} 万</b></div>
        <div class="kv"><span>今日动作</span><b style="color:{color}">{dtxt}</b></div>
        <div class="kv"><span>仓位系数</span><b>{r['weight']*100:.0f}%</b></div>
        <div class="why">{r['why']}</div>
        <div class="ev">{'　'.join(evbits) if evbits else '固定仓位，不参与择时'}</div>
        <div class="inst">{inst}</div>
      </div>
    </div>""")

    act_rows = ''.join(
        f"<tr><td>{r['name']}</td><td style='color:{act_of(r)[1]};font-weight:700'>{act_of(r)[0]}</td>"
        f"<td class='r'>{r['hold_wan']:.1f}</td><td class='r'>{r['target_wan']:.1f}</td>"
        f"<td class='r' style='color:{act_of(r)[1]}'>{act_of(r)[2]}</td>"
        f"<td>{r['why']}</td></tr>"
        for r in acts) or "<tr><td colspan='6' class='empty'>今日无动作，全部品种仓位在目标区间内</td></tr>"

    rule_rows = []
    for s in cfg['sleeves']:
        if s.get('legs'):
            k = 'legs'
        else:
            k = s['rule']['kind']
        if k == 'fixed':
            desc = '固定，不择时'
        elif k == 'legs':
            desc = '按腿分别看 PE 3 年分位：' + '、'.join(
                f'{l["name"]}（{l["share"]*100:.0f}%）' for l in s['legs'])
        elif k == 'microcap':
            desc = '微盘400 距 250 日峰值回撤分档；成交额 20 日均低于 1 万亿降权'
        elif k == 'drawdown':
            desc = '指数距 250 日峰值回撤分档'
        elif k == 'valuation':
            desc = 'PE 近 750 交易日分位分档'
        elif k == 'gold_drawdown':
            desc = '伦敦金距 5 年峰值回撤分档'
        elif k == 'rate':
            desc = '美国 10 年期国债收益率分档'
        else:
            desc = k
        rule_rows.append(f"<tr><td>{s['name']}</td><td>{s['cap_wan']:.0f} 万</td><td>{desc}</td></tr>")

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<title>100 万配置计划 · 盘后对照</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#0b1017; color:{C['ink']};
    font:15px/1.65 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; }}
  .wrap {{ max-width:1180px; margin:0 auto; padding:28px 20px 60px; }}
  h1 {{ font-size:23px; margin:0 0 6px; letter-spacing:.3px; }}
  .sub {{ color:{C['mute']}; font-size:13.5px; margin-bottom:22px; }}
  .hero {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; margin-bottom:22px; }}
  .hcard {{ background:#131b26; border:1px solid #1f2b3a; border-radius:12px; padding:14px 16px; }}
  .hcard span {{ color:{C['mute']}; font-size:12.5px; display:block; }}
  .hcard b {{ font-size:24px; font-variant-numeric:tabular-nums; }}
  h2 {{ font-size:16px; margin:26px 0 12px; padding-left:10px; border-left:3px solid #3b82f6; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(330px,1fr)); gap:12px; }}
  .card {{ background:#131b26; border:1px solid #1f2b3a; border-radius:12px; overflow:hidden; }}
  .card-h {{ display:flex; align-items:center; gap:8px; padding:12px 14px; border-bottom:1px solid #1f2b3a; }}
  .card-h b {{ font-size:14.5px; }}
  .spacer {{ flex:1; }}
  .num {{ font-size:20px; font-variant-numeric:tabular-nums; }}
  .num small {{ font-size:12px; color:{C['mute']}; }}
  .tag {{ font-size:11.5px; padding:2px 8px; border-radius:999px; border:1px solid; }}
  .card-b {{ padding:12px 14px; }}
  .kv {{ display:flex; justify-content:space-between; font-size:13px; padding:2px 0; }}
  .kv span {{ color:{C['mute']}; }}
  .why {{ margin-top:8px; font-size:13px; color:#c7d2e0; }}
  .ev {{ margin-top:6px; font-size:12.5px; color:{C['mute']}; }}
  .inst {{ margin-top:8px; font-size:12px; color:#7f8ea3; border-top:1px dashed #22303f; padding-top:7px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.5px; background:#131b26;
    border:1px solid #1f2b3a; border-radius:10px; overflow:hidden; }}
  th, td {{ padding:9px 11px; border-bottom:1px solid #1b2634; text-align:left; }}
  th {{ background:#182231; color:#a9b7c8; font-weight:600; font-size:12.5px; }}
  td.r, th.r {{ text-align:right; font-variant-numeric:tabular-nums; }}
  tr:last-child td {{ border-bottom:none; }}
  .empty {{ color:{C['mute']}; text-align:center; padding:18px; }}
  .note {{ margin-top:26px; font-size:12.5px; color:{C['mute']}; line-height:1.8; }}
  code {{ background:#1b2634; padding:1px 5px; border-radius:4px; font-size:12px; }}
</style>
</head>
<body><div class="wrap">
  <h1>100 万配置计划 · 盘后对照</h1>
  <div style="margin:0 0 10px"><a href="advice.html" style="color:#3b82f6;text-decoration:none;font-size:12.5px">→ 打开每日评估建议页（逐品种加/减多少、档位触发提示）</a></div>
  <div class="sub">数据日 {doc['asof']}　生成于 {doc['built_at']}　规则版本 {cfg['meta']['version']}　
    口径：目标仓位 = 满仓额 × 仓位系数，系数由价格档位（回撤 / 估值分位 / 利率）机械决定，不含日历</div>

  <div class="hero">
    <div class="hcard"><span>计划总额</span><b>{total:.0f} 万</b></div>
    <div class="hcard"><span>今日应有仓位</span><b>{tot_target:.1f} 万</b><small style="color:{C['mute']}"> / {tot_target/total*100:.0f}%</small></div>
    <div class="hcard"><span>当前持有</span><b>{tot_hold:.1f} 万</b><small style="color:{C['mute']}"> / {tot_hold/total*100:.0f}%</small></div>
    <div class="hcard"><span>待调整差额</span><b style="color:{C['add'] if tot_target>=tot_hold else C['cut']}">{tot_target-tot_hold:+.1f} 万</b></div>
    <div class="hcard"><span>未分配（回货基）</span><b>{total-tot_target:.1f} 万</b><small style="color:{C['mute']}"> / {(total-tot_target)/total*100:.0f}%</small></div>
  </div>

  <h2>今日动作清单</h2>
  <table>
    <tr><th>品种</th><th>动作</th><th class="r">持有(万)</th><th class="r">目标(万)</th><th class="r">差额</th><th>依据</th></tr>
    {act_rows}
  </table>

  <h2>逐品种明细</h2>
  <div class="grid">{''.join(cards)}</div>

  <h2>规则表</h2>
  <table>
    <tr><th>品种</th><th>满仓额</th><th>仓位系数依据</th></tr>
    {''.join(rule_rows)}
  </table>

  <div class="note">
    <b>统计口径</b><br>
    1. 回撤＝当日值 ÷ 近 N 日峰值 − 1，峰值窗口见规则表（微盘 250 日、黄金 1,250 日）。<br>
    2. 估值分位＝当前 PE 在近 750 个交易日中的百分位，样本不足 750 日按实际长度。<br>
    3. 成交额＝上证指数（000001）与深证成指（399001）的 amount 合计，单位万亿元。<br>
    4. 美国 10 年期国债收益率来自 akshare <code>bond_zh_us_rate</code>，T+1 更新；取不到时用本地缓存并标注。<br>
    5. 目标仓位只回答「该到多少」，不回答「今天必须成交」。差额小于 0.5 万不触发动作。<br>
    6. 差额 ≥5 万时按 1/3 分批进，间隔不短于 5 个交易日；差额为负时一次性减到目标（减仓不等回抽）。<br>
    7. 本页为个人资产管理记录，不构成投资建议。
  </div>
</div></body></html>"""


def build_advice_html(doc, cfg):
    """每日评估建议页：每个品种一张卡 + 驱动序列图 + 档位线 + 待确认状态。"""
    charts, cards = [], []
    for r in doc['sleeves']:
        e = r['evidence']
        delta = r['target_wan'] - r['hold_wan']
        if delta >= 0.5:
            lab, col = '加仓', C['add']
        elif delta <= -0.5:
            lab, col = '减仓', C['cut']
        else:
            lab, col = '不动', C['hold']
        pend = e.get('pending') if isinstance(e, dict) else None
        badge = ''
        if pend:
            badge = (f"<span class='pend'>破线 {pend['days']}/{pend['need']} 日</span>"
                     f"<span class='pendnote'>{pend['label']}</span>")

        lines = []
        if 'dd' in e and e.get('dd') is not None:
            lines.append(f"回撤 <b>{e['dd']*100:.2f}%</b>　峰值 {e['peak']:,.2f}（{e['peak_date']}）　现值 {e.get('point') or e.get('close') or e.get('price'):,.2f}")
        if e.get('turnover20'):
            lines.append(f"两市成交额 当日 {e['turnover']/10000:.2f} 万亿　20 日均 {e['turnover20']/10000:.2f} 万亿")
        if 'pct' in e:
            lines.append(f"PE {e['pe']:.2f}　近 {e['n']} 日分位 <b>{e['pct']:.1f}%</b>　中位 {e['med']:.2f}　区间 {e['min']:.2f}~{e['max']:.2f}")
        if r['id'] == 'overseas_bond' and 'value' in e:
            lines.append(f"美国 10Y <b>{e['value']:.3f}%</b>（{e['date']}，{e['source']}）")

        spec = None
        cfg_s = next(x for x in cfg['sleeves'] if x['id'] == r['id'])
        rule = cfg_s.get('rule') or (cfg_s['legs'][0]['rule'] if cfg_s.get('legs') else {})
        kind = rule.get('kind')
        if cfg_s.get('legs') and e.get('legs'):
            for l in e['legs']:
                v = l.get('val') or {}
                pe = v.get('pe') or {}
                if pe.get('value'):
                    lines.append(f"{l['name']} PE <b>{pe['value']:.2f}</b>　3 年 {pe['pct3']:.0f}% 分位　"
                                 f"PB {((v.get('pb') or {}).get('value') or 0):.2f}　"
                                 f"股息率 {((v.get('dyr') or {}).get('value') or 0):.2f}%")
        if r['id'] == 'overseas_bond' and e.get('path'):
            stage_cfg = [{'y': 5.30, 'label': '5.30% 满仓'},
                         {'y': 5.10, 'label': '5.10% 七成'},
                         {'y': 4.90, 'label': '4.90% 三成'}]
            spec = {'id': 'c_' + r['id'], 'unit': '%', 'kind': 'rate', 'pts': e['path'],
                    'marks': stage_cfg, 'cur': e['value'], 'thr': None}
        elif kind in ('microcap', 'drawdown', 'gold_drawdown') and e.get('path'):
            spec = {'id': 'c_' + r['id'], 'unit': '%', 'kind': 'dd',
                    'pts': [[d, round(v, 2)] for d, v in e['path']],
                    'marks': [{'y': s['max_dd'], 'label': f"{s['max_dd']:g}% × {s['weight']*100:.0f}%",
                               'color': '#64748b'} for s in rule['stages']],
                    'cur': e.get('cur'), 'thr': e.get('stage_thr')}
        elif e.get('series'):
            spec = {'id': 'c_' + r['id'], 'unit': '', 'kind': 'pe', 'pts': e['series'],
                    'marks': [{'y': round(e['med'], 2), 'label': f"中位 {e['med']:.2f}",
                               'color': '#64748b'}],
                    'cur': e.get('pe', e.get('value')), 'thr': None}
        if spec:
            charts.append(spec)

        chart_div = (f"<div class='chart' id='{spec['id']}'></div>" if spec
                     else "<div class='chart nochart'>固定仓位，不参与择时</div>")
        why = r['why']
        ev = '<br>'.join(lines) if lines else '固定仓位，不参与择时'
        cards.append(f"""
    <section class="blk">
      <div class="blk-h">
        <span class="pill" style="color:{col};background:{col}18;border-color:{col}55">{lab}</span>
        <b>{r['name']}</b>
        <span class="spacer"></span>
        <span class="num" style="color:{col}">{r['target_wan']:.1f}<small> · 占比 {r['target_wan']/doc['total_wan']*100:.0f}%</small></span>
      </div>
      {badge}
      <div class="blk-b">
        <div class="left">
          <div class="why">{why}</div>
          <div class="ev">{ev}</div>
          <div class="inst">{'　'.join(f"{i['name']}（{i['code']}）{i['share']*100:.0f}%" for i in r['instruments'])}</div>
        </div>
        <div class="right">{chart_div}</div>
      </div>
    </section>""")

    tpl = """<!DOCTYPE html>
<html lang="zh-CN" data-theme="dark"><head><meta charset="utf-8">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>每日评估建议 · 100 万配置</title>
<script src="/shared/js/echarts.min.js"></script>
<style>
  :root{color-scheme:dark}
  *{box-sizing:border-box}
  body{margin:0;background:#0b1017;color:#e8edf5;font:15px/1.7 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
  .wrap{max-width:1240px;margin:0 auto;padding:26px 20px 60px}
  h1{font-size:23px;margin:0 0 6px}
  .sub{color:#8b98ab;font-size:13.5px;margin-bottom:20px}
  .hero{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:24px}
  .hc{background:#131b26;border:1px solid #1f2b3a;border-radius:12px;padding:13px 16px}
  .hc span{display:block;color:#8b98ab;font-size:12.5px}
  .hc b{font-size:23px;font-variant-numeric:tabular-nums}
  .blk{background:#131b26;border:1px solid #1f2b3a;border-radius:13px;margin-bottom:13px;overflow:hidden}
  .blk-h{display:flex;align-items:center;gap:9px;padding:12px 16px;border-bottom:1px solid #1f2b3a}
  .blk-h b{font-size:15px}
  .spacer{flex:1}
  .num{font-size:21px;font-variant-numeric:tabular-nums}
  .num small{font-size:12px;color:#8b98ab}
  .pill{font-size:11.5px;padding:2px 9px;border-radius:999px;border:1px solid}
  .pend{display:inline-block;margin:9px 16px 0;font-size:12px;padding:2px 9px;border-radius:999px;
    color:#f59e0b;background:#f59e0b18;border:1px solid #f59e0b55}
  .pendnote{margin-left:8px;font-size:12px;color:#b9932f}
  .blk-b{display:grid;grid-template-columns:1fr 420px;gap:16px;padding:12px 16px 16px}
  .why{font-size:13.5px;color:#cfd9e6;margin-bottom:7px}
  .ev{font-size:12.5px;color:#8b98ab;line-height:1.85}
  .ev b{color:#dbe6f3}
  .inst{margin-top:9px;padding-top:7px;border-top:1px dashed #22303f;font-size:12px;color:#7f8ea3}
  .chart{height:190px;width:100%}
  .nochart{display:flex;align-items:center;justify-content:center;color:#5c6b80;font-size:12.5px;
    background:#0f1720;border-radius:9px;border:1px dashed #22303f}
  .note{margin-top:22px;font-size:12.5px;color:#8b98ab;line-height:1.85}
  @media(max-width:900px){.blk-b{grid-template-columns:1fr}.chart{height:170px}}
</style></head><body><div class="wrap">
<h1>每日评估建议</h1>
  <div style="margin:0 0 10px"><a href="index.html" style="color:#3b82f6;text-decoration:none;font-size:12.5px">← 返回盘后对照表</a></div>
<div class="sub">数据日 __ASOF__　生成于 __BUILT__　规则版本 __VER__　
总目标 __TOT__ 万（__PCT__%）／未分配 __FREE__ 万　
口径：目标 = 满仓额 × 仓位系数；系数由回撤档位（且须持续 20 个交易日）或估值分位决定</div>
<div class="hero">
  <div class="hc"><span>今日目标仓位</span><b>__TOT__ 万</b></div>
  <div class="hc"><span>占总计划</span><b>__PCT__%</b></div>
  <div class="hc"><span>未分配（回货基）</span><b>__FREE__ 万</b></div>
  <div class="hc"><span>待确认档位</span><b>__PEND__ 个</b></div>
</div>
__CARDS__
<div class="note">
<b>怎么读这张页</b><br>
1. 灰虚线是档位线，右侧标注「档位 × 仓位系数」。当前值落在哪两档之间，就按下面那一档取系数。<br>
2. 橙色「待确认」= 刚跌破该档不满 20 个交易日，规则只按上一档给仓位；满 20 日后自动升档。<br>
3. 回撤图是「距近 N 日峰值的回撤路径」，不是价格；向下＝离高点更远。<br>
4. 估值图是 PE-TTM 序列与近 750 交易日中位数，不含分位带；分位数值见文字。<br>
5. 本页每日 18:30 由日更第 44 步重算，也可手动 <code>python scripts/portfolio_daily_check.py</code>。<br>
6. 个人资产管理记录，不构成投资建议。
</div>
</div>
<script>
const CHARTS = __CHARTJSON__;
CHARTS.forEach(function(s){{
  const el = document.getElementById(s.id);
  if(!el) return;
  const dates = s.pts.map(p=>p[0]);
  const vals  = s.pts.map(p=>p[1]);
  const isDd = s.kind === 'dd';
  const color = isDd ? '#60a5fa' : (s.kind === 'pe' ? '#a78bfa' : '#34d399');
  const c = echarts.init(el, null, {{renderer:'canvas'}});
  c.setOption({{
    backgroundColor:'transparent',
    grid:{{left:44,right:14,top:16,bottom:26}},
    tooltip:{{trigger:'axis',backgroundColor:'#131b26',borderColor:'#2a3a4d',textStyle:{{color:'#e8edf5',fontSize:12}},
      formatter:function(ps){{const p=ps[0];return p.axisValue+'<br>'+(isDd?'回撤 ':'')+p.data.toFixed(2)+(s.unit||'');}}}},
    xAxis:{{type:'category',data:dates,boundaryGap:false,
      axisLine:{{lineStyle:{{color:'#2a3a4d'}}}},axisLabel:{{color:'#718096',fontSize:10,
        formatter:function(v){{return v.slice(2,7);}}}},axisTick:{{show:false}}}},
    yAxis:{{type:'value',scale:true,
      axisLabel:{{color:'#718096',fontSize:10,formatter:function(v){{return v.toFixed(0)+(s.unit||'');}}}},
      splitLine:{{lineStyle:{{color:'#1b2634'}}}}}},
    series:[{{type:'line',data:vals,showSymbol:false,smooth:false,
      lineStyle:{{width:1.6,color:color}},
      areaStyle:isDd?{{color:'rgba(96,165,250,0.10)'}}:null,
      markLine:{{silent:true,symbol:'none',
        label:{{position:'insideEndTop',color:'#8798ad',fontSize:10,formatter:'{b}'}},
        data:(s.marks||[]).map(function(m){{return {{yAxis:m.y,name:m.label,
          lineStyle:{{type:'dashed',color:m.color,width:1}},label:{{formatter:m.label}}}};}})}}}}]
  }});
  window.addEventListener('resize', function(){{ c.resize(); }});
}});
</script></body></html>"""
    pend_n = sum(1 for r in doc['sleeves'] if isinstance(r['evidence'], dict) and r['evidence'].get('pending'))
    tpl = tpl.replace('{{', '{').replace('}}', '}')   # 模板是普通字符串，双花括号要还原成单花括号
    out = (tpl.replace('__ASOF__', doc['asof'])
              .replace('__BUILT__', doc['built_at'])
              .replace('__VER__', str(cfg['meta']['version']))
              .replace('__TOT__', f"{doc['tot_target']:.1f}")
              .replace('__PCT__', f"{doc['tot_target']/doc['total_wan']*100:.0f}")
              .replace('__FREE__', f"{doc['total_wan']-doc['tot_target']:.1f}")
              .replace('__PEND__', str(pend_n))
              .replace('__CARDS__', ''.join(cards))
              .replace('__CHARTJSON__', json.dumps(charts, ensure_ascii=False)))
    return out




def funding_plan(doc, cfg):
    """首期投入计划：按配置里的 first_wan 逐品种给出，合计不超过 initial_max_wan。"""
    order = cfg['meta'].get('funding_order') or [r['id'] for r in doc['sleeves']]
    budget = float(cfg['meta'].get('initial_max_wan') or doc['total_wan'])
    by_id = {r['id']: r for r in doc['sleeves']}
    first_wan = {s['id']: float(s.get('first_wan') or 0) for s in cfg['sleeves']}
    rows, left = [], budget
    for sid in order:
        r = by_id.get(sid)
        if not r:
            continue
        take = min(first_wan.get(sid, 0.0), r['target_wan'], left)
        rows.append({'id': sid, 'name': r['name'], 'target': r['target_wan'],
                     'first': round(take, 1), 'left_after': round(left - take, 1),
                     'wish': first_wan.get(sid, 0.0)})
        left = round(left - take, 1)
    return {'budget': budget, 'rows': rows, 'left': left}


def risk_budget(doc, cfg):
    """风险预算：满仓额 × 该品种触发序列的历史最大回撤（同涨同跌的下界估计）。"""
    out, total = [], 0.0
    for s, r in zip(cfg['sleeves'], doc['sleeves']):
        dd = float(s.get('hist_max_dd') or 0)
        loss = r['cap_wan'] * dd / 100
        total += loss
        out.append({'id': r['id'], 'name': r['name'], 'cap': r['cap_wan'],
                    'dd': dd, 'loss': round(loss, 2)})
    return {'rows': out, 'total': round(total, 2)}


def build_plan_html(doc, cfg):
    """投资规划页（驾驶舱）。渲染逻辑在 scripts/plan_page.py，本函数只做调用。"""
    import plan_page
    return plan_page.render(doc, cfg)


def load_prev_weights(end_date):
    """取上一个交易日的权重快照，用于「今天变了什么」。"""
    path = os.path.join(os.path.dirname(OUT_JSON), 'history.jsonl')
    if not os.path.exists(path):
        return None
    best = None
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not rec.get('asof') or rec['asof'] >= end_date:
                continue
            if best is None or rec['asof'] >= best['asof']:
                best = rec
    return best


def build_review(doc, cfg, prev):
    """每日复核：状态、相比上一交易日的变化、今日动作清单、待确认倒计时。"""
    asof = doc['asof']
    sleeves = {r['id']: r for r in doc['sleeves']}
    cfg_sleeves = {s['id']: s for s in cfg['sleeves']}
    by_name = {s['id']: s.get('name') or s['id'] for s in cfg['sleeves']}
    tot_hold, tot_target = doc['tot_hold'], doc['tot_target']

    phases = cfg.get('phases') or []
    phase = None
    for p in phases:
        if p['from_wan'] <= tot_hold < p['to_wan']:
            phase = p
            break
    if phase is None and phases:
        phase = phases[-1]

    # 1) 相比上一交易日变了什么
    changed = []
    if prev:
        pw = prev.get('weights') or {}
        for sid, r in sleeves.items():
            old = pw.get(sid)
            if old is None:
                continue
            if abs(r['weight'] - old) >= 0.05:
                changed.append({'name': by_name[sid], 'old': old, 'new': r['weight'],
                                'up': r['weight'] > old, 'why': r.get('why')})

    # 2) 待确认档位倒计时（给系数，不给金额：金额已被风险额归一化改写）
    pending = []
    for sid, r in sleeves.items():
        p = (r.get('evidence') or {}).get('pending')
        if p:
            pending.append({'name': by_name[sid], 'days': p.get('days'),
                            'need': p.get('need'),
                            'left': max(0, (p.get('need') or 0) - (p.get('days') or 0)),
                            'target': round(float(r.get('weight') or 0), 2),
                            'target_after': round(float(p['next_weight']), 2)
                            if p.get('next_weight') is not None else None})

    # 3) 今日动作
    actions = []
    if phase and phase['id'] == 'p1':
        order = cfg['meta'].get('funding_order') or []
        cap = float(cfg['meta'].get('initial_max_wan') or 20)
        batch = float(cfg['buckets']['guard'].get('batch_split_wan') or 5)
        room = max(0.0, cap - tot_hold)
        for sid in order:
            r = sleeves.get(sid)
            if not r or room <= 0:
                continue
            need = float(cfg_sleeves.get(sid, {}).get('first_wan') or 0) - float(r.get('hold_wan') or 0)
            if need < 0.5:
                continue
            amt = round(min(need, batch, room), 1)
            actions.append({'kind': 'buy', 'name': by_name[sid], 'wan': amt,
                            'note': f'首期额度 {cfg_sleeves.get(sid, {}).get("first_wan") or 0:g} 万，'
                                    f'已投 {r.get("hold_wan") or 0:g} 万；'
                                    f'单笔上限 {batch:g} 万，间隔 ≥'
                                    f'{cfg["buckets"]["guard"].get("gap_days") or 5} 个交易日'})
            room = round(room - amt, 1)
            break          # 建仓期一次只买一笔，买完等下一个交易日再看
    else:
        for sid, r in sleeves.items():
            d = r.get('delta_wan') or 0
            if d >= 0.5:
                actions.append({'kind': 'buy', 'name': by_name[sid],
                                'wan': round(min(d, 5.0), 1),
                                'note': r.get('why') or ''})
            elif d <= -0.5:
                actions.append({'kind': 'sell', 'name': by_name[sid], 'wan': round(-d, 1),
                                'note': '减仓一次到位，不分批'})

    # 4) 一句话结论
    if actions:
        head = f"今天有 {len(actions)} 笔动作，第一笔：{actions[0]['kind'] == 'buy' and '买' or '卖'}" \
               f"{actions[0]['name']} {actions[0]['wan']:g} 万。"
    elif pending and min(p['left'] for p in pending) == 0:
        head = '有档位确认到期，但今日无需动手。'
    else:
        head = '今天不动手，等价格走到下一档。'

    return {'asof': asof, 'prev_asof': (prev or {}).get('asof'), 'phase': phase,
            'tot_hold': tot_hold, 'tot_target': tot_target,
            'changed': changed, 'pending': pending, 'actions': actions, 'headline': head}


def normalize_risk(results, cfg):
    """把风险品种的目标额等比缩放到 meta.risk_wan，保持总仓位固定。

    没有这一步时，各品种目标额之和随档位浮动：行情便宜时总额超过本金，
    行情贵时大量资金闲置。归一化后系数只改变品种之间的相对分配。
    """
    risk_wan = float(cfg['meta'].get('risk_wan') or 0)
    if risk_wan <= 0:
        return
    fixed_ids = set(cfg['meta'].get('fixed_ids') or ['cash', 'short_bond'])
    risk = [r for r in results if r['id'] not in fixed_ids]
    raw = sum(r['target_wan'] for r in risk)
    if raw <= 0:
        return
    scale = risk_wan / raw
    for r in risk:
        r['raw_target_wan'] = round(r['target_wan'], 1)
        r['target_wan'] = round(r['target_wan'] * scale, 1)
        for leg in r.get('legs') or []:
            leg['raw_target_wan'] = round(leg['target_wan'], 1)
            leg['target_wan'] = round(leg['target_wan'] * scale, 1)
    drift = round(risk_wan - sum(r['target_wan'] for r in risk), 1)
    if drift:
        big = max(risk, key=lambda x: x['target_wan'])
        big['target_wan'] = round(big['target_wan'] + drift, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None, help='评估日（YYYY-MM-DD），默认取库内最新交易日')
    ap.add_argument('--no-html', action='store_true')
    args = ap.parse_args()

    with open(CFG_PATH, encoding='utf-8') as f:
        cfg = yaml.safe_load(f)

    conn = connect()
    end_date = args.date
    if not end_date:
        end_date = conn.execute(
            "SELECT MAX(date) FROM index_daily_kline WHERE stock_code='000001' "
            "AND kline_type='normal'").fetchone()[0]

    results = []
    for s in cfg['sleeves']:
        r = eval_sleeve(conn, s, end_date)
        if r is None:
            raise SystemExit(f'[FAIL] {s["id"]} 数据不足，评估中止')
        results.append(r)
    normalize_risk(results, cfg)
    conn.close()

    holdings, hold_asof = load_holdings(cfg['sleeves'])
    for r in results:
        r['hold_wan'] = holdings.get(r['id'], 0.0)
        r['delta_wan'] = round(r['target_wan'] - r['hold_wan'], 1)

    doc = {'asof': end_date, 'built_at': __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M'),
           'total_wan': cfg['meta']['total_wan'], 'holdings_asof': hold_asof,
           'sleeves': results,
           'tot_target': round(sum(r['target_wan'] for r in results), 1),
           'tot_hold': round(sum(r['hold_wan'] for r in results), 1)}

    prev = load_prev_weights(end_date)
    doc['review'] = build_review(doc, cfg, prev)

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    hist_path = os.path.join(os.path.dirname(OUT_JSON), 'history.jsonl')
    rows = []
    if os.path.exists(hist_path):
        with open(hist_path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get('asof') == end_date:      # 同一天重跑：覆盖，不重复追加
                    continue
                rows.append(line)
    rows.append(json.dumps({'asof': end_date, 'tot_target': doc['tot_target'],
                            'tot_hold': doc['tot_hold'],
                            'weights': {r['id']: r['weight'] for r in results}},
                           ensure_ascii=False))
    with open(hist_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(rows) + '\n')

    if not args.no_html:
        os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
        with open(OUT_HTML, 'w', encoding='utf-8') as f:
            f.write(build_html(doc, cfg))
        with open(OUT_ADVICE, 'w', encoding='utf-8') as f:
            f.write(build_advice_html(doc, cfg))
        with open(OUT_PLAN, 'w', encoding='utf-8') as f:
            f.write(build_plan_html(doc, cfg))

    print(f"[OK] {end_date}  应有 {doc['tot_target']:.1f} 万 / 持有 {doc['tot_hold']:.1f} 万")
    for r in results:
        flag = '加' if r['delta_wan'] >= 0.5 else ('减' if r['delta_wan'] <= -0.5 else '持')
        print(f"  {flag}  {r['name']:<14} 目标 {r['target_wan']:5.1f} 万  系数 {r['weight']*100:5.0f}%  {r['why']}")
    rv = doc['review']
    print(f"[复核] 阶段 {rv['phase']['name'] if rv['phase'] else '—'} · 已投 {rv['tot_hold']:.1f} 万 · "
          f"较 {rv['prev_asof'] or '无'} 变化 {len(rv['changed'])} 项 · 待确认 {len(rv['pending'])} 档")
    print(f"[建议] {rv['headline']}")
    for a in rv['actions']:
        print(f"  {a['kind'] == 'buy' and '买入' or '卖出'}  {a['name']} {a['wan']:g} 万  {a['note']}")


if __name__ == '__main__':
    sys.exit(main())
