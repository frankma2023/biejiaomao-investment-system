# -*- coding: utf-8 -*-
"""小红书笔记 01 ——《十年年化 18%，但你买不到》
生成 6 张 3:4 卡片（PNG+SVG，240 dpi）+ 两个版本的长文页：
  index.html        说人话（humanizer-zh 处理后）
  index_before.html 处理前（原始文案）
"""
import os
import sqlite3

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch

ROOT = r'D:\hanako\investment-system'
DB = os.path.join(ROOT, 'data', 'lixinger.db')
OUT = os.path.join(ROOT, 'docs', 'article', '微盘股笔记', '微盘笔记01_十年18%但你买不到')
IMG = os.path.join(OUT, 'images')
os.makedirs(IMG, exist_ok=True)

DPI = 240
BG = '#0e0e12'
CARD = '#1b1b21'
LINE = '#2a2a33'
TXT = '#e8e8ea'
MUTED = '#8b8b90'
AMBER = '#f59e0b'
RED = '#ef4444'
GREEN = '#10b981'
BLUE = '#539BF5'
TEAL = '#2dd4bf'
PURPLE = '#a78bfa'

matplotlib.rcParams['axes.unicode_minus'] = False


def F(size, bold=False):
    return FontProperties(fname=r'C:\Windows\Fonts\msyhbd.ttc' if bold else r'C:\Windows\Fonts\msyh.ttc', size=size)


def save(fig, name):
    fig.savefig(os.path.join(IMG, name + '.png'), dpi=DPI, facecolor=BG)
    fig.savefig(os.path.join(IMG, name + '.svg'), facecolor=BG)
    plt.close(fig)
    print('  %s ok' % name)


def canvas(w=10.8, h=14.4):
    fig = plt.figure(figsize=(w, h), dpi=100, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis('off')
    ax.set_facecolor(BG)
    return fig, ax


def card(ax, x, y, w, h, fc=CARD, ec='none', lw=0):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.012',
                                facecolor=fc, edgecolor=ec, linewidth=lw))


def head(ax, kicker, title, sub=''):
    ax.text(0.075, 0.952, kicker, fontproperties=F(20, True), color=AMBER, va='top')
    ax.text(0.075, 0.912, title, fontproperties=F(42, True), color=TXT, va='top', linespacing=1.35)
    n = title.count('\n') + 1
    y = 0.912 - 0.056 * n
    if sub:
        ax.text(0.075, y, sub, fontproperties=F(19), color=MUTED, va='top', linespacing=1.5)
    return y - 0.030 - (0.032 * (sub.count('\n') + 1) if sub else 0)


def foot(ax, text, y=0.035):
    ax.text(0.075, y, text, fontproperties=F(13), color='#6b7280', va='bottom', linespacing=1.6)


# ── 数据 ──
con = sqlite3.connect('file:%s?mode=ro' % DB.replace('\\', '/'), uri=True)


def series(sql, args=()):
    return [(r[0], r[1]) for r in con.execute(sql, args)]


m400 = series("SELECT date, point FROM microcap_index_daily WHERE index_type='400' ORDER BY date")
m100 = series("SELECT date, point FROM microcap_index_daily WHERE index_type='100' ORDER BY date")
hs300 = series("SELECT date, close FROM index_full_return_daily WHERE stock_code='000300' ORDER BY date")
div = series("SELECT date, close FROM index_full_return_daily WHERE stock_code='000922' ORDER BY date")

LAST = m400[-1][0]
PEAK_D, PEAK_V = max(m400, key=lambda x: x[1])
P400 = m400[-1][1]
DD400 = P400 / PEAK_V - 1


def norm(s, start='2016-01-04'):
    v = [(d, x) for d, x in s if d >= start]
    if not v:
        return []
    b = v[0][1]
    return [(d, x / b * 1000) for d, x in v]


N400, N100, N300, NDIV = norm(m400), norm(m100), norm(hs300), norm(div)


def yearly(rows):
    by = {}
    for d, v in rows:
        by.setdefault(d[:4], []).append(v)
    out, prev = {}, None
    for y in sorted(by):
        b = by[y][0] if prev is None else prev
        out[y] = (by[y][-1] / b - 1) * 100
        prev = by[y][-1]
    return out


Y400, Y300 = yearly(m400), yearly(hs300)


# ── p1 封面 ──
fig, ax = canvas()
ax.add_patch(FancyBboxPatch((0.075, 0.918), 0.30, 0.048, boxstyle='round,pad=0.008',
                            facecolor='#2a2a32', edgecolor='none'))
ax.text(0.225, 0.942, '微盘股系列 · 第 1 篇', fontproperties=F(19, True), color=AMBER, ha='center', va='center')
ax.text(0.075, 0.855, '十年 6.4 倍', fontproperties=F(74, True), color=TXT, va='top')
ax.text(0.075, 0.775, '但你买不到', fontproperties=F(74, True), color=AMBER, va='top')
ax.text(0.075, 0.700, '市值最小的 400 只股票，月末换一次池，等权买入', fontproperties=F(20), color=MUTED, va='top')
ax.text(0.075, 0.665, '2016-01-04 ~ %s' % LAST, fontproperties=F(16), color='#5b5b62', va='top')

for i, (val, lab, col) in enumerate([('18.5%', '十年年化', AMBER), ('−48.6%', '最大回撤', RED), ('144%', '年换手', TEAL)]):
    x = 0.075 + i * 0.295
    card(ax, x, 0.470, 0.265, 0.150)
    ax.text(x + 0.020, 0.585, val, fontproperties=F(38, True), color=col, va='top')
    ax.text(x + 0.020, 0.500, lab, fontproperties=F(15), color=MUTED, va='top')

card(ax, 0.075, 0.300, 0.85, 0.140)
ax.text(0.100, 0.405, '这一篇讲四件事', fontproperties=F(17, True), color=AMBER, va='top')
ax.text(0.100, 0.360, '这个指数是什么、十年赚了多少  ·  编制规则怎么定的  ·  为什么没有一个产品能买到它',
        fontproperties=F(16), color=TXT, va='top')

