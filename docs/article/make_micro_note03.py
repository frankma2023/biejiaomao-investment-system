# -*- coding: utf-8 -*-
"""小红书笔记 03 ——《能买的只有基金，而且只拿到 23%~44%》

6 张 3:4 卡片 + 长文 index.html。数据源：snapshot.json（advice/valuation）+ fund_vs_idx.json（逐年对照）。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import micro_note_kit as K
from micro_note_kit import (AMBER, BLUE, CARD, GRAY, GREEN, LINE, MUTED, PURPLE, RED, TEAL, TXT,
                            canvas, card, fig, foot, head, save, set_out, write_html)

OUT, IMG = set_out('微盘股笔记', '微盘笔记03_能买的只有基金')

DATA = os.path.join(K.ROOT, 'docs', 'report', '微盘股指数研究报告', 'data')
SNAP = json.load(open(os.path.join(DATA, 'snapshot.json'), encoding='utf-8'))
VS = json.load(open(os.path.join(DATA, 'fund_vs_idx.json'), encoding='utf-8'))
A400 = SNAP['advice']['400']
CUR = A400
BUCKETS = A400['buckets']
BASE = A400['base']
RSIB = A400['rsi_buckets']
RSI20 = A400['rsi']['20']
LEVELS = A400['levels']
VAL = SNAP['valuation']
FUNDS = VS['funds']
IY = VS['index_yearly']
FA = json.load(open(os.path.join(DATA, 'fund_attrib.json'), encoding='utf-8'))
FH = FA['funds']

POINT = CUR['point']
PEAK = CUR['peak']
DD = CUR['dd']
PCT = CUR['dd_pctile']
LAST = CUR['last_date']

RATIO = {f['code']: f['ratio'] for f in FUNDS}
LOW = min(FUNDS, key=lambda f: f['ratio'])
HIGH = max(FUNDS, key=lambda f: f['ratio'])

L_NOW = [x for x in LEVELS if x['k'] == -10][0]
L20 = [x for x in LEVELS if x['k'] == -20][0]
L30 = [x for x in LEVELS if x['k'] == -30][0]
L45 = [x for x in LEVELS if x['k'] == -45][0]
CURPT = '{:,.1f}'.format(POINT)
PEAKS = '{:,.2f}'.format(PEAK)
CURDDS = '%.1f%%' % abs(DD)
CURPCTS = '%.0f' % PCT
L20S = '{:,.0f}'.format(L20['level'])
L30S = '{:,.0f}'.format(L30['level'])
L45S = '{:,.0f}'.format(L45['level'])

# ── p1 封面 ──
f1, axl = canvas()
card(axl, 0.075, 0.842, 0.30, 0.046, fc='#2a2a32')
axl.text(0.225, 0.865, '微盘股系列 · 03', fontproperties=K.F(19, True), color=AMBER, ha='center', va='center')
axl.text(0.075, 0.780, '指数十年 6.7 倍', fontproperties=K.F(50, True), color=TXT, va='top')
axl.text(0.075, 0.700, '基金只拿到', fontproperties=K.F(50, True), color=TXT, va='top')
axl.text(0.075, 0.620, '23% 到 44%', fontproperties=K.F(50, True), color=AMBER, va='top')
axl.text(0.075, 0.548, '五只主动基金，同期 1 元变 1.72 到 3.17 元', fontproperties=K.F(18), color=MUTED, va='top')
for i, (val, lab, col) in enumerate([('×6.68', '指数（规则收益）', AMBER),
                                    ('×2.24', '五只基金平均', BLUE),
                                    ('%.0f%%' % (sum(RATIO.values()) / len(RATIO) * 100), '平均到手比例', RED)]):
    x = 0.075 + i * 0.286
    card(axl, x, 0.330, 0.256, 0.150)
    axl.text(x + 0.02, 0.448, val, fontproperties=K.F(30, True), color=col, va='top')
    axl.text(x + 0.02, 0.386, lab, fontproperties=K.F(13), color=MUTED, va='top')
card(axl, 0.075, 0.105, 0.85, 0.190)
axl.text(0.105, 0.262, '本篇看点', fontproperties=K.F(19, True), color=AMBER, va='top')
for i, t in enumerate(['现在的位置：回撤 %.0f%%，十年第 %d 百分位' % (abs(DD), PCT),
                       '买点：跌多少买，RSI 低了买，哪个有用',
                       '载体：五只基金与四只 ETF 的差别',
                       '逐年对照：它们到底在跟踪什么']):
    axl.text(0.105, 0.212 - i * 0.032, '· ' + t, fontproperties=K.F(14), color=TXT, va='top')
foot(axl, '数据：本地行情库与基金净值 ｜ 截至 %s ｜ 不构成投资建议' % LAST)
save(f1, 'p1')
K.CAPS['p1'] = '封面'

# ── p2 回撤分档后 60 日 ──
fig, axl = canvas()
head(axl, '买点', '跌多少买，有用吗', '锚定回撤分档后 60 个交易日的平均涨幅')
axc = fig.add_axes([0.115, 0.545, 0.80, 0.200])
axc.set_facecolor(CARD)
labs = [b['label'].replace('~-', '~\n−') for b in BUCKETS] + ['全部交易日']
vals = [b['m60'] for b in BUCKETS] + [BASE['m60']]
cols = [BLUE, AMBER, TEAL, PURPLE, GRAY]
axc.bar(range(5), vals, color=cols, width=0.62)
for i, v in enumerate(vals):
    axc.text(i, v + 0.22, '+%.2f%%' % v, ha='center', fontproperties=K.F(15, True), color=cols[i])
axc.set_xticks(range(5))
axc.set_xticklabels(labs, fontproperties=K.F(11), color=MUTED, linespacing=1.6)
axc.set_ylim(0, 11)
axc.set_yticks([0, 3, 6, 9])
axc.set_yticklabels(['0', '3%', '6%', '9%'], fontproperties=K.F(12), color=MUTED)
axc.tick_params(axis='x', pad=10)
axc.tick_params(axis='y', pad=8)
for sp in ('top', 'right'):
    axc.spines[sp].set_visible(False)
for sp in ('left', 'bottom'):
    axc.spines[sp].set_color(LINE)
axc.grid(axis='y', alpha=0.10, color=MUTED)
axc.set_axisbelow(True)
card(axl, 0.075, 0.320, 0.85, 0.155)
axl.text(0.105, 0.448, '最浅的一档 +%.2f%%，只比「随便哪天买」低 %.2f 个百分点' % (BUCKETS[0]['m60'], BASE['m60'] - BUCKETS[0]['m60']),
         fontproperties=K.F(15, True), color=TXT, va='top')
axl.text(0.105, 0.392, '−10%%~−20%% 档只有 +%.2f%%，比基准低 %.2f 个百分点，是四档里最差的。' % (BUCKETS[1]['m60'], BASE['m60'] - BUCKETS[1]['m60']),
         fontproperties=K.F(14), color=MUTED, va='top')
axl.text(0.105, 0.348, '越深越好的规律只在 250 日维度成立（第 03 张图）。', fontproperties=K.F(14), color=MUTED, va='top')
card(axl, 0.075, 0.160, 0.85, 0.130, fc='#1f1a12', ec=AMBER, lw=1.2)
axl.text(0.105, 0.262, '换句话说：「跌得越多越该买」在 60 日尺度上不成立。',
         fontproperties=K.F(15, True), color=AMBER, va='top')
axl.text(0.105, 0.212, '样本 %d 个交易日，按天口径，相邻交易日不独立。' % BASE['n'],
         fontproperties=K.F(13), color=MUTED, va='top')
foot(axl, '锚定回撤：以本轮运行最高点为分母；前瞻为买后第 60 个交易日收盘')
save(fig, 'p2')
K.CAPS['p2'] = '回撤分档后 60 日：最浅的一档最好'

# ── p3 250 日维度 ──
fig, axl = canvas()
head(axl, '买点', '把期限拉长，规律才出现', '同样四档，看 250 个交易日')
axc = fig.add_axes([0.115, 0.545, 0.80, 0.200])
axc.set_facecolor(CARD)
v250 = [b['m250'] for b in BUCKETS] + [BASE['m250']]
axc.bar(range(5), v250, color=cols, width=0.62)
for i, v in enumerate(v250):
    axc.text(i, v + 0.8, '+%.1f%%' % v, ha='center', fontproperties=K.F(15, True), color=cols[i])
axc.set_xticks(range(5))
axc.set_xticklabels(labs, fontproperties=K.F(11), color=MUTED, linespacing=1.6)
axc.set_ylim(0, 42)
axc.set_yticks([0, 10, 20, 30, 40])
axc.set_yticklabels(['0', '10%', '20%', '30%', '40%'], fontproperties=K.F(12), color=MUTED)
axc.tick_params(axis='x', pad=10)
axc.tick_params(axis='y', pad=8)
for sp in ('top', 'right'):
    axc.spines[sp].set_visible(False)
for sp in ('left', 'bottom'):
    axc.spines[sp].set_color(LINE)
axc.grid(axis='y', alpha=0.10, color=MUTED)
axc.set_axisbelow(True)
card(axl, 0.075, 0.320, 0.85, 0.155)
axl.text(0.105, 0.448, '−20%%~−30%% 档 +%.1f%%，是四档最高' % BUCKETS[2]['m250'],
         fontproperties=K.F(15, True), color=TXT, va='top')
axl.text(0.105, 0.392, '−30%% 以下回落到 +%.1f%%，深跌之后往往还要磨很久。' % BUCKETS[3]['m250'],
         fontproperties=K.F(14), color=MUTED, va='top')
axl.text(0.105, 0.348, '四档全部高于基准 +%.1f%%：拉长看，跌下去买确实有超额。' % BASE['m250'],
         fontproperties=K.F(14), color=MUTED, va='top')
card(axl, 0.075, 0.160, 0.85, 0.130, fc='#12201a', ec=GREEN, lw=1.2)
axl.text(0.105, 0.262, '结论：这套规则适合长期持有，不适合抢 60 天的反弹。',
         fontproperties=K.F(15, True), color=GREEN, va='top')
axl.text(0.105, 0.212, '同一批数据，换个持有期，结论就变了。', fontproperties=K.F(13), color=MUTED, va='top')
foot(axl, '250 个交易日约等于一年；胜率见长文第 02 节')
save(fig, 'p3')
K.CAPS['p3'] = '250 日维度：四档全部高于基准'

# ── p4 现在的位置与四档价位 ──
fig, axl = canvas()
head(axl, '位置', '现在在哪一档', '点位 %s，距高点 −%.1f%%' % ('{:,.0f}'.format(POINT), abs(DD)))
rows = [('当前', '{:,.1f}'.format(POINT), '−%.1f%%' % abs(DD), '十年第 %d 百分位' % round(PCT), TXT),
        ('−10%', '{:,.1f}'.format(L_NOW['level']), '高出 %.1f%%' % L_NOW['need'], '这一档早已跌破，现在是第 2 档区间', MUTED),
        ('−20%', '{:,.1f}'.format(L20['level']), '再跌 %.1f%%' % L20['need'], '最近的一道门槛', AMBER),
        ('−30%', '{:,.1f}'.format(L30['level']), '再跌 %.1f%%' % abs(L30['need']), '历史最优前瞻区间（250 日）', TEAL),
        ('−45%', '{:,.1f}'.format(L45['level']), '再跌 %.1f%%' % abs(L45['need']), '2024 年 1 月的深度', RED)]
for i, (name, pt, dist, note, col) in enumerate(rows):
    top = 0.790 - i * 0.128
    card(axl, 0.075, top - 0.092, 0.85, 0.096)
    axl.text(0.105, top - 0.016, name, fontproperties=K.F(18, True), color=col, va='top')
    axl.text(0.290, top - 0.018, pt, fontproperties=K.F(21, True), color=TXT, va='top')
    axl.text(0.640, top - 0.018, dist, fontproperties=K.F(14), color=MUTED, va='top')
    axl.text(0.105, top - 0.062, note, fontproperties=K.F(12), color=MUTED, va='top')
axl.text(0.075, 0.150, '−10%% 档早就跌破了，现在离 −20%% 档只有 %.1f 个百分点。' % L20['need'],
         fontproperties=K.F(15, True), color=AMBER, va='top')
axl.text(0.075, 0.108, '分档只是刻度，不是保证：−10%% 之后还可能再跌 35%%。', fontproperties=K.F(13), color=MUTED, va='top')
foot(axl, '高点 %s 于 %s；锚定回撤口径' % ('{:,.1f}'.format(PEAK), CUR['peak_date']), y=0.045)
save(fig, 'p4')
K.CAPS['p4'] = '现在的位置与四档价位'

# ── p5 到手比例 ──
fig, axl = canvas()
head(axl, '载体', '指数 6.7 倍，基金 1.7 到 3.2 倍', '同一区间，1 元本金的终值')
axc = fig.add_axes([0.115, 0.520, 0.80, 0.220])
axc.set_facecolor(CARD)
order = sorted(FUNDS, key=lambda f: f['mult'])
nm = [f['code'] for f in order]
mv = [f['mult'] for f in order]
axc.bar(range(len(mv) + 1), mv + [FUNDS[0]['idx_mult']],
        color=[BLUE] * len(mv) + [AMBER], width=0.60)
for i, v in enumerate(mv + [FUNDS[0]['idx_mult']]):
    axc.text(i, v + 0.10, '%.2f' % v, ha='center', fontproperties=K.F(13, True),
             color=AMBER if i == len(mv) else BLUE)
axc.set_xticks(range(len(mv) + 1))
axc.set_xticklabels(nm + ['指数'], fontproperties=K.F(12), color=MUTED)
axc.set_ylim(0, 8)
axc.set_yticks([0, 2, 4, 6, 8])
axc.set_yticklabels(['0', '2', '4', '6', '8'], fontproperties=K.F(12), color=MUTED)
axc.tick_params(pad=8)
for sp in ('top', 'right'):
    axc.spines[sp].set_visible(False)
for sp in ('left', 'bottom'):
    axc.spines[sp].set_color(LINE)
axc.grid(axis='y', alpha=0.10, color=MUTED)
axc.set_axisbelow(True)
card(axl, 0.075, 0.330, 0.85, 0.145)
axl.text(0.105, 0.448, '到手比例 %.0f%% 到 %.0f%%' % (LOW['ratio'] * 100, HIGH['ratio'] * 100),
         fontproperties=K.F(17, True), color=AMBER, va='top')
axl.text(0.105, 0.392, '最高 %s：1 元变 %.2f，到手 %.0f%%' % (HIGH['code'], HIGH['mult'], HIGH['ratio'] * 100),
         fontproperties=K.F(14), color=TXT, va='top')
axl.text(0.105, 0.352, '最低 %s：1 元变 %.2f，到手 %.0f%%（它的对照起点更晚）' % (LOW['code'], LOW['mult'], LOW['ratio'] * 100),
         fontproperties=K.F(13), color=MUTED, va='top')
card(axl, 0.075, 0.165, 0.85, 0.140, fc='#1a1620', ec=PURPLE, lw=1.2)
axl.text(0.105, 0.272, '五只基金与微盘指数的相关性只有 0.41 到 0.84。',
         fontproperties=K.F(14, True), color=PURPLE, va='top')
axl.text(0.105, 0.222, '它们不是「微盘指数的替代品」，是「另一类策略」。', fontproperties=K.F(13), color=MUTED, va='top')
axl.text(0.105, 0.185, '把基金当指数买，等于换了标的还多付管理费。', fontproperties=K.F(13), color=MUTED, va='top')
foot(axl, '区间 %s 至 %s；基金用累计净值，指数用自建序列' % (FUNDS[0]['start'], FUNDS[0]['end']))
save(fig, 'p5')
K.CAPS['p5'] = '到手比例：指数 6.7 倍，基金 1.7 到 3.2 倍'

# ── p6 逐年偏离 ──
fig, axl = canvas()
head(axl, '偏离', '它们到底在跟踪什么', '指数与五只基金的年收益差（百分点）')
yrs = ['2017', '2019', '2021', '2022', '2023', '2025']
axc = fig.add_axes([0.135, 0.470, 0.775, 0.235])
axc.set_facecolor(CARD)
w = 0.16
fcols = [BLUE, TEAL, PURPLE, AMBER, GRAY]
for j, f in enumerate(FUNDS[:5]):
    vals = []
    for y in yrs:
        pair = f['yearly'].get(y)
        vals.append((pair[0] - pair[1]) if pair else 0.0)
    axc.bar([i + (j - 2) * w for i in range(len(yrs))], vals, width=w, color=fcols[j], label=f['code'])
axc.axhline(0, color=MUTED, lw=0.9, alpha=0.6)
axc.set_xticks(range(len(yrs)))
axc.set_xticklabels(yrs, fontproperties=K.F(13), color=MUTED)
axc.set_ylim(-64, 30)
axc.set_yticks([-60, -40, -20, 0, 20])
axc.set_yticklabels(['−60', '−40', '−20', '0', '+20'], fontproperties=K.F(12), color=MUTED)
axc.tick_params(pad=8)
for sp in ('top', 'right'):
    axc.spines[sp].set_visible(False)
for sp in ('left', 'bottom'):
    axc.spines[sp].set_color(LINE)
axc.grid(axis='y', alpha=0.10, color=MUTED)
axc.set_axisbelow(True)
for j, f in enumerate(FUNDS[:5]):
    axl.plot([0.135 + j * 0.165, 0.168 + j * 0.165], [0.432, 0.432], color=fcols[j], lw=3.2, solid_capstyle='butt')
    axl.text(0.135 + j * 0.165, 0.402, f['code'], fontproperties=K.F(12), color=MUTED, va='top')
card(axl, 0.075, 0.215, 0.85, 0.155)
axl.text(0.105, 0.340, '2017 年指数跌 %.0f%%，诺安只跌 %.0f%%，中信保诚还涨 %.0f%%。' % (
    IY['2017'], FUNDS[0]['yearly']['2017'][0], FUNDS[1]['yearly']['2017'][0]),
    fontproperties=K.F(14, True), color=TXT, va='top')
axl.text(0.105, 0.286, '2022 年指数涨 %.0f%%，五只全部亏钱（最差 −24.4%%）。' % IY['2022'],
         fontproperties=K.F(14), color=MUTED, va='top')
axl.text(0.105, 0.240, '2023 年指数涨 45.5%%，五只全部跑输 27 到 47 个百分点。', fontproperties=K.F(14), color=MUTED, va='top')
card(axl, 0.075, 0.105, 0.85, 0.092, fc='#1f1a12', ec=AMBER, lw=1.2)
axl.text(0.105, 0.172, '连续三年方向相反，就不是跟踪误差了。', fontproperties=K.F(14, True), color=AMBER, va='top')
foot(axl, '差值 = 基金当年收益 − 指数当年收益；负值表示跑输')
save(fig, 'p6')
K.CAPS['p6'] = '逐年偏离：连续三年方向相反'

fig = K.fig  # 恢复 kit 的 fig()，前面局部变量 fig 指向 matplotlib figure

# ── 长文 ──
B_ROWS = ''.join(
    '<tr><td>%s</td><td>%d</td><td>+%.2f%%</td><td>%.1f%%</td><td>+%.2f%%</td><td>%.1f%%</td></tr>'
    % (b['label'], b['n'], b['m60'], b['w60'], b['m250'], b['w250']) for b in BUCKETS)
T_BUCKET = f'''<div class="tw"><table>
<thead><tr><th>回撤档</th><th>交易日</th><th>60 日均值</th><th>60 日胜率</th><th>250 日均值</th><th>250 日胜率</th></tr></thead>
<tbody>{B_ROWS}
<tr><td>全部交易日（基准）</td><td>{BASE['n']}</td><td>+{BASE['m60']:.2f}%</td><td>{BASE['w60']:.1f}%</td><td>+{BASE['m250']:.2f}%</td><td>{BASE['w250']:.1f}%</td></tr>
</tbody></table></div>'''

R_ROWS = ''.join('<tr><td>%s</td><td>%d</td><td>+%.2f%%</td><td>%.1f%%</td></tr>'
                 % (b['label'], b['n'], b['m60'], b['w60']) for b in RSIB)
T_RSI = f'''<div class="tw"><table>
<thead><tr><th>RSI20 区间</th><th>交易日</th><th>60 日均值</th><th>60 日胜率</th></tr></thead>
<tbody>{R_ROWS}</tbody></table></div>'''

F_ROWS = ''.join(
    '<tr><td>%s %s</td><td>%.2f</td><td>%.1f%%</td><td>%.2f</td><td>%.0f%%</td><td>%.2f</td></tr>'
    % (f['code'], f['name'], f['mult'], f['cagr'], f['idx_mult'], f['ratio'] * 100, f['corr'])
    for f in sorted(FUNDS, key=lambda x: -x['ratio']))
FNAME = {'320016': '诺安多策略A', '165531': '中信保诚多策略A', '001917': '招商量化精选A',
         '005457': '景顺长城量化小盘A', '000006': '西部利得量化成长A'}
FEE = {'320016': '1.40%', '165531': '1.40%', '001917': '1.40%', '005457': '1.40%', '000006': '1.30%'}
AUM = {'320016': '21.5 亿', '165531': '7.6 亿', '001917': '29.5 亿', '005457': '3.6 亿', '000006': '15.3 亿'}
BUY = {'320016': '开放', '165531': '限 5,000 万/日', '001917': '限 500 万/日', '005457': '开放', '000006': '开放'}

BETA_ROWS = ''.join(
    '<tr><td>%s</td><td>%.2f</td><td>%.2f</td><td>%.2f</td><td>%.2f</td><td>%+.1f%%</td></tr>'
    % (FNAME[k], v['beta400_3f'], v['beta2000_3f'], v['beta300_3f'], v['r2_3f'], v['alpha_ann_3f'])
    for k, v in FH.items())
T_BETA = f"""<div class="tw"><table class="wc">
<thead><tr><th style="width:32%">基金</th><th style="width:15%">β 对微盘400</th><th style="width:15%">β 对中证2000</th><th style="width:15%">β 对沪深300</th><th style="width:10%">R²</th><th style="width:13%">年化 α</th></tr></thead>
<tbody>{BETA_ROWS}</tbody></table></div>"""

RV = {f['code']: f['ratio'] * 100 for f in FUNDS}
CAP_ROWS = ''.join(
    '<tr><td>%s</td><td>%.2f</td><td>%.2f</td><td>%.0f%%</td><td>%s</td><td>%s</td><td>%s</td></tr>'
    % (FNAME[k], v['up_capture'], v['dn_capture'], RV[k], FEE[k], AUM[k], BUY[k])
    for k, v in sorted(FH.items(), key=lambda kv: -RV[kv[0]]))
T_CAP = f"""<div class="tw"><table class="wc">
<thead><tr><th style="width:26%">基金</th><th style="width:13%">上行捕获</th><th style="width:13%">下行捕获</th><th style="width:12%">到手比例</th><th style="width:12%">管理+托管</th><th style="width:12%">规模</th><th style="width:12%">申购</th></tr></thead>
<tbody>{CAP_ROWS}</tbody></table></div>"""

_CD = FA['cost']['drag_pp']
COST_ROWS = ''.join(
    '<tr><td>%s</td>%s</tr>' % (lbl, ''.join('<td>%.2f pp</td>' % _CD[key][c] for c in ('0.2', '0.3', '0.5', '1.0')))
    for lbl, key in (('日度再平衡 705%／年', 'daily'), ('月末换池 37%／年', 'monthly')))
T_COST = f"""<div class="tw"><table class="wc">
<thead><tr><th style="width:28%">年换手</th><th>单边 0.2%</th><th>单边 0.3%</th><th>单边 0.5%</th><th>单边 1.0%</th></tr></thead>
<tbody>{COST_ROWS}</tbody></table></div>"""

T_FUND = f'''<div class="tw"><table class="wc">
<thead><tr><th style="width:42%">基金</th><th style="width:12%">1 元变</th><th style="width:12%">年化</th><th style="width:12%">指数 1 元变</th><th style="width:12%">到手</th><th style="width:10%">相关</th></tr></thead>
<tbody>{F_ROWS}</tbody></table></div>'''

ABS_DD = abs(DD)
PCT_R = round(PCT)

BODY = f'''
<p class="sub">第 3 篇 ｜ 数据截至 {LAST} ｜ 全文约 1,200 字</p>
<div class="lede">前两篇讲清了这套规则是什么、收益从哪来。这一篇只剩一个现实问题：如果真想买，能买到什么，
拿到的是多少。结论先说：买得到的是小盘，不是微盘；就算买到最像的产品，也只拿到规则收益的 23% 到 44%。</div>
<div class="kpi">
<div><div class="v" style="color:#f59e0b">×{FUNDS[0]['idx_mult']:.2f}</div><div class="l">指数十年终值</div></div>
<div><div class="v" style="color:#539BF5">×{sum(f['mult'] for f in FUNDS) / len(FUNDS):.2f}</div><div class="l">五只基金平均</div></div>
<div><div class="v" style="color:#ef4444">{LOW['ratio'] * 100:.0f}%–{HIGH['ratio'] * 100:.0f}%</div><div class="l">到手比例</div></div>
</div>

<h2><span class="n">01</span>先说现在的位置</h2>
<p>微盘 400 当前点位 {POINT:,.1f}，前高 {PEAK:,.1f}（{CUR['peak_date']}），回撤 −{ABS_DD:.1f}%，
处于十个年度的第 {PCT_R} 百分位（数字越小越接近高点）。按锚定回撤算，−10% 档（{L_NOW['level']:,.1f}）早已跌破，
距 −20% 档（{L20['level']:,.1f}）只有 {L20['need']:.1f} 个百分点。</p>
<p>位置只说明贵不贵，不说明该不该买。要回答「该不该买」，得先知道历史上在类似位置买入之后发生了什么。</p>
{{p4}}

<h2><span class="n">02</span>买点一：跌多少买</h2>
<p>用锚定回撤把历史分成四档，看每一档之后 60 个交易日与 250 个交易日的表现：</p>
{{tbucket}}
<p>两个结果与直觉相反。<b>第一，60 日维度上，跌得最浅的一档反而最好</b>（+{BUCKETS[0]['m60']:.2f}%），
−10% 到 −20% 档只有 +{BUCKETS[1]['m60']:.2f}%，是四档里最差的，低于基准 +{BASE['m60']:.2f}%。
<b>第二，250 日维度上四档全部高于基准</b>，最高的是 −20% 到 −30% 档（+{BUCKETS[2]['m250']:.1f}%），
而 −30% 以下回落到 +{BUCKETS[3]['m250']:.1f}%——深跌之后往往还要磨很久。</p>
{{p2}}
{{p3}}

<h2><span class="n">03</span>买点二：RSI 低了买</h2>
<p>RSI20 当前 {RSI20['v']:.1f}，历史分位 {RSI20['pct']:.1f}%，区间 {RSI20['p10']:.1f} 到 {RSI20['p90']:.1f}。
按 RSI20 分四档看之后 60 个交易日：</p>
{{trsi}}
<p>信号很弱：RSI20 低于 30 之后 60 日均值 +{RSIB[0]['m60']:.2f}%，只比基准高 {RSIB[0]['m60'] - BASE['m60']:.2f} 个百分点；
而 ≥70 的超买档之后仍有 +{RSIB[3]['m60']:.2f}%。<b>微盘的 RSI 很难跌到 30 以下（历史只有 {RSIB[0]['n']} 个交易日），
所以这个指标更适合用来判断「同一档里偏强还是偏弱」，不适合当买点触发器。</b></p>

<h2><span class="n">04</span>买点三：看估值</h2>
<p>这一条对微盘基本失效。自建序列没有估值数据，我们借用中证2000（932000）的披露值：
PE {VAL['pe']:.2f} 倍（可用区间分位 {VAL['pe_pct']:.1f}%，区间 {VAL['pe_min']:.2f} 到 {VAL['pe_max']:.2f}），
PB {VAL['pb']:.3f}（分位 {VAL['pb_pct']:.1f}%），股息率 {VAL['dyr']:.2f}%。
<b>问题在于分母：微盘成分里亏损公司占比高，PE 会被压成异常值，且估值序列只有 {VAL['n']} 个交易日（{VAL['first']} 起），
只能叫「近三年分位」，不能叫十年分位。</b></p>

<h2><span class="n">05</span>载体：能买到什么，拿到多少</h2>
<p>微盘 400 没有对应产品。能买到的是五只主动量化基金与四只中证2000 的 ETF。把五只基金与自建序列放在同一区间比：</p>
{{tfund}}
<p>指数这十年 1 元变 {FUNDS[0]['idx_mult']:.2f} 元，五只基金是 {LOW['mult']:.2f} 到 {HIGH['mult']:.2f} 元，
到手比例 {LOW['ratio'] * 100:.0f}% 到 {HIGH['ratio'] * 100:.0f}%。<b>而且相关性只有 0.41 到 0.84——它们不是微盘指数的替代品，
是另一类策略。</b>把基金当指数买，等于换了标的还多付管理费。</p>
{{p5}}

<h2><span class="n">06</span>逐年偏离：它们到底在跟踪什么</h2>
<p>如果只是跟踪误差，逐年偏离应该正负交替、幅度有限。实际不是：</p>
<p>2017 年指数跌 23.0%，诺安多策略只跌 5.5%，中信保诚还涨 1.1%；2022 年指数涨 17.0%，五只基金全部亏钱，
最差 −24.4%；2023 年指数涨 45.5%，五只全部跑输 27 到 47 个百分点；直到 2025 年才同向（指数 +80.8%，
五只 +29.3% 到 +71.0%）。<b>连续三年方向相反，不能解释为跟踪误差，只能说明策略发生过变化。</b>
需要说明的是：我们只能看到行为变了，无法证明基金合同改过——公开资料里查不到明确的策略变更公告。</p>
{{p6}}

<h2><span class="n">07</span>所以该怎么做</h2>
<p>三篇看下来只有一个结论能用：<b>这个指数的规则收益是真的，但它不是你能直接买到的东西</b>。
所以真正要回答的是两个问题 —— 主动基金值不值得买，现在是不是买点。这两问都有数据可查，不靠感觉。</p>

<h3>7.1 先说结论</h3>
<p><b>第一，五只基金没有一只是「微盘 400 的替代品」。</b>它们对微盘 400 的 β 只有 0.49 到 0.81，
其中两只（招商量化精选、景顺长城量化小盘）的 β 甚至接近 0 或为负，真正加载的是中证2000（0.56 与 0.84）。
买它们等于买了「小盘加量化选股」，不是买了微盘 400。</p>
<p><b>第二，跑输的主因不是摩擦成本。</b>就算按日度再平衡的年换手 705% 计算，单边 0.3% 只拖累 2.12 个百分点，
单边 1.0% 也只拖 7.05 个百分点；月末换池 37% 的换手，同一个成本假设只拖 0.11 到 0.37 个百分点。
而实际差距是每年 8 到 15 个百分点。<b>成本解释不了这个缺口，β 不足与选股偏离才是主因。</b></p>
<p><b>第三，指数本身也不可执行。</b>自建序列每天把 400 只十几亿市值的股票拉回等权，不扣成本、
不避 ST、不设容量上限、不受单票 10% 限制。它是理论上限，不是可实现收益。</p>

<h3>7.2 它们到底在跟踪什么</h3>
<p>把日收益同时对三个指数回归（微盘400、中证2000、沪深300）。β 越大说明跟随越紧，R² 是拟合优度，
年化 α 是扣掉这三条暴露之后的残差。</p>
{T_BETA}
<p>读法：{FNAME['320016']} 的 β 对微盘400 是 0.81，是五只里最接近微盘的；{FNAME['001917']} 与 {FNAME['005457']}
的 β 对微盘400 分别是 0.02 与 −0.24，对中证2000 是 0.56 与 0.84 —— 它们跟的是小盘，不是微盘。
α 为正是「在给定暴露下的额外收益」，不等于绝对收益高：{FNAME['001917']} 的 α 有 +10.4%，
但它十年只涨 3.2 倍，指数是 6.7 倍。</p>

<h3>7.3 涨的时候只吃到一半</h3>
<p>把月度收益按微盘400 的涨跌分成两组，算基金在两组里的平均涨跌幅（捕获率）。大于 1 说明比指数更猛，小于 1 说明跟不上。</p>
{T_CAP}
<p>五只的上行捕获率只有 0.38 到 0.53 —— <b>指数涨 10%，它们平均涨 3.8 到 5.3</b>；下行捕获率 0.39 到 0.72。
{FNAME['005457']} 是唯一「跌得比涨得快」的（上行 0.52、下行 0.72），{FNAME['000006']} 最对称（0.53 与 0.50）。
这也解释了长期到手比例只有 23% 到 44%：不是某一年失手，是结构上每次都只跟一半。</p>

<h3>7.4 摩擦成本能解释多少</h3>
{T_COST}
<p>按最保守的假设（单边 1.0%，含冲击成本），日度再平衡一年也只多花 7 个百分点。五只基金的实际换手远低于 705%，
所以它们的成本拖累在 0.1 到 3 个百分点量级。<b>把跑输全部归给「调仓太频繁」是错的</b> —— 这条解释听上去合理，
但量级差了一个数量级。</p>

<h3>7.5 那要不要买，买哪只</h3>
<p>先分清你要的是哪种暴露。三只产品对应三件事：</p>
<ul>
<li><b>要微盘暴露</b> → {FNAME['320016']}。β 0.81 最像微盘、规模 21.5 亿、开放申购，近一年 −12.0% 说明它确实跟着微盘跌。
代价是三年 +66.9%，也只有指数的三分之一。</li>
<li><b>要量化选股的绝对收益</b> → {FNAME['000006']}。到手比例 44% 最高、上下行捕获最对称（0.53 / 0.50），
但它对微盘400 的 β 是 −0.05，<b>它已经不是微盘基金</b>：2023 年指数 +45.5% 时它跑输 30 个百分点以上。</li>
<li><b>只想要便宜的小盘暴露</b> → 中证2000 ETF（159531），费率 0.20%，规模 14.0 亿。它拿不到微盘的超额，
但也不会收你 1.4% 的管理费、再叠加主动偏离。</li>
</ul>
<p><b>只选一只、且目标是「参与微盘这个风格」时，排序是 {FNAME['320016']} → {FNAME['000006']} → {FNAME['001917']}</b>，
理由分别是暴露最纯、到手比例最高、规模最大（但限购 500 万元/日）。{FNAME['005457']} 规模 3.6 亿最小、
到手 23% 最低，只适合当「跌得少」的防守位；{FNAME['165531']} 限购 5,000 万元/日且 β 只有 0.56，排在最后。</p>
<p>要提醒的是：<b>这五只都在 1.3% 到 1.4% 的费率上再叠加主动偏离风险</b>。如果不接受「规则收益打三到四折」，
正确的动作是不买这个风格，而不是找一只更差的替代品。</p>

<h3>7.6 现在是不是买点</h3>
<p>截至 {LAST}，微盘400 收 {CURPT}，距 2026-05-11 的高点 {PEAKS} 回撤 <b>{CURDDS}</b>，处在十年回撤分布的第 {CURPCTS} 百分位 ——
比过去十年约八成的交易日更便宜，但还没到 2024 年 1 月那种极值（−45.4%）。当前点位在 −20% 档（{L20S}）下方。</p>
{T_BUCKET}
<p>历史上落在 −20% 到 −30% 这一档（n=458 个交易日）：60 日平均 +7.56%、胜率 64.8%（基准 +5.81% / 70.0%）；
250 日平均 +35.45%、胜率 69.6%（基准 +26.16%）。<b>优势在 250 日尺度，60 日尺度并不占优</b> ——
这一档的 60 日表现比最浅的 0~−10% 档还差（+3.90% 对 +5.42%）。</p>
<p>所以「现在能不能买」要分两种问法：</p>
<ul>
<li><b>问「能不能开始建仓」</b>：能。回撤已进 −20% 档，250 日维度历史优势明确，可以下第一笔，但不超过目标仓位的三分之一。</li>
<li><b>问「能不能一次买满」</b>：不能。60 日维度没有优势，且从 11 月的低点已经反弹一段，追反弹这个动作没有统计支持。
剩下两笔留给 −30%（{L30S}）与 −45%（{L45S}）。</li>
</ul>

<h3>7.7 什么情况下这个判断失效</h3>
<p>三条可验证的翻转条件，出现任意两条就要重做这套分析：一是微盘400 相对中证2000 的超额连续三年收窄到 5 个百分点以内
（风格溢价消失）；二是月频换池的替换率从 3.1% 降到 1% 以下（池子不再换血，机制收益的来源断了）；
三是五只基金与指数的相关性重新回到 0.9 以上（说明它们又回到微盘暴露，届时的「跑输」结论要重算）。</p>
<blockquote class="end">系列完。前两篇：《十年年化 18%，但你买不到》《钱不是从「买小公司」来的》。</blockquote>
<div class="foot">数据来源：本地行情库、公开基金净值与基金合同。回撤分档为按天口径，相邻交易日不独立，样本量已标注；
捕获率按月度收益分组；β 为日收益三因子回归。微盘序列为自建模拟，不含交易成本。
本文为研究记录，不构成投资建议，不推荐任何具体产品。</div>
'''.replace('{p4}', fig('p4', '现在的位置与四档价位')) \
   .replace('{tbucket}', T_BUCKET) \
   .replace('{p2}', fig('p2', '回撤分档后 60 日')) \
   .replace('{p3}', fig('p3', '250 日维度')) \
   .replace('{trsi}', T_RSI) \
   .replace('{tfund}', T_FUND) \
   .replace('{p5}', fig('p5', '到手比例')) \
   .replace('{p6}', fig('p6', '逐年偏离'))

p = write_html('index.html', '微盘股系列 · 03', '指数十年 6.7 倍，基金只拿到 23% 到 44%',
               '<h1>指数十年 <em>6.7</em> 倍，<br>基金只拿到 <em>23%</em> 到 <em>44%</em></h1>', BODY)
print('out', p)
