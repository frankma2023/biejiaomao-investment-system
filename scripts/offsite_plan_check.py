# -*- coding: utf-8 -*-
"""场外 220 万 · 执行台账（plan.html）：每日净值 → 市值 → 盈亏 → 再平衡建议。

读：
  config/portfolio/offsite_220w.yaml   目标权重与规则
  config/portfolio/offsite_buys.yaml   已买入台账（页面录入）
  data/portfolio/fixed_plus.json       自建固收+ 现值（第 45 步产物）
取基金历史单位净值（akshare），缓存 data/portfolio/offsite_nav_hist.json
写：
  data/portfolio/offsite_220w.json
  web/portfolio/plan.html

用法：
  python scripts/offsite_plan_check.py
  python scripts/offsite_plan_check.py --no-html
"""
from __future__ import annotations

import argparse
import bisect
import calendar
import json
import os
from datetime import date

import yaml

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'offsite_220w.yaml')
BUYS_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'offsite_buys.yaml')
FP_JSON = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'fixed_plus.json')
NAV_CACHE = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'offsite_nav_hist.json')
OUT_JSON = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'offsite_220w.json')
OUT_HTML = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'plan.html')


# ── 净值 ────────────────────────────────────────────────
def load_nav_hist(codes):
    """取基金历史单位净值，成功则覆盖缓存；失败沿用缓存。"""
    cache = {}
    if os.path.exists(NAV_CACHE):
        try:
            cache = json.load(open(NAV_CACHE, encoding='utf-8'))
        except Exception:
            cache = {}
    try:
        import akshare as ak
    except Exception as e:  # noqa: BLE001
        print('[WARN] akshare 不可用:', e)
        ak = None
    for code in codes:
        if ak is None:
            continue
        try:
            df = ak.fund_open_fund_info_em(symbol=code, indicator='单位净值走势')
            if df is not None and len(df):
                cache[code] = {
                    'date': [str(x)[:10] for x in df['净值日期']],
                    'nav': [round(float(x), 4) for x in df['单位净值']],
                }
        except Exception as e:  # noqa: BLE001
            print(f'[WARN] 取净值失败 {code}: {type(e).__name__} {e}')
    os.makedirs(os.path.dirname(NAV_CACHE), exist_ok=True)
    with open(NAV_CACHE, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False)
    return cache


def nav_on(rec, d):
    """买入日净值：取 >= d 的第一个净值日（非交易日顺延）。"""
    if not rec:
        return None, None
    dates, navs = rec.get('date') or [], rec.get('nav') or []
    if not dates:
        return None, None
    i = bisect.bisect_left(dates, d)
    if i >= len(dates):
        return dates[-1], navs[-1]
    return dates[i], navs[i]


def _in_quarter_end_window(d: date) -> bool:
    last = calendar.monthrange(d.year, d.month)[1]
    return d.month in (3, 6, 9, 12) and d.day >= last - 4


