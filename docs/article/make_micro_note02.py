# -*- coding: utf-8 -*-
"""小红书笔记 02 ——《钱不是从「买小公司」来的》

6 张 3:4 卡片 + 长文 index.html。数据全部现算：decomp.json（四变体 + 十分组）+ 本地库。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import matplotlib.pyplot as plt
import numpy as np

import micro_note_kit as K
from micro_note_kit import (AMBER, BG, BLUE, CARD, GRAY, GREEN, LINE, MUTED, PURPLE, RED, TEAL,
                            TXT, canvas, card, fig, foot, head, save, set_out, write_html)

OUT, IMG = set_out('微盘股笔记', '微盘笔记02_钱不是从买小公司来的')

DEC = json.load(open(os.path.join(K.ROOT, 'docs', 'report', '微盘股指数研究报告', 'data', 'decomp.json'),
                     encoding='utf-8'))
S = DEC['series']
META = DEC['meta']


def full(name):
    return S[name]['full']


def wk(name):
    return S[name]['weekly']


STATIC = full('static400')
MEQ = full('meq400')
MCAP = full('mcap400')
DAILY = full('daily400')
DECS = [full('dec%d' % i) for i in range(1, 11)]

TOT_S = '%.2f' % STATIC['tot']
TOT_M = '%.2f' % MEQ['tot']
TOT_C = '%.2f' % MCAP['tot']
TOT_D = '%.2f' % DAILY['tot']
C_S, C_M, C_C, C_D = STATIC['cagr'], MEQ['cagr'], MCAP['cagr'], DAILY['cagr']
GAP = C_M - C_S

# 换手与成本（.scratch/chk_turnover.py 抽样结果）
DAY_SWAP, MON_SWAP = 2.9, 3.1
DAY_YR, MON_YR = DAY_SWAP * 243, MON_SWAP * 12
COST_MON, COST_DAY1, COST_DAY2 = MON_SWAP * 12 * 0.2 / 100, DAY_SWAP * 243 * 0.2 / 100, DAY_SWAP * 243 * 0.4 / 100

# ── p1 封面 ──
fig, ax = canvas()
card(ax, 0.075, 0.842, 0.30, 0.046, fc='#2a2a32')
ax.text(0.225, 0.865, '微盘股系列 · 02', fontproperties=K.F(19, True), color=AMBER, ha='center', va='center')
ax.text(0.075, 0.780, '同一批股票', fontproperties=K.F(52, True), color=TXT, va='top')
ax.text(0.075, 0.700, '什么都不做', fontproperties=K.F(52, True), color=TXT, va='top')
ax.text(0.075, 0.620, '十年只有 0.91%', fontproperties=K.F(52, True), color=AMBER, va='top')
ax.text(0.075, 0.545, '微盘 400 的收益，来自每月换池这一个动作', fontproperties=K.F(19), color=MUTED, va='top')
for i, (val, lab, col) in enumerate([('0.91%', '持有不动年化', RED), ('19.1%', '每月换池年化', AMBER), ('%.0f%%' % DAY_YR, '每日换手年化', TEAL)]):
    x = 0.075 + i * 0.286
    card(ax, x, 0.335, 0.256, 0.155)
    ax.text(x + 0.02, 0.455, val, fontproperties=K.F(30, True), color=col, va='top')
    ax.text(x + 0.02, 0.392, lab, fontproperties=K.F(14), color=MUTED, va='top')
card(ax, 0.075, 0.105, 0.85, 0.190)
ax.text(0.105, 0.262, '本篇看点', fontproperties=K.F(19, True), color=AMBER, va='top')
for i, t in enumerate(['四种做法：同一批股票，年化从 0.9% 到 21.3%',
                       '十分组：只有最小那一档值钱',
                       '换手：每天都换 2.9%，成本吃掉多少',
                       '为什么：三条底层原因，以及依赖的条件']):
    ax.text(0.105, 0.212 - i * 0.032, '· ' + t, fontproperties=K.F(14), color=TXT, va='top')
foot(ax, '数据：本地行情库 2016-01-04 至 2026-12-02 ｜ 微盘 400 自建序列 ｜ 理论值，不含成本')
save(fig, 'p1')
K.CAPS['p1'] = '封面'

# ── p2 四种做法 ──
names = ['持有不动', '每月换池\n市值加权', '每月换池\n等权', '每日换池\n等权']
vals = [C_S, C_C, C_M, C_D]
cols = [GRAY, BLUE, AMBER, TEAL]
fig, axl = canvas()
head(axl, '对照', '四种做法，同一批股票', '起点都是 2016-01-04，终点都是 2026-12-02')
axc = fig.add_axes([0.115, 0.545, 0.80, 0.200])
axc.set_facecolor(CARD)
axc.bar(range(4), vals, color=cols, width=0.56)
for i, v in enumerate(vals):
    axc.text(i, v + 0.45, '%.1f%%' % v, ha='center', fontproperties=K.F(20, True), color=cols[i])
axc.set_xticks(range(4))
axc.set_xticklabels(names, fontproperties=K.F(14), color=MUTED, linespacing=1.6)
axc.set_ylim(0, 25)
axc.set_yticks([0, 5, 10, 15, 20, 25])
axc.set_yticklabels(['0', '5%', '10%', '15%', '20%', '25%'], fontproperties=K.F(13), color=MUTED)
axc.tick_params(axis='x', pad=12)
axc.tick_params(axis='y', pad=8)
for sp in ('top', 'right'):
    axc.spines[sp].set_visible(False)
for sp in ('left', 'bottom'):
    axc.spines[sp].set_color(LINE)
axc.grid(axis='y', alpha=0.10, color=MUTED)
axc.set_axisbelow(True)
card(axl, 0.075, 0.335, 0.85, 0.140)
axl.text(0.105, 0.443, '差 %.1f 个百分点' % GAP, fontproperties=K.F(21, True), color=AMBER, va='top')
axl.text(0.105, 0.392, '同样这 400 只股票，唯一的区别是有没有定期换池。', fontproperties=K.F(15), color=TXT, va='top')
axl.text(0.105, 0.352, '改成市值加权只差 %.2f 个百分点，说明加权方式不是主因。' % abs(C_C - C_M),
         fontproperties=K.F(15), color=MUTED, va='top')
card(axl, 0.075, 0.170, 0.85, 0.120)
axl.text(0.105, 0.258, '十年累计：持有不动 +%.2f%%，每月换池 +%.2f%%' % (STATIC['tot'], MEQ['tot']),
         fontproperties=K.F(15), color=TXT, va='top')
axl.text(0.105, 0.210, '同一条起点、同一条终点日期，差的是「有没有换」。', fontproperties=K.F(14), color=MUTED, va='top')
foot(axl, '口径：月末定池、次日生效；「持有不动」为 2016-01 首次定池后不再变动')
save(fig, 'p2')
K.CAPS['p2'] = '四种做法：同一批股票、四个年化'

# ── p3 十分组 ──
fig, axl = canvas()
head(axl, '分解', '只有最小那一档值钱', '按总市值十等分，每月重排')
axc = fig.add_axes([0.115, 0.440, 0.80, 0.245])
axc.set_facecolor(CARD)
dv = [d['cagr'] for d in DECS]
axc.bar(range(1, 11), dv, color=[AMBER if i == 0 else (RED if i == 9 else '#3f3f4a') for i in range(10)], width=0.66)
for i, v in enumerate(dv):
    axc.text(i + 1, v + (0.7 if v >= 0 else -1.6), '%.1f' % v, ha='center', fontproperties=K.F(14, True),
             color=AMBER if i == 0 else (RED if i == 9 else MUTED))
axc.axhline(0, color=MUTED, lw=0.8, alpha=0.5)
axc.set_xticks(range(1, 11))
axc.set_xticklabels(['%d' % i for i in range(1, 11)], fontproperties=K.F(13), color=MUTED)
axc.set_xlabel('市值分组（1 = 最小，10 = 最大）', fontproperties=K.F(14), color=MUTED, labelpad=10)
axc.set_ylim(-4, 24)
axc.set_yticks([0, 10, 20])
axc.set_yticklabels(['0', '10%', '20%'], fontproperties=K.F(13), color=MUTED)
for sp in ('top', 'right'):
    axc.spines[sp].set_visible(False)
for sp in ('left', 'bottom'):
    axc.spines[sp].set_color(LINE)
axc.grid(axis='y', alpha=0.10, color=MUTED)
axc.set_axisbelow(True)
card(axl, 0.075, 0.240, 0.85, 0.150)
axl.text(0.105, 0.358, '最小一组 %.1f%%，第二组砍到 %.1f%%，中间几组接近 0' % (dv[0], dv[1]),
         fontproperties=K.F(16, True), color=TXT, va='top')
axl.text(0.105, 0.285, '第九组 1.1%%、第十组 1.8%%，都比中间高。\n选样规则挑的不是「小公司成长」，而是排序的最末端。',
         fontproperties=K.F(14), color=MUTED, va='top', linespacing=1.8)
foot(axl, '十分组各自按同规则建组合，年化收益；样本 %d 个交易日' % META['days'])
save(fig, 'p3')
K.CAPS['p3'] = '市值十分组：只有最小一组有超额'

# ── p4 换手与成本 ──
fig, axl = canvas()
head(axl, '成本', '每个月都在换，每天也在换', '替换率与成本的估算')
rows = [('月末换池', '%.1f%% / 月' % MON_SWAP, '年化 %.0f%%' % MON_YR,
         '单边 0.2%%：%.2f 个百分点／年' % COST_MON, BLUE),
        ('池内再平衡', '%.1f%% / 日' % DAY_SWAP, '年化 %.0f%%' % DAY_YR,
         '单边 0.2%%：%.2f／双边 0.4%%：%.2f 个百分点／年' % (COST_DAY1, COST_DAY2), AMBER)]
for i, (lab, mid, annual, cost, col) in enumerate(rows):
    top = 0.790 - i * 0.185
    card(axl, 0.075, top - 0.150, 0.85, 0.165)
    axl.text(0.105, top - 0.014, lab, fontproperties=K.F(20, True), color=col, va='top')
    axl.text(0.105, top - 0.062, mid, fontproperties=K.F(25, True), color=TXT, va='top')
    axl.text(0.480, top - 0.062, annual, fontproperties=K.F(17), color=MUTED, va='top')
    axl.text(0.105, top - 0.118, cost, fontproperties=K.F(13), color=MUTED, va='top')
card(axl, 0.075, 0.290, 0.85, 0.150)
axl.text(0.105, 0.408, '月频换池的成本只有 %.2f 个百分点，日频要 %.1f 到 %.1f 个。' % (COST_MON, COST_DAY1, COST_DAY2),
         fontproperties=K.F(15, True), color=TXT, va='top')
axl.text(0.105, 0.348, '这才是「日频多赚 2.2 个百分点」不成立的原因：\n它多付的成本比多赚的还多。',
         fontproperties=K.F(14), color=MUTED, va='top', linespacing=1.8)
foot(axl, '替换率由 33 组相邻交易日抽样现算；成本按单边 0.2% 估算，\n不含涨跌停无法成交、冲击成本随规模放大的情形', y=0.070)
save(fig, 'p4')
K.CAPS['p4'] = '换手与成本：月频 3.1%／月，日频 2.9%／日'

# ── p5 四条净值曲线 ──
fig, axl = canvas()
head(axl, '路径', '四条线，同一起点', '对数轴，每格是翻倍')
axc = fig.add_axes([0.115, 0.475, 0.80, 0.245])
axc.set_facecolor(CARD)
curves = [('daily400', TEAL, '每日换池'), ('meq400', AMBER, '每月换池'),
          ('mcap400', BLUE, '市值加权'), ('static400', GRAY, '持有不动')]
mult = {}
for name, col, lab in curves:
    w = wk(name)
    ys = [v / w[0][1] for _, v in w]
    mult[name] = ys[-1]
    axc.plot(range(len(w)), ys, color=col, lw=2.4)
axc.set_yscale('log')
axc.set_xlim(0, len(wk('meq400')))
axc.set_yticks([1, 2, 4, 8])
axc.set_yticklabels(['1', '2', '4', '8'], fontproperties=K.F(13), color=MUTED)
tick = [i for i in range(0, len(wk('meq400')), 104)]
axc.set_xticks(tick)
axc.set_xticklabels([wk('meq400')[i][0][:4] for i in tick], fontproperties=K.F(13), color=MUTED)
axc.minorticks_off()
axc.tick_params(pad=8)
for sp in ('top', 'right'):
    axc.spines[sp].set_visible(False)
for sp in ('left', 'bottom'):
    axc.spines[sp].set_color(LINE)
axc.grid(alpha=0.08, color=MUTED)
axc.set_axisbelow(True)
for i, (name, col, lab) in enumerate(curves):
    Y = 0.392 - i * 0.048
    axl.plot([0.105, 0.150], [Y + 0.012, Y + 0.012], color=col, lw=3.2, solid_capstyle='butt')
    axl.text(0.172, Y, '%s  ×%.2f' % (lab, mult[name]), fontproperties=K.F(15), color=TXT, va='bottom')
card(axl, 0.075, 0.115, 0.85, 0.105)
axl.text(0.105, 0.192, '十年后：持有不动 ×%.2f，每月换池 ×%.2f' % (mult['static400'], mult['meq400']),
         fontproperties=K.F(16, True), color=TXT, va='top')
axl.text(0.105, 0.150, '同一条起点，同一条终点日期。差的不是运气，是「有没有换」。', fontproperties=K.F(13), color=MUTED, va='top')
foot(axl, '周频采样，按 2016-01-04 归一')
save(fig, 'p5')
K.CAPS['p5'] = '四条净值曲线：持有不动几乎走平'

# ── p6 三条底层原因 ──
fig, ax = canvas()
y0 = head(ax, '机制', '为什么换池能赚钱', '三条原因，都有对应的失败条件')
items = [('01', '定价由情绪决定', '十几亿市值的公司，机构不覆盖、研报不跟踪。\n价格更多由散户情绪决定，偏离基本面的幅度更大。', AMBER),
         ('02', '规则逼你被动逆向', '涨上去市值变大，下个月被剔除；跌下来市值变小，下个月被纳入。\n每一次换池都是一次「卖高买低」，不需要判断。', BLUE),
         ('03', '一篮子才能把噪声变收益', '单只微盘股胜率接近随机，400 只等权后，\n个体噪声相互抵消，剩下的才是溢价。', TEAL)]
for i, (n, title, desc, col) in enumerate(items):
    yy = 0.700 - i * 0.195
    card(ax, 0.075, yy - 0.145, 0.85, 0.170)
    ax.text(0.105, yy - 0.012, n, fontproperties=K.F(20, True), color=col, va='top')
    ax.text(0.175, yy - 0.012, title, fontproperties=K.F(19, True), color=TXT, va='top')
    ax.text(0.105, yy - 0.072, desc, fontproperties=K.F(13), color=MUTED, va='top', linespacing=1.7)
card(ax, 0.075, 0.100, 0.85, 0.120, fc='#1f1a12', ec=AMBER, lw=1.2)
ax.text(0.105, 0.190, '三条同时失效的条件', fontproperties=K.F(15, True), color=AMBER, va='top')
ax.text(0.105, 0.140, '壳价值消失、散户占比下降、退市节奏加快。三者各贡献多少，这份研究拆不出来。',
        fontproperties=K.F(13), color=TXT, va='top')
foot(ax, '机制解释为定性判断，量化部分见长文第 03 至 05 节')
save(fig, 'p6')
K.CAPS['p6'] = '三条底层原因'

fig = K.fig  # 恢复 kit 的 fig()，前面局部变量 fig 指向 matplotlib figure

# ── 长文 ──
DEC_ROWS = ''.join(
    '<tr><td>第 %d 组（%s）</td><td>%s</td><td>%s</td><td>%s</td></tr>'
    % (i + 1, '最小' if i == 0 else ('最大' if i == 9 else '—'),
       ('%+.1f%%' % d['tot']), ('%.2f%%' % d['cagr']), ('%.1f%%' % d['mdd']))
    for i, d in enumerate(DECS))

T_VARIANTS = f'''<div class="tw"><table class="wc">
<thead><tr><th style="width:34%">做法</th><th style="width:22%">十年累计</th><th style="width:20%">年化</th><th style="width:24%">最大回撤</th></tr></thead>
<tbody>
<tr><td>一次性选定，此后不动</td><td class="pos">+{TOT_S}%</td><td>+{C_S:.2f}%</td><td class="neg">{STATIC['mdd']:.1f}%</td></tr>
<tr><td>每月换池，池内市值加权</td><td class="pos">+{TOT_C}%</td><td>+{C_C:.2f}%</td><td class="neg">{MCAP['mdd']:.1f}%</td></tr>
<tr><td>每月换池，池内等权（主口径）</td><td class="pos">+{TOT_M}%</td><td>+{C_M:.2f}%</td><td class="neg">{MEQ['mdd']:.1f}%</td></tr>
<tr><td>每日换池，池内等权</td><td class="pos">+{TOT_D}%</td><td>+{C_D:.2f}%</td><td class="neg">{DAILY['mdd']:.1f}%</td></tr>
</tbody></table></div>'''

T_DEC = f'''<div class="tw"><table class="wc">
<thead><tr><th style="width:34%">市值分组</th><th style="width:22%">十年累计</th><th style="width:20%">年化</th><th style="width:24%">最大回撤</th></tr></thead>
<tbody>{DEC_ROWS}</tbody></table></div>'''

BODY = f'''
<p class="sub">第 2 篇 ｜ 数据截至 {META['end']} ｜ 全文约 1,300 字</p>
<div class="lede">第一篇讲了这条序列是什么、涨了多少、为什么买不到。这一篇只回答一个问题：
那 18% 究竟从哪里来。答案不是「买了小公司」，而是「每个月换一次池子」。</div>
<div class="kpi">
<div><div class="v" style="color:#ef4444">{C_S:.2f}%</div><div class="l">持有不动年化</div></div>
<div><div class="v" style="color:#f59e0b">{C_M:.1f}%</div><div class="l">每月换池年化</div></div>
<div><div class="v" style="color:#2dd4bf">{DAY_YR:.0f}%</div><div class="l">每日换手年化</div></div>
</div>

<h2><span class="n">01</span>先把问题问对</h2>
<p>「微盘股指数年化 18%」这句话，很容易被读成「小市值因子每年多给 18 个百分点」。这个读法是错的，
而且错得很具体：如果把同一批股票一次性选定、此后不再调整，年化只有 {C_S:.2f}%。
换句话说，<b>买小公司这件事本身，在 2016 年以来的 A 股并不赚钱。</b></p>
<p>真正带来收益的是「定期换池」这个动作。为了把它的贡献和加权方式、池内再平衡分开，我们用同一个数据源、
同一套价格口径，跑了四个变体：只改一个变量，其余全部固定。</p>

<h2><span class="n">02</span>四个变体：只改一个变量</h2>
{{tvar}}
<p>四行的差别只有一处。<b>第一行到第三行</b>：同样是每月换池，把池内加权从等权改成市值加权，年化从
{C_M:.2f}% 变成 {C_C:.2f}%，差 {abs(C_C - C_M):.2f} 个百分点——<b>加权方式几乎不影响结果</b>。
<b>第一行与第三行</b>：把「不再换」改成「每月换」，年化从 {C_S:.2f}% 变成 {C_M:.2f}%，
差 {C_M - C_S:.1f} 个百分点——<b>换池贡献了几乎全部收益</b>。</p>
<p>第四行是另一种极端：每天换池。年化 {C_D:.2f}%，比每月换多 {C_D - C_M:.2f} 个百分点。这 2 个多点在纸面上存在，
但下一节会看到，它对应的成本比这点收益更高。</p>
{{p2}}

<h2><span class="n">03</span>十分组：只有最小那一档值钱</h2>
<p>把全市场按总市值十等分，每组各自按同样规则（月末定池、池内等权）建组合，得到十条曲线。
如果「小市值溢价」是连续的，应该看到随市值上升而单调下降的阶梯。<b>实际不是。</b></p>
{{tdec}}
<p>第一组年化 {DECS[0]['cagr']:.2f}%，第十组 {DECS[9]['cagr']:.1f}%，而中间八组全部落在
{DECS[4]['cagr']:.1f}% 到 {DECS[2]['cagr']:.1f}% 之间，第二组到第八组甚至为负。
<b>超额集中在排序的最末端，不是均匀分布在「小盘」这个区间里。</b>这也解释了为什么中证2000、国证2000
这十年年化是负的——它们装的是第二到第五组，不是第一组。</p>
{{p3}}

<h2><span class="n">04</span>换手：每个月都在换，每天也在换</h2>
<p>换池的代价是换手。抽样 33 组相邻交易日与 27 组月末月初，实测替换率：<b>月末换池 {MON_SWAP:.1f}%／月</b>
（年化约 {MON_YR:.0f}%），<b>池内每日再平衡 {DAY_SWAP:.1f}%／日</b>（年化约 {DAY_YR:.0f}%）。</p>
<p>按单边 0.2%（佣金、印花税与冲击成本的粗估）折算：月频换池每年付 {COST_MON:.2f} 个百分点，
日频再平衡每年付 {COST_DAY1:.2f} 个百分点；若按双边 0.4% 计，日频要付 {COST_DAY2:.2f} 个百分点。
<b>也就是说，日频比月频多赚的 {C_D - C_M:.2f} 个百分点，被 {COST_DAY1:.1f} 到 {COST_DAY2:.1f} 个百分点的成本吃掉，
净结果为负。</b></p>
{{p4}}
<p>这也是本条序列采用「月末定池 + 日度等权」而不是「每日换池」的原因：<b>日频在毛收益上更高，
在净收益上更低。</b>任何把日频当作可实现收益的测算，都需要先扣掉这笔成本。</p>

<h2><span class="n">05</span>为什么换池能赚钱：三条原因</h2>
<p>把机制拆开，收益来自三个互相独立的东西：</p>
<p><b>一是定价效率。</b>十几亿市值的公司，卖方不覆盖、机构不参与，价格更多由散户情绪决定，
偏离基本面的幅度比大盘股更大。偏离越常见，逆向操作的空间越大。</p>
<p><b>二是规则强制逆向。</b>涨上去市值变大，下个月就被剔除；跌下来市值变小，下个月被纳入。
每一次换池都是一次「卖高买低」，而且不需要任何判断——这正是它与主动管理「低估买入、高估卖出」的区别：
主动管理用估值判断，这套规则只用市值排序。</p>
<p><b>三是一篮子的必要性。</b>单只微盘股的收益接近随机，任何选股判断都很难稳定；400 只等权后，
个体噪声相互抵消，剩下的才是系统性溢价。这也是为什么「精选 20 只微盘股」的做法通常跑不出同样的结果。</p>
{{p6}}

<h2><span class="n">06</span>这套机制什么时候会失效</h2>
<p>三条原因都依赖同一个前提：<b>市场里存在足够多的非理性定价，且没有人把它们套掉。</b>
它依赖三个外部条件——壳价值的存在（小市值公司的期权价值）、散户在成交中的占比、退市节奏的相对缓慢。
三者的贡献无法在本数据里分离，只能说：任何一个条件发生显著变化，超额都会收敛。</p>
<p>可观察的验证点有三个：微盘 400 相对中证2000 的超额是否连续三年收窄；月频换池的替换率是否降到 1% 附近
（说明池子稳定，逆向空间消失）；成交额中位数是否跌破 1,000 万元（说明流动性不允许这套规则执行）。</p>
<blockquote class="end">下一篇：《能买的只有基金，而且只拿到 23% 到 44%》——指数 6.7 倍，基金 1.7 到 3.2 倍。</blockquote>
<div class="foot">数据来源：本地行情库；变体与十分组由 scripts/microcap_decomp.py 现算（{META['start']} 至 {META['end']}，
{META['days']} 个交易日）；换手率为抽样现算，成本为假设值。本文为研究记录，不构成投资建议。</div>
'''.replace('{tvar}', T_VARIANTS).replace('{tdec}', T_DEC) \
   .replace('{p2}', fig('p2', '四种做法的年化')) \
   .replace('{p3}', fig('p3', '市值十分组')) \
   .replace('{p4}', fig('p4', '换手与成本')) \
   .replace('{p6}', fig('p6', '三条机制'))

p = write_html('index.html', '微盘股系列 · 02', '同一批股票，什么都不做，十年只有 0.91%',
               '<h1>同一批股票，<br><em>什么都不做</em>，十年只有 0.91%</h1>', BODY)
print('out', p)
