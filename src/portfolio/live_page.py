# -*- coding: utf-8 -*-
"""实盘组合页面渲染：快照 → HTML。

纯函数：只吃 snap（data/portfolio/live.json），不读文件、不联网。
"""
from __future__ import annotations

import html
import json

CSS = """
:root{
  --bg:#f7f4ee; --card:#fffefb; --ink:#1b1916; --ink2:#4a443c; --mute:#8a8175;
  --line:#e4dccd; --line2:#efe8db;
  --teal:#0f6656; --teal-bg:#e6f2ee; --amber:#a35f14; --amber-bg:#fbf0e0;
  --red:#9e2b25; --red-bg:#fbeae8; --blue:#2f4d86; --blue-bg:#e9eef7;
  --shadow:0 1px 2px rgba(27,25,22,.04),0 8px 24px rgba(27,25,22,.06);
  --r:14px; --maxw:1120px;
}
@media (prefers-color-scheme:dark){
  :root{--bg:#14120f;--card:#1c1916;--ink:#f2eee6;--ink2:#cfc7b9;--mute:#9a9184;
        --line:#332e26;--line2:#272320;--teal:#63c3ae;--teal-bg:#16302b;--amber:#e0a05a;
        --amber-bg:#33260f;--red:#e7827c;--red-bg:#331a18;--blue:#96b2e6;--blue-bg:#1a2438;
        --shadow:0 1px 2px rgba(0,0,0,.3),0 8px 24px rgba(0,0,0,.25);}
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.62 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased}
h1,h2,h3,h4{margin:0;font-weight:650;letter-spacing:-.01em;line-height:1.25}
p{margin:0}
a{color:var(--teal);text-decoration:none}
code{font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;
  background:var(--line2);padding:1px 5px;border-radius:5px}
.num{font-variant-numeric:tabular-nums}
.wrap{max-width:var(--maxw);margin:0 auto;padding:0 24px}
.top{position:sticky;top:0;z-index:20;background:color-mix(in srgb,var(--bg) 88%,transparent);
  backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.top-in{max-width:var(--maxw);margin:0 auto;padding:10px 24px;display:flex;align-items:center;gap:18px}
.brand{display:flex;align-items:baseline;gap:10px;min-width:0}
.brand b{font-size:14px;letter-spacing:.02em;white-space:nowrap}
.brand span{font-size:12px;color:var(--mute);white-space:nowrap}
.nav{margin-left:auto;display:flex;gap:4px;flex-wrap:wrap}
.nav a{font-size:12.5px;color:var(--ink2);padding:5px 9px;border-radius:8px}
.nav a:hover{background:var(--line2);color:var(--ink)}
section{padding:26px 0 6px;scroll-margin-top:64px}
section > h2{font-size:19px;margin-bottom:4px}
section > .hint{font-size:13px;color:var(--mute);margin-bottom:14px}
.kpis{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:12px}
@media (max-width:900px){.kpis{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:560px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:var(--r);
  box-shadow:var(--shadow);padding:14px 14px 12px}
.kpi .k{font-size:11.5px;letter-spacing:.04em;color:var(--mute)}
.kpi .v{font-size:21px;font-weight:650;margin-top:5px;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.kpi .s{font-size:11.5px;color:var(--mute);margin-top:3px}
.pos{color:var(--teal)} .neg{color:var(--red)}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);
  box-shadow:var(--shadow);padding:16px 16px 12px;margin-top:14px;overflow-x:auto}
.card h3{font-size:13px;color:var(--ink2);margin-bottom:8px}
table{border-collapse:collapse;width:100%;font-size:12.5px;white-space:nowrap}
th,td{padding:5px 6px;text-align:right;border-bottom:1px solid var(--line2);vertical-align:middle}
th{color:var(--mute);font-weight:600;font-size:12px;text-align:right}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:0}
tr.sub td{background:transparent;color:var(--ink2);font-size:12.5px}
tr.sub td:first-child{padding-left:20px}
tr.tot td{font-weight:650;border-top:1px solid var(--line)}
td .muted,.muted{color:var(--mute)}
.frozen{display:inline-block;font-size:10.5px;border:1px solid var(--line);border-radius:6px;
  padding:0 4px;color:var(--mute);margin-left:4px;vertical-align:1px}
.pill{display:inline-block;font-size:11.5px;padding:1px 7px;border-radius:999px;font-weight:600}
.pill.done{background:var(--teal-bg);color:var(--teal)}
.pill.ready{background:var(--blue-bg);color:var(--blue)}
.pill.progress{background:var(--line2);color:var(--ink)}
.pill.overdue{background:var(--red-bg);color:var(--red)}
.pill.waiting{background:var(--line2);color:var(--ink2)}
.bar{height:6px;border-radius:4px;background:var(--line2);overflow:hidden;min-width:70px}
.bar i{display:block;height:100%;border-radius:4px;background:var(--teal)}
.phases{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-top:6px}
@media (max-width:960px){.phases{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:560px){.phases{grid-template-columns:1fr}}
.ph{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:13px}
.ph h4{font-size:13px;display:flex;justify-content:space-between;align-items:center;gap:6px}
.ph .due{font-size:11.5px;color:var(--mute);margin-top:2px}
.ph ul{list-style:none;margin:9px 0 0;padding:0;font-size:12.5px}
.ph li{display:flex;justify-content:space-between;gap:6px;padding:2px 0}
.ph .g{color:var(--mute)}
.ph .pe{font-size:11px;color:var(--ink2);margin-top:8px}
.form{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;margin:4px 0 12px;align-items:end}
@media (max-width:900px){.form{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:560px){.form{grid-template-columns:repeat(2,minmax(0,1fr))}}
.form label{display:block;font-size:11px;color:var(--mute);margin-bottom:3px}
input,select,textarea{width:100%;font:13px/1.4 inherit;padding:7px 8px;border:1px solid var(--line);
  border-radius:8px;background:var(--card);color:var(--ink)}
textarea{min-height:34px;resize:vertical}
button{font:13px/1.4 inherit;padding:8px 13px;border-radius:9px;border:1px solid var(--teal);
  background:var(--teal);color:#fff;cursor:pointer;font-weight:600}
button.ghost{background:transparent;color:var(--teal)}
button.sm{padding:4px 8px;font-size:11.5px;border-radius:7px}
.msg{font-size:12.5px;margin:6px 0 0}
.notes{font-size:12.5px;color:var(--ink2);margin-top:8px}
.notes div{padding:2px 0}
#chart{width:100%;height:450px}
.foot{font-size:12px;color:var(--mute);padding:30px 0 46px;line-height:1.7}
.warn{background:var(--amber-bg);color:var(--amber);border-radius:10px;padding:9px 12px;
  font-size:12.5px;margin-top:10px}
.warn ul{margin:0;padding-left:18px}
"""