# ── 计算 ────────────────────────────────────────────────
def compute(cfg, led, nav_hist, fp_total, today):
    targets = cfg.get('targets') or []
    tmap = {t['id']: t for t in targets}
    buys = led.get('buys') or []
    capital = float(led.get('capital_wan') or 0)

    agg = {t['id']: {'cost': 0.0, 'value': 0.0, 'lots': []} for t in targets}
    lots = []
    for b in buys:
        tid = str(b.get('target') or '')
        t = tmap.get(tid)
        try:
            amt = float(b.get('amount_wan') or 0)
        except Exception:
            amt = 0.0
        d = str(b.get('date') or '')
        if not t or amt <= 0 or not d:
            continue
        lot = {'date': d, 'target': tid, 'name': t.get('name', ''),
               'amount_wan': amt, 'note': b.get('note', '')}
        if tid == 'fixed_plus':
            lot['nav'] = None
            lot['shares_wan'] = None
            lot['nav_date'] = None
            lot['value_wan'] = None
        else:
            code = str(t['fund']).zfill(6)
            rec = nav_hist.get(code) or {}
            dn, nv = nav_on(rec, d)
            latest = rec.get('nav')[-1] if rec.get('nav') else None
            if nv and latest:
                shares = amt / nv
                lot['nav'] = nv
                lot['shares_wan'] = round(shares, 4)
                lot['nav_date'] = dn
                lot['value_wan'] = round(shares * latest, 4)
            else:
                lot['nav'] = None
                lot['shares_wan'] = None
                lot['nav_date'] = None
                lot['value_wan'] = None
        agg[tid]['cost'] += amt
        lots.append(lot)

    # 固收+ 的市值来自第 45 步的 fixed_plus.json
    if agg.get('fixed_plus', {}).get('cost', 0) > 0:
        agg['fixed_plus']['value'] = float(fp_total or 0)
    for tid, a in agg.items():
        if tid != 'fixed_plus' and tid != 'cash':
            a['value'] = sum(l.get('value_wan') or 0 for l in lots if l['target'] == tid)

    cost_total = sum(a['cost'] for a in agg.values())
    cash = max(0.0, capital - cost_total)

    rows = []
    for t in targets:
        tid = t['id']
        if tid == 'cash':
            continue
        a = agg[tid]
        rows.append({
            'id': tid, 'name': t.get('name', ''), 'fund': str(t.get('fund', '')),
            'fund_name': t.get('fund_name', ''), 'frozen': bool(t.get('frozen')),
            'weight_target': float(t.get('weight') or 0),
            'cost_wan': round(a['cost'], 2), 'value_wan': round(a['value'], 2),
            'pnl_wan': round(a['value'] - a['cost'], 2),
            'pnl_pct': round((a['value'] / a['cost'] - 1) * 100, 2) if a['cost'] > 0 else 0.0,
        })

    value_total = sum(r['value_wan'] for r in rows) + cash
    for r in rows:
        r['weight_now'] = round(r['value_wan'] / value_total * 100, 2) if value_total else 0.0
        r['target_wan'] = round(r['weight_target'] / 100 * value_total, 2)
        r['drift_pp'] = round(r['weight_now'] - r['weight_target'], 2)

    rows.append({
        'id': 'cash', 'name': '现金（待投）', 'fund': '', 'fund_name': '', 'frozen': False,
        'is_cash': True,
        'weight_target': 0.0, 'cost_wan': round(cash, 2), 'value_wan': round(cash, 2),
        'pnl_wan': 0.0, 'pnl_pct': 0.0,
        'weight_now': round(cash / value_total * 100, 2) if value_total else 0.0,
        'target_wan': 0.0, 'drift_pp': round(cash / value_total * 100, 2) if value_total else 0.0,
    })

    rb = cfg.get('rebalance') or {}
    min_order = float(rb.get('min_order_wan') or 1)
    band = float(rb.get('hard_band_pp') or 8)
    quarter = _in_quarter_end_window(today)
    if quarter:
        band = float(rb.get('band_pp') or 5)

    execution = cfg.get('execution') or {}
    first_batch = float(execution.get('first_batch_wan') or 40)
    orders = []
    mode = 'rebalance'
    if cash >= min_order:
        mode = 'build'
        gaps = {r['id']: max(0.0, r['target_wan'] - r['value_wan'])
                for r in rows if r['id'] != 'cash' and not r['frozen']}
        gap_sum = sum(gaps.values())
        batch = min(cash, first_batch) if gap_sum > 0 else 0.0
        alloc = {}
        if gap_sum > 0 and batch > 0:
            left = batch
            keys = sorted(gaps, key=lambda k: -gaps[k])
            for i, k in enumerate(keys):
                if i == len(keys) - 1:
                    v = left
                else:
                    v = round(batch * gaps[k] / gap_sum, 2)
                    left -= v
                if v > 0:
                    alloc[k] = round(v, 2)
        for r in rows:
            if r['id'] == 'cash':
                r['suggest'] = f'待投 {cash:.1f} 万'
            elif r['frozen']:
                r['suggest'] = '冻结，不买'
            elif r['id'] in alloc:
                r['suggest'] = f'买入 {alloc[r["id"]]:.1f} 万'
                orders.append({'target': r['id'], 'name': r['name'], 'fund': r['fund'],
                               'side': 'buy', 'amount_wan': alloc[r['id']]})
        for r in rows:
            if r['id'] != 'cash' and not r['frozen'] and r['id'] not in alloc:
                r['suggest'] = '已到位'
    else:
        for r in rows:
            if r['id'] == 'cash':
                r['suggest'] = '—'
                continue
            drift = r['drift_pp']
            if r['frozen']:
                r['suggest'] = '冻结，不买'
            elif abs(drift) >= band:
                amt = abs(round(r['target_wan'] - r['value_wan'], 2))
                if amt >= min_order:
                    side = '买' if drift < 0 else '卖'
                    r['suggest'] = f'{side}入 {amt:.1f} 万' if drift < 0 else f'卖出 {amt:.1f} 万'
                    orders.append({'target': r['id'], 'name': r['name'], 'fund': r['fund'],
                                   'side': 'buy' if drift < 0 else 'sell', 'amount_wan': amt})
                else:
                    r['suggest'] = '不动'
            else:
                r['suggest'] = '不动'

    snap = {
        'date': today.isoformat(),
        'capital_wan': round(capital, 2),
        'cost_wan': round(cost_total, 2),
        'value_wan': round(value_total, 2),
        'cash_wan': round(cash, 2),
        'pnl_wan': round(value_total - capital, 2),
        'pnl_pct': round((value_total / capital - 1) * 100, 2) if capital else 0.0,
        'mode': mode,
        'band_pp': band,
        'quarter_window': quarter,
        'rows': rows,
        'orders': orders,
        'lots': lots,
        'buys': buys,
        'capital_input': capital,
        'targets': [{'id': t['id'], 'name': t.get('name', ''), 'fund': str(t.get('fund', ''))}
                    for t in targets if t['id'] != 'cash'],
        'execution': {
            'first_batch_wan': first_batch,
            'deploy_months': execution.get('deploy_months'),
            'note': execution.get('note', ''),
        },
        'nav_date': max([rec['date'][-1] for rec in nav_hist.values() if rec.get('date')] or ['—']),
        'fp_nav_date': '',
    }
    for r in rows:
        if r['id'] == 'fixed_plus' and r['cost_wan'] > 0:
            pass
    return snap


