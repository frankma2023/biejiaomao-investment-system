# -*- coding: utf-8 -*-
"""自建固收+（类 365 天）：每日检查，季末或偏离超限时给再平衡指令。

读 config/portfolio/fixed_plus.yaml（目标权重、规则）
读 config/portfolio/fixed_plus_holdings.yaml（真实份额）
输出 data/portfolio/fixed_plus.json 与 web/portfolio/fixed-plus.html

用法：
  python scripts/fixed_plus_check.py
  python scripts/fixed_plus_check.py --no-html
"""
from __future__ import annotations

import argparse
import calendar
import json
import os
import sys
from datetime import date, datetime

import yaml

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'fixed_plus.yaml')
HOLD_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'fixed_plus_holdings.yaml')
NAV_CACHE = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'fixed_plus_nav.json')
OUT_JSON = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'fixed_plus.json')
OUT_HTML = os.path.join(PROJECT_DIR, 'web', 'portfolio', 'fixed-plus.html')

MONTH_END = ('3-31', '6-30', '9-30', '12-31')


def _last_quarter_end(d: date):
    y = d.year
    for m, day in ((3, 31), (6, 30), (9, 30), (12, 31)):
        if (m, day) >= (d.month, d.day):
            return date(y, m, day)
    return date(y + 1, 3, 31)


def _in_quarter_end_window(d: date) -> bool:
    """季末最后 5 个自然日之内（含季末当天）。"""
    last = calendar.monthrange(d.year, d.month)[1]
    return d.month in (3, 6, 9, 12) and d.day >= last - 4