ax.text(0.075, 0.245, '数据自建：A 股全市场按总市值最小 400 只，月末定池，日度等权',
        fontproperties=F(14), color=MUTED, va='top')
foot(ax, '仅供研究，不构成投资建议。指数不可直接交易。')
save(fig, 'p1')


# ── p2 净值曲线 ──
fig, ax = canvas()
y0 = head(ax, '十年', '四条线放在一起', '对数轴，起点都归一成 1000')
ca = fig.add_axes([0.095, 0.420, 0.80, 0.300], facecolor=CARD)
sets = [('微盘100', N100, PURPLE), ('微盘400', N400, AMBER), ('中证红利', NDIV, BLUE), ('沪深300', N300, '#6b7280')]
for name, s, col in sets:
    if not s:
        continue
    xs = list(range(len(s)))
    ys = [v for _, v in s]
    ca.plot(xs, ys, color=col, lw=2.6 if name == '微盘400' else 2.0, label=name, solid_capstyle='round')
    ca.annotate('%s ×%.1f' % (name, ys[-1] / 1000), xy=(xs[-1], ys[-1]), xytext=(6, 0),
                textcoords='offset points', fontproperties=F(13, True), color=col, va='center')
ca.set_yscale('log')
ca.minorticks_off()
ca.set_yticks([500, 1000, 2000, 4000, 8000, 16000])
ca.set_yticklabels(['500', '1000', '2000', '4000', '8000', '16000'], fontproperties=F(11), color=MUTED)
n = len(N400)
ticks = [i for i in range(0, n, 250)]
ca.set_xticks(ticks)
ca.set_xticklabels([N400[i][0][:4] for i in ticks], fontproperties=F(11), color=MUTED)
ca.set_xlim(0, n + 210)
ca.grid(alpha=0.08, color='#ffffff')
for sp in ca.spines.values():
    sp.set_color(LINE)
ca.axhline(1000, color='#3a3a44', lw=1, ls=':')
ax.text(0.075, 0.393, '十年里，微盘 400 变成 %.1f 倍，沪深300 变成 %.1f 倍' % (N400[-1][1] / 1000, N300[-1][1] / 1000),
         fontproperties=F(17, True), color=TXT, va='top')
ax.text(0.075, 0.363, '注意纵轴是对数：每格都是翻倍，看起来平的地方其实也在涨', fontproperties=F(14), color=MUTED, va='top')
card(ax, 0.075, 0.205, 0.85, 0.120)
ax.text(0.100, 0.303, '同一个十年，差距有多大', fontproperties=F(15, True), color=AMBER, va='top')
ax.text(0.100, 0.257, '微盘 100  +1,045%   微盘 400  +541%   中证红利  +120%   沪深300  +52%',
        fontproperties=F(15), color=TXT, va='top')
ax.text(0.100, 0.221, '年化：25.0%  /  18.5%  /  7.5%  /  3.9%', fontproperties=F(14), color=MUTED, va='top')
foot(ax, '全收益口径（含分红再投）。微盘为自建序列，非交易所发布指数。')
save(fig, 'p2')


# ── p3 年度柱 ──
fig, ax = canvas()
y0 = head(ax, '逐年', '它不是一个稳定的东西', '有的年翻倍，有的年腰斩')
ca = fig.add_axes([0.10, 0.420, 0.79, 0.305], facecolor=CARD)
yrs = sorted(Y400)
xs = list(range(len(yrs)))
w = 0.36
for i, y in enumerate(yrs):
    a = Y400.get(y, 0)
    b = Y300.get(y, 0)
    ca.bar(i - w / 2, a, w, color=AMBER if a >= 0 else '#b45309')
    ca.bar(i + w / 2, b, w, color='#4b5563' if b >= 0 else '#374151')
    if abs(a) >= 8:
        ca.text(i - w / 2, a + (3.0 if a >= 0 else -3.0), '%.0f' % a, ha='center',
                va='bottom' if a >= 0 else 'top', fontproperties=F(11), color=AMBER)
ca.axhline(0, color='#4b5563', lw=1)
ca.set_xticks(xs)
ca.set_xticklabels([y[2:] for y in yrs], fontproperties=F(12), color=MUTED)
ca.set_ylim(-35, 95)
ca.set_yticks([-30, 0, 30, 60, 90])
ca.set_yticklabels(['−30%', '0', '+30%', '+60%', '+90%'], fontproperties=F(11), color=MUTED)
ca.grid(axis='y', alpha=0.08, color='#ffffff')
for sp in ca.spines.values():
    sp.set_color(LINE)
ax.text(0.075, 0.393, '琥珀 = 微盘 400，灰 = 沪深300', fontproperties=F(14), color=MUTED, va='top')
ax.text(0.075, 0.363, '2017 年 −23%，2024 年 1 月一个月跌 45%，2025 年又涨 80%', fontproperties=F(15), color=TXT, va='top')
card(ax, 0.075, 0.205, 0.85, 0.120)
ax.text(0.100, 0.303, '最反直觉的一条', fontproperties=F(15, True), color=AMBER, va='top')
ax.text(0.100, 0.260, '它涨最多的年份（2021 +50%、2023 +46%），沪深300 是跌的。',
        fontproperties=F(15), color=TXT, va='top')
ax.text(0.100, 0.222, '它跌最惨的年份（2017 −23%），沪深300 涨 23%。', fontproperties=F(15), color=TXT, va='top')
foot(ax, '年度收益按各年最后一个交易日与前一年最后一个交易日计算。')
save(fig, 'p3')