# ── HTML ───────────────────────────────────────────────
CSS = """
:root{--bg:#f7f4ee;--card:#fffefb;--ink:#1b1916;--ink2:#4a443c;--mute:#8a8175;--line:#e4dccd;
--teal:#0f6656;--teal-bg:#e6f2ee;--amber:#a35f14;--amber-bg:#fbf0e0;--red:#9e2b25;--red-bg:#fbeae8}
@media(prefers-color-scheme:dark){:root{--bg:#14120f;--card:#1c1916;--ink:#f2eee6;--ink2:#cfc7b9;
--mute:#9a9184;--line:#332e26;--teal:#63c3ae;--teal-bg:#16302b;--amber:#e0a05a;--amber-bg:#33260f;
--red:#e7827c;--red-bg:#331a18}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.62 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:0 24px 48px}
h1{font-size:22px;margin:28px 0 8px}h2{font-size:16px;margin:26px 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 20px;margin:14px 0}
.kpis{display:flex;flex-wrap:wrap;gap:12px;margin:14px 0}
.kpi{flex:1 1 150px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.kpi .k{font-size:12px;color:var(--mute)}
.kpi .v{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:4px}
.kpi .s{font-size:12px;color:var(--mute)}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
th{color:var(--mute);font-weight:500;font-size:12px}
.num{text-align:right;font-variant-numeric:tabular-nums}
.pos{color:var(--red)}.neg{color:var(--teal)}
.muted{color:var(--mute)}a{color:var(--teal)}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;background:var(--teal-bg);color:var(--teal)}
.tag.frozen{background:var(--amber-bg);color:var(--amber)}
input,select{font:inherit;padding:4px 6px;border:1px solid var(--line);border-radius:6px;
background:var(--card);color:var(--ink)}
button{font:inherit;padding:5px 12px;border-radius:8px;border:1px solid var(--line);
background:var(--card);color:var(--ink);cursor:pointer}
button.primary{background:var(--teal);color:#fff;border-color:var(--teal)}
ul.orders{margin:8px 0;padding-left:18px}
.rowgap{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:8px 0}
"""


