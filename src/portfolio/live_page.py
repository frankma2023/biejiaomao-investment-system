# -*- coding: utf-8 -*-
"""实盘组合页面渲染：快照 → HTML。

纯函数：只吃 snap（data/portfolio/live.json），不读文件、不联网。
"""
from __future__ import annotations

import html
import json

CSS = """
/* 实盘组合页 —— 只放本页独有布局；全局组件由 hanako-glass.css 提供 */
section{padding:22px 0 2px;scroll-margin-top:70px}
section > h2{font-family:var(--font-display);font-size:1.05rem;font-weight:400;color:var(--text-primary);letter-spacing:-.01em;margin-bottom:4px}
section > .hint{font-size:11px;color:var(--muted);margin-bottom:10px;font-weight:300;line-height:1.6}
.meta{font-size:11px;color:var(--muted);font-weight:300}
.tabs{display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap}
a.pill-tab{text-decoration:none;display:inline-block}
.kpis{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;margin-bottom:4px}
@media (max-width:900px){.kpis{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:560px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
.stat-card{padding:12px 8px}
.kpi-sub{font-size:10px;color:var(--muted);margin-top:3px;font-weight:300}
.stat-card .val.pos{color:var(--fall)}
.stat-card .val.neg{color:var(--rise)}
.num{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.pos{color:var(--fall)} .neg{color:var(--rise)} .muted{color:var(--muted)}
.glass-card h3{font-family:var(--font-display);font-size:14px;font-weight:400;color:var(--text-primary);margin-bottom:6px}
.table-shell{overflow-x:auto}
.table-scroll{overflow-x:auto}
.data-table th,.data-table td{text-align:right;white-space:nowrap;padding:7px 6px;font-size:11.5px}
.data-table th{text-transform:none;letter-spacing:0;font-size:10.5px}
.data-table th:first-child,.data-table td:first-child{text-align:left}
.data-table td{font-family:var(--font-mono);font-weight:400}
.data-table td:first-child{font-family:var(--font-body)}
tr.sub td{color:var(--text-secondary)}
tr.sub td:first-child{padding-left:18px}
tr.tot td{font-weight:600;border-top:1px solid var(--border)}
tr.tot td:first-child{font-family:var(--font-body)}
.frozen{display:inline-block;font-size:9px;border:1px solid var(--border);border-radius:4px;
  padding:0 4px;color:var(--muted);margin-left:4px;vertical-align:1px}
.pill{display:inline-block;font-size:10px;padding:1px 7px;border-radius:6px;font-weight:500;border:1px solid transparent}
.pill.done{background:rgba(16,185,129,.12);color:var(--rise);border-color:rgba(16,185,129,.2)}
.pill.ready{background:var(--accent-subtle);color:var(--accent);border-color:var(--accent-border)}
.pill.progress{background:var(--bg-surface);color:var(--text-secondary);border-color:var(--border)}
.pill.overdue{background:rgba(239,68,68,.12);color:var(--fall);border-color:rgba(239,68,68,.2)}
.pill.waiting{background:transparent;color:var(--muted);border-color:var(--border)}
.bar{height:5px;border-radius:3px;background:var(--bg-surface);overflow:hidden;min-width:70px}
.bar i{display:block;height:100%;border-radius:3px;background:var(--accent)}
.phases{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-top:6px}
.phases.n3{grid-template-columns:repeat(3,minmax(0,1fr))}
@media (max-width:960px){.phases,.phases.n3{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:560px){.phases,.phases.n3{grid-template-columns:1fr}}
.ph{padding:12px;margin-bottom:0}
.ph h4{font-family:var(--font-display);font-size:12.5px;font-weight:400;color:var(--text-primary);display:flex;justify-content:space-between;align-items:center;gap:6px}
.ph .due{font-size:10.5px;color:var(--muted);margin-top:2px}
.ph ul{list-style:none;margin:8px 0 0;padding:0;font-size:11px}
.ph li{display:flex;justify-content:space-between;gap:6px;padding:2px 0}
.ph .g{color:var(--muted)}
.ph .pe{font-size:10.5px;color:var(--text-secondary);margin-top:7px}
.form{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;margin:4px 0 10px;align-items:end}
@media (max-width:900px){.form{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:560px){.form{grid-template-columns:repeat(2,minmax(0,1fr))}}
.form label{display:block;font-size:10px;color:var(--muted);margin-bottom:3px;font-weight:500;letter-spacing:.03em;text-transform:uppercase}
.form .glass-input,.form .glass-select{width:100%}
.msg{font-size:11px;margin:6px 0 0;color:var(--muted)}
.notes{font-size:11.5px;color:var(--text-secondary);margin-top:8px;line-height:1.65}
.notes div{padding:2px 0}
#chart{width:100%;height:450px}
.foot{font-size:10.5px;color:var(--muted);padding:26px 0 40px;line-height:1.7}
.warn{background:var(--accent-subtle);color:var(--accent);border:1px solid var(--accent-border);
  border-radius:10px;padding:9px 12px;font-size:11.5px;margin-top:10px}
.warn ul{margin:0;padding-left:18px}
"""