# ── p4 编制规则 ──
fig, ax = canvas()
y0 = head(ax, '编制规则', '五步，全是机械动作', '没有判断，没有主观')
steps = [
    ('1', '从全 A 股开始', '剔除北交所、B 股、上市不足 60 个自然日的新股'),
    ('2', '每个月最后一个交易日', '按当日总市值排序，取最小的 400 只（或 100 只）'),
    ('3', '下个月第一个交易日换池', '不设缓冲，不设停留期，掉出前 400 就卖出'),
    ('4', '等权买入', '每只 1/400，不用市值加权（市值加权会拖累 0.8 个点）'),
    ('5', '每天再平衡', '当天涨多了就减回等权，跌多了就补回来'),
]
yy = 0.790
for num, t, d in steps:
    card(ax, 0.075, yy - 0.098, 0.85, 0.098)
    ax.add_patch(plt.Circle((0.115, yy - 0.049), 0.021, color=AMBER, alpha=0.18))
    ax.text(0.115, yy - 0.049, num, fontproperties=F(17, True), color=AMBER, ha='center', va='center')
    ax.text(0.160, yy - 0.032, t, fontproperties=F(19, True), color=TXT, va='center')
    ax.text(0.160, yy - 0.072, d, fontproperties=F(14), color=MUTED, va='center')
    yy -= 0.116
ax.text(0.075, 0.115, '这就是「低估纳入、高估剔除」的全部含义：不是估值判断，是按市值排序。',
        fontproperties=F(15, True), color=AMBER, va='top')
foot(ax, '口径差异：本序列月末定池、日度等权；万得 868008 于 2025-01-02 上线，前身 8841431 为日频（见正文 03 节）')
save(fig, 'p4')


# ── p5 为什么买不到 ──
fig, ax = canvas()
y0 = head(ax, '现实', '三个东西，名字像但它不是', '这就是为什么你搜不到代码')
rows = [
    ('万得微盘股 868008', '唯一的真微盘', 'Wind 终端内部指数，没有 ETF、没有场外基金，取不到数据', RED),
    ('中证2000 932000', '名字最接近', '是「小盘」不是「微盘」，十年年化 −1.2%，有 ETF 但不是这个策略', '#f59e0b'),
    ('本报告的自建序列', '能算不能买', '由历史数据回算出来的模拟线，任何人都无法按它下单', '#6b7280'),
]
yy = 0.780
for name, tag, desc, col in rows:
    card(ax, 0.075, yy - 0.132, 0.85, 0.132)
    ax.text(0.100, yy - 0.030, name, fontproperties=F(20, True), color=TXT, va='top')
    ax.text(0.100, yy - 0.066, tag, fontproperties=F(13, True), color=col, va='top')
    ax.text(0.100, yy - 0.098, desc, fontproperties=F(13), color=MUTED, va='top', wrap=True)
    yy -= 0.152
card(ax, 0.075, 0.185, 0.85, 0.150, fc='#241a1a')
ax.text(0.100, 0.307, '一个数字', fontproperties=F(15, True), color=RED, va='top')
ax.text(0.100, 0.267, '中证2000 十年年化 −1.2%', fontproperties=F(24, True), color=RED, va='top')
ax.text(0.100, 0.217, '同样叫「小票」，一个是 −1%，一个是 +18%。差的是选样规则，不是运气。',
        fontproperties=F(13), color=TXT, va='top')
foot(ax, '「能不能买到」决定这份收益和研究结论之间隔着多远，第 3 篇会算这笔折扣。')
save(fig, 'p5')


# ── p6 风险与三个条件 ──
fig, ax = canvas()
y0 = head(ax, '代价', '它跌起来是什么样', '两次 −45% 级回撤，最快的一次只用 35 个交易日')
card(ax, 0.075, 0.640, 0.85, 0.130)
ax.text(0.100, 0.742, '2018-10-18  最大回撤 −48.6%', fontproperties=F(22, True), color=RED, va='top')
ax.text(0.100, 0.694, '从 2016-11 的高点跌到 2018-10，用了 694 个交易日；收复用了 630 个交易日',
        fontproperties=F(14), color=MUTED, va='top')
card(ax, 0.075, 0.500, 0.85, 0.130)
ax.text(0.100, 0.602, '2024-02-07  一个月 −45.4%', fontproperties=F(22, True), color=RED, va='top')
ax.text(0.100, 0.554, '2024-01-03 起 35 个交易日跌掉 45%，是流动性踩踏，不是基本面',
        fontproperties=F(14), color=MUTED, va='top')
card(ax, 0.075, 0.330, 0.85, 0.155)
ax.text(0.100, 0.455, '它靠三个外部条件吃饭', fontproperties=F(16, True), color=AMBER, va='top')
ax.text(0.100, 0.415, '壳价值还在  ·  散户成交占比高  ·  退市节奏不快', fontproperties=F(15), color=TXT, va='top')
ax.text(0.100, 0.372, '任何一个条件明显改变，超额就会收敛。三个条件各自贡献多少，本报告无法拆分。',
        fontproperties=F(13), color=MUTED, va='top')
ax.text(0.075, 0.270, '现在的位置', fontproperties=F(16, True), color=TXT, va='top')
ax.text(0.075, 0.228, '6,674.5 点，距 5 月 11 日高点 %s 点回撤 23.2%%' % ('{:,}'.format(int(PEAK_V))),
        fontproperties=F(16), color=TXT, va='top')
ax.text(0.075, 0.190, '这个回撤放在十年里，属于第 20 百分位（越靠近 0 越接近高点）',
        fontproperties=F(14), color=MUTED, va='top')
foot(ax, '回撤为锚定口径：波段高点不被突破就不换高。数据截至 %s。' % LAST)
save(fig, 'p6')