def _esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


def render_html(snap):
    rows = snap['rows']
    mode_txt = '建仓期' if snap['mode'] == 'build' else '再平衡'
    band = snap['band_pp']

    kpi = f"""
<div class="kpis">
  <div class="kpi"><div class="k">累计投入</div><div class="v">{snap['capital_wan']:.1f} 万</div>
    <div class="s">{('本金 220 万' if abs(snap['capital_wan'] - 220.0) < 0.01 else f'本金 220 + 充值 {snap["capital_wan"] - 220:.1f} 万')}</div></div>
  <div class="kpi"><div class="k">当前市值</div><div class="v">{snap['value_wan']:.1f} 万</div>
    <div class="s">净值日 {snap['nav_date']}</div></div>
  <div class="kpi"><div class="k">累计盈亏</div>
    <div class="v {'neg' if snap['pnl_wan'] < 0 else 'pos'}">{snap['pnl_wan']:+.1f} 万</div>
    <div class="s">{snap['pnl_pct']:+.2f}%</div></div>
  <div class="kpi"><div class="k">现金（待投）</div><div class="v">{snap['cash_wan']:.1f} 万</div>
    <div class="s">{mode_txt}</div></div>
</div>"""

    trs = []
    for r in rows:
        cls = 'neg' if r['pnl_wan'] < 0 else 'pos' if r['pnl_wan'] > 0 else ''
        name = _esc(r['name'])
        fund = _esc(r['fund']) if r['fund'] else '—'
        tag = '<span class="tag frozen">冻结</span>' if r['frozen'] else ''
        if r.get('is_cash'):
            cost_s, pnl_s, pct_s = '—', '—', '—'
        else:
            cost_s, pnl_s, pct_s = (f"{r['cost_wan']:.2f}", f"{r['pnl_wan']:+.2f}",
                                    f"{r['pnl_pct']:+.2f}%")
        trs.append(
            f"<tr><td>{name} {tag}</td><td class='num'>{fund}</td>"
            f"<td class='num'>{r['weight_target']:.2f}%</td><td class='num'>{r['target_wan']:.1f}</td>"
            f"<td class='num'>{cost_s}</td><td class='num'>{r['value_wan']:.2f}</td>"
            f"<td class='num {cls}'>{pnl_s}</td>"
            f"<td class='num {cls}'>{pct_s}</td>"
            f"<td class='num'>{r['weight_now']:.2f}%</td>"
            f"<td class='num'>{r['drift_pp']:+.2f}pp</td>"
            f"<td>{_esc(r['suggest'])}</td></tr>")

    orders_li = ''.join(
        f"<li>{'买入' if o['side'] == 'buy' else '卖出'} {_esc(o['name'])}"
        f"（{_esc(o['fund'])}）{o['amount_wan']:.1f} 万</li>" for o in snap['orders'])
    if not orders_li:
        orders_li = '<li class="muted">今天不动。</li>'

    lot_trs = []
    for l in snap['lots']:
        nav = '—' if l['nav'] is None else f"{l['nav']:.4f}"
        sh = '—' if l['shares_wan'] is None else f"{l['shares_wan']:.4f}"
        val = '—' if l['value_wan'] is None else f"{l['value_wan']:.2f}"
        pnl = '—' if l['value_wan'] is None else f"{l['value_wan'] - l['amount_wan']:+.2f}"
        lot_trs.append(
            f"<tr><td>{_esc(l['date'])}</td><td>{_esc(l.get('name') or l['target'])}</td>"
            f"<td class='num'>{l['amount_wan']:.2f}</td>"
            f"<td class='num'>{nav}</td><td class='num'>{sh}</td>"
            f"<td class='num'>{val}</td><td class='num'>{pnl}</td>"
            f"<td class='muted'>{_esc(l.get('note', ''))}</td></tr>")

    init_json = json.dumps(
        {'capital_wan': snap['capital_input'], 'buys': [
            {'date': b.get('date', ''), 'target': b.get('target', ''),
             'amount_wan': b.get('amount_wan', 0), 'note': b.get('note', '')}
            for b in snap['buys']]}, ensure_ascii=False)
    targets_json = json.dumps(snap['targets'], ensure_ascii=False)

    head = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<title>场外 220 万 · 执行台账 · {snap['date']}</title>
