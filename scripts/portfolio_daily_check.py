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
CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', '100w_2026q4.yaml')
HOLD_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'holdings.yaml')
OUT_JSON = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'latest.json')
OUT_HTML = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'index.html')
OUT_ADVICE = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'advice.html')
OUT_PLAN = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'plan.html')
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
                       'label': f'跌破 {thr:g}% 仅 {since} 个交易日，需满 {confirm} 日'}
            nxt = hit + 1 if hit + 1 < len(stages) else hit
            weight = float(stages[nxt]['weight'])
            why = f"{why}（待确认，暂按上一档）"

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


def eval_sleeve(conn, s, end_date):
    rule = s['rule']
    kind = rule['kind']
    ev, weight, why = {}, 1.0, ''

    if kind == 'fixed':
        weight, why = float(rule['weight']), rule['why']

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
              'pending': d['pending'], 'path': d['path'],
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
              'pending': d['pending'], 'path': d['path']}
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
              'pending': d['pending'], 'path': d['path']}

    elif kind == 'rate':
        u = us10y_latest(conn, end_date)
        if u['value'] is None:
            return None
        ev = dict(u)
        st = pick_stage(rule['stages'], 'min_value', u['value'], 'ge')
        weight, why = float(st['weight']), st['why']

    else:
        raise ValueError(f'未知规则 {kind}')

    for cap in rule.get('caps', []):
        pass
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
        <span class="num">{r['target_wan']:.1f}<small> / {r['cap_wan']:.0f} 万</small></span></div>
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
        k = s['rule']['kind']
        if k == 'fixed':
            desc = '固定，不择时'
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
        rule = next(x for x in cfg['sleeves'] if x['id'] == r['id'])['rule']
        kind = rule.get('kind')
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
        <span class="num" style="color:{col}">{r['target_wan']:.1f}<small> / {r['cap_wan']:.0f} 万</small></span>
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