# ── 长文 ──
CSS = """
:root{--bg:#0e0e12;--card:#1b1b21;--line:#2a2a33;--amber:#f59e0b;--risk:#ef4444;--good:#10b981;--blue:#539BF5;--txt:#e8e8ea;--muted:#8b8b90}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);font:16px/1.85 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:680px;margin:0 auto;padding:28px 20px 60px}
.tag{display:inline-block;padding:4px 12px;border-radius:999px;background:#2a2a32;color:var(--amber);font-size:13px;font-weight:700;letter-spacing:.04em}
h1{font-size:30px;line-height:1.35;margin:16px 0 10px;letter-spacing:-.01em}
h1 em{font-style:normal;color:var(--amber)}
.sub{color:var(--muted);font-size:14px;margin:0 0 26px}
h2{font-size:21px;margin:44px 0 14px;padding-top:18px;border-top:1px solid var(--line)}
h2 .n{color:var(--amber);font-size:15px;margin-right:8px;letter-spacing:.08em}
p{margin:0 0 14px;color:#d6d6da}
.lede{border-left:3px solid var(--amber);background:rgba(245,158,11,.06);padding:14px 16px;border-radius:0 8px 8px 0;margin:0 0 20px;color:#f0e6d2}
.kpi{display:flex;gap:10px;margin:18px 0 24px}
.kpi div{flex:1;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi .v{font-size:24px;font-weight:800;line-height:1.2}
.kpi .l{font-size:12px;color:var(--muted);margin-top:4px}
figure{margin:22px 0}
figure img{width:100%;border-radius:12px;border:1px solid var(--line);display:block}
figcaption{font-size:13px;color:var(--muted);margin-top:8px;text-align:center}
.tw{overflow-x:auto;margin:18px 0}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{padding:9px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left;white-space:normal}
table.wc{font-size:12.5px}
table.wc td{text-align:left;white-space:normal;vertical-align:top;line-height:1.7}
th{color:var(--muted);font-weight:600;font-size:13px}
td.pos{color:var(--good)}td.neg{color:var(--risk)}
blockquote.warn{border-left:3px solid var(--risk);background:rgba(239,68,68,.07);margin:20px 0;padding:14px 16px;border-radius:0 8px 8px 0;font-size:14px;color:#f3d7d7}
blockquote.end{border-left:3px solid var(--good);background:rgba(16,185,129,.07);margin:24px 0 0;padding:14px 16px;border-radius:0 8px 8px 0;font-size:14px;color:#d7f0e4}
.foot{margin-top:40px;padding-top:18px;border-top:1px solid var(--line);font-size:12px;color:#6b7280;line-height:1.7}
"""

FIG = {
    'p2': '四条线：微盘100、微盘400、中证红利、沪深300（对数轴，起点 1000）',
    'p3': '逐年收益：琥珀为微盘400，灰为沪深300',
    'p4': '编制规则五步：从全 A 股到日度再平衡',
    'p5': '三个「名字像但不是」的东西',
    'p6': '两次 −45% 级回撤与三个外部条件',
}


def fig(name, cap):
    return '<figure><img src="images/%s.png" alt="%s"><figcaption>%s</figcaption></figure>' % (name, cap, FIG.get(name, cap))


KPI = """<div class="kpi"><div><div class="v" style="color:#f59e0b">18.5%</div><div class="l">十年年化</div></div>
<div><div class="v" style="color:#ef4444">−48.6%</div><div class="l">最大回撤</div></div>
<div><div class="v" style="color:#2dd4bf">144%</div><div class="l">年换手</div></div></div>"""

T_DUAL = """<p class="sub">上表的「十年累计 / 年化」与实际站点序列同源：月末定池，池内<b>每日</b>调回等权。
若改成「月内权重随涨跌漂移、只在换池时调回等权」（更接近真实持有），微盘 400 是 +516%、年化 18.1%，
比上表少 0.4 个百分点；研究报告采用后一个口径，所以那边写 +515.7%。两个数都来自同一条规则，只是再平衡假设不同。</p>"""

T_PERF = """<div class="tw"><table>
<thead><tr><th>指数</th><th>十年累计</th><th>年化</th><th>最大回撤</th><th>夏普</th></tr></thead>
<tbody>
<tr><td>微盘100（自建）</td><td class="pos">+1,045%</td><td class="pos">25.0%</td><td class="neg">−47.6%</td><td>0.87</td></tr>
<tr><td>微盘400（自建）</td><td class="pos">+541%</td><td class="pos">18.5%</td><td class="neg">−48.6%</td><td>0.68</td></tr>
<tr><td>中证红利（全收益）</td><td class="pos">+120%</td><td class="pos">7.5%</td><td class="neg">−27.1%</td><td>0.43</td></tr>
<tr><td>沪深300（全收益）</td><td class="pos">+52%</td><td class="pos">3.9%</td><td class="neg">−41.6%</td><td>0.22</td></tr>
<tr><td>中证全指（全收益）</td><td class="pos">+17%</td><td class="pos">1.5%</td><td class="neg">−37.1%</td><td>0.10</td></tr>
<tr><td>中证2000（价格）</td><td class="neg">−11.8%</td><td class="neg">−1.1%</td><td class="neg">−56.5%</td><td>0.03</td></tr>
</tbody></table></div>"""

T_RULE = """<div class="tw"><table class="wc">
<thead><tr><th style="width:18%%">环节</th><th style="width:52%%">本站怎么定</th><th style="width:30%%">参数</th></tr></thead>
<tbody>
<tr><td>股票池</td><td>全部 A 股，剔除北交所、B 股、上市不足 60 个自然日的新股</td><td>前缀 0／3／6；上市 ≥ 60 天</td></tr>
<tr><td>市值怎么算</td><td>总股本 × 当日收盘价，用不复权价算市值</td><td>总股本取当日值</td></tr>
<tr><td>排序与取样</td><td>当月最后一个交易日按市值从小到大排，取最小的 400 只</td><td>N = 400（另一条 N = 100）</td></tr>
<tr><td>加权</td><td>等权，每只 1/400；不用市值加权</td><td>1/N</td></tr>
<tr><td>换池</td><td>下月第一个交易日整体生效，没有缓冲期</td><td>无缓冲带</td></tr>
<tr><td>再平衡</td><td>每日收盘把权重调回等权</td><td>每日</td></tr>
<tr><td>ST 与退市</td><td>不剔除历史 ST，也不剔退市整理股</td><td>避免前视</td></tr>
<tr><td>成本与税费</td><td>不扣。曲线是理论值，不是能拿到的收益</td><td>影响见第 06 节</td></tr>
</tbody></table></div>"""