def _e(v):
    return html.escape('' if v is None else str(v))


def _n(v, d=2):
    if v is None:
        return '—'
    try:
        return f'{float(v):,.{d}f}'
    except (TypeError, ValueError):
        return '—'


def _sign(v, d=2, unit=''):
    if v is None:
        return '—'
    try:
        x = float(v)
    except (TypeError, ValueError):
        return '—'
    return f'{x:+,.{d}f}{unit}'


def _cls(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 'muted'
    return 'pos' if x > 0 else ('neg' if x < 0 else 'muted')


def _pct(v, d=2):
    if v is None:
        return '—'
    return f'{float(v):,.{d}f}%'


STATUS = {
    'done': ('完成', 'done'),
    'ready': ('可提前', 'ready'),
    'overdue': ('逾期', 'overdue'),
    'progress': ('进行中', 'progress'),
    'waiting': ('待买', 'waiting'),
}


def render(snap):
    asof = _e(snap.get('asof'))
    k = snap.get('kpi') or {}
    pe = snap.get('pe') or {}
    rb = snap.get('rebalance') or {}
    target_total = snap.get('target_total_wan')
    funds = snap.get('funds') or []
    targets = snap.get('targets') or []
    classes = snap.get('classes') or []
    phases = snap.get('phases') or []
    trades = snap.get('trades') or []
    cashflows = snap.get('cashflows') or []
    divs = snap.get('dividends') or []
    hist = snap.get('history') or []
    warnings = snap.get('warnings') or []

    # 代码下拉（按基金清单）
    opts = ''.join(
        f'<option value="{_e(f.get("code"))}">{_e(f.get("code"))} · {_e(f.get("name"))}</option>'
        for f in funds)

    # ── KPI ──
    kpi_cards = [
        ('总市值', _n(k.get('value_wan')), '万元'),
        ('累计净投入', _n(k.get('net_in_wan')), '万元'),
        ('累计盈亏', _sign(k.get('pnl_wan')), f'{_sign(k.get("pnl_pct"))}% · 已实现 {_sign(k.get("realized_wan"))} 万'),
        ('资金加权年化', ('—' if k.get('xirr_pct') is None else f'{k["xirr_pct"]:+.2f}%'), 'XIRR'),
        ('目标达成', _pct(k.get('progress_pct'), 1), f'目标 {_n(target_total, 1)} 万'),
        ('待投现金', _n(k.get('cash_wan')), '万元待投'),
    ]
    kpi_html = ''.join(
        f'<div class="kpi"><div class="k">{t}</div><div class="v {_cls(v) if t == "累计盈亏" else ""}">{_e(v)}</div>'
        f'<div class="s">{_e(s)}</div></div>' for t, v, s in kpi_cards)

    # ── 持仓明细：类别 → 目标 → 子基金 ──
    hold_rows = []
    for c in classes:
        cr = [t for t in targets if t['id'] in (c.get('targets') or [])]
        hold_rows.append(
            f'<tr class="tot"><td>{_e(c.get("name"))}</td><td>{_n(c.get("weight_target"), 2)}%</td>'
            f'<td>{_n(c.get("target_wan"))}</td><td>—</td><td>—</td><td>{_n(c.get("value_wan"))}</td>'
            f'<td>{_n(c.get("cost_wan"))}</td>'
            f'<td class="{_cls(c.get("pnl_wan"))}">{_sign(c.get("pnl_wan"))}</td>'
            f'<td class="{_cls(c.get("pnl_wan"))}">—</td>'
            f'<td>{_n(c.get("weight_now"), 2)}%</td>'
            f'<td class="{_cls(c.get("drift_pp"))}">{_sign(c.get("drift_pp"), 2, "pp")}</td>'
            f'<td>{_pct(c.get("progress_pct"), 1)}</td>'
            f'<td></td></tr>')
        for t in cr:
            if t.get('kind') == 'cash':
                hold_rows.append(
                    f'<tr class="sub"><td>{_e(t.get("name"))}{("（" + _e(t.get("code")) + "）") if t.get("code") else ""}</td>'
                    f'<td>{_n(t.get("weight_target"), 2)}%</td>'
                    f'<td>{_n(t.get("target_wan"))}</td><td>—</td><td>—</td>'
                    f'<td>{_n(t.get("value_wan"))}</td><td>—</td>'
                    f'<td class="muted">—</td><td class="muted">—</td>'
                    f'<td>{_n(t.get("weight_now"), 2)}%</td>'
                    f'<td class="muted">—</td>'
                    f'<td class="muted">—</td>'
                    f'<td class="muted">{_e(t.get("suggest") or "")}</td></tr>')
                continue
            fr = [f for f in funds if f.get('target_id') == t['id']]
            if t['id'] == 'fixed_plus':
                hold_rows.append(
                    f'<tr class="sub"><td>{_e(t.get("name"))}（合计）</td>'
                    f'<td>{_n(t.get("weight_target"), 2)}%</td><td>{_n(t.get("target_wan"))}</td>'
                    f'<td>{_n(t.get("shares_wan"), 4)}</td><td>—</td>'
                    f'<td>{_n(t.get("value_wan"))}</td><td>{_n(t.get("cost_wan"))}</td>'
                    f'<td class="{_cls(t.get("pnl_wan"))}">{_sign(t.get("pnl_wan"))}</td>'
                    f'<td class="{_cls(t.get("pnl_pct"))}">{_sign(t.get("pnl_pct"), 2, "%")}</td>'
                    f'<td>{_n(t.get("weight_now"), 2)}%</td>'
                    f'<td class="{_cls(t.get("drift_pp"))}">{_sign(t.get("drift_pp"), 2, "pp")}</td>'
                    f'<td>{_pct(t.get("progress_pct"), 1)}</td>'
                    f'<td class="muted">{_e(t.get("suggest") or "")}</td></tr>')
            for f in fr:
                fund_sug = '—' if t['id'] == 'fixed_plus' else (t.get('suggest') or '')
                hold_rows.append(
                    f'<tr class="sub"><td>{_e(f.get("code"))} · {_e(f.get("name"))}</td>'
                    f'<td>{_n(f.get("weight_target"), 2)}%</td><td>{_n(f.get("target_wan"))}</td>'
                    f'<td>{_n(f.get("shares_wan"), 4)}</td><td>{_n(f.get("nav"), 4)}</td>'
                    f'<td>{_n(f.get("value_wan"))}</td><td>{_n(f.get("cost_wan"))}</td>'
                    f'<td class="{_cls(f.get("pnl_wan"))}">{_sign(f.get("pnl_wan"))}</td>'
                    f'<td class="{_cls(f.get("pnl_pct"))}">{_sign(f.get("pnl_pct"), 2, "%")}</td>'
                    f'<td>{_n(f.get("weight_now"), 2)}%</td>'
                    f'<td class="{_cls(f.get("drift_pp"))}">{_sign(f.get("drift_pp"), 2, "pp")}</td>'
                    f'<td>{_pct(f.get("progress_pct"), 1)}</td>'
                    f'<td class="muted">{_e(fund_sug)}</td></tr>')
            if t['id'] != 'fixed_plus' and not fr:
                hold_rows.append(
                    f'<tr class="sub"><td>{_e(t.get("name"))}</td>'
                    f'<td>{_n(t.get("weight_target"), 2)}%</td><td>{_n(t.get("target_wan"))}</td>'
                    f'<td>—</td><td>—</td><td>{_n(t.get("value_wan"))}</td>'
                    f'<td>{_n(t.get("cost_wan"))}</td>'
                    f'<td class="{_cls(t.get("pnl_wan"))}">{_sign(t.get("pnl_wan"))}</td>'
                    f'<td class="muted">—</td><td>{_n(t.get("weight_now"), 2)}%</td>'
                    f'<td class="{_cls(t.get("drift_pp"))}">{_sign(t.get("drift_pp"), 2, "pp")}</td>'
                    f'<td>{_pct(t.get("progress_pct"), 1)}</td>'
                    f'<td class="muted">{_e(t.get("suggest") or "")}</td></tr>')

    # ── 阶段 ──
    phase_cards = []
    for p in phases:
        label, cls = STATUS.get(p.get('status'), (p.get('status'), 'waiting'))
        items = ''.join(
            f'<li><span>{_e(it.get("name"))}</span><span class="num">{_n(it.get("cost_wan"), 1)} / '
            f'{_n(it.get("need_wan"), 1)} 万</span></li>' for it in (p.get('items') or []))
        pe_txt = ''
        if p.get('pe_below'):
            pe_txt = (f'<div class="pe">提前条件：PE 分位 &lt; {p["pe_below"]:.0f}% · '
                      f'当前 {_n(pe.get("pct"), 1)}% · {"满足" if p.get("pe_ok") else "未满足"}</div>')
        phase_cards.append(
            f'<div class="ph"><h4><span>{_e(p.get("name"))}</span><span class="pill {cls}">{_e(label)}</span></h4>'
            f'<div class="due">最晚 {_e(p.get("due"))}{" · 还差 " + _n(p.get("gap_wan")) + " 万" if float(p.get("gap_wan") or 0) > 0 else ""}</div>'
            f'<ul>{items}</ul>{pe_txt}</div>')

    # ── 再平衡 ──
    orders = rb.get('orders') or []
    if orders:
        order_rows = ''.join(
            f'<tr><td>{_e(o.get("name"))}</td><td>{"买入" if o.get("side") == "buy" else "卖出"}</td>'
            f'<td class="num">{_n(o.get("amount_wan"))}</td><td>{_e(o.get("phase"))}</td></tr>' for o in orders)
        order_tbl = ('<table><thead><tr><th>标的</th><th>方向</th><th>金额（万元）</th><th>所属阶段</th></tr></thead>'
                     f'<tbody>{order_rows}</tbody></table>')
    else:
        order_tbl = '<p class="muted" style="font-size:13px">当前没有触发再平衡或建仓指令。</p>'
    rb_notes = ''.join(f'<div>{_e(n)}</div>' for n in (rb.get('notes') or []))
    rb_rule = (f'规则：季末最后 5 个自然日偏离 ±{_n(rb.get("band_pp"), 0)}pp 触发；非季末 ±{_n(rb.get("hard_band_pp") or rb.get("band_pp"), 0)}pp；'
               f'单笔 ≥ {_n(rb.get("min_order_wan"), 0)} 万；单一指数上限 {_n(rb.get("single_index_cap_pct"), 0)}%。'
               f'当前模式：{"建仓期" if snap.get("mode") == "build" else "再平衡期"}。')
    targets_tbl = ''.join(
        f'<tr><td>{_e(t.get("name"))}{"<span class=frozen>冻结</span>" if t.get("frozen") else ""}</td>'
        f'<td>{_n(t.get("weight_target"), 2)}%</td><td>{_n(t.get("target_wan"))}</td>'
        f'<td>{_n(t.get("value_wan"))}</td><td>{_n(t.get("weight_now"), 2)}%</td>'
        f'<td class="{_cls(t.get("drift_pp"))}">{_sign(t.get("drift_pp"), 2, "pp")}</td>'
        f'<td>{_pct(t.get("progress_pct"), 1)}</td>'
        f'<td class="muted">{_e(t.get("suggest") or "")}</td></tr>' for t in targets)

    # ── 交易 & 流水 ──
    trade_tr = ''.join(
        f'<tr><td>{_e(t.get("date"))}</td><td>{_e(t.get("code"))} · {_e(t.get("name"))}</td>'
        f'<td>{"买入" if t.get("side") == "buy" else "卖出"}</td>'
        f'<td class="num">{_n(t.get("amount_wan")) if t.get("amount_wan") is not None else "—"}</td>'
        f'<td class="num">{_n(t.get("shares_wan"), 4) if t.get("shares_wan") is not None else "—"}</td>'
        f'<td class="num">{_n(t.get("nav"), 4)}</td><td class="num">{_n(t.get("fee_wan"))}</td>'
        f'<td class="muted">{_e(t.get("note") or "")}</td>'
        f'<td><button class="sm ghost" onclick="delTrade(\'{_e(t.get("id"))}\')">删除</button></td></tr>'
        for t in trades)
    cf_tr = ''.join(
        f'<tr><td>{_e(c.get("date"))}</td><td class="num">{_n(c.get("amount_wan"))}</td>'
        f'<td class="muted">{_e(c.get("note") or "")}</td>'
        f'<td><button class="sm ghost" onclick="delCashflow(\'{_e(c.get("id"))}\')">删除</button></td></tr>'
        for c in cashflows)
    div_tr = ''.join(
        f'<tr><td>{_e(d.get("ex_date"))}</td><td>{_e(d.get("code"))} · {_e(d.get("name"))}</td>'
        f'<td class="num">{_n(d.get("per10"), 4)}</td><td class="num">{_n(d.get("nav"), 4)}</td>'
        f'<td class="num">{_n(d.get("shares_added"), 4)}</td><td class="num">{_n(d.get("amount_wan"))}</td></tr>'
        for d in divs)

    warn_html = ''
    if warnings:
        warn_html = ('<div class="warn"><b>提示</b><ul>'
                     + ''.join(f'<li>{_e(w)}</li>' for w in warnings)
                     + '</ul></div>')

    pe_line = ''
    if pe:
        pe_line = (f'估值：{_e(pe.get("name") or pe.get("index"))} PE {_n(pe.get("pe"))} · '
                   f'分位 {_n(pe.get("pct"), 1)}%（{_e(pe.get("start"))} 起，n={_e(pe.get("n"))}，'
                   f'数据 {_e(pe.get("date"))}）')
    n_fp = sum(1 for f in funds if str(f.get('target_id')) == 'fixed_plus')
    n_ph = max(0, len(phases) - 1)
    hold_hint = '按权益 / 固收 / 黄金 / 现金四类分组。'
    if n_fp:
        hold_hint += f'固收+ 展开 {n_fp} 只子基金。'
    hold_hint += '金额单位万元，份额万份，净值元。'
    phase_hint = f'打底 + 红利 {n_ph} 期。' if phases else ''

    history_json = json.dumps(hist, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<title>实盘组合 · {_e(target_total)} 万</title>
<style>{CSS}</style>
</head><body>
<div class="top"><div class="top-in">
  <div class="brand"><b>实盘组合</b><span>场外 {_n(target_total, 0)} 万 · 数据 {asof} · 刷新 {_e(snap.get('updated') or '')}</span></div>
  <div class="nav">
    <a href="#overview">总览</a><a href="#holdings">持仓</a><a href="#phases">阶段</a>
    <a href="#rebalance">再平衡</a><a href="#trades">交易</a><a href="#cashflows">流水</a><a href="#data">数据</a>
  </div>
</div></div>
<div class="wrap">

<section id="overview">
  <h2>总览</h2>
  <p class="hint">市值 = Σ(份额 × 最新净值) + 待投现金；盈亏 = 市值 − 累计净投入。净值日期 {_e(snap.get('nav_date'))}。</p>
  <div class="kpis">{kpi_html}</div>
  {warn_html}
  <div class="card"><h3>净值走势（市值 / 累计投入 / 累计盈亏，单位：万元）</h3>
    <div id="chart"></div>
  </div>
</section>

<section id="holdings">
  <h2>持仓明细</h2>
  <p class="hint">{_e(hold_hint)}</p>
  <div class="card">
    <table><thead><tr>
      <th>标的</th><th>目标权重</th><th>目标金额</th><th>份额</th><th>净值</th>
      <th>市值</th><th>成本</th><th>盈亏</th><th>盈亏%</th><th>当前权重</th><th>偏离</th><th>达成</th><th>建议</th>
    </tr></thead><tbody>{''.join(hold_rows)}</tbody></table>
  </div>
</section>

<section id="phases">
  <h2>阶段计划</h2>
  <p class="hint">{_e(phase_hint)}{_e(pe_line)}</p>
  <div class="phases">{''.join(phase_cards)}</div>
</section>

<section id="rebalance">
  <h2>再平衡</h2>
  <p class="hint">{_e(rb_rule)}</p>
  <div class="card">{order_tbl}<div class="notes">{rb_notes}</div></div>
  <div class="card"><h3>目标与偏离</h3>
    <table><thead><tr><th>标的</th><th>目标权重</th><th>目标金额</th><th>市值</th><th>当前权重</th><th>偏离</th><th>达成</th><th>建议</th></tr></thead>
    <tbody>{targets_tbl}</tbody></table>
    <div class="notes" style="margin-top:10px">
      <label style="font-size:11px;color:var(--mute)">目标总额（万元）</label>
      <span style="display:inline-flex;gap:6px;align-items:center;margin-left:6px">
        <input id="targetTotal" type="number" step="1" value="{_e(target_total)}" style="width:110px">
        <button class="sm" onclick="saveTarget()">保存</button>
        <span id="targetMsg" class="msg"></span>
      </span>
    </div>
  </div>
</section>

<section id="trades">
  <h2>交易记录</h2>
  <p class="hint">买入填金额（万元）；卖出填份额（万份）。费用留空 = 按自动抓取的费率计算。日期取当日或之后的第一个净值。</p>
  <div class="form">
    <div><label>日期</label><input id="tDate" type="date" value="{asof}"></div>
    <div><label>标的</label><select id="tCode">{opts}</select></div>
    <div><label>方向</label><select id="tSide"><option value="buy">买入</option><option value="sell">卖出</option></select></div>
    <div><label>金额（万元）</label><input id="tAmt" type="number" step="0.01" placeholder="买入必填"></div>
    <div><label>份额（万份）</label><input id="tShares" type="number" step="0.0001" placeholder="卖出必填"></div>
    <div><label>费用（万元，可空）</label><input id="tFee" type="number" step="0.0001"></div>
    <div><label>备注</label><input id="tNote" type="text"></div>
    <div><button onclick="saveTrade()">保存交易</button></div>
  </div>
  <p id="tradeMsg" class="msg"></p>
  <div class="card">
    <table><thead><tr><th>日期</th><th>标的</th><th>方向</th><th>金额</th><th>份额</th><th>净值</th><th>费用</th><th>备注</th><th></th></tr></thead>
    <tbody>{trade_tr}</tbody></table>
  </div>
</section>

<section id="cashflows">
  <h2>资金流水</h2>
  <p class="hint">入金填正数，出金填负数。累计净投入 = 入金 − 出金。</p>
  <div class="form">
    <div><label>日期</label><input id="cDate" type="date" value="{asof}"></div>
    <div><label>金额（万元，正=入金）</label><input id="cAmt" type="number" step="0.01"></div>
    <div><label>备注</label><input id="cNote" type="text"></div>
    <div><button onclick="saveCashflow()">保存流水</button></div>
  </div>
  <p id="cfMsg" class="msg"></p>
  <div class="card">
    <table><thead><tr><th>日期</th><th>金额（万元）</th><th>备注</th><th></th></tr></thead>
    <tbody>{cf_tr}</tbody></table>
  </div>
</section>

<section id="data">
  <h2>分红与数据</h2>
  <div class="card"><h3>分红再投记录</h3>
    <table><thead><tr><th>除息日</th><th>基金</th><th>每 10 份分红</th><th>净值</th><th>新增份额（万份）</th><th>折合金额（万元）</th></tr></thead>
    <tbody>{div_tr or '<tr><td colspan="6" class="muted">暂无分红记录</td></tr>'}</tbody></table>
  </div>
  <div class="card"><h3>口径</h3>
    <div class="notes">
      <div>市值 = Σ(份额 × 最新单位净值) + 待投现金；待投现金 = 累计净入金 − 已买成本 + 卖出净额。</div>
      <div>盈亏 = 市值 − 累计净投入；盈亏% = 盈亏 ÷ 累计净投入。</div>
      <div>达成比例 = 累计投入成本 ÷ 目标金额；目标金额 = 目标权重 × 目标总额（默认 220 万）。</div>
      <div>资金加权年化（XIRR）：按每笔出入金的实际日期与现金流求解。</div>
    </div>
  </div>
  <div class="card"><h3>数据来源</h3>
    <div class="notes">
      <div>净值：akshare `fund_open_fund_info_em`（单位净值走势），最新 {_e(snap.get('nav_date'))}。</div>
      <div>分红：同上，「分红送配详情」，按除息日再投为份额。</div>
      <div>费率：天天基金 `jjfl_{{code}}.html`，申购费取「天天基金优惠费率」，赎回按持有天数取档。</div>
      <div>PE 分位：本地 `index_fundamental_daily`（中证红利（000922），自 2016-01-04）。</div>
      <div>快照：`data/portfolio/live.json`；历史：`data/portfolio/live_history.jsonl`。</div>
    </div>
  </div>
</section>

<div class="foot">
  数据日期 {asof} · 净值日期 {_e(snap.get('nav_date'))} · 金额单位万元。<br>
  本页由 scripts/portfolio_live_update.py 生成，交易与流水在页面录入后自动重算。
  <a href="../index.html">← 返回首页</a>
</div>
</div>

<script src="../shared/js/echarts.min.js"></script>
<script>
const HIST = {history_json};
(function(){{
  const el = document.getElementById('chart');
  if (!el || typeof echarts === 'undefined') return;
  const dates = HIST.map(d => d.date);
  const c = echarts.init(el, null, {{renderer:'canvas'}});
  c.setOption({{
    backgroundColor: 'transparent',
    tooltip: {{trigger:'axis'}},
    legend: {{data:['市值','累计投入','累计盈亏'], textStyle:{{color:'#8a8175'}}, top:0}},
    grid: {{left:56,right:20,top:34,bottom:30}},
    xAxis: {{type:'category', data:dates, axisLabel:{{color:'#8a8175',fontSize:10}}, axisLine:{{lineStyle:{{color:'#e4dccd'}}}}}},
    yAxis: {{type:'value', axisLabel:{{color:'#8a8175',fontSize:10}}, splitLine:{{lineStyle:{{color:'#efe8db'}}}}}},
    series: [
      {{name:'市值', type:'line', smooth:true, showSymbol:false, data:HIST.map(d=>d.value_wan), lineStyle:{{width:2,color:'#0f6656'}}, itemStyle:{{color:'#0f6656'}}}},
      {{name:'累计投入', type:'line', smooth:true, showSymbol:false, data:HIST.map(d=>d.net_in_wan), lineStyle:{{width:2,color:'#2f4d86'}}, itemStyle:{{color:'#2f4d86'}}}},
      {{name:'累计盈亏', type:'line', smooth:true, showSymbol:false, data:HIST.map(d=>d.pnl_wan), lineStyle:{{width:2,color:'#a35f14'}}, itemStyle:{{color:'#a35f14'}}}}
    ]
  }});
  window.addEventListener('resize', ()=>c.resize());
}})();

async function post(url, body) {{
  const r = await fetch(url, {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(body)}});
  const j = await r.json().catch(()=>({{}}));
  if (!r.ok || !j.ok) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}}
async function saveTrade() {{
  const msg = document.getElementById('tradeMsg');
  try {{
    const side = document.getElementById('tSide').value;
    const body = {{
      date: document.getElementById('tDate').value,
      code: document.getElementById('tCode').value,
      side: side,
      amount_wan: side === 'buy' ? parseFloat(document.getElementById('tAmt').value) : null,
      shares_wan: side === 'sell' ? parseFloat(document.getElementById('tShares').value) : null,
      fee_wan: document.getElementById('tFee').value === '' ? null : parseFloat(document.getElementById('tFee').value),
      note: document.getElementById('tNote').value
    }};
    if (side === 'buy' && !(body.amount_wan > 0)) throw new Error('请填写买入金额');
    if (side === 'sell' && !(body.shares_wan > 0)) throw new Error('请填写卖出份额');
    await post('/api/portfolio/live/trades', body);
    location.reload();
  }} catch (e) {{ msg.textContent = '保存失败：' + e.message; }}
}}
async function delTrade(id) {{
  if (!confirm('删除这条交易？')) return;
  try {{ await fetch('/api/portfolio/live/trades/' + encodeURIComponent(id), {{method:'DELETE'}}); location.reload(); }}
  catch (e) {{ alert(e.message); }}
}}
async function saveCashflow() {{
  const msg = document.getElementById('cfMsg');
  try {{
    const body = {{
      date: document.getElementById('cDate').value,
      amount_wan: parseFloat(document.getElementById('cAmt').value),
      note: document.getElementById('cNote').value
    }};
    if (!(Math.abs(body.amount_wan) > 0)) throw new Error('请填写金额');
    await post('/api/portfolio/live/cashflows', body);
    location.reload();
  }} catch (e) {{ msg.textContent = '保存失败：' + e.message; }}
}}
async function delCashflow(id) {{
  if (!confirm('删除这条流水？')) return;
  try {{ await fetch('/api/portfolio/live/cashflows/' + encodeURIComponent(id), {{method:'DELETE'}}); location.reload(); }}
  catch (e) {{ alert(e.message); }}
}}
async function saveTarget() {{
  const msg = document.getElementById('targetMsg');
  try {{
    const v = parseFloat(document.getElementById('targetTotal').value);
    if (!(v > 0)) throw new Error('请填写正数');
    await post('/api/portfolio/live/target', {{total_wan: v}});
    location.reload();
  }} catch (e) {{ msg.textContent = '保存失败：' + e.message; }}
}}
</script>
</body></html>
"""
