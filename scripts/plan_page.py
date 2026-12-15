# -*- coding: utf-8 -*-
"""投资规划页（驾驶舱）渲染。

设计目标（按优先级）：
  1. 五秒内看懂「现在做什么」——首屏给动作，不给背景。
  2. 四阶段路线图：每阶段的启动条件与额度都写成可判的句子。
  3. 股债现金三桶：什么时候看、看什么、做什么，加十年回测证据。
  4. 建仓期与再平衡期分开——建仓看价格档位，再平衡看偏离阈值，两套规则不混用。

数据全部来自 doc（当日评估）、cfg（配置）与 rebalance_backtest.json（回测），
本模块不查库、不写死数字。
"""
import json
import os

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------- 数据准备

def _f(v, nd=1):
    return f'{v:,.{nd}f}'


def _bucket_of(cfg):
    b = cfg.get('buckets') or {}
    return b.get('members') or {}, b.get('target_pct') or {}, (b.get('guard') or {})


def build_ctx(doc, cfg):
    members, target, guard = _bucket_of(cfg)
    rows = {r['id']: r for r in doc['sleeves']}
    by_id = {s['id']: s for s in cfg['sleeves']}

    buckets = {}
    for key, ids in members.items():
        tgt = float(doc['total_wan']) * target.get(key, 0) / 100
        sig = sum(float(rows[i]['target_wan']) for i in ids if i in rows)
        hold = sum(float(rows[i].get('hold_wan') or 0) for i in ids if i in rows)
        buckets[key] = {'target_pct': target.get(key, 0), 'target_wan': tgt, 'sig_wan': sig,
                        'hold_wan': hold, 'ids': ids}

    rb = cfg.get('rebalance') or {}
    total = float(doc['total_wan'])
    band = float(rb.get('band_pp') or 5)

    # 再平衡触发区间（按满仓 100 万计；实际按当时总资产等比缩放）
    for key, b in buckets.items():
        b['lo_pct'] = b['target_pct'] - band
        b['hi_pct'] = b['target_pct'] + band
        b['lo_wan'] = total * b['lo_pct'] / 100
        b['hi_wan'] = total * b['hi_pct'] / 100

    # 首期计划
    order = cfg['meta'].get('funding_order') or [r['id'] for r in doc['sleeves']]
    budget = float(cfg['meta'].get('initial_max_wan') or total)
    first = {s['id']: float(s.get('first_wan') or 0) for s in cfg['sleeves']}
    plan, left = [], budget
    for sid in order:
        r = rows.get(sid)
        if not r:
            continue
        take = min(first.get(sid, 0.0), r['target_wan'], left)
        hold = float(r.get('hold_wan') or 0)
        plan.append({'id': sid, 'name': r['name'], 'target': r['target_wan'],
                     'first': round(take, 1), 'hold': hold,
                     'gap': round(max(0.0, take - hold), 1),
                     'why': r.get('why', ''), 'instruments': r.get('instruments') or [],
                     'sleeve': r})
        left = round(left - take, 1)

    # 当前阶段
    phases = cfg.get('phases') or []
    hold_total = float(doc.get('tot_hold') or 0)
    cur_phase = None
    for p in phases:
        if hold_total < float(p['to_wan']) - 1e-9:
            cur_phase = p
            break
    if cur_phase is None and phases:
        cur_phase = phases[-1]

    # 下一笔动作
    next_row = next((x for x in plan if x['gap'] > 0.05), None)

    # 回测
    bt = None
    path = os.path.join(PROJECT, rb.get('backtest') or '')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            bt = json.load(f)

    # 压力测试：各品种同时回到历史最大回撤
    risk = 0.0
    for s in cfg['sleeves']:
        risk += float(s.get('cap_wan') or 0) * float(s.get('hist_max_dd') or 0) / 100

    return {'rows': rows, 'by_id': by_id, 'buckets': buckets, 'rb': rb, 'band': band,
            'total': total, 'total_wan': total, 'plan': plan, 'left': left, 'budget': budget,
            'phases': phases, 'cur_phase': cur_phase, 'hold_total': hold_total,
            'next_row': next_row, 'bt': bt, 'guard': guard, 'risk': risk,
            'asof': doc['asof'], 'built': doc['built_at'],
            'tot_target': doc['tot_target'], 'holdings_asof': doc.get('holdings_asof'),
            'version': cfg['meta'].get('version'),
            'review': doc.get('review') or {}}


# ---------------------------------------------------------------- 片段

def bar(pct, cls='', h=10):
    pct = max(0.0, min(100.0, pct))
    return f'<div class="bar {cls}" style="--p:{pct:.1f}%;--h:{h}px"><span></span></div>'


def badge(text, kind='mute'):
    return f'<span class="badge {kind}">{text}</span>'


def inst_hint(instruments):
    """表格里的一行小字：代码 + 权重"""
    if not instruments:
        return ''
    parts = [f'{i["code"]} {i["share"]*100:.0f}%' for i in instruments]
    return f'<div class="inst-hint">{" · ".join(parts)}</div>'


def instrument_lines(instruments):
    out = []
    for i in instruments:
        fee = (i.get('mgmt') or 0) + (i.get('cust') or 0)
        buy = i.get('buy')
        buy_txt = '场内' if buy is None else (f'申购 {buy:.2f}%' if buy else '免申购费')
        out.append(
            f'<div class="inst"><code>{i["code"]}</code> {i["name"]}'
            f'<span class="inst-meta">{i["share"]*100:.0f}% · 持有 {fee:.2f}%/年 · {buy_txt}'
            f' · 规模 {i.get("size") or "—"} 亿</span></div>')
    return ''.join(out)


def stages_text(s):
    """把 YAML 档位翻成一句人话"""
    rule = s.get('rule') or {}
    kind = rule.get('kind')
    st = rule.get('stages') or []
    if kind == 'rate':
        parts = [f'10Y {x["min_value"]:.1f}% 以上 → {x["weight"]*100:.0f}%' for x in st]
    elif kind == 'valuation':
        parts = [f'分位 ≤{x["max_pct"]}% → {x["weight"]*100:.0f}%' for x in st]
    elif kind in ('drawdown', 'microcap', 'gold_drawdown'):
        parts = [f'回撤 {x["max_dd"]:g}% 以上 → {x["weight"]*100:.0f}%' for x in st]
    else:
        parts = ['固定仓位']
    return '　'.join(parts)


# ---------------------------------------------------------------- 页面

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

/* 顶栏 */
.top{position:sticky;top:0;z-index:20;background:color-mix(in srgb,var(--bg) 88%,transparent);
  backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.top-in{max-width:var(--maxw);margin:0 auto;padding:10px 24px;display:flex;align-items:center;gap:18px}
.brand{display:flex;align-items:baseline;gap:10px;min-width:0}
.brand b{font-size:14px;letter-spacing:.02em;white-space:nowrap}
.brand span{font-size:12px;color:var(--mute);white-space:nowrap}
.nav{margin-left:auto;display:flex;gap:4px;flex-wrap:wrap}
.nav a{font-size:12.5px;color:var(--ink2);padding:5px 9px;border-radius:8px}
.nav a:hover{background:var(--line2);color:var(--ink)}
.nav a.on{background:var(--teal-bg);color:var(--teal);font-weight:600}

/* 首屏 */
.hero{padding:44px 0 8px}
.eyebrow{font-size:12.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--mute);margin-bottom:14px}
.hero-grid{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:36px;align-items:start}
.hero h1{font-size:34px;line-height:1.22;letter-spacing:-.02em}
.hero h1 em{font-style:normal;color:var(--teal)}
.hero .sub{margin-top:14px;font-size:15.5px;color:var(--ink2);max-width:34em}
.hero-acts{margin-top:22px;display:flex;gap:10px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;gap:6px;font-size:13.5px;font-weight:600;
  padding:9px 15px;border-radius:10px;border:1px solid var(--line);color:var(--ink);
  background:var(--card);cursor:pointer}