PARTICLE_JS = """(function(){var c=document.getElementById("bg-canvas"),w=c.width=window.innerWidth,h=c.height=window.innerHeight;var ctx=c.getContext("2d"),N=60;var p=[];for(var i=0;i<N;i++)p.push({x:Math.random()*w,y:Math.random()*h,r:Math.random()*1.5+.3,vx:(Math.random()-.5)*.3,vy:(Math.random()-.5)*.3,o:Math.random()*.4+.1});function draw(){ctx.clearRect(0,0,w,h);for(var i=0;i<N;i++){var P=p[i];P.x+=P.vx;P.y+=P.vy;if(P.x<0)P.x=w;if(P.x>w)P.x=0;if(P.y<0)P.y=h;if(P.y>h)P.y=0;ctx.beginPath();ctx.arc(P.x,P.y,P.r,0,Math.PI*2);ctx.fillStyle="rgba(245,158,11,"+P.o+")";ctx.fill()}for(var i=0;i<N;i++){for(var j=i+1;j<N;j++){var dx=p[i].x-p[j].x,dy=p[i].y-p[j].y,dist=Math.sqrt(dx*dx+dy*dy);if(dist<100){ctx.beginPath();ctx.moveTo(p[i].x,p[i].y);ctx.lineTo(p[j].x,p[j].y);ctx.strokeStyle="rgba(245,158,11,"+((100-dist)/100*.06)+")";ctx.stroke()}}}requestAnimationFrame(draw)}draw();window.addEventListener("resize",function(){w=c.width=window.innerWidth;h=c.height=window.innerHeight})})();"""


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

    # 页面可参数化（实盘操作 2 复用本渲染器；220 万页不传这些字段，保持原样）
    api_base = snap.get('api_base') or '/api/portfolio/live'
    page_h1 = snap.get('page_h1') or '实盘组合'
    page_title = snap.get('page_title') or f'实盘组合 · {_n(target_total, 0)} 万'
    target_total_note = snap.get('target_total_note') or f'目标 {_n(target_total, 1)} 万'
    page_sub = snap.get('page_sub') or (
        f'场外 {_n(target_total, 0)} 万 · 数据 {asof} · 刷新 {snap.get("updated") or ""}')
    nav_brand = snap.get('nav_brand') or '实盘组合'
    nav_page = snap.get('nav_page') or 'portfolio'
    goal_html = (f'<p class="hint">{_e(snap.get("goal_text"))}</p>'
                 if snap.get('goal_text') else '')
    json_path = snap.get('json_path') or 'data/portfolio/live.json'
    hist_path = snap.get('hist_path') or 'data/portfolio/live_history.jsonl'
    generator = snap.get('generator') or 'scripts/portfolio_live_update.py'
    cfg_src_line = (f'<div>配置：<code>{_e(snap.get("config_path"))}</code></div>'
                    if snap.get('config_path') else '')
    pe_src_line = ('<div>PE 分位：本地 <code>index_fundamental_daily</code>（中证红利（000922），'
                   '自 2016-01-04）。</div>' if pe else '')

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
        ('目标达成', _pct(k.get('progress_pct'), 1), target_total_note),
        ('待投现金', _n(k.get('cash_wan')), '万元待投'),
    ]
    kpi_html = ''.join(
        f'<div class="stat-card"><div class="val {_cls(v) if t == "累计盈亏" else ""}">{_e(v)}</div>'
        f'<div class="lbl">{_e(t)}</div><div class="kpi-sub">{_e(s)}</div></div>' for t, v, s in kpi_cards)

    # ── 持仓明细：类别 → 目标 → 子基金 ──
    hold_rows = []
    for c in classes:
        cr = [t for t in targets if t['id'] in (c.get('targets') or [])]
        cname = c.get('name') or ''
        fp = next((t for t in cr if t.get('id') == 'fixed_plus'), None)
        if fp and fp.get('name'):
            cname = f'{cname} {fp.get("name")}'
        hold_rows.append(
            f'<tr class="tot"><td>{_e(cname)}</td><td>{_n(c.get("weight_target"), 2)}%</td>'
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
            f'<li><span>{_e(it.get("name"))}</span><span class="num">累计成本 {_n(it.get("cost_wan"), 1)} / '
            f'{_n(it.get("need_wan"), 1)} 万</span></li>' for it in (p.get('items') or []))
        pe_txt = ''
        if p.get('pe_below'):
            pe_txt = (f'<div class="pe">提前条件：PE 分位 &lt; {p["pe_below"]:.0f}% · '
                      f'当前 {_n(pe.get("pct"), 1)}% · {"满足" if p.get("pe_ok") else "未满足"}</div>')
        phase_cards.append(
            f'<div class="glass-card ph"><h4><span>{_e(p.get("name"))}</span><span class="pill {cls}">{_e(label)}</span></h4>'
            f'<div class="due">最晚 {_e(p.get("due"))}{" · 累计成本还差 " + _n(p.get("gap_wan")) + " 万" if float(p.get("gap_wan") or 0) > 0 else ""}</div>'
            f'<ul>{items}</ul>{pe_txt}</div>')

    # ── 再平衡 ──
    orders = rb.get('orders') or []
    if orders:
        order_rows = ''.join(
            f'<tr><td>{_e(o.get("name"))}</td><td>{"买入" if o.get("side") == "buy" else "卖出"}</td>'
            f'<td class="num">{_n(o.get("amount_wan"))}</td><td>{_e(o.get("phase"))}</td></tr>' for o in orders)
        order_tbl = ('<div class="table-scroll"><table class="data-table"><thead><tr><th>标的</th><th>方向</th><th>金额（万元）</th><th>所属阶段</th></tr></thead>'
                     f'<tbody>{order_rows}</tbody></table></div>')
    else:
        order_tbl = '<p class="muted" style="font-size:13px">当前没有触发再平衡或建仓指令。</p>'
    rb_notes = ''.join(f'<div>{_e(n)}</div>' for n in (rb.get('notes') or []))
    if rb.get('check') == 'annual_last':
        if rb.get('band_rel_pct'):
            band_txt = (f'max({_n(rb.get("band_pp"), 0)}pp, {_n(rb.get("band_rel_pct"), 0)}%×目标权重)')
            hard_txt = (f'；单指数 > {_n(rb.get("hard_cap_pct"), 0)}% 硬上限也触发'
                        if rb.get('hard_cap_pct') else '')
            rb_rule = (f'规则：每年 12 月最后一个工作日检查；任一指数偏离超过 {band_txt} 即触发，全部调回目标权重{hard_txt}；'
                       f'单笔 ≥ {_n(rb.get("min_order_wan"), 0)} 万；单一指数上限 {_n(rb.get("single_index_cap_pct"), 0)}%。'
                       f'当前模式：{"建仓期" if snap.get("mode") == "build" else "再平衡期"}。')
        else:
            rb_rule = (f'规则：每年 12 月最后一个工作日检查；任一指数偏离目标权重 ±{_n(rb.get("band_pp"), 0)}pp 即触发，全部调回目标权重；'
                       f'单笔 ≥ {_n(rb.get("min_order_wan"), 0)} 万；单一指数上限 {_n(rb.get("single_index_cap_pct"), 0)}%。'
                       f'当前模式：{"建仓期" if snap.get("mode") == "build" else "再平衡期"}。')
    else:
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
        f'<td><button class="btn-glass" onclick="delTrade(\'{_e(t.get("id"))}\')">删除</button></td></tr>'
        for t in trades)
    cf_tr = ''.join(
        f'<tr><td>{_e(c.get("date"))}</td><td class="num">{_n(c.get("amount_wan"))}</td>'
        f'<td class="muted">{_e(c.get("note") or "")}</td>'
        f'<td><button class="btn-glass" onclick="delCashflow(\'{_e(c.get("id"))}\')">删除</button></td></tr>'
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
    hold_hint = snap.get('holdings_hint')
    if not hold_hint:
        hold_hint = '按权益 / 固收 / 黄金 / 现金四类分组。'
        if n_fp:
            hold_hint += f'固收+ 展开 {n_fp} 只子基金。'
        hold_hint += '金额单位万元，份额万份，净值元。'
    phase_hint = snap.get('phase_hint') or (f'打底 + 红利 {n_ph} 期。' if phases else '')

    history_json = json.dumps(hist, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<script>(function(){{try{{var s=localStorage.getItem('theme')||'light';document.documentElement.dataset.theme=s}}catch(e){{}}}})();</script>
<title>{_e(page_title)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Inter:wght@300;400;500;600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<link rel="stylesheet" href="../shared/css/hanako-glass.css">
<style>{CSS}</style>
</head><body>
<canvas id="bg-canvas"></canvas>
<script>{PARTICLE_JS}</script>
<div class="app-container">
<nav id="top-nav"></nav>
<div class="page-header">
  <h1>{_e(page_h1)}</h1>
  <span class="meta">{_e(page_sub)}</span>
</div>
<div class="tabs">
  <a class="pill-tab" href="#overview">总览</a><a class="pill-tab" href="#holdings">持仓</a><a class="pill-tab" href="#phases">阶段</a>
  <a class="pill-tab" href="#rebalance">再平衡</a><a class="pill-tab" href="#trades">交易</a><a class="pill-tab" href="#cashflows">流水</a><a class="pill-tab" href="#data">数据</a>
</div>

<section id="overview">
  <h2>总览</h2>
  <p class="hint">市值 = Σ(份额 × 最新净值) + 待投现金；盈亏 = 市值 − 累计净投入。净值日期 {_e(snap.get('nav_date'))}。</p>
  {goal_html}
  <div class="kpis">{kpi_html}</div>
  {warn_html}
  <div class="chart-card"><div class="chart-title">净值走势（市值 / 累计投入 / 累计盈亏，单位：万元）</div>
    <div id="chart"></div>
  </div>
</section>

<section id="holdings">
  <h2>持仓明细</h2>
  <p class="hint">{_e(hold_hint)}</p>
  <div class="table-shell">
    <table class="data-table"><thead><tr>
      <th>标的</th><th>目标权重</th><th>目标市值</th><th>份额</th><th>净值</th>
      <th>市值</th><th>成本</th><th>盈亏</th><th>盈亏%</th><th>当前权重</th><th>偏离</th><th>达成</th><th>建议</th>
    </tr></thead><tbody>{''.join(hold_rows)}</tbody></table>
  </div>
</section>

<section id="phases">
  <h2>阶段计划</h2>
  <p class="hint">{_e(phase_hint)}{_e(pe_line)}</p>
  <p class="hint">阶段卡金额按累计成本计：x 为已投入成本，y 为阶段成本目标。阶段成本目标 = 基准日成本 + 距目标市值的缺口（ADR-0014）；目标市值见「目标与偏离」。</p>
  <div class="phases n{len(phases)}">{''.join(phase_cards)}</div>
</section>

<section id="rebalance">
  <h2>再平衡</h2>
  <p class="hint">{_e(rb_rule)}</p>
  <div class="glass-card">{order_tbl}<div class="notes">{rb_notes}</div></div>
  <div class="glass-card"><h3>目标与偏离</h3>
    <div class="table-scroll"><table class="data-table"><thead><tr><th>标的</th><th>目标权重</th><th>目标市值</th><th>市值</th><th>当前权重</th><th>偏离</th><th>达成</th><th>建议</th></tr></thead>
    <tbody>{targets_tbl}</tbody></table></div>
    <div class="notes" style="margin-top:10px">
      <label style="font-size:10px;color:var(--muted)">目标总额（万元）</label>
      <span style="display:inline-flex;gap:6px;align-items:center;margin-left:6px">
        <input id="targetTotal" class="glass-input" type="number" step="1" value="{_e(target_total)}" style="width:110px">
        <button class="btn-glass btn-accent" onclick="saveTarget()">保存</button>
        <span id="targetMsg" class="msg"></span>
      </span>
    </div>
  </div>
</section>

<section id="trades">
  <h2>交易记录</h2>
  <p class="hint">买入填金额（万元）；卖出填份额（万份）。费用留空 = 按自动抓取的费率计算。日期取当日或之后的第一个净值。</p>
  <div class="form">
    <div><label>日期</label><input id="tDate" class="glass-input" type="date" value="{asof}"></div>
    <div><label>标的</label><select id="tCode" class="glass-select">{opts}</select></div>
    <div><label>方向</label><select id="tSide" class="glass-select"><option value="buy">买入</option><option value="sell">卖出</option></select></div>
    <div><label>金额（万元）</label><input id="tAmt" class="glass-input" type="number" step="0.01" placeholder="买入必填"></div>
    <div><label>份额（万份）</label><input id="tShares" class="glass-input" type="number" step="0.0001" placeholder="卖出必填"></div>
    <div><label>费用（万元，可空）</label><input id="tFee" class="glass-input" type="number" step="0.0001"></div>
    <div><label>备注</label><input id="tNote" class="glass-input" type="text"></div>
    <div><button class="btn-glass btn-accent" onclick="saveTrade()">保存交易</button></div>
  </div>
  <p id="tradeMsg" class="msg"></p>
  <div class="table-shell">
    <table class="data-table"><thead><tr><th>日期</th><th>标的</th><th>方向</th><th>金额</th><th>份额</th><th>净值</th><th>费用</th><th>备注</th><th></th></tr></thead>
    <tbody>{trade_tr}</tbody></table>
  </div>
</section>

<section id="cashflows">
  <h2>资金流水</h2>
  <p class="hint">入金填正数，出金填负数。累计净投入 = 入金 − 出金。</p>
  <div class="form">
    <div><label>日期</label><input id="cDate" class="glass-input" type="date" value="{asof}"></div>
    <div><label>金额（万元，正=入金）</label><input id="cAmt" class="glass-input" type="number" step="0.01"></div>
    <div><label>备注</label><input id="cNote" class="glass-input" type="text"></div>
    <div><button class="btn-glass btn-accent" onclick="saveCashflow()">保存流水</button></div>
  </div>
  <p id="cfMsg" class="msg"></p>
  <div class="table-shell">
    <table class="data-table"><thead><tr><th>日期</th><th>金额（万元）</th><th>备注</th><th></th></tr></thead>
    <tbody>{cf_tr}</tbody></table>
  </div>
</section>

<section id="data">
  <h2>分红与数据</h2>
  <div class="glass-card"><h3>分红再投记录</h3>
    <div class="table-scroll"><table class="data-table"><thead><tr><th>除息日</th><th>基金</th><th>每 10 份分红</th><th>净值</th><th>新增份额（万份）</th><th>折合金额（万元）</th></tr></thead>
    <tbody>{div_tr or '<tr><td colspan="6" class="muted">暂无分红记录</td></tr>'}</tbody></table></div>
  </div>
  <div class="glass-card"><h3>口径</h3>
    <div class="notes">
      <div>市值 = Σ(份额 × 最新单位净值) + 待投现金；待投现金 = 累计净入金 − 已买成本 + 卖出净额。</div>
      <div>盈亏 = 市值 − 累计净投入；盈亏% = 盈亏 ÷ 累计净投入。</div>
      <div>达成比例 = 累计投入成本 ÷ 目标市值；目标市值 = 目标权重 × 目标总额（本页 {_n(target_total, 1)} 万）。</div>
      <div>资金加权年化（XIRR）：按每笔出入金的实际日期与现金流求解。</div>
    </div>
  </div>
  <div class="glass-card"><h3>数据来源</h3>
    <div class="notes">
      <div>净值：akshare `fund_open_fund_info_em`（单位净值走势），最新 {_e(snap.get('nav_date'))}。</div>
      <div>分红：同上，「分红送配详情」，按除息日再投为份额。</div>
      <div>费率：天天基金 `jjfl_{{code}}.html`，申购费取「天天基金优惠费率」，赎回按持有天数取档。</div>
      {pe_src_line}
      {cfg_src_line}
      <div>快照：<code>{_e(json_path)}</code>；历史：<code>{_e(hist_path)}</code>。</div>
    </div>
  </div>
</section>

<div class="foot">
  数据日期 {asof} · 净值日期 {_e(snap.get('nav_date'))} · 金额单位万元。<br>
  本页由 {_e(generator)} 生成，交易与流水在页面录入后自动重算。
  <a href="../index.html">← 返回首页</a>
</div>
</div>

<script src="../shared/js/echarts.min.js"></script>
<script>
const HIST = {history_json};
let chartEl = null;
function renderChart() {{
  const el = document.getElementById('chart');
  if (!el || typeof echarts === 'undefined') return;
  if (chartEl) chartEl.dispose();
  const isDark = document.documentElement.dataset.theme === 'dark';
  const tx = isDark ? '#999' : '#6E6E6E';
  const sp = isDark ? 'rgba(200,200,200,0.08)' : 'rgba(128,128,128,0.1)';
  const chartBg = isDark ? 'rgba(26,26,31,.6)' : 'rgba(255,255,255,.75)';
  const dates = HIST.map(d => d.date);
  chartEl = echarts.init(el, null, {{renderer:'canvas'}});
  chartEl.setOption({{
    backgroundColor: chartBg,
    tooltip: {{trigger:'axis'}},
    legend: {{data:['市值','累计投入','累计盈亏'], bottom:0, textStyle:{{color:tx,fontSize:9}}}},
    grid: {{left:'8%',right:'4%',top:12,bottom:92}},
    xAxis: {{type:'category', data:dates, axisLabel:{{color:tx,fontSize:9}}, axisLine:{{lineStyle:{{color:sp}}}}}},
    yAxis: {{type:'value', axisLabel:{{color:tx,fontSize:9}}, splitLine:{{lineStyle:{{color:sp}}}}}},
    dataZoom: [
      {{type:'inside'}},
      {{type:'slider', height:10, bottom:52,
        dataBackground:{{lineStyle:{{opacity:0}}, areaStyle:{{opacity:0}}}},
        selectedDataBackground:{{lineStyle:{{opacity:0}}, areaStyle:{{opacity:0}}}},
        borderColor:'rgba(139,139,144,.25)', fillerColor:'rgba(139,139,144,.12)',
        handleSize:'80%', showDetail:false}}
    ],
    series: [
      {{name:'市值', type:'line', smooth:true, showSymbol:false, data:HIST.map(d=>d.value_wan), lineStyle:{{width:2,color:'#E8A838'}}, itemStyle:{{color:'#E8A838'}}}},
      {{name:'累计投入', type:'line', smooth:true, showSymbol:false, data:HIST.map(d=>d.net_in_wan), lineStyle:{{width:2,color:'#539BF5'}}, itemStyle:{{color:'#539BF5'}}}},
      {{name:'累计盈亏', type:'line', smooth:true, showSymbol:false, data:HIST.map(d=>d.pnl_wan), lineStyle:{{width:2,color:'#FF6B6B'}}, itemStyle:{{color:'#FF6B6B'}}}}
    ]
  }});
}}
renderChart();
window.addEventListener('resize', () => {{ if (chartEl) chartEl.resize(); }});
function toggleTheme() {{
  var h = document.documentElement;
  h.setAttribute('data-theme-switching', '');
  var n = h.dataset.theme === 'dark' ? 'light' : 'dark';
  h.dataset.theme = n;
  localStorage.setItem('theme', n);
  requestAnimationFrame(function() {{ requestAnimationFrame(function() {{ h.removeAttribute('data-theme-switching'); }}); }});
  renderChart();
}}
</script>
<script src="../shared/js/nav.js"></script>
<script>Nav.init({{brandIcon:'💼', brandText:{json.dumps(nav_brand, ensure_ascii=False)}, currentPage:{json.dumps(nav_page)}}});</script>
<script>
const API = {json.dumps(api_base)};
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
    await post(API + '/trades', body);
    location.reload();
  }} catch (e) {{ msg.textContent = '保存失败：' + e.message; }}
}}
async function delTrade(id) {{
  if (!confirm('删除这条交易？')) return;
  try {{ await fetch(API + '/trades/' + encodeURIComponent(id), {{method:'DELETE'}}); location.reload(); }}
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
    await post(API + '/cashflows', body);
    location.reload();
  }} catch (e) {{ msg.textContent = '保存失败：' + e.message; }}
}}
async function delCashflow(id) {{
  if (!confirm('删除这条流水？')) return;
  try {{ await fetch(API + '/cashflows/' + encodeURIComponent(id), {{method:'DELETE'}}); location.reload(); }}
  catch (e) {{ alert(e.message); }}
}}
async function saveTarget() {{
  const msg = document.getElementById('targetMsg');
  try {{
    const v = parseFloat(document.getElementById('targetTotal').value);
    if (!(v > 0)) throw new Error('请填写正数');
    await post(API + '/target', {{total_wan: v}});
    location.reload();
  }} catch (e) {{ msg.textContent = '保存失败：' + e.message; }}
}}
</script>
</body></html>
"""
