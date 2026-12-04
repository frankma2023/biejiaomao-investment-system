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
<p>三条可执行的结论。第一，<b>把它当长期工具，不当反弹工具</b>：250 日维度四档全部有超额，60 日维度没有规律。
第二，<b>按档位分批，不按单点判断</b>：−20% 与 −30% 两档是历史上有优势的位置，当前距离 −20% 档只有
{L20['need']:.1f} 个百分点。第三，<b>接受折扣</b>：无论买 ETF 还是主动基金，拿到的都不是规则收益，
ETF 拿到的是中证2000 的小盘暴露（十年年化 −1.2%），主动基金拿到的是 23% 到 44% 的到手比例。</p>
<p>三个可验证的观察点：微盘 400 相对中证2000 的超额是否连续三年收窄；月频换池的替换率是否降到 1% 附近；
五只基金与指数的相关性是否重新回到 0.9 以上（说明它们又回到微盘暴露）。</p>
<blockquote class="end">系列完。前两篇：《十年年化 18%，但你买不到》《钱不是从「买小公司」来的》。</blockquote>
<div class="foot">数据来源：本地行情库与公开基金净值；回撤分档为按天口径，相邻交易日不独立，样本量已标注；
微盘序列为自建模拟，不含交易成本。本文为研究记录，不构成投资建议，不推荐任何具体产品。</div>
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