T_WHY = """<div class="tw"><table class="wc">
<thead><tr><th>名字</th><th>它是什么</th><th>能不能买</th></tr></thead>
<tbody>
<tr><td>万得微盘股 868008</td><td>真正的微盘指数，等权；现行为 2025-01-02 上线的新序列，前身 8841431 为日频（见 03 节）</td><td class="neg">不能，Wind 终端内部指数，无载体</td></tr>
<tr><td>中证2000 932000</td><td>小盘指数，市值中位数比微盘高一截</td><td>能买 ETF，但十年年化 −1.2%</td></tr>
<tr><td>国证2000 399303</td><td>同样是小盘，不是微盘</td><td>能买，同样不是这套规则</td></tr>
<tr><td>本报告的自建序列</td><td>用历史数据回算出的模拟线</td><td class="neg">不能，任何人都无法按它下单</td></tr>
</tbody></table></div>"""

T_SMALL = """<div class="tw"><table class="wc">
<thead><tr><th style="width:23%">指数</th><th style="width:40%">怎么编的</th><th style="width:37%">和 868008 差在哪</th></tr></thead>
<tbody>
<tr><td><b>中证2000</b><br>932000</td>
<td>① 样本空间与中证全指相同；<br>② 先剔掉中证800 与中证1000 的成分，再剔掉日均总市值排名前 1500 的股票；<br>③ 剩下的按过去一年日均总市值从高到低取 2000 只；<br>④ 自由流通市值加权，第一大权重不足 0.5%、前十大不到 2.5%；<br>⑤ 每半年调一次（6 月、12 月第二个星期五的下一交易日），单次换样一般不超过 20%</td>
<td>数量 2000 对 400，覆盖的是沪深总市值 85%~95% 分位，不是最小的那一截；<br>加权是市值不是等权；<br>半年调一次且有缓冲区，不是每月全额换池</td></tr>
<tr><td><b>国证2000</b><br>399303</td>
<td>① 非 ST、*ST，科创与北交所上市满 1 年、其他满 6 个月；<br>② 先剔掉日均成交金额排名后 10% 的股票；<br>③ 按日均总市值排序，扣除前 1000 只后取前 2000 只；<br>④ 自由流通市值加权，前十大合计约 2.8%；<br>⑤ 每半年调整一次</td>
<td>同样 2000 只、市值加权、半年调仓；<br>它的下限是「市值第 1001 名」，868008 的下限是「全市场最小」，两条线在市值轴上不重叠</td></tr>
</tbody></table></div>"""

T_CMP = """<div class="tw"><table class="wc">
<thead><tr><th style="width:30%">区间</th><th style="width:18%">微盘400<br>（自建）</th><th style="width:18%">中证2000</th><th style="width:17%">国证2000</th><th style="width:17%">沪深300</th></tr></thead>
<tbody>
<tr><td>十年年化</td><td class="pos">+18.5%</td><td class="neg">−1.2%</td><td class="neg">−1.3%</td><td>+1.6%</td></tr>
<tr><td>最大回撤</td><td class="neg">−48.6%</td><td class="neg">−56.5%</td><td class="neg">−52.2%</td><td class="neg">−45.6%</td></tr>
<tr><td>2024 年 1 月至 2 月</td><td class="neg">−45.5%</td><td class="neg">−33.4%</td><td class="neg">−24.5%</td><td>−1.3%</td></tr>
<tr><td>2026 年 5 月至 11 月</td><td class="neg">−31.0%</td><td class="neg">−37.2%</td><td class="neg">−37.3%</td><td class="neg">−21.2%</td></tr>
</tbody></table></div>"""

T_WIND = """<div class="tw"><table class="wc">
<thead><tr><th style="width:14%%">口径<br>项目</th><th style="width:86%%">本站微盘 400 ／ 万得 868008 ／ 万得 868114</th></tr></thead>
<tbody>
<tr><td>样本空间</td><td><b>本站</b> 全部 A 股，剔除北交所、B 股、上市不足 60 天<br><b>868008</b> 沪深两市全部 A 股，剔除 ST、*ST、退市警示<br><b>868114</b> 未取得公开方案</td></tr>
<tr><td>成分数量</td><td><b>本站</b> 400 只（另有 100 只版本）<br><b>868008</b> 400 只<br><b>868114</b> 400 只</td></tr>
<tr><td>加权方式</td><td><b>本站</b> 等权，每只 1/400<br><b>868008</b> 等权<br><b>868114</b> 未取得公开方案</td></tr>
<tr><td>定池频率</td><td><b>本站</b> 每月最后一个交易日定池<br><b>868008</b> 官方公告未明写频率。可确证：2025-01-02 上线；前身 8841431 名为「日频等权」，2021 年每个交易日都发调样公告；多数二手一致记为 2025-01-02 起按月调仓（百度百科、私募排排网、南方基金、渐近投研、兴银基金）<br><b>868114</b> 半年度（2025-12-17、2026-06-15 公告，分别自 2025-12-31、2026-06-30 生效）</td></tr>
<tr><td>单次替换量</td><td><b>本站</b> 约 3.1%／月<br><b>868008</b> 未取得公开数据<br><b>868114</b> 约 50 只／次（2026-06 纳入 52、剔除 54）</td></tr>
<tr><td>池内再平衡</td><td><b>本站</b> 每日收盘调回等权<br><b>868008</b> 未取得公开说明<br><b>868114</b> 未取得公开说明</td></tr>
<tr><td>官方编制方案</td><td><b>本站</b> 本项目 scripts/build_microcap_index.py<br><b>868008</b> 编制方案<span class="neg">未公开</span>；发布公告已取得（2024-12-19）<br><b>868114</b> 公告公开，方案未公开</td></tr>
<tr><td>可否投资</td><td><b>本站</b> <span class="neg">不可</span><br><b>868008</b> <span class="neg">不可</span>，无跟踪产品<br><b>868114</b> <span class="neg">不可</span>，无跟踪产品</td></tr>
</tbody></table></div>"""

