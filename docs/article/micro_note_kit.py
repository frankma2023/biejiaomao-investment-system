# -*- coding: utf-8 -*-
"""微盘笔记共用：画布、字体、卡片、CSS、HTML 头。由 make_micro_note02/03 导入。"""
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch

ROOT = r'D:\hanako\investment-system'
DB = os.path.join(ROOT, 'data', 'lixinger.db')
ART = os.path.join(ROOT, 'docs', 'article')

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
GRAY = '#6b7280'

STATE = {'out': None, 'img': None}


def set_out(dirname):
    out = os.path.join(ART, dirname)
    img = os.path.join(out, 'images')
    os.makedirs(img, exist_ok=True)
    STATE['out'], STATE['img'] = out, img
    return out, img


def F(size, bold=False):
    return FontProperties(fname=r'C:\Windows\Fonts\msyhbd.ttc' if bold else r'C:\Windows\Fonts\msyh.ttc', size=size)


def save(fig, name):
    d = STATE['img']
    fig.savefig(os.path.join(d, name + '.png'), dpi=DPI, facecolor=BG)
    fig.savefig(os.path.join(d, name + '.svg'), facecolor=BG)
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
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.012', facecolor=fc, edgecolor=ec, linewidth=lw))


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


CAPS = {}


def fig(name, cap):
    return '<figure><img src="images/%s.svg" alt="%s"><figcaption>%s</figcaption></figure>' % (name, cap, CAPS.get(name, cap))


def write_html(fname, tag, title_plain, h1_html, body):
    head = HEAD_TMPL % {'title': title_plain, 'css': CSS, 'tag': tag, 'h1': h1_html}
    html = head + body + '\n</div></body></html>'
    p = os.path.join(STATE['out'], fname)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(html)
    print('  %s %d 字节' % (fname, len(html.encode('utf-8'))))
    return p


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

HEAD_TMPL = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>%(title)s</title>
<style>%(css)s</style></head><body><div class="wrap">
<span class="tag">%(tag)s</span>
%(h1)s
"""