<style>{CSS}</style></head><body><div class="wrap">
<h1>场外 220 万 · 稳健复利</h1>
<p class="muted">数据日 {snap['date']} · 净值日 {snap['nav_date']} · 权重基数 = 当前市值（ADR-0005）</p>
{kpi}
<div class="card"><b>{mode_txt}</b>
<p class="muted">再平衡检查：{'季末窗口，±' + str(band) + 'pp' if snap['quarter_window'] else '非季末，±' + str(band) + 'pp'}</p>
<ul class="orders">{orders_li}</ul>
<p class="muted">首批 {snap['execution']['first_batch_wan']:.0f} 万，{snap['execution'].get('deploy_months') or 2} 个月投完。</p>
</div>
<h2>目标与持仓</h2>
<div class="card"><table><thead><tr><th>标的</th><th class="num">基金</th>
<th class="num">目标权重</th><th class="num">目标金额</th><th class="num">已投入</th>
<th class="num">市值</th><th class="num">盈亏</th><th class="num">盈亏%</th>
<th class="num">当前权重</th><th class="num">偏离</th><th>建议</th></tr></thead>
<tbody>{''.join(trs)}</tbody></table></div>
<h2>买入明细</h2>
<div class="card"><table><thead><tr><th>买入日期</th><th>标的</th>
<th class="num">金额（万）</th><th class="num">买入净值</th><th class="num">份额（万份）</th>
<th class="num">市值（万）</th><th class="num">盈亏（万）</th><th>备注</th></tr></thead>
<tbody>{''.join(lot_trs)}</tbody></table></div>
<h2>已买入台账（可编辑）</h2>
<div class="card">
<div class="rowgap">累计投入（万元）：<input id="capital" type="number" step="0.01" style="width:120px"></div>
<table><thead><tr><th>日期</th><th>标的</th><th class="num">金额（万元）</th><th>备注</th><th></th></tr></thead>
<tbody id="tb"></tbody></table>
<div class="rowgap"><button id="add">＋ 添加一行</button>
<button id="save" class="primary">保存</button>
<span id="msg" class="muted"></span></div>
<p class="muted">保存后重算并重写本页。买入日按当日或之后第一个净值日的单位净值折算份额。</p>
</div>
<h2>规则</h2>
<div class="card"><ul>
<li>季末检查：单品种偏离目标 ±{band if snap['quarter_window'] else 5}pp 时调回；非季末偏离 ±8pp 时提前调回。</li>
<li>差额 &lt; 1 万不调。单一指数上限 45%，超限不强制减仓，只停新增。</li>
<li>固收+ 市值取自第 45 步；买入固收+ 后需同步更新 config/portfolio/fixed_plus_holdings.yaml。</li>
</ul></div>
<p><a href="plan-200w.html">← 200 万投资规划（旧版）</a> · <a href="fixed-plus.html">自建固收+</a></p>
<script>
const TARGETS = {targets_json};
const INIT = {init_json};
function opt(t, sel) {{
  let h = '<option value=""></option>';
  for (const x of TARGETS) {{
    h += `<option value="${{x.id}}" ${{x.id === sel ? 'selected' : ''}}>${{x.name}}（${{x.fund}}）</option>`;
  }}
  return h;
}}
function addRow(b) {{
  const tr = document.createElement('tr');
  tr.innerHTML = `<td><input class="d" type="date" value="${{b.date || ''}}"></td>
    <td><select class="t">${{opt(null, b.target || '')}}</select></td>
    <td><input class="a" type="number" step="0.01" style="width:100px" value="${{b.amount_wan || ''}}"></td>
    <td><input class="n" style="width:260px" value="${{(b.note || '').replace(/"/g, '&quot;')}}"></td>
    <td><button class="del">删除</button></td>`;
  tr.querySelector('.del').onclick = () => tr.remove();
  document.getElementById('tb').appendChild(tr);
}}
document.getElementById('capital').value = INIT.capital_wan;
for (const b of INIT.buys) addRow(b);
document.getElementById('add').onclick = () => addRow({{}});
document.getElementById('save').onclick = async () => {{
  const buys = [...document.querySelectorAll('#tb tr')].map(tr => ({{
    date: tr.querySelector('.d').value,
    target: tr.querySelector('.t').value,
    amount_wan: parseFloat(tr.querySelector('.a').value || '0'),
    note: tr.querySelector('.n').value,
  }})).filter(x => x.date && x.target && x.amount_wan > 0);
  const payload = {{capital_wan: parseFloat(document.getElementById('capital').value || '0'), buys}};
  document.getElementById('msg').textContent = '保存中…';
  try {{
    const r = await fetch('/api/portfolio/offsite/buys', {{
      method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(payload)}});
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error(j.error || r.status);
    location.reload();
  }} catch (e) {{
    document.getElementById('msg').textContent = '保存失败：' + e.message;
  }}
}};
</script>
</div></body></html>"""
    return head


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-html', action='store_true')
    ap.add_argument('--date', default=None)
    args = ap.parse_args()
    today = date.fromisoformat(args.date) if args.date else date.today()

    cfg = yaml.safe_load(open(CFG_PATH, encoding='utf-8'))
    led = {}
    if os.path.exists(BUYS_PATH):
        led = yaml.safe_load(open(BUYS_PATH, encoding='utf-8')) or {}

    codes = [str(t['fund']).zfill(6) for t in (cfg.get('targets') or [])
             if str(t.get('fund', '')).isdigit()]
    nav_hist = load_nav_hist(codes)

    fp_total = 0.0
    if os.path.exists(FP_JSON):
        try:
            fp_total = float(json.load(open(FP_JSON, encoding='utf-8')).get('total_wan_actual') or 0)
        except Exception:
            fp_total = 0.0

    snap = compute(cfg, led, nav_hist, fp_total, today)

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)

    if not args.no_html:
        os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
        with open(OUT_HTML, 'w', encoding='utf-8') as f:
            f.write(render_html(snap))

    print(f"[台账] {snap['date']} 投入 {snap['capital_wan']:.1f} 万 · "
          f"市值 {snap['value_wan']:.1f} 万 · 盈亏 {snap['pnl_wan']:+.1f} 万 "
          f"({snap['pnl_pct']:+.2f}%) · 现金 {snap['cash_wan']:.1f} 万 · "
          f"{'建仓期' if snap['mode'] == 'build' else '再平衡'}")
    for o in snap['orders']:
        print(f"  {'买入' if o['side'] == 'buy' else '卖出'} {o['name']} "
              f"({o['fund']}) {o['amount_wan']:.1f} 万")


if __name__ == '__main__':
    main()