BODY_RAW = """
<p class="sub">微盘股系列 · 第 1 篇 ｜ 数据截至 %(last)s ｜ 全文约 1,100 字</p>
<div class="lede">本文讨论一个过去十年年化收益约 18.5%% 的股票组合规则。该规则由市值排序与月度换池构成，
无法通过任何公开产品直接复制。文中所有收益为指数或自建序列的理论值，不含交易成本与税费。</div>
%(kpi)s
<h2><span class="n">01</span>研究对象的界定</h2>
<p>本文所指的「微盘股指数」，并非交易所或指数公司发布的正式指数，而是一条按固定规则回算得到的模拟序列。
其构造方式为：以全部 A 股为起点，剔除北交所、B 股与上市不足 60 个自然日的新股；在每个月的最后一个交易日
按当日总市值升序排列，取市值最小的 400 只（另有一条 100 只的版本）；对入选股票等权配置，并在每个交易日
收盘时把权重调回等权；下一个月第一个交易日按新的排序结果整体换池。</p>
<p>之所以需要自建，是因为市场上并不存在可直接引用的微盘指数序列。万得微盘股指数（868008）属于 Wind 终端
内部指数，不对外提供数据接口，也没有任何跟踪产品；中证2000（932000）与国证2000（399303）在名称上最为接近，
但其成分股市值中位数显著高于微盘区间，编制规则亦不相同。</p>
%(p2)s
<h2><span class="n">02</span>十年与近期的收益表现</h2>
<p>以 2016-01-04 为基期（基点为 1000），至 %(last)s，微盘 400 序列累计上涨 541%%，年化 18.5%%；
微盘 100 序列累计上涨 1,045%%，年化 25.0%%。同期沪深300 全收益指数年化 3.9%%，中证红利全收益指数年化 7.5%%，
中证全指全收益指数年化 1.5%%。</p>
<p>需要强调的是，上述差异并不能简单归因于「小市值因子」。本报告第六部分将收益率分解为三个机制后发现：
在同一股票池内改用市值加权，年化仅相差 0.8 个百分点；而把「每月换池」改成「一次性选定后不再更换」，
年化从 19.1%%（同一引擎、月内权重不漂移的对照口径）降至 0.9%%。也就是说，收益的主要来源是定期换池这一动作，而非持有小市值股票本身。</p>
%(tperf)s
%(tdual)s
%(p3)s
<h2><span class="n">03</span>编制规则的五个环节</h2>
<p>该规则的每一个环节都可以机械执行，不含任何主观判断。这一点与主动管理的「低估买入、高估卖出」有本质区别：
后者的判断依据是估值，前者的判断依据只是市值排序。</p>
%(trule)s
<p>与万得的两条微盘指数相比，我们在三处不同：样本空间（我们剔除次新股，万得剔除 ST 与退市警示）、
定池频率（我们按月定池，万得 868008 的官方公告未明写频率）、池内再平衡（我们每日调回等权）。
另外四件事我们<b>刻意没有做</b>：没有缓冲带（跌出前 400 名立即剔除）、没有流动性门槛（市值够小就入选）、没有剔除历史 ST（本地库无历史标记，硬剔会造成前视）、没有扣成本与税费（所以曲线是理论值）。
其中定池频率最影响可比性：改成日频换池，年化多 2.18 个百分点，但按双边成本要多付 2.79 个百分点，
净影响在 −0.6 到 +0.8 个百分点之间。</p>
%(twind)s
%(p4)s
<h2><span class="n">04</span>可投资性：为什么没有产品能买到它</h2>
<p>这是本研究最需要提前说明的限制。指数的收益属于规则收益，不等同于投资者可以获得的收益。
下表先列出三个常被混淆的对象，以及它们各自能不能买。</p>
%(twhy)s
<p>但只写「不能买」并不够。<b>中证2000 与国证2000 都是 2000 只股票，看起来与微盘指数很像，实际上选法完全不同。</b>
下面把两者的编制规则摊开，再放在同一张表里比跌幅。</p>

<h3>4.1 中证2000（932000）是怎么编的</h3>
<p>它的样本空间与中证全指相同，但做了两道剔除：<b>先剔掉中证800 与中证1000 的成分，再剔掉日均总市值排名前 1500 的股票</b>，
剩下的按过去一年日均总市值从高到低取 2000 只。加权用自由流通市值，第一大权重不足 0.5%%、前十大合计不到 2.5%%——
<b>2000 只股票按市值分配权重，不是每只一样多。</b></p>
<p>调仓每半年一次，实施时间是 6 月与 12 月第二个星期五的下一交易日，单次换样一般不超过 20%%，还设了缓冲区。
中证指数公司在发布公告里给的定位是「覆盖沪深市场总市值 85%%~95%% 分位的微盘证券」——
<b>注意这个「微盘」是相对全市场总市值分布说的；868008 取的是最小的 400 只，两者在市值轴上首尾不接。</b></p>

<h3>4.2 国证2000（399303）是怎么编的</h3>
<p>它先做入围筛选：非 ST、*ST，科创板与北交所上市满一年、其他满六个月，最近一年无重大违规与异常波动。
然后<b>剔掉日均成交金额排名后 10%% 的股票</b>，再按日均总市值排序，<b>扣除前 1000 只后取前 2000 只</b>。
加权同样是自由流通市值，前十大合计约 2.8%%，每半年调整一次。</p>
<p>关键在那句「扣除前 1000 只」：<b>它的下限是「市值第 1001 名」，而 868008 的下限是「全市场最小」。</b>
两条线的市值区间几乎不重叠——中证2000 与国证2000 是「小盘」，868008 与我们的自建序列是「微盘」。</p>
%(tsmall)s

<h3>4.3 同一个月，跌得一样多吗</h3>
<p>规则上的差别，最后要落在数字上。下表是同一段区间的对照：</p>
%(tcmp)s
<p>三个数字值得记住。第一，<b>十年年化差 20 个百分点</b>：微盘 400 是 +18.5%%，中证2000 是 −1.2%%，国证2000 是 −1.3%%。
第二，<b>2024 年 1 月的踩踏里微盘跌得最狠</b>（−45.5%%），中证2000 跌 33.4%%，国证2000 跌 24.5%%，沪深300 只跌 1.3%%——
市值越小，流动性冲击越集中。第三，<b>2026 年这轮反过来</b>：微盘跌 31.0%%，两个 2000 指数各跌 37%% 左右。
微盘不是「小盘的加强版」，它有独立的涨跌节奏。</p>

<h3>4.4 所以「没有产品能买到它」是什么意思</h3>
<p>这句话有两层。<b>第一层是标的层面</b>：868008 是 Wind 终端内部指数，没有基金公司发行跟踪它的产品；
中证2000 与国证2000 有 ETF 与指数增强基金，但它们跟踪的是另一套规则，买它们得到小盘暴露，不是微盘暴露。
<b>第二层是规则层面</b>：即使有人照着 400 只等权、月末换池去建组合，也要面对每月约 3%% 的换手与微盘股偏低的成交额——
这套规则在纸上是收益，在账户里是成本。</p>
<p>换句话说，<b>读者能买到的是「小盘」，买不到的是「最小 400 只 + 等权 + 月频换池」这个组合。</b>
这正是下一篇要处理的题目：如果连产品都不存在，那 18%% 到底从哪来。</p>
%(p5)s

<h2><span class="n">05</span>风险特征</h2>
<p>该序列的最大回撤为 −48.6%%，发生于 2016-11 至 2018-10，历时 694 个交易日，此后又用 630 个交易日才收复。
2024 年 1 月至 2 月的回撤为 −45.4%%，仅用 35 个交易日即完成，属于流动性冲击而非基本面变化。
此外，年换手率约 144%%，意味着每年有相当比例的成分股被替换。</p>
%(p6)s
<h2><span class="n">06</span>结论与后续</h2>
<p>综合来看，该规则在 2016 年以来的样本内表现出较高的年化收益与较深的回撤，其收益来源主要是换池机制，
而非小市值暴露。该机制的有效性依赖三个外部条件：壳价值的存在、散户成交占比较高、退市节奏相对缓慢。
上述条件若发生显著变化，超额收益将趋于收敛，而本报告无法量化各条件的贡献比例。</p>
<p>截至目前，微盘 400 点位为 %(point)s，较 2026-05-11 的高点回撤 23.2%%，处于十年区间的第 20 百分位。
第二篇将讨论收益来源的分解，第三篇将讨论买点方法的有效性与可投资载体的收益折扣。</p>
<blockquote class="end">下一篇：《钱不是从「买小公司」来的》——同一批股票，什么都不做，十年年化只有 0.9%%。</blockquote>
<div class="foot">数据来源：本地行情库（2016-01-04 至 %(last)s，2,651 个交易日）；指数收益取全收益口径；
微盘序列为自建模拟，非交易所发布指数，不含交易成本与冲击成本。
本文为研究记录，不构成投资建议，不推荐任何具体产品。</div>
""" % {'last': LAST, 'kpi': KPI, 'p2': fig('p2', '四条线'), 'p3': fig('p3', '逐年'), 'p4': fig('p4', '五步'),
       'p5': fig('p5', '三个对象'), 'p6': fig('p6', '回撤'), 'tperf': T_PERF, 'tdual': T_DUAL, 'trule': T_RULE, 'twhy': T_WHY, 'tsmall': T_SMALL, 'tcmp': T_CMP,
       'twind': T_WIND,
       'point': '{:,}'.format(int(P400))}