.btn:hover{border-color:var(--mute)}
.btn.primary{background:var(--teal);border-color:var(--teal);color:#fff}
.btn.primary:hover{filter:brightness(1.08)}

.panel{background:var(--card);border:1px solid var(--line);border-radius:var(--r);
  box-shadow:var(--shadow);padding:20px}
.panel h3{font-size:12.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--mute);font-weight:600}
.dial-row{display:flex;align-items:center;gap:18px;margin-top:12px}
.dial{--p:0;width:92px;height:92px;border-radius:50%;flex:none;position:relative;
  background:conic-gradient(var(--teal) calc(var(--p)*1%),var(--line2) 0)}
.dial::after{content:"";position:absolute;inset:9px;background:var(--card);border-radius:50%}
.dial b{position:absolute;inset:0;display:grid;place-items:center;font-size:19px;z-index:1}
.dial small{position:absolute;bottom:16px;left:0;right:0;text-align:center;font-size:10.5px;color:var(--mute);z-index:1}
.kv{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;font-size:13.5px;margin-top:4px}
.kv dt{color:var(--mute)}
.kv dd{margin:0;text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.mini{margin-top:12px;padding-top:12px;border-top:1px dashed var(--line);
  font-size:12px;color:var(--mute);font-variant-numeric:tabular-nums}

/* 今日复核 */
.rv-head{margin:14px 0 18px;padding:16px 18px;border-radius:12px;
  background:var(--card);border-left:3px solid var(--accent);font-size:16.5px;font-weight:600}
.rv-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
.rv-card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}
.rv-card h3{font-size:14px;margin:0 0 10px;color:var(--mute);font-weight:600;letter-spacing:.02em}
.rv-list{list-style:none;margin:0;padding:0;font-size:13.5px;line-height:1.75}
.rv-list li{padding:3px 0;border-bottom:1px dashed var(--line)}
.rv-list li:last-child{border-bottom:0}
.rv-list .mut{font-size:12.5px;margin-left:6px}
.tag{display:inline-block;padding:1px 7px;border-radius:5px;font-size:11.5px;font-weight:600;
  vertical-align:1px}