def load_navs(codes):
    """取最新单位净值；失败时退回本地缓存。返回 {code: (date, nav)}。"""
    cache = {}
    if os.path.exists(NAV_CACHE):
        try:
            cache = json.load(open(NAV_CACHE, encoding='utf-8'))
        except Exception:
            cache = {}
    out = {}
    try:
        import akshare as ak
    except Exception as e:
        ak = None
        print('[WARN] akshare 不可用:', e)
    for code in codes:
        rec = cache.get(code)
        if ak is not None:
            try:
                df = ak.fund_open_fund_info_em(symbol=code, indicator='单位净值走势')
                if len(df):
                    last = df.iloc[-1]
                    rec = {'date': str(last['净值日期'])[:10], 'nav': float(last['单位净值'])}
            except Exception as e:
                print(f'[WARN] 取净值失败 {code}: {type(e).__name__} {e}')
        if rec:
            out[code] = (rec['date'], float(rec['nav']))
            cache[code] = rec
    os.makedirs(os.path.dirname(NAV_CACHE), exist_ok=True)
    json.dump(cache, open(NAV_CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-html', action='store_true')
    ap.add_argument('--date', default=None)
    args = ap.parse_args()
    today = date.fromisoformat(args.date) if args.date else date.today()

    cfg = yaml.safe_load(open(CFG_PATH, encoding='utf-8'))
    hold_doc = {}
    if os.path.exists(HOLD_PATH):
        hold_doc = yaml.safe_load(open(HOLD_PATH, encoding='utf-8')) or {}
    holdings = hold_doc.get('holdings') or {}

    insts = cfg['instruments']
    codes = [str(i['code']).zfill(6) for i in insts]
    navs = load_navs(codes)

    rows = []
    total = 0.0
    for it in insts:
        code = str(it['code']).zfill(6)
        shares = float(holdings.get(code) or 0)
        nav_date, nav = navs.get(code, (None, None))
        value = shares * nav if nav else 0.0
        total += value
        rows.append({'code': code, 'name': it['name'], 'role': it.get('role', ''),
                     'target_pct': float(it['target_pct']), 'shares': shares,
                     'nav': nav, 'nav_date': nav_date, 'value': round(value, 2),
                     'fee_pct': it.get('fee_pct'), 'size_yi': it.get('size_yi'),
                     'r3': it.get('r3_cagr_pct'), 'mdd3': it.get('mdd3_pct')})

    for r in rows:
        r['weight_pct'] = round(r['value'] / total * 100, 2) if total > 0 else 0.0
        r['drift_pp'] = round(r['weight_pct'] - r['target_pct'], 2) if total > 0 else 0.0

    total_wan = float(cfg['meta'].get('total_wan') or 0)
    target_total = total if total > 0 else total_wan * 10000

    # 决定是否触发
    equity_w = sum(r['weight_pct'] for r in rows if r['role'] == '股票') if total > 0 else 0.0
    eq_target = float(cfg['target_pct'].get('equity', 10))
    hard = total > 0 and abs(equity_w - eq_target) >= float(cfg['rebalance'].get('hard_band_pp', 5))
    quarter_win = _in_quarter_end_window(today)
    band = float(cfg['rebalance'].get('band_pp', 3))
    bond_band = float(cfg['rebalance'].get('bond_band_pp', 5))
    min_order = float(cfg['rebalance'].get('min_order_wan', 0.5)) * 10000

    triggered = False
    reason = ''
    if total <= 0:
        triggered = True
        reason = '未建仓，按目标权重给出建仓清单'
    elif hard:
        triggered = True
        reason = f'股票权重 {equity_w:.1f}%，偏离目标 {equity_w - eq_target:+.1f} 个百分点（超过 ±{cfg["rebalance"].get("hard_band_pp",5)}pp 硬阈值）'
    elif quarter_win and (abs(equity_w - eq_target) >= band
                          or any(abs(r['drift_pp']) >= bond_band for r in rows if r['role'] != '股票')):
        triggered = True
        reason = '季末检查：有品种偏离超过阈值'
    elif quarter_win:
        reason = '季末检查通过，偏离在阈值内'
    else:
        reason = '非季末，未触发'

    orders = []
    if triggered and target_total > 0:
        for r in rows:
            tgt = target_total * r['target_pct'] / 100.0
            diff = tgt - r['value']
            if abs(diff) >= min_order:
                orders.append({'code': r['code'], 'name': r['name'],
                               'side': '买入' if diff > 0 else '卖出',
                               'amount_wan': round(abs(diff) / 10000, 2),
                               'shares': round(abs(diff) / r['nav'], 2) if r['nav'] else None})
        if total <= 0 and orders:
            reason += '；单笔不超过 %.0f 万，分 %d 天买完' % (
                float(cfg['meta'].get('build_single_max_wan', 5)),
                max(1, int(total_wan / max(1e-9, float(cfg['meta'].get('build_single_max_wan', 5))))))

    result = {
        'date': today.isoformat(),
        'nav_date': max((r['nav_date'] for r in rows if r['nav_date']), default=None),
        'total_wan_actual': round(total / 10000, 2),
        'total_wan_target': total_wan,
        'target_pct': cfg['target_pct'],
        'equity_weight_pct': round(equity_w, 2),
        'triggered': triggered,
        'reason': reason,
        'next_check': _last_quarter_end(today).isoformat(),
        'rows': rows,
        'orders': orders,
        'fees_compare': cfg.get('fees_compare', {}),
        'backtest': cfg.get('backtest', {}),
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    json.dump(result, open(OUT_JSON, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    print(f"[固收+] {result['date']} 总额 {result['total_wan_actual']:.1f} 万 · 股票 {equity_w:.1f}% · "
          f"{'触发' if triggered else '不调'}：{reason}")
    for o in orders:
        print(f"[固收+]   {o['side']} {o['name']} {o['amount_wan']:.2f} 万")
    if total <= 0:
        print(f"[固收+] 建仓参考：总 {total_wan:.0f} 万，单笔 ≤ {cfg['meta'].get('build_single_max_wan')} 万")

    if not args.no_html:
        write_html(result, cfg, rows, today)
    return 0


def write_html(res, cfg, rows, today):
    eq = res['equity_weight_pct']
    trs = ''
    for r in rows:
        dr = r['drift_pp']
        cls = 'pos' if dr > 0.5 else ('neg' if dr < -0.5 else '')
        trs += (f'<tr><td>{r["name"]}</td><td class="num">{r["code"]}</td><td>{r["role"]}</td>'
                f'<td class="num">{r["target_pct"]:.0f}%</td><td class="num">{r["weight_pct"]:.1f}%</td>'
                f'<td class="num {cls}">{dr:+.1f}pp</td>'
                f'<td class="num">{r["value"] / 10000:.2f} 万</td>'
                f'<td class="num">{r["nav"] if r["nav"] else "—"}</td>'
                f'<td class="num">{r["fee_pct"]:.2f}%</td></tr>')
    orders_html = ''
    if res['orders']:
        li = ''.join(f'<li><b>{o["side"]}</b> {o["name"]}（{o["code"]}）'
                     f'约 {o["amount_wan"]:.2f} 万</li>' for o in res['orders'])
        orders_html = f'<ul class="orders">{li}</ul>'
    else:
        orders_html = '<p class="muted">今天不动。</p>'
    bt = res.get('backtest') or {}
    fee = res.get('fees_compare') or {}
    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="../images/favicon.svg" type="image/svg+xml">
<title>自建固收+ · {res['date']}</title>
<style>
:root{{--bg:#f7f4ee;--card:#fffefb;--ink:#1b1916;--ink2:#4a443c;--mute:#8a8175;--line:#e4dccd;
--teal:#0f6656;--teal-bg:#e6f2ee;--amber:#a35f14;--amber-bg:#fbf0e0;--red:#9e2b25;--red-bg:#fbeae8}}
@media(prefers-color-scheme:dark){{:root{{--bg:#14120f;--card:#1c1916;--ink:#f2eee6;--ink2:#cfc7b9;
--mute:#9a9184;--line:#332e26;--teal:#63c3ae;--teal-bg:#16302b;--amber:#e0a05a;--amber-bg:#33260f;
--red:#e7827c;--red-bg:#331a18}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.62 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}}
.wrap{{max-width:960px;margin:0 auto;padding:0 24px}}
h1{{font-size:22px;margin:28px 0 8px}}h2{{font-size:16px;margin:26px 0 10px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin:14px 0}}
table{{width:100%;border-collapse:collapse;font-size:13.5px}}
th,td{{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}}
th{{color:var(--mute);font-weight:500;font-size:12px}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.pos{{color:var(--red)}}.neg{{color:var(--teal)}}
.muted{{color:var(--mute)}}a{{color:var(--teal)}}
ul.orders{{margin:8px 0;padding-left:18px}}
</style></head><body><div class="wrap">
<h1>自建固收+ · 类 365 天</h1>
<p class="muted">数据日 {res['nav_date']} · 生成于 {res['date']} · 目标 债 {cfg['target_pct'].get('bond',90)}% / 股 {cfg['target_pct'].get('equity',10)}%</p>
<div class="card"><b>当前状态</b>
<p>总市值 {res['total_wan_actual']:.1f} 万（目标 {res['total_wan_target']:.0f} 万）· 股票权重 {eq:.1f}%</p>
<p>触发：{'是' if res['triggered'] else '否'} · {res['reason']}</p>
<p>下次季末检查：{res['next_check']}</p>
{orders_html}</div>
<h2>目标与持仓</h2>
<div class="card"><table><thead><tr><th>基金</th><th class="num">代码</th><th>角色</th><th class="num">目标</th>
<th class="num">当前</th><th class="num">偏离</th><th class="num">市值</th><th class="num">净值</th><th class="num">费率</th></tr></thead>
<tbody>{trs}</tbody></table></div>
<h2>规则</h2>
<div class="card"><ul>
<li>每季末检查一次；股债偏离 ±{cfg['rebalance'].get('band_pp',3)} 个百分点、单只债基偏离 ±{cfg['rebalance'].get('bond_band_pp',5)} 个百分点时调回目标。</li>
<li>非季末只有股票权重偏离目标 ±{cfg['rebalance'].get('hard_band_pp',5)} 个百分点才提前调。</li>
<li>全部 A 类；持有满 30 天后赎回免费（股票联接满 7 天免费），季度调仓不产生赎回费。</li>
<li>单笔小于 {cfg['rebalance'].get('min_order_wan',0.5)} 万不调。</li>
</ul></div>
<h2>费用与回测</h2>
<div class="card"><p>加权费率 {fee.get('self_pct',0.355):.3f}%/年，银钉宝365天 {fee.get('dai_365_pct',1.02):.2f}%/年，每年省约 {(fee.get('dai_365_pct',1.02)-fee.get('self_pct',0.355)):.2f} 个百分点。</p>
<p>近 3 年年化 {bt.get('cagr3_pct',4.5):.2f}%（1 年 {bt.get('cagr1_pct',2.75):.2f}%），3 年最大回撤 {bt.get('mdd3_pct',-0.83):.2f}%，年化波动 {bt.get('vol_pct',1.87):.2f}%。</p>
<p class="muted">{bt.get('note','')}</p></div>
<p><a href="plan-200w.html">← 200 万投资规划</a></p>
</div></body></html>"""
    os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
    open(OUT_HTML, 'w', encoding='utf-8').write(html)


if __name__ == '__main__':
    sys.exit(main())