BODY_HUMAN = """
<p class="sub">微盘股系列 · 第 1 篇 ｜ 数据截至 %(last)s ｜ 全文约 1,000 字</p>
<div class="lede">过去十年，有一类股票组合的年化收益大约 18%%。它的规则很简单，但你在任何平台都买不到。
这篇文章讲清楚它是什么、赚了多少、以及为什么买不到。</div>
%(kpi)s
<h2><span class="n">01</span>先说清楚：这个「指数」是我们自己算的</h2>
<p>它不是交易所发的指数。市面上找不到一条可以直接引用的微盘股曲线，所以我们按固定规则自己回算了一条。</p>
<p>规则是这样：从全部 A 股出发，去掉北交所、B 股、上市不满 60 天的新股；每个月最后一个交易日，
按当天总市值从小到大排，取最小的 400 只（另有一条取 100 只的版本）；这 400 只等权买入，每只占 1/400；
每天收盘把权重调回等权；下个月第一个交易日，按新的排序整体换一遍。</p>
<p>为什么要自己算？因为真正的微盘指数拿不到。万得微盘股指数（868008）只在 Wind 终端里，没有数据接口，
也没有任何产品跟踪它。名字最像的是中证2000（932000）和国证2000（399303），但它们装的是「小盘」，
不是「微盘」，编制规则也不是这套。</p>
%(p2)s
<h2><span class="n">02</span>十年赚了多少</h2>
<p>2016-01-04 从 1000 点出发，到 %(last)s：微盘 400 涨到 6,408 点，累计 +541%%，年化 18.5%%；
微盘 100 累计 +1,045%%，年化 25.0%%。同期沪深300 全收益年化 3.9%%，中证红利 7.5%%，中证全指 1.5%%。</p>
<p>但别急着把它归成「小市值因子」。我们把这套规则拆开测过：同样这 400 只股票，改成市值加权，
年化只差 0.8 个百分点；改成「一次选定、之后不再换」，年化从 19.1%%（同一引擎、月内权重不漂移）掉到 0.9%%。
真正赚钱的是每个月换一遍池子这个动作，不是「买小公司」这件事本身。</p>
%(tperf)s
%(p3)s
<h2><span class="n">03</span>规则只有五步，没有一步需要判断</h2>
<p>这和主动管理完全不同。主动管理说「低估买入、高估卖出」，判断依据是估值；这套规则的依据只有市值排序——
谁小谁进来，谁变大谁出去。</p>
%(trule)s
<p>它和万得的微盘指数有三处不一样：我们剔掉次新股，万得剔 ST；我们按月定池，万得 868008 的官方公告没写频率；
我们每天把权重调回等权。定池频率最要紧 —— 换成日频，年化多 2.18 个百分点，但成本要多付 2.79 个百分点，
一进一出在 −0.6 到 +0.8 之间。</p>
%(twind)s
%(p4)s
<h2><span class="n">04</span>为什么买不到</h2>
<p>这是全篇最该先知道的一件事：指数的收益是「规则收益」，不是「你能拿到的收益」。下面三个东西经常被混为一谈。</p>
%(twhy)s
<p>有人会说：中证2000、国证2000 不也能买吗，不都是小票？<b>不是一回事。</b>这两只各装 2000 只股票，
我们这只装 400 只，而且选法完全不同。摊开看就清楚了。</p>
%(tsmall)s
<p>中证2000 的做法是：先剔掉中证800 与中证1000 的成分，再剔掉市值最大的 1500 只，剩下的取 2000 只，
按自由流通市值加权，半年调一次。国证2000 的做法是：先剔掉成交额后 10%%，按市值排序，扣掉前 1000 只后取 2000 只。
<b>一个的下限是「市值第 1001 名」，一个覆盖的是总市值 85%%~95%% 分位；868008 取的是全市场最小的 400 只。</b>
名字都带「2000」，装的东西不在同一段市值上。</p>
<p>差别有多大，看数字：</p>
%(tcmp)s
<p>十年下来，微盘 400 年化 +18.5%%，中证2000 是 −1.2%%，国证2000 是 −1.3%%。同样叫「小票」，差 20 个百分点，
差的是选样规则，不是运气。但 2024 年 1 月那次踩踏里，微盘跌 45.5%%、中证2000 跌 33.4%%、国证2000 跌 24.5%%——
<b>小票跌的时候，越小的跌得越狠。</b></p>
<p>所以「买不到」有两层意思。一是<b>没有产品</b>：868008 是 Wind 终端里的指数，没有基金跟踪它；
中证2000 与国证2000 有 ETF，但买的是小盘，不是微盘。二是<b>规则搬不动</b>：就算自己照着 400 只等权、
每月换池去做，每月约 3%% 的换手和微盘股偏低的成交额，也会把纸面收益磨掉一块。</p>
%(p5)s
<h2><span class="n">05</span>它跌起来是什么样</h2>
<p>最大回撤 −48.6%%，从 2016 年 11 月的高点跌到 2018 年 10 月，用了 694 个交易日，之后又花了 630 个交易日才回来。</p>
<p>2024 年 1 月到 2 月更狠：35 个交易日跌掉 45.4%%。那是流动性踩踏，不是公司出了什么问题。
另外，它一年换手约 144%%，也就是说每年有相当一部分股票被换掉。</p>
%(p6)s
<h2><span class="n">06</span>所以该怎么看它</h2>
<p>2016 年以来的样本里，它年化 18%%、回撤 −48.6%%，收益主要来自换池，不是小市值暴露。
这套机制靠三个外部条件吃饭：壳价值还在、散户成交占比高、退市节奏不快。任何一个条件明显改变，
超额就会收敛。三个条件各占多少，这份研究拆不出来。</p>
<p>现在的点位是 %(point)s，距 2026-05-11 的高点回撤 23.2%%，放在十年里属于第 20 百分位
（数字越小越靠近高点）。</p>
<p>下一篇讲钱到底从哪来：同一批股票，什么都不做，十年年化只有 0.9%%。</p>
<blockquote class="end">下一篇：《钱不是从「买小公司」来的》——同一批股票，什么都不做，十年年化只有 0.9%%。</blockquote>
<div class="foot">数据来源：本地行情库，2016-01-04 至 %(last)s，2,651 个交易日；指数收益取全收益口径（含分红再投）；
微盘序列为自建模拟，不是交易所发布指数，未扣交易成本与冲击成本。
本文是研究记录，不构成投资建议，也不推荐任何具体产品。</div>
""" % {'last': LAST, 'kpi': KPI, 'p2': fig('p2', '四条线'), 'p3': fig('p3', '逐年'), 'p4': fig('p4', '五步'),
       'p5': fig('p5', '三个对象'), 'p6': fig('p6', '回撤'), 'tperf': T_PERF, 'tdual': T_DUAL, 'trule': T_RULE, 'twhy': T_WHY, 'tsmall': T_SMALL, 'tcmp': T_CMP,
       'twind': T_WIND,
       'point': '{:,}'.format(int(P400))}

HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>十年年化 18%%，但你买不到</title>
<style>%s</style></head><body><div class="wrap">
<span class="tag">微盘股系列 · 01</span>
<h1>十年年化 <em>18%%</em>，<br>但你买不到</h1>
"""

for fname, body in (('index.html', BODY_RAW), ('index_plain.html', BODY_HUMAN)):
    html = HEAD % CSS + body + '\n</div></body></html>'
    with open(os.path.join(OUT, fname), 'w', encoding='utf-8') as f:
        f.write(html)
    print('  %s %d 字节' % (fname, len(html.encode('utf-8'))))