.tag.buy{background:rgba(16,185,129,.14);color:#0f8a63}
.tag.sell{background:rgba(239,68,68,.14);color:#b33636}
.rv-foot{margin-top:14px;font-size:12.5px;color:var(--mute)}

/* 区块 */
section{padding:52px 0 0}
.sec-head{display:flex;align-items:baseline;gap:14px;margin-bottom:8px}
.sec-head h2{font-size:23px}
.sec-head p{font-size:13.5px;color:var(--mute)}
.lede{font-size:14.5px;color:var(--ink2);max-width:62em;margin:6px 0 22px}

/* 阶段路线 */
.stages{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.stage{position:relative;background:var(--card);border:1px solid var(--line);border-radius:var(--r);
  padding:18px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:10px;
  justify-content:space-between}
.stage::before{content:"";position:absolute;left:0;top:14px;bottom:14px;width:3px;border-radius:3px;background:var(--line)}
.stage.now::before{background:var(--teal)}
.stage.done::before{background:var(--blue)}
.stage-top{display:flex;align-items:center;gap:8px}
.stage-no{width:24px;height:24px;border-radius:50%;display:grid;place-items:center;font-size:12px;
  font-weight:700;background:var(--line2);color:var(--ink2);flex:none}
.stage.now .stage-no{background:var(--teal);color:#fff}
.stage.done .stage-no{background:var(--blue);color:#fff}
.stage h3{font-size:15.5px}
.stage .wan{font-size:12.5px;color:var(--mute);margin-left:auto;font-variant-numeric:tabular-nums}
.stage dl{margin:0;display:grid;gap:8px}
.stage dt{font-size:11.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--mute)}
.stage dd{margin:2px 0 0;font-size:13px;color:var(--ink2)}
.stage .badge{align-self:flex-start}

.badge{display:inline-flex;align-items:center;gap:5px;font-size:11.5px;font-weight:600;
  padding:3px 9px;border-radius:999px;letter-spacing:.01em}
.badge.now{background:var(--teal-bg);color:var(--teal)}
.badge.done{background:var(--blue-bg);color:var(--blue)}
.badge.mute{background:var(--line2);color:var(--mute)}
.badge.warn{background:var(--amber-bg);color:var(--amber)}
.badge.risk{background:var(--red-bg);color:var(--red)}

/* 动作表 */
.tblwrap{overflow-x:auto;border:1px solid var(--line);border-radius:var(--r);background:var(--card);
  box-shadow:var(--shadow)}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{padding:11px 14px;text-align:left;border-bottom:1px solid var(--line2);vertical-align:top}
th{font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--mute);font-weight:600;
  background:var(--line2);white-space:nowrap}
tr:last-child td{border-bottom:0}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
tr.next td{background:var(--teal-bg)}
tr.next td:first-child{box-shadow:inset 3px 0 0 var(--teal)}
.pill{display:inline-block;font-size:11.5px;font-weight:600;padding:2px 8px;border-radius:999px;
  white-space:nowrap}
td.why{font-size:12.5px;color:var(--mute)}
.pill.buy{background:var(--teal-bg);color:var(--teal)}
.pill.wait{background:var(--line2);color:var(--mute)}
.pill.hold{background:var(--blue-bg);color:var(--blue)}
.inst-hint{font-size:11.5px;color:var(--mute);margin-top:3px;font-variant-numeric:tabular-nums}

/* 决策卡 */
.decs{display:flex;flex-direction:column;gap:14px}
.dec{background:var(--card);border:1px solid var(--line);border-radius:15px;padding:16px 18px;
  box-shadow:var(--shadow)}
.dec.now{border-color:var(--teal);box-shadow:0 0 0 3px var(--teal-bg)}
.dec-h{display:flex;align-items:flex-start;gap:12px}
.dec-no{flex:none;width:24px;height:24px;border-radius:8px;background:var(--line2);
  display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;
  color:var(--mute);margin-top:2px}
.dec.now .dec-no{background:var(--teal);color:#fff}
.dec-t h3{font-size:16.5px;margin:0;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.dec-t h3 em{font-style:normal;font-size:12px;color:var(--mute);font-weight:500}
.dec-sub{font-size:12px;color:var(--mute);margin-top:5px;font-variant-numeric:tabular-nums}
.dec-h .pill{margin-left:auto;flex:none}
.mets{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:9px;margin-top:13px}
.met{background:var(--line2);border-radius:10px;padding:9px 12px}
.met i{display:block;font-style:normal;font-size:11.5px;color:var(--mute)}
.met b{font-size:17px;font-weight:650;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.met s{display:block;text-decoration:none;font-size:11.5px;color:var(--mute);margin-top:1px}
.dec-line{display:flex;gap:12px;margin-top:11px;font-size:13.5px;color:var(--ink2);line-height:1.65}
.dec-line>i{flex:0 0 84px;font-style:normal;color:var(--mute);font-size:12px;line-height:1.75}
.dec-line>span{flex:1}
.funds-line{align-items:flex-start}
.funds{list-style:none;margin:0;padding:0;flex:1}
.funds li{display:flex;flex-wrap:wrap;align-items:baseline;gap:7px;padding:5px 0;
  border-bottom:1px dashed var(--line2);font-variant-numeric:tabular-nums}
.funds li:last-child{border-bottom:0;padding-bottom:0}
.funds li b{font-weight:650}
.funds .nm{color:var(--ink2)}
.funds em{font-style:normal;font-weight:650;margin-left:auto}
.funds s{text-decoration:none;color:var(--mute);font-size:11.5px;flex-basis:100%}
.legs-tbl{width:100%;border-collapse:collapse;margin-top:13px;font-size:13px}
.legs-tbl th{font-size:11px;text-transform:none;letter-spacing:0;padding:6px 8px;
  background:transparent;border-bottom:1px solid var(--line)}
.legs-tbl td{padding:8px;border-bottom:1px solid var(--line2)}
.legs-tbl td s{display:block;text-decoration:none;font-size:11px;color:var(--mute);font-weight:400}
.legs-tbl tr:last-child td{border-bottom:0}

/* 三桶 */
.buckets{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:18px}
.bk{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:18px;
  box-shadow:var(--shadow)}
.bk h3{font-size:14px;display:flex;align-items:center;gap:8px}
.dot{width:9px;height:9px;border-radius:50%;flex:none}
.dot.a{background:var(--teal)} .dot.d{background:var(--blue)} .dot.c{background:var(--amber)}
.bk .big{font-size:27px;font-weight:650;font-variant-numeric:tabular-nums;margin:10px 0 2px}
.bk .big small{font-size:13px;color:var(--mute);font-weight:500;margin-left:4px}
.bk .rng{font-size:12.5px;color:var(--mute);font-variant-numeric:tabular-nums}
.bar{position:relative;height:var(--h,10px);background:var(--line2);border-radius:999px;overflow:hidden}
.bar span{position:absolute;left:0;top:0;bottom:0;width:var(--p);background:var(--mute);border-radius:999px}
.bar.target span{background:var(--line);border:1px dashed var(--mute);width:var(--p)}
.bar-wrap{position:relative;margin-top:12px}
.bar-wrap .bar span{background:var(--teal)}
.bk.d .bar-wrap .bar span{background:var(--blue)} .bk.c .bar-wrap .bar span{background:var(--amber)}
.tick{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink);opacity:.55;
  border-radius:2px;transform:translateX(-1px)}
.bk-tag{margin-left:auto;font-size:11.5px;font-weight:600;color:var(--mute);
  background:var(--line2);padding:2px 8px;border-radius:999px}

.stage-prog{font-size:11.5px;color:var(--mute);font-variant-numeric:tabular-nums;
  display:flex;justify-content:space-between;margin-top:2px}
.stage-prog .bar{flex:1;margin:0 0 0 8px;align-self:center}

.readguide{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:30px}
.rg{border-top:2px solid var(--line);padding-top:12px;font-size:13px;color:var(--ink2)}
.rg b{display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;
  color:var(--mute);margin-bottom:4px;font-weight:600}

.rule3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:22px 0}
.rc{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:18px}
.rc .step{font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--teal);font-weight:700}
.rc h4{font-size:15px;margin:6px 0 6px}
.rc p{font-size:13.5px;color:var(--ink2)}

.callout{border-left:3px solid var(--amber);background:var(--amber-bg);border-radius:0 10px 10px 0;
  padding:14px 16px;font-size:13.5px;color:var(--ink2);margin:16px 0}
.callout b{color:var(--ink)}
.callout.risk{border-color:var(--red);background:var(--red-bg)}

/* 品种 */
.sleeves{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}
details.sv{background:var(--card);border:1px solid var(--line);border-radius:var(--r);
  box-shadow:var(--shadow);overflow:hidden}
details.sv>summary{cursor:pointer;padding:15px 18px;display:flex;align-items:center;gap:12px;
  list-style:none;font-size:14px}
details.sv>summary::-webkit-details-marker{display:none}
details.sv>summary::after{content:"＋";margin-left:auto;color:var(--mute);font-size:13px}
details.sv[open]>summary::after{content:"－"}
.sv .nm{font-weight:600}
.sv .sv-wan{font-size:12.5px;color:var(--mute);font-variant-numeric:tabular-nums}
.sv-body{padding:0 18px 16px;font-size:13px;color:var(--ink2);display:grid;gap:8px}
.sv-body .lab{font-size:11.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--mute)}
.inst{display:flex;flex-direction:column;gap:2px;padding:7px 0;border-top:1px dashed var(--line2)}
.inst-meta{font-size:12px;color:var(--mute)}

/* 规则手册 */
.manual{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
.manual .card.wide{grid-column:1/-1}
.manual .card ul.cols2{columns:2;column-gap:28px}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:20px;
  box-shadow:var(--shadow)}
.card h3{font-size:15px;margin-bottom:10px}
.card ol,.card ul{margin:0;padding-left:18px;font-size:13.5px;color:var(--ink2)}
.card li{margin:5px 0}
.card li b{color:var(--ink)}

footer{margin-top:56px;padding:26px 0 46px;border-top:1px solid var(--line);font-size:12.5px;color:var(--mute)}
footer p{margin:5px 0;max-width:74em}

@media (max-width:960px){
  .hero-grid{grid-template-columns:1fr;gap:24px}
  .stages{grid-template-columns:repeat(2,1fr)}
  .buckets,.rule3,.manual{grid-template-columns:1fr}
  .manual .card ul.cols2{columns:1}
  .sleeves{grid-template-columns:1fr}
  .hero h1{font-size:27px}
  .nav{display:none}
}
@media (max-width:640px){
  .wrap{padding:0 16px}
  .hero{padding:28px 0 4px}
  .hero h1{font-size:24px}
  .hero .sub{font-size:14.5px}
  .stages{grid-template-columns:1fr}
  .readguide{grid-template-columns:1fr}
  .sec-head{flex-direction:column;gap:2px}
  .sec-head h2{font-size:20px}
  th,td{padding:9px 11px}
  table{font-size:13px}
  .panel{padding:16px}

  /* 决策卡：手机上一列读 */
  .dec{padding:14px}
  .dec-h{flex-wrap:wrap}
  .dec-h .pill{margin-left:auto}
  .mets{grid-template-columns:1fr 1fr;gap:8px}
  .met b{font-size:16px}
  .dec-line{flex-direction:column;gap:3px}
  .dec-line>i{flex:none}
  .funds em{margin-left:0;flex-basis:100%}
  .legs-tbl{display:block;overflow-x:auto}
}
@media print{
  .top,.hero-acts,button{display:none}
  body{background:#fff}
  section{padding-top:26px;break-inside:avoid}
  details.sv{break-inside:avoid}
}
"""

JS = """
(function(){
  var links=[].slice.call(document.querySelectorAll('.nav a'));
  var secs=links.map(function(a){return document.querySelector(a.getAttribute('href'));});
  function sync(){
    var y=window.scrollY+120, best=0;
    secs.forEach(function(s,i){ if(s && s.offsetTop<=y) best=i; });
    links.forEach(function(a,i){ a.classList.toggle('on', i===best); });
  }
  window.addEventListener('scroll',sync,{passive:true}); sync();
  var p=document.getElementById('print'); if(p) p.addEventListener('click',function(){window.print();});
})();
"""


def hero(c):
    nxt = c['next_row']
    hold, budget = c['hold_total'], c['budget']
    pct = 100 * hold / budget if budget else 0
    cur = c['cur_phase'] or {}
    if nxt:
        title = f'第 1 笔先买 <em>{nxt["name"]}</em> {_f(nxt["gap"])} 万'
        sub = (f'首期额度 {_f(budget,0)} 万，已记录持仓 {_f(hold)} 万，还剩 '
               f'{_f(max(0.0,budget-hold))} 万。按既定顺序，这一笔是{nxt["name"]}；'
               f'买完再进下一笔，单笔间隔不少于 {c["guard"].get("gap_days", 5)} 个交易日。')
    else:
        title = '首期额度已打满，等下一档信号'
        sub = ('七个品种的首期额度都已完成。接下来只在出现加仓信号时动手，'
               '信号未出现就不操作。')
    rows = ''.join(
        f'<div class="kv"><dt>{k}</dt><dd>{v}</dd></div>' for k, v in [
            ('满仓总目标', f'{_f(c["total"],0)} 万'),
            ('按信号的目标仓位', f'{_f(c["tot_target"])} 万'),
            ('已记录持仓', f'{_f(hold)} 万'),
            ('当前阶段', cur.get('name') or '—'),
        ])
    a, d = c['buckets'].get('attack'), c['buckets'].get('defense')
    mini = ''
    if a and d:
        mini = (f'<div class="mini">按信号结构（分母为今日目标 {_f(c["tot_target"])} 万，未分配计入现金）：'
                f'进攻 {a["sig_wan"]/c["tot_target"]*100:.0f}% · '
                f'防守 {d["sig_wan"]/c["tot_target"]*100:.0f}% · '
                f'现金 {c["buckets"]["cash"]["sig_wan"]/c["tot_target"]*100:.0f}%</div>')

    return f"""
<section class="hero" id="now">
  <div class="wrap">
    <div class="hero-grid">
      <div>
        <div class="eyebrow">{c['total_wan']:.0f} 万配置计划 · 数据 {c['asof']} · 版本 {c['version']}</div>
        <h1>{title}</h1>
        <p class="sub">{sub}</p>
        <div class="hero-acts">
          <button class="btn primary" id="print">打印执行清单</button>
          <a class="btn" href="#phases">四阶段路线</a>
          <a class="btn" href="#buckets">股债再平衡</a>
        </div>
      </div>
      <div class="panel">
        <h3>进度</h3>
        <div class="dial-row">
          <div class="dial" style="--p:{pct:.1f}"><b>{pct:.0f}%</b><small>首期</small></div>
          <div style="flex:1">
            <div class="num" style="font-size:20px;font-weight:650">{_f(hold)} <small style="font-size:13px;color:var(--mute)">/ {_f(budget,0)} 万</small></div>
            {bar(pct, h=8)}
            <div style="font-size:12px;color:var(--mute);margin-top:8px">
              首期额度 {_f(budget,0)} 万，完成后再看下一阶段信号
            </div>
          </div>
        </div>
        <dl style="margin-top:16px">{rows}</dl>
        {mini}
      </div>
    </div>
    <div class="readguide">
      <div class="rg"><b>这一页怎么读</b>先看上面的动作，再往下核对阶段与三桶。每次只看一屏，不需要通读。</div>
      <div class="rg"><b>多久更新一次</b>每次买入后改 <code>holdings.yaml</code>，页面次日盘后自动重算；市场信号每天更新。</div>
      <div class="rg"><b>季末才做的事</b>3 / 6 / 9 / 12 月最后一个交易日，看三桶是否越界。其余时间不动。</div>
    </div>
  </div>
</section>"""


def phases(c):
    hold = c['hold_total']
    out = []
    for i, p in enumerate(c['phases'], 1):
        lo, hi = float(p['from_wan']), float(p['to_wan'])
        if hold >= hi - 1e-9:
            state, cls = '已完成', 'done'
        elif lo - 1e-9 <= hold < hi:
            state, cls = '进行中', 'now'
        else:
            state, cls = '未启动', 'mute'
        span = max(1e-9, hi - lo)
        done = max(0.0, min(1.0, (hold - lo) / span))
        out.append(f"""
    <div class="stage {'now' if cls=='now' else ('done' if cls=='done' else '')}">
      <div class="stage-top">
        <span class="stage-no">{i}</span>
        <h3>{p['name']}</h3>
        <span class="wan">{lo:.0f}–{hi:.0f} 万</span>
      </div>
      {badge(state, cls)}
      <dl>
        <div><dt>启动条件</dt><dd>{p['when']}</dd></div>
        <div><dt>这一阶段做什么</dt><dd>{p['todo']}</dd></div>
      </dl>
      <div class="stage-prog"><span>已投 {_f(hold)} / {hi:.0f} 万</span>{bar(done*100, h=6)}</div>
    </div>""")
    return f"""
<section id="phases">
  <div class="wrap">
    <div class="sec-head"><h2>四阶段路线</h2><p>累计投入 0 → {c['total_wan']:.0f} 万</p></div>
    <p class="lede">阶段之间只由两件事驱动：<b>钱到位多少</b>，以及<b>市场给不给折价</b>。
      没有折价就不加仓，有钱也不加——这是这套计划与「定期定额」最大的不同。</p>
    <div class="stages">{''.join(out)}</div>
  </div>
</section>"""


def _met(label, value, sub=''):
    return (f'<div class="met"><i>{label}</i><b>{value}</b>'
            + (f'<s>{sub}</s>' if sub else '') + '</div>')


def _pct1(v):
    return f'{v:.1f}%'.replace('-', '−')


def _num(v, nd=2):
    return f'{v:,.{nd}f}'


def _valb(x, code):
    return (x.get('vals') or {}).get(code) or {}


def _win(blk):
    """分位窗口标签：满 750 交易日写「3 年」，不足则写「近 N 日」。"""
    n = blk.get('n_win')
    if not n or blk.get('pct3') is None:
        return '—'
    return f'3 年 {blk["pct3"]:.0f}%' if n >= 700 else f'近 {n} 日 {blk["pct3"]:.0f}%'


def _fund_rows(x, target):
    """买入明细：名称、代码、金额、占比、费率。"""
    out = []
    for inst in x['instruments']:
        amt = target * float(inst.get('share') or 0)
        fee = []
        if inst.get('mgmt') is not None:
            fee.append(f'管理 {inst["mgmt"]:.2f}%')
        if inst.get('cust') is not None:
            fee.append(f'托管 {inst["cust"]:.2f}%')
        if inst.get('buy') is not None:
            fee.append(f'申购 {inst["buy"]:.2f}%')
        out.append(
            f'<li><b>{inst["code"]}</b><span class="nm">{inst["name"]}</span>'
            f'<em>{_f(amt)} 万 · {float(inst.get("share") or 0)*100:.0f}%</em>'
            f'<s>{" · ".join(fee) or "场内"}</s></li>')
    return '<ul class="funds">' + ''.join(out) + '</ul>'


def _drawdown_next(rule, ev):
    """下一个更深的档位：回撤再跌多少、系数变多少。"""
    st = rule.get('stages') or []
    cur_thr = ev.get('stage_thr')
    if cur_thr is None:
        return ''
    idx = next((i for i, s in enumerate(st) if s.get('max_dd') == cur_thr), None)
    if idx is None or idx == 0:
        return '已在最深一档，再跌也不加'
    nxt = st[idx - 1]
    return (f'回撤再深到 {nxt["max_dd"]:g}% → 系数 {nxt["weight"]:.2f}'
            f'（目标 {rule.get("_cap", 0)*nxt["weight"]:.1f} 万）')


def _cap_note(rule):
    out = []
    for cap in rule.get('caps') or []:
        w = cap['when']
        if 'pe_pct_3y_above' in w:
            out.append(f'PE 3 年 >{w["pe_pct_3y_above"]:g}% → 上限系数 {cap["max_weight"]:.2f}')
        if 'turnover20_below' in w:
            out.append(f'两市 20 日均成交 <{w["turnover20_below"]:g} 万亿 → 上限 {cap["max_weight"]:.2f}')
    return '；'.join(out)


def _legs_tbl(legs):
    rows = []
    for l in legs:
        v = l.get('val') or {}
        pe, pb, dy = v.get('pe') or {}, v.get('pb') or {}, v.get('dyr') or {}
        rows.append(
            f'<tr><td><b>{l["name"]}</b> <code>{l["code"]}</code></td>'
            f'<td class="n">{_num(pe.get("value"))}<s>{_win(pe)}</s></td>'
            f'<td class="n">{_num(pb.get("value"))}<s>{_win(pb)}</s></td>'
            f'<td class="n">{_num(dy.get("value"))}%<s>{_win(dy)}</s></td>'
            f'<td class="n">{l["weight"]:.2f}</td>'
            f'<td class="n"><b>{_f(l["target_wan"])} 万</b></td></tr>')
    return ('<table class="legs-tbl"><thead><tr><th>腿</th><th class="n">PE</th>'
            '<th class="n">PB</th><th class="n">股息率</th><th class="n">系数</th>'
            '<th class="n">这笔目标</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table>')


def _metrics(x, s, ev, rule):
    """指标条：每项都是「绝对值 + 分位/位置」，不只给一句形容词。"""
    sid = x['id']
    m = []
    if sid == 'cash':
        return _met('用途', '随时可用', '不参与择时，只在三桶再平衡时动用')
    if sid == 'short_bond':
        cn = ev.get('cn_yield') or {}
        if cn.get('y10'):
            m.append(_met('中国 10Y 国债', f'{cn["y10"]:.2f}%', f'3 年 {cn["y10_pct3"]:.0f}% 分位'))
        if cn.get('y2'):
            m.append(_met('2Y 国债', f'{cn["y2"]:.2f}%', f'3 年 {cn["y2_pct3"]:.0f}% 分位'))
        m.append(_met('久期定位', '短', '不赌利率方向，只替代存款'))
        return ''.join(m)
    if sid == 'microcap':
        if ev.get('cur') is not None:
            m.append(_met('微盘400 回撤', _pct1(ev['cur']), f'高点 {ev.get("peak_date")}（{_num(ev.get("peak"), 0)}）'))
        if ev.get('turnover20'):
            m.append(_met('两市 20 日均成交', f'{ev["turnover20"]/10000:.2f} 万亿', '散户活跃度，低于 1 万亿减配'))
        if ev.get('pending'):
            m.append(_met('确认天数', f'{ev["pending"]["days"]}/{ev["pending"]["need"]}',
                          '跌破当日不算数'))
        return ''.join(m)
    if sid == 'small_enh':
        if ev.get('cur') is not None:
            m.append(_met('中证2000 回撤', _pct1(ev['cur']), f'高点 {ev.get("peak_date")}'))
        pe = _valb(ev, '932000').get('pe') or {}
        if pe:
            m.append(_met('中证2000 PE', _num(pe.get('value')), f'{_win(pe)} 分位（亏损面大，仅参考）'))
        if ev.get('pending'):
            m.append(_met('确认天数', f'{ev["pending"]["days"]}/{ev["pending"]["need"]}', '跌破当日不算数'))
        return ''.join(m)
    if sid == 'growth':
        if ev.get('cur') is not None:
            m.append(_met('创业板50 回撤', _pct1(ev['cur']), f'高点 {ev.get("peak_date")}'))
        for code, nm in (('399673', '创业板50 PE'), ('000698', '科创100 PE')):
            pe = _valb(ev, code).get('pe') or {}
            if pe:
                m.append(_met(nm, _num(pe.get('value')), f'{_win(pe)} 分位'))
        return ''.join(m)
    if sid == 'dividend':
        return ''      # 单独用表渲染
    if sid == 'broad':
        if ev.get('cur') is not None:
            m.append(_met('中证A500 回撤', _pct1(ev['cur']), f'高点 {ev.get("peak_date")}'))
        for code, nm in (('000510', 'A500 PE'), ('000300', '沪深300 PE')):
            pe = _valb(ev, code).get('pe') or {}
            if pe:
                m.append(_met(nm, _num(pe.get('value')), f'{_win(pe)} 分位'))
        return ''.join(m)
    if sid == 'gold':
        if ev.get('price'):
            m.append(_met('伦敦金', _num(ev['price'], 0), ev.get('date', '')))
        if ev.get('cur') is not None:
            m.append(_met('距高点', _pct1(ev['cur']), f'高点 {ev.get("peak_date")}（{_num(ev.get("peak"), 0)}）'))
        if ev.get('pending'):
            m.append(_met('确认天数', f'{ev["pending"]["days"]}/{ev["pending"]["need"]}', '跌破当日不算数'))
        return ''.join(m)
    if sid == 'overseas_bond':
        if ev.get('value'):
            m.append(_met('美国 10Y', f'{ev["value"]:.2f}%', ev.get('date', '')))
            path = [v for _, v in (ev.get('path') or [])]
            if path:
                cur = ev['value']
                pct = sum(1 for v in path if v <= cur) / len(path) * 100
                m.append(_met('近 2 年位置', f'{pct:.0f}% 分位', '越高越接近「再加息」假设'))
        m.append(_met('触发线', '5.30%', '站上才满配；当前每低 0.1pp 减一档'))
        return ''.join(m)
    return ''.join(m)


def _why_line(x, s, ev, rule, weight, target):
    sid = x['id']
    if sid == 'dividend':
        legs = ev.get('legs') or []
        parts = []
        for l in legs:
            if l.get('metric') == 'dyr':
                parts.append(f'{l["name"]} 股息率 {l["mval"] * 100:.2f}% → 系数 {l["weight"]:.2f}（{l["why"]}）')
            else:
                parts.append(f'{l["name"]} {l["pe_pct"]:.0f}% 分位 → 系数 {l["weight"]:.2f}（{l["why"]}）')
        return '；'.join(parts) + f'。按份额加权后总系数 {weight:.2f}，目标 {_f(target)} 万。'
    if rule.get('kind') == 'valuation':
        return ev.get('why') or x['why']
    base = x['why'] or ev.get('stage') or ''
    if ev.get('pending'):
        p = ev['pending']
        nw = p.get('next_weight')
        after = s['cap_wan'] * nw if nw is not None else target
        tail = (f'这次按上一档 {weight:.2f} 给'
                f'（确认中 {p.get("days")}/{p.get("need")} 个交易日），'
                f'确认后升档 → 目标 {_f(after)} 万')
    else:
        tail = f'系数 {weight:.2f} → 目标 {_f(target)} 万'
    return f'{base}；{tail}。'


def _next_line(x, s, ev, rule):
    sid = x['id']
    if rule.get('kind') == 'fixed':
        return '固定额度，不随行情调整'
    if sid == 'dividend':
        legs = ev.get('legs') or []
        out = []
        for leg in legs:
            rule_leg = next((l['rule'] for l in (s.get('legs') or []) if l['id'] == leg['id']), {})
            stages = rule_leg.get('stages') or []
            if leg.get('metric') == 'dyr':
                cur = leg['mval']
                cand = [z for z in stages if z['min_yield'] > cur]
                nxt = min(cand, key=lambda z: z['min_yield']) if cand else None
                if nxt:
                    out.append(f'{leg["name"]} 股息率升到 {nxt["min_yield"] * 100:.1f}% → 系数 {nxt["weight"]:.2f}')
            else:
                nxt = next((z for z in stages if z['max_pct'] > leg['pe_pct']), None)
                if nxt:
                    out.append(f'{leg["name"]} PE 回到 {nxt["max_pct"]:g}% 分位以下 → 系数 {nxt["weight"]:.2f}')
        return '；'.join(out)
    if rule.get('kind') in ('drawdown', 'microcap', 'gold_drawdown'):
        parts = [_drawdown_next(dict(rule, _cap=s['cap_wan']), ev)]
        if _cap_note(rule):
            parts.append(_cap_note(rule))
        return '；'.join([p for p in parts if p])
    if rule.get('kind') == 'rate':
        return '10Y 升到 5.10% → 系数 0.70；升到 5.30% → 系数 1.00；回落则维持观察仓'
    if rule.get('kind') == 'valuation':
        return 'PE 分位下行到下一档时自动加配'
    return ''


def review(c):
    """今日复核：状态 / 相比上一交易日的变化 / 动作清单 / 待确认倒计时。"""
    rv = c.get('review') or {}
    if not rv:
        return ''
    ph = (rv.get('phase') or {}).get('name') or '—'
    hold, tgt = rv.get('tot_hold') or 0, rv.get('tot_target') or 0

    chg = rv.get('changed') or []
    if chg:
        chg_html = ''.join(
            f'<li><b>{x["name"]}</b> 系数 {x["old"]:.2f} → {x["new"]:.2f}'
            f'（{"上调" if x["up"] else "下调"}）'
            f'<span class="mut">{x.get("why") or ""}</span></li>' for x in chg)
    elif rv.get('prev_asof'):
        chg_html = f'<li class="mut">与 {rv["prev_asof"]} 相比，九个品种的档位都没有变化。</li>'
    else:
        chg_html = '<li class="mut">这是第一条记录，没有可比的上一交易日。</li>'

    pend = rv.get('pending') or []
    if pend:
        def _pend(p):
            after = p.get('target_after')
            tail = (f' → 系数 {p["target"]:.2f} 升到 {after:.2f}'
                    if after is not None else f' → 当前系数 {p["target"]:.2f}')
            return (f'<li>{p["name"]}：已确认 <b>{p["days"]}/{p["need"]}</b> 个交易日，'
                    f'再满 <b>{p["left"]}</b> 日升档{tail}</li>')
        pend_html = ''.join(_pend(p) for p in sorted(pend, key=lambda x: x['left']))
    else:
        pend_html = '<li class="mut">没有处于确认期的档位。</li>'

    acts = rv.get('actions') or []
    if acts:
        act_html = ''.join(
            f'<li><span class="tag {"buy" if a["kind"] == "buy" else "sell"}">'
            f'{"买入" if a["kind"] == "buy" else "卖出"}</span> '
            f'<b>{a["name"]}</b> <b>{_f(a["wan"])} 万</b>'
            f'<span class="mut">{a.get("note") or ""}</span></li>' for a in acts)
    else:
        act_html = '<li class="mut">今天不动手。没有品种跌破新档位，持仓也不需要调整。</li>'

    return f"""
<section id="review">
  <div class="wrap">
    <div class="sec-head"><h2>今日复核</h2><p>数据 {rv.get('asof')} · 每日盘后自动重算</p></div>
    <div class="rv-head">{rv.get('headline') or ''}</div>
    <div class="rv-grid">
      <div class="rv-card">
        <h3>状态</h3>
        <div class="kv"><dt>当前阶段</dt><dd>{ph}</dd></div>
        <div class="kv"><dt>今日目标</dt><dd>{_f(tgt)} 万</dd></div>
        <div class="kv"><dt>已记录持仓</dt><dd>{_f(hold)} 万</dd></div>
        <div class="kv"><dt>持仓台账日期</dt><dd>{c.get('holdings_asof') or '未登记'}</dd></div>
      </div>
      <div class="rv-card">
        <h3>今日动作</h3>
        <ul class="rv-list">{act_html}</ul>
      </div>
      <div class="rv-card">
        <h3>待确认档位</h3>
        <ul class="rv-list">{pend_html}</ul>
      </div>
      <div class="rv-card">
        <h3>相比上一交易日</h3>
        <ul class="rv-list">{chg_html}</ul>
      </div>
    </div>
    <p class="rv-foot">复核时点在日更最后一步（第 44 步，指数与估值全部入库之后）。除季末再平衡日外，平日只看这一屏；没有动作就关掉。</p>
  </div>
</section>"""


def actions(c):
    cards = []
    total = float(c.get('total_wan') or 0) or 1.0
    for n, x in enumerate(c['plan'], 1):
        s = c['by_id'].get(x['id']) or {}
        rule = s.get('rule') or {}
        ev = x['sleeve'].get('evidence') or {}
        is_next = c['next_row'] and x['id'] == c['next_row']['id']
        if is_next:
            act, cls = f'现在买 {_f(x["gap"])} 万', 'buy'
        elif x['gap'] <= 0.05:
            act, cls = '这笔已完成', 'hold'
        else:
            act, cls = '排队等', 'wait'
        weight = float(x['sleeve'].get('weight') or 0)
        mets = _metrics(x, s, ev, rule)
        legs = ev.get('legs') or []
        legs_html = _legs_tbl(legs) if legs else ''
        if legs:
            mets = ''      # 两腿的估值在表里给全
        cards.append(f"""
    <article class="dec {'now' if is_next else ''}">
      <div class="dec-h">
        <span class="dec-no">{n}</span>
        <div class="dec-t"><h3>{x['name']}<em>{x['sleeve'].get('role') or ''}</em></h3>
          <div class="dec-sub">今天的目标 {_f(x['target'])} 万（占总资产 {x['target'] / total * 100:.0f}% · 系数 {weight:.2f}）
            · 已投 {_f(x['hold'])} 万 · 首期额度 {_f(x['first'])} 万</div></div>
        <span class="pill {cls}">{act}</span>
      </div>
      {f'<div class="mets">{mets}</div>' if mets else ''}
      {legs_html}
      <div class="dec-line"><i>为什么是这个数</i><span>{_why_line(x, s, ev, rule, weight, x['target'])}</span></div>
      <div class="dec-line funds-line"><i>买什么</i>{_fund_rows(x, x['target'])}</div>
      <div class="dec-line"><i>下一步</i><span>{_next_line(x, s, ev, rule) or '—'}</span></div>
    </article>""")

    batch = (c['guard'].get('batch_split_wan') or 5)
    gap = c['guard'].get('gap_days') or 5
    return f"""
<section id="actions">
  <div class="wrap">
    <div class="sec-head"><h2>现在该做什么</h2><p>九个品种逐条拆开 · 数据 {c['asof']}</p></div>
    <p class="lede">每张卡回答四件事：<b>给多少</b>（今天的目标额与系数）、<b>凭什么</b>（回撤或估值，
      带绝对值与 3 年分位）、<b>买哪只</b>（名称、代码、金额、费率）、<b>下一步</b>（再跌多少、或估值回到哪一档，系数怎么变）。
      只有一张卡标「现在买」，其余是排队或已完成。</p>
    <div class="decs">{''.join(cards)}</div>
    <div class="callout">
      <b>执行细节。</b>单笔超过 {_f(batch, 0)} 万就拆成两批，间隔不少于 {gap} 个交易日。
      减仓一次到位，不等反弹。买入当天把金额写进 <code>config/portfolio/holdings.yaml</code>，
      页面第二天自动更新进度。分位口径：滚动 3 年（750 个交易日）内「不高于当日值」的样本占比；
      股息率分位越低越贵。
    </div>
  </div>
</section>"""


def buckets(c):
    names = {'attack': ('进攻桶', 'a', '股票与商品：微盘、小盘、成长、宽基、黄金'),
             'defense': ('防守桶', 'd', '债与红利：红利、短债、海外债'),
             'cash': ('现金桶', 'c', '货基与未动用的弹药')}
    cards = []
    for key in ('attack', 'defense', 'cash'):
        b = c['buckets'].get(key)
        if not b:
            continue
        nm, cls, desc = names[key]
        pct_sig = 100 * b['sig_wan'] / c['tot_target'] if c['tot_target'] else 0
        pct_hold = 100 * b['hold_wan'] / c['tot_target'] if c['tot_target'] else 0
        tick = b['target_pct']
        cards.append(f"""
      <div class="bk {cls}">
        <h3><span class="dot {cls}"></span>{nm}
          <span class="bk-tag">目标 {b['target_pct']:.0f}%</span></h3>
        <div class="big">{_f(b['sig_wan'])}<small>万 · 按当前信号</small></div>
        <div class="rng">已记录持仓 {_f(b['hold_wan'])} 万 · 满仓目标 {_f(b['target_wan'])} 万</div>
        <div class="bar-wrap">
          {bar(pct_sig, h=9)}
          <span class="tick" style="left:{tick}%"></span>
        </div>
        <div class="rng" style="margin-top:8px">按信号 {pct_sig:.0f}%
          · 满仓后允许 {b['lo_pct']:.0f}%–{b['hi_pct']:.0f}%（{_f(b['lo_wan'])}–{_f(b['hi_wan'])} 万）</div>
        <div class="rng" style="margin-top:4px;color:var(--mute)">{desc}</div>
      </div>""")

    # 回测表
    bt_rows = ''
    if c['bt']:
        for v in c['bt']['variants']:
            hot = '季末检查 · 偏离 5pp 触发' == v['label']
            bt_rows += (
                f'<tr{" class=next" if hot else ""}>'
                f'<td>{v["label"]}</td>'
                f'<td class="n">{v["cagr"]*100:.2f}%</td>'
                f'<td class="n">{v["mdd"]*100:.2f}%</td>'
                f'<td class="n">{v["per_year"]:.2f}</td>'
                f'<td class="n">{v["turnover"]*100:.0f}%</td></tr>')
        cfg_bt = c['bt']['config']
        bt_note = (f'{cfg_bt["start"]} ~ {cfg_bt["end"]}，{cfg_bt["days"]:,} 个交易日；'
                   f'股腿 {cfg_bt["stock_leg"]}，债腿 {cfg_bt["bond_leg"]}，'
                   f'目标 52/33/15，现金按 {cfg_bt["cash_annual"]*100:.0f}%/年折算，'
                   f'单边成本 {cfg_bt["cost_one_way"]*100:.2f}%')
        dev = c['bt'].get('daily_dev') or {}
        dev_txt = (f'日度偏离超过 5pp 的交易日占 {dev.get("share_over_5",0)*100:.1f}%，'
                   f'中位数 {dev.get("median",0):.2f}pp，最大 {dev.get("max",0):.2f}pp。')
    else:
        bt_note, dev_txt = '回测数据未生成，运行 scripts/portfolio_rebalance_backtest.py。', ''

    rb = c['rb']
    a = c['buckets']['attack']
    d = c['buckets']['defense']
    return f"""
<section id="buckets">
  <div class="wrap">
    <div class="sec-head"><h2>股、债、现金三桶</h2><p>满仓后按偏离阈值再平衡</p></div>
    <p class="lede">三桶的作用不是提高收益，是把「涨多了的」换成「没涨的」。
      目标权重与阈值写死，十年不变；变的只有总资产规模。
      <br><span style="color:var(--mute);font-size:13px">卡片里的占比按「当日目标仓位
      {_f(c['tot_target'])} 万」计（不是按 {c['total_wan']:.0f} 万），因为还没建满仓——
      所以现金占比 {c['buckets']['cash']['sig_wan']/c['tot_target']*100:.0f}% 高于满仓后的
      {c['buckets']['cash']['target_pct']:.0f}%。建满仓后按 10%–20% 管。</span></p>
    <div class="buckets">{''.join(cards)}</div>

    <div class="rule3">
      <div class="rc"><div class="step">第一步 · 什么时候看</div>
        <h4>只在季末最后一个交易日看</h4>
        <p>3 / 6 / 9 / 12 月的最后一个交易日，收盘后 15 分钟内完成。其余时间只看不动。</p></div>
      <div class="rc"><div class="step">第二步 · 看什么</div>
        <h4>进攻桶偏离目标超过 {c['band']:.0f} 个百分点</h4>
        <p>不看收益率、不看新闻、不看估值分位。只比较三个桶的实际占比与 {a['target_pct']:.0f}/{d['target_pct']:.0f}/{c['buckets']['cash']['target_pct']:.0f} 的差。</p></div>
      <div class="rc"><div class="step">第三步 · 做什么</div>
        <h4>一次调回目标权重</h4>
        <p>卖掉超配的、买入低配的，两侧同时做。不设「先卖一半观察」这种中间态。</p></div>
    </div>

    <div class="callout">
      <b>双向都触发。</b>进攻桶<b>占比</b>涨到 {a['hi_pct']:.0f}% 以上（偏离目标 5 个百分点，每 {c['total_wan']:.0f} 万约 {c['total_wan'] * 0.05:.0f} 万），
      卖出超额部分直到回到 {a['target_pct']:.0f}%，钱进防守桶；
      跌到 {a['lo_pct']:.0f}% 以下，卖出 {c['band']:.0f} 万防守桶买回进攻桶。
      两个方向对称，没有「只减不加」。
    </div>
    <div class="callout risk">
      <b>再平衡不早于阶段 ④。</b>累计投入不足 {_f(rb.get('from_wan',85),0)} 万时，仓位由价格档位决定，
      不做股债切换——否则刚买的股票一涨就被换走，建仓永远建不完。
      建仓期只设一条护栏：进攻桶不超过总资产的 {c['guard'].get('attack_max_pct',60)}%。
    </div>

    <h3 style="margin:26px 0 6px;font-size:16px">这套阈值有回测支持</h3>
    <p class="lede" style="margin-bottom:12px">{bt_note}</p>
    <div class="tblwrap">
      <table>
        <thead><tr><th>规则</th><th class="n">年化</th><th class="n">最大回撤</th>
          <th class="n">每年触发</th><th class="n">年换手</th></tr></thead>
        <tbody>{bt_rows}</tbody>
      </table>
    </div>
    <p style="font-size:12.5px;color:var(--mute);margin-top:10px">
      结论：{dev_txt} 阈值放宽到 8pp 以上，十一年里一次都不会触发——等于没有规则。
      收紧到 3pp，每年要动两次以上、换手翻倍，多出来的收益不稳定。
      季末 + 5pp 是「每年动一次、成本可忽略」的那一档。
    </p>
  </div>
</section>"""


def sleeves(c):
    out = []
    for r in c['rows'].values():
        ev = r.get('evidence') or {}
        s = c['by_id'].get(r['id']) or {}
        hold = float(r.get('hold_wan') or 0)
        out.append(f"""
    <details class="sv">
      <summary><span class="nm">{r['name']}</span>
        <span class="sv-wan">目标 {_f(r['target_wan'])} 万 · 占总资产 {r['target_wan'] / (float(c.get('total_wan') or 200)) * 100:.0f}% · 当前系数 {r['weight']*100:.0f}%</span>
      </summary>
      <div class="sv-body">
        <div><span class="lab">档位阶梯（跌破即按该档系数）</span><br>{stages_text(s)}</div>
        <div><span class="lab">已记录持仓</span> {_f(hold)} 万 · 今日目标 {_f(r['target_wan'])} 万</div>
      </div>
    </details>""")
    return f"""
<section id="sleeves">
  <div class="wrap">
    <div class="sec-head"><h2>九个品种的档位阶梯</h2><p>跌破哪一档，就取哪一档的系数</p></div>
    <p class="lede">每个品种的满仓额固定，系数由当前价格档位决定。系数乘满仓额，就是今天的应有仓位。这里只列阶梯与持仓，买入标的与逐项指标见上一节。</p>
    <div class="sleeves">{''.join(out)}</div>
  </div>
</section>"""


def rules(c):
    gap = c['guard'].get('gap_days') or 5
    return f"""
<section id="rules">
  <div class="wrap">
    <div class="sec-head"><h2>十年执行手册</h2><p>照做即可，不需要判断行情</p></div>
    <div class="manual">
      <div class="card"><h3>每个季末（15 分钟）</h3>
        <ol>
          <li>打开本页，看<b>三桶占比</b>与允许区间。</li>
          <li>进攻桶越界 → 按页面给的金额调回目标。</li>
          <li>没越界 → 什么也不做，关掉页面。</li>
          <li>记账：把调仓后的持有额写进 <code>holdings.yaml</code>。</li>
        </ol></div>
      <div class="card"><h3>每年 1 月（30 分钟）</h3>
        <ol>
          <li>核对四个阶段的累计投入进度。</li>
          <li>核对总资产是否接近 {c['total_wan']:.0f} 万；超出就按同一比例放大三桶。</li>
          <li>检查标的是否还在、费率是否变化、规模是否缩水到 2 亿以下。</li>
          <li>不改目标权重、不改阈值。</li>
        </ol></div>
      <div class="card"><h3>建仓期的三条硬约束</h3>
        <ul>
          <li>单笔不超过 {c['guard'].get('batch_split_wan',5):.0f} 万，间隔 ≥{gap} 个交易日。</li>
          <li>进攻桶不超过总资产的 {c['guard'].get('attack_max_pct',60)}%。</li>
          <li>减仓一次到位，不加「等等看」。</li>
        </ul></div>
      <div class="card"><h3>压力测试</h3>
        <p style="font-size:13.5px;color:var(--ink2);margin:0 0 8px">
          九个品种同时回到各自历史最大回撤，满仓 {c['total_wan']:.0f} 万时合计约
          <b style="color:var(--red);font-size:16px">−{_f(c['risk'])} 万</b>
          （占总资产 {c['risk']/c['total']*100:.0f}%）。</p>
        <p style="font-size:12.5px;color:var(--mute);margin:0">
          这是各项分别触底的加总，同一时间发生的概率很低；但它说明「满仓」不是无风险状态。
          真到这一步，按阶段 ③ 的规则分批加，不加杠杆。</p></div>
      <div class="card wide"><h3>不做清单</h3>
        <ul class="cols2">
          <li>不预测指数点位，不因为新闻改变档位。</li>
          <li>不加杠杆，不用融资，不买期权。</li>
          <li>不在非季末时点做股债切换。</li>
          <li>不因为某个品种「涨得好」而提高它的满仓额。</li>
        </ul></div>
    </div>
  </div>
</section>"""


def footer(c):
    return f"""
<footer>
  <div class="wrap">
    <p><b>口径。</b>数据日 {c['asof']}，生成于 {c['built']}。
      目标仓位 = 满仓额 × 信号系数；信号系数由各品种的规则现算（回撤档位、估值分位、利率档位）。
      持仓以 <code>config/portfolio/holdings.yaml</code> 为准，未记录视为 0。
      再平衡回测区间见上表注，股腿沪深300 全收益、债腿上证国债指数（全价，票息体现在价格里、无票息再投）。</p>
    <p><b>免责。</b>本页是个人资金管理记录与规则说明，不构成投资建议、不承诺收益。
      基金费率与规模来自天天基金公开页面，数据日期 2026-12-12；场内价格与折溢价会变化。
      市场有风险，任何规则都可能失效。</p>
    <p style="margin-top:10px"><a href="index.html">盘后对照表</a> · <a href="advice.html">每日评估建议</a> · <a href="fixed-plus.html">自建固收+</a></p>
  </div>
</footer>"""


def render(doc, cfg):
    c = build_ctx(doc, cfg)
    nav = [('review', '复核'), ('phases', '路线'), ('actions', '清单'),
           ('buckets', '三桶再平衡'), ('sleeves', '品种'), ('rules', '手册')]
    nav_html = ''.join(f'<a href="#{i}">{t}</a>' for i, t in nav)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<title>{c['total_wan']:.0f} 万投资规划 · {c['asof']}</title>
<style>{CSS}</style></head>
<body>
<div class="top"><div class="top-in">
  <div class="brand"><b>{c['total_wan']:.0f} 万投资规划</b><span>数据 {c['asof']}</span></div>
  <nav class="nav">{nav_html}</nav>
</div></div>
{hero(c)}
{review(c)}
{phases(c)}
{actions(c)}
{buckets(c)}
{sleeves(c)}
{rules(c)}
{footer(c)}
<script>{JS}</script>
</body></html>"""