__PLAN_TPL__ = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>投资规划 · 100 万池</title>
<style>
  :root{color-scheme:dark}
  *{box-sizing:border-box}
  body{margin:0;background:#0d1117;color:#e6edf3;
       font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif}
  .wrap{max-width:1240px;margin:0 auto;padding:28px 20px 60px}
  h1{font-size:24px;margin:0 0 6px}
  h2{font-size:15.5px;margin:30px 0 10px;padding-left:9px;border-left:3px solid #3b82f6;font-weight:600}
  .sub{color:#8b949e;font-size:12.5px;line-height:1.9}
  .hero{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:16px 0 6px}
  .hc{background:#161b22;border:1px solid #262c36;border-radius:10px;padding:12px 14px}
  .hc span{display:block;color:#8b949e;font-size:11.5px;margin-bottom:4px}
  .hc b{font-size:20px;letter-spacing:.3px}
  table{width:100%;border-collapse:collapse;background:#161b22;border:1px solid #262c36;
        border-radius:10px;overflow:hidden;font-size:13px}
  th{background:#1c2430;text-align:left;padding:9px 10px;font-weight:600;color:#c9d1d9;
     font-size:12.5px;border-bottom:1px solid #262c36;white-space:nowrap}
  td{padding:10px;border-bottom:1px solid #21262d;vertical-align:top}
  tr:last-child td{border-bottom:none}
  .nm{width:150px;font-weight:600}
  .sig{width:210px;font-size:12.5px}
  .stg{width:230px;font-size:12px;color:#c9d1d9}
  .now{width:92px;text-align:right}
  .mut{color:#8b949e;font-size:11.5px}
  .num{text-align:right;font-variant-numeric:tabular-nums}
  .b{font-weight:700;color:#10b981}
  .cut{color:#ef4444}
  .box{background:#161b22;border:1px solid #262c36;border-radius:10px;padding:14px 16px;margin-top:10px}
  .box ul{margin:6px 0 0;padding-left:18px}
  .box li{margin:4px 0;color:#c9d1d9;font-size:13px}
  .warn{border-left:3px solid #d4a017}
  .two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  @media(max-width:900px){.two{grid-template-columns:1fr}.hero{grid-template-columns:1fr 1fr}}
</style></head>
<body><div class="wrap">
  <h1>投资规划 · 100 万池</h1>
  <div class="sub">数据日 __ASOF__　生成于 __BUILT__　规则版本 __VER__　
    <a href="advice.html" style="color:#3b82f6;text-decoration:none">每日评估建议 →</a>　
    <a href="index.html" style="color:#3b82f6;text-decoration:none">盘后对照 →</a></div>

  <div class="hero">
    <div class="hc"><span>池子总额</span><b>__TOT__ 万</b></div>
    <div class="hc"><span>首期风险资产上限</span><b>__INIT__ 万</b></div>
    <div class="hc"><span>当前信号应有仓位</span><b>__NOW__ 万</b></div>
    <div class="hc"><span>同涨同跌下的下界损失</span><b class="cut">__RBTOT__ 万</b></div>
  </div>

  <h2>一、品种、信号、档位、标的</h2>
  <table>
    <thead><tr><th>品种</th><th>触发信号</th><th>档位（阈值→仓位系数）</th><th>标的与费率</th><th style="text-align:right">当前</th></tr></thead>
    <tbody>__ROWS__</tbody>
  </table>
  <div class="sub" style="margin-top:8px">费率＝管理费＋托管费，按年计提，已含在净值里；申购费为一次性成本，多数第三方平台打 1 折。
    规模为 2026-09-30 披露值，抓取日 2026-12-12。</div>

  <h2>二、首期怎么投（上限 __INIT__ 万）</h2>
  <div class="two">
    <table>
      <thead><tr><th>品种</th><th style="text-align:right">目标额</th><th style="text-align:right">首期投入</th><th style="text-align:right">剩余额度</th></tr></thead>
      <tbody>__FPROWS__</tbody>
    </table>
    <div class="box">
      <b>为什么是这个顺序</b>
      <ul>
        <li><b>宽基与微盘先买</b>：中证A500 回撤 −24.6%，破 −20% 已满 20 个交易日，信号最确定；微盘先给 3 万试探，它跌得深但确认不足，满 20 日再加。</li>
        <li><b>小盘增强第三</b>：中证2000 回撤 −30.8%，虽然破线的日子还短，但深度够，先建一半。</li>
        <li><b>成长卫星第四</b>：创业板50 回撤 −51.7%，是本轮跌得最深的宽基，位置换空间。</li>
        <li><b>黄金与红利押后</b>：黄金刚破 −30%，红利 PE 仍在 96% 分位，都只放小钱。</li>
        <li>首期之外剩余 <b>__FPLEFT__ 万</b> 留在货基，等下一档信号。</li>
      </ul>
    </div>
  </div>

  <h2>三、建仓与再平衡纪律</h2>
  <div class="box">
    <ul>
      <li>差额 <b>&lt;5 万</b> 不动；<b>≥5 万</b> 分 3 批，每批间隔 <b>≥5 个交易日</b>，单日单品种不超过 5 万。</li>
      <li>目标只回答「该到多少」，不回答「今天必须成交」。没到档位就不动。</li>
      <li>每档「破线满 20 个交易日」才生效；未满按上一档执行，页面标「破线 N/20 日」。</li>
      <li>单品种涨到目标额的 1.5 倍以上，或组合权重偏离目标 5 个百分点，做一次再平衡。</li>
      <li>微盘触发熔断（回撤 &gt;35% 或成交额 20 日均 &lt;0.8 万亿）：该品种目标仓位减半。</li>
    </ul>
  </div>

  <h2>四、风险预算（满仓 × 各自历史最大回撤）</h2>
  <table>
    <thead><tr><th>品种</th><th style="text-align:right">满仓（万）</th><th style="text-align:right">历史最大回撤</th><th style="text-align:right">对组合的损失（万）</th></tr></thead>
    <tbody>__RBROWS__<tr style="background:#1c2430">
      <td><b>合计</b></td><td class="num"></td><td class="num"></td>
      <td class="num cut"><b>__RBTOT__（占 __RBPCT__%）</b></td></tr></tbody>
  </table>
  <div class="sub" style="margin-top:8px">这是<b>上界估计</b>：假设所有品种同时跌到各自历史最深位置，且中途不加仓、不熔断。实际不会同时发生。
    回撤按价格指数计算，不含分红；红利类指数若按全收益口径，回撤更浅。</div>

  <h2>五、口径与数据来源</h2>
  <div class="box warn">
    <ul>
      <li><b>回撤</b>：近 N 个交易日峰值到最新收盘，窗口：指数 250 日、伦敦金 1,250 日。</li>
      <li><b>分位</b>：PE-TTM 在近 750 个交易日中的百分位，样本不足 750 按实际长度并标注。</li>
      <li><b>成交额</b>：上证指数（000001）＋深证成指（399001）的成交额合计，20 日均，单位万亿。</li>
      <li><b>成长卫星无估值序列</b>：创业板50（399673）自 2026-04-16 起理杏仁停止更新且无估值记录，改用价格回撤触发。</li>
      <li><b>中证A500 历史长度</b>：发布日 2024-09，价格序列回溯到 2004-12-31，2024-09 之前属编制方回溯数据。</li>
      <li><b>海外债</b>：美国 10Y 走 akshare，T+1；QDII 有汇率与信用下沉风险，「十年国债ETF」是人民币替代、不承担汇率。</li>
      <li>生成器 <code>scripts/portfolio_daily_check.py</code>，配置 <code>config/portfolio/100w_2026q4.yaml</code>，每日盘后重算。</li>
    </ul>
  </div>
  <div class="sub" style="margin-top:14px">本文为个人资产管理记录，不构成投资建议；历史回撤不代表未来，极限情况可能更深。</div>
</div></body></html>"""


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
    """投资规划页：标的口径、档位表、首期计划、风险预算、纪律。"""
    C = {'bg': '#0d1117', 'card': '#161b22', 'line': '#262c36', 'txt': '#e6edf3',
         'mute': '#8b949e', 'add': '#10b981', 'cut': '#ef4444', 'gold': '#d4a017'}
    fp = funding_plan(doc, cfg)
    rb = risk_budget(doc, cfg)

    def fee_txt(i):
        m, c, b = i.get('mgmt'), i.get('cust'), i.get('buy')
        ann = (m or 0) + (c or 0)
        parts = [f"管理 {m:.2f}%" if m is not None else '管理 —',
                 f"托管 {c:.2f}%" if c is not None else '托管 —']
        fee = f"<b>{ann:.2f}%</b>/年"
        buy = f"申购 {b:.2f}%" if b else ('场内' if b is None else '免申购费')
        return f"{fee}（{' + '.join(parts)}）<br><span class='mut'>{buy}　规模 {i.get('size') or '—'} 亿</span>"

    # 品种表
    rows = []
    for s, r in zip(cfg['sleeves'], doc['sleeves']):
        rule = s['rule']
        kind = rule.get('kind')
        if kind == 'fixed':
            sig = '固定，不择时'
        elif kind == 'rate':
            sig = '美国 10Y 收益率档位'
        elif kind == 'valuation':
            sig = f"{rule.get('code')} PE-TTM 近 {rule.get('window_days')} 日分位"
        elif kind == 'microcap':
            sig = f"微盘400 近 {rule.get('peak_days')} 日回撤 + 成交额约束"
        elif kind == 'gold_drawdown':
            sig = f"伦敦金 近 {rule.get('peak_days')} 日回撤"
        else:
            sig = f"{rule.get('code')} 近 {rule.get('peak_days')} 日回撤"
        conf = rule.get('confirm_days')
        if conf:
            sig += f"<br><span class='mut'>破线需满 {conf} 个交易日</span>"

        if kind == 'rate':
            st = '　'.join(f"{x['min_value']:.2f}%→{x['weight']*100:.0f}%" for x in rule['stages'])
        elif kind == 'valuation':
            st = '　'.join(f"分位≤{x['max_pct']}%→{x['weight']*100:.0f}%" for x in rule['stages'])
        elif kind in ('drawdown', 'microcap', 'gold_drawdown'):
            st = '　'.join(f"{x['max_dd']:g}%→{x['weight']*100:.0f}%" for x in rule['stages'])
        else:
            st = '满仓'

        inst = '<br>'.join(
            f"<b>{i['code']}</b> {i['name']}　{i['share']*100:.0f}%<br>"
            f"<span class='mut'>{fee_txt(i)}</span>"
            + (f"<br><span class='mut'>{i['note']}</span>" if i.get('note') else '')
            for i in s['instruments'])

        now = (f"<b style='color:{C['add'] if r['weight'] >= 0.5 else C['gold']}'>{r['weight']*100:.0f}%</b>"
               f"<br><span class='mut'>{r['target_wan']:.1f} 万</span>")
        rows.append(f"""<tr>
  <td class="nm">{s['name']}<br><span class="mut">{s['role']}<br>满仓 {s['cap_wan']} 万</span></td>
  <td class="sig">{sig}</td>
  <td class="stg">{st}</td>
  <td class="inst">{inst}</td>
  <td class="now">{now}</td></tr>""")

    # 首期计划
    fp_rows = ''.join(
        f"<tr><td>{x['name']}</td><td class='num'>{x['target']:.1f}</td>"
        f"<td class='num b'>{x['first']:.1f}</td><td class='num mut'>{x['left_after']:.1f}</td></tr>"
        for x in fp['rows'])

    # 风险预算
    rb_rows = ''.join(
        f"<tr><td>{x['name']}</td><td class='num'>{x['cap']:.0f}</td>"
        f"<td class='num'>{x['dd']:.2f}%</td><td class='num cut'>{x['loss']:.2f}</td></tr>"
        for x in rb['rows'])

    tpl = __PLAN_TPL__
    out = (tpl.replace('__ASOF__', doc['asof'])
              .replace('__BUILT__', doc['built_at'])
              .replace('__VER__', str(cfg['meta']['version']))
              .replace('__TOT__', f"{doc['total_wan']:.0f}")
              .replace('__INIT__', f"{fp['budget']:.0f}")
              .replace('__NOW__', f"{doc['tot_target']:.1f}")
              .replace('__ROWS__', ''.join(rows))
              .replace('__FPROWS__', fp_rows)
              .replace('__FPLEFT__', f"{fp['left']:.1f}")
              .replace('__RBROWS__', rb_rows)
              .replace('__RBTOT__', f"{rb['total']:.2f}")
              .replace('__RBPCT__', f"{rb['total']/doc['total_wan']*100:.1f}"))
    return out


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

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with open(os.path.join(os.path.dirname(OUT_JSON), 'history.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps({'asof': end_date, 'tot_target': doc['tot_target'],
                            'tot_hold': doc['tot_hold'],
                            'weights': {r['id']: r['weight'] for r in results}},
                           ensure_ascii=False) + '\n')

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


if __name__ == '__main__':
    sys.exit(main())
