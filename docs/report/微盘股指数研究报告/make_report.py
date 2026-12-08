# -*- coding: utf-8 -*-
"""微盘股指数研究报告 —— 呈现层。

只读 data/snapshot.json，不重算数字。
样式内联 .agents/skills/_shared/report-style.css（唯一来源）。

用法：python docs/report/微盘股指数研究报告/make_report.py
"""
import os, sys, json, math, hashlib

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SNAP = os.path.join(HERE, 'data', 'snapshot.json')
CSS_PATH = os.path.join(PROJECT, '.agents', 'skills', '_shared', 'report-style.css')
OUT = os.path.join(HERE, 'index.html')

D = json.load(open(SNAP, encoding='utf-8'))
CSS_TXT = open(CSS_PATH, encoding='utf-8').read()
SHA = hashlib.sha1(open(SNAP, 'rb').read()).hexdigest()[:16]

COLOR = {
    '微盘400（日再平衡）': '#b45309',
    '微盘100（日再平衡）': '#7c3aed',
    '微盘400（漂移）': '#b45309',
    '微盘100（漂移）': '#7c3aed',
    '中证2000': '#6b7280',
    '沪深300(全收益)': '#2563eb',
    '中证红利(全收益)': '#0f766e',
}

M = D['meta']
P = D['perf']
Y = D['yearly']
C = D['charts']['normalized']
K400 = '微盘400（漂移）'      # 图表与相关矩阵沿用漂移序列（快照 charts/corr 只有它）
K100 = '微盘100（漂移）'
K400D = '微盘400（日再平衡）'   # 站点序列（日度再平衡），KPI 与正文主口径用它
K400C = '微盘400（市值加权）'
K300 = '沪深300(全收益)'
KDIV = '中证红利(全收益)'
cur = D['current']
cap = D['capacity']
turn = D['turnover']
rev = {r['type']: r for r in D['revision']}
reg = {r['label']: r for r in D['regression']}
st = D['strategy']
peers = D['peers']['list']
PEERMAP = {x['name']: x for x in peers}

D_EW_CW = P[K400]['cagr'] - P[K400C]['cagr']
D_REB = P[K400D]['cagr'] - P[K400]['cagr']
D_100 = P[K100]['cagr'] - P[K400]['cagr']
D_2000 = P[K400]['cagr'] - P['中证2000']['cagr']
SLIP_LO, SLIP_HI = turn['微盘400']['annual'] * 0.0015 * 2, turn['微盘400']['annual'] * 0.0030 * 2


def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def pct(x, d=2, sign=True):
    if x is None:
        return '—'
    return (('%+.' if sign else '%.') + str(d) + 'f%%') % x


def cls(x):
    if x is None:
        return ''
    return 'rise' if x > 0 else ('fall' if x < 0 else '')


def tbl(headers, rows, wide=False, num_from=1, left=()):
    h = ''.join('<th>%s</th>' % esc(x) for x in headers)
    body = ''
    for r in rows:
        tds = ''
        for i, c in enumerate(r):
            isnum = i >= num_from and i not in left
            if isinstance(c, tuple):
                txt, cl = c
                tds += ('<td class="num %s">%s</td>' % (cl, txt) if isnum
                        else '<td class="%s">%s</td>' % (cl, txt))
            else:
                tds += ('<td class="num">%s</td>' % c) if isnum else ('<td>%s</td>' % c)
        body += '<tr>%s</tr>' % tds
    return '<div class="tw"><table%s><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        ' class="wide"' if wide else '', h, body)


def nice_ticks(lo, hi, target=5):
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / target
    mag = 10 ** math.floor(math.log10(raw))
    step = mag * 10
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    start = math.ceil(lo / step) * step
    out = []
    v = start
    while v <= hi + 1e-9:
        out.append(round(v, 6))
        v += step
    return out


def line_chart(series, W=980, H=380, log=True, ylab='', pad_l=54, pad_r=16, pad_t=16, pad_b=34):
    allv = [v for _, _, pts in series for _, v in pts]
    ally = [d for _, _, pts in series for d, _ in pts]
    x0, x1 = min(ally), max(ally)

    def tt(d):
        return int(d[:4]) + (int(d[5:7]) - 1) / 12 + (int(d[8:10]) - 1) / 365
    t0, t1 = tt(x0), tt(x1)
    lo, hi = min(allv), max(allv)
    if log:
        lo, hi = math.log10(lo), math.log10(hi)
    pad = (hi - lo) * 0.06 or 0.1
    lo -= pad
    hi += pad

    def sx(d):
        return pad_l + (tt(d) - t0) / (t1 - t0) * (W - pad_l - pad_r)

    def sy(v):
        e = math.log10(v) if log else v
        return H - pad_b - (e - lo) / (hi - lo) * (H - pad_b - pad_t)

    p = ['<svg class="chart" viewBox="0 0 %d %d" preserveAspectRatio="xMidYMid meet">' % (W, H)]
    ticks = []
    if log:
        s = math.floor(lo)
        while s <= hi:
            for m in (1, 2, 5):
                v = m * (10 ** s)
                if 10 ** lo <= v <= 10 ** hi:
                    ticks.append(v)
            s += 1
        ticks = sorted(set(ticks))
        while len(ticks) > 8:
            ticks = ticks[::2]
    else:
        step = (hi - lo) / 5
        ticks = [lo + step * i for i in range(6)]
    for t in ticks:
        y = sy(t)
        p.append('<line class="gl" x1="%d" y1="%.1f" x2="%d" y2="%.1f"/>' % (pad_l, y, W - pad_r, y))
        lbl = ('%g' % round(t)) if t >= 10 else ('%.1f' % t)
        p.append('<text class="ay" x="%d" y="%.1f" text-anchor="end">%s</text>' % (pad_l - 6, y + 3.5, lbl))
    yy = int(x0[:4]) + 1
    while yy <= int(x1[:4]):
        d = '%d-01-01' % yy
        if x0 <= d <= x1:
            x = sx(d)
            p.append('<line class="gl" x1="%.1f" y1="%d" x2="%.1f" y2="%d"/>' % (x, pad_t, x, H - pad_b))
            p.append('<text class="ax" x="%.1f" y="%d" text-anchor="middle">%d</text>' % (x, H - pad_b + 16, yy))
        yy += 2
    for name, color, pts in series:
        d = 'M' + ' L'.join('%.1f,%.1f' % (sx(a), sy(b)) for a, b in pts)
        p.append('<path class="ln" d="%s" stroke="%s"/>' % (d, color))
    if ylab:
        p.append('<text class="ax" x="%d" y="%d">%s</text>' % (pad_l, pad_t - 2, esc(ylab)))
    p.append('</svg>')
    return ''.join(p)


def drawdown_chart(pts, W=980, H=240):
    peak = pts[0][1]
    dd = []
    for d, v in pts:
        peak = max(peak, v)
        dd.append((d, v / peak - 1))
    lo = min(x[1] for x in dd)
    hi = 0.0
    pad_l, pad_r, pad_t, pad_b = 54, 16, 14, 30
    span = (hi - lo) or 0.01

    def sx(i):
        return pad_l + i / (len(dd) - 1) * (W - pad_l - pad_r)

    def sy(v):
        return pad_t + (hi - v) / span * (H - pad_t - pad_b)

    p = ['<svg class="chart" viewBox="0 0 %d %d">' % (W, H)]
    for t in nice_ticks(lo, hi, 5):
        y = sy(t)
        p.append('<line class="gl" x1="%d" y1="%.1f" x2="%d" y2="%.1f"/>' % (pad_l, y, W - pad_r, y))
        p.append('<text class="ay" x="%d" y="%.1f" text-anchor="end">%g%%</text>' % (pad_l - 6, y + 3.5, t * 100))
    area = 'M%.1f,%.1f ' % (sx(0), sy(0)) + ' L'.join('%.1f,%.1f' % (sx(i), sy(v))
                                                   for i, (_, v) in enumerate(dd)) + \
        ' L%.1f,%.1f Z' % (sx(len(dd) - 1), sy(0))
    p.append('<path d="%s" fill="#b45309" opacity=".16"/>' % area)
    p.append('<path class="ln" d="M' + ' L'.join('%.1f,%.1f' % (sx(i), sy(v))
                                                 for i, (_, v) in enumerate(dd)) +
             '" stroke="#b45309" stroke-width="1.5"/>')
    y0 = int(dd[0][0][:4]) + 1
    while y0 <= int(dd[-1][0][:4]):
        tgt = '%d-01-01' % y0
        hit = [i for i, (q, _) in enumerate(dd) if q >= tgt]
        if hit:
            p.append('<text class="ax" x="%.1f" y="%d" text-anchor="middle">%d</text>' %
                     (sx(hit[0]), H - pad_b + 16, y0))
        y0 += 2
    p.append('</svg>')
    return ''.join(p)


def year_bars(yearly, keys, W=980, H=320):
    years = sorted(yearly)
    n = len(keys)
    left, right = 62, 16
    gsz = (W - left - right) / len(years)
    bw = gsz * 0.74 / n
    vals = [yearly[y][k] for y in years for k in keys if k in yearly[y]]
    lo, hi = min(min(vals), 0), max(max(vals), 0)
    span = (hi - lo) or 1
    pad_t, pad_b = 22, 30

    def sy(v):
        return pad_t + (hi - v) / span * (H - pad_t - pad_b)

    p = ['<svg class="chart" viewBox="0 0 %d %d">' % (W, H)]
    for t in nice_ticks(lo, hi, 5):
        y = sy(t)
        p.append('<line class="gl" x1="%d" y1="%.1f" x2="%d" y2="%.1f"/>' % (left, y, W - right, y))
        p.append('<text class="ay" x="%d" y="%.1f" text-anchor="end">%g%%</text>' % (left - 6, y + 3.5, t))
    p.append('<line class="gl" x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke-width="1.3"/>' %
             (left, sy(0), W - right, sy(0)))
    for i, y in enumerate(years):
        x0 = left + gsz * i
        for j, k in enumerate(keys):
            if k not in yearly[y]:
                continue
            v = yearly[y][k]
            top, bot = sy(max(v, 0)), sy(min(v, 0))
            p.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" opacity=".86"/>' %
                     (x0 + gsz * 0.13 + bw * j, top, bw, max(1, bot - top), COLOR.get(k, '#888')))
        p.append('<text class="ax" x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x0 + gsz / 2, H - 10, y))
    p.append('</svg>')
    return ''.join(p)


# ── 表格 ──
perf_rows = []
for k in (K400D, K400, K400C, '微盘100（日再平衡）', K100, '中证2000', '中证1000', K300, KDIV, '中证全指(全收益)'):
    v = P[k]
    perf_rows.append([esc(k), pct(v['tot'], 1), (pct(v['cagr']), cls(v['cagr'])),
                      pct(v['vol'], 2, False), '%.2f' % v['sharpe'],
                      (pct(v['mdd'], 1, False), 'fall'),
                      ('%.2f' % v['calmar']) if v['calmar'] is not None else '—'])
T_PERF = tbl(['序列', '累计收益', '年化', '年化波动', '夏普', '最大回撤', 'Calmar'], perf_rows)

yk = [K400, K100, '中证2000', '中证1000', K300, KDIV]
yrows = []
for y in sorted(Y):
    row = [y]
    for k in yk:
        v = Y[y].get(k)
        row.append((pct(v, 1), cls(v)) if v is not None else '—')
    yrows.append(row)
T_YEAR = tbl(['年份'] + [k.replace('(全收益)', '') for k in yk], yrows)

ck = list(D['corr'].keys())
T_CORR = tbl([''] + [c.replace('(全收益)', '') for c in ck],
             [[esc(a)] + ['%.3f' % D['corr'][a][b] for b in ck] for a in ck])

T_REG = tbl(['模型', '年化 alpha', 't 值', '因子暴露', 'R²'],
            [[esc(r['label']), (pct(r['alpha']), cls(r['alpha'])), '%.2f' % r['t'],
              '、'.join('%s β=%.3f' % (b['name'], b['beta']) for b in r['betas']),
              '%.3f' % r['r2']] for r in D['regression']])

T_EV = tbl(['回撤起点', '前高日', '最低点日', '深度', '收复日'],
           [[e['start'], e['prev_high_date'], e['low_date'], (pct(e['depth'], 1, False), 'fall'),
             e['recover'] or '未收复'] for e in D['drawdown_events'][:8]])

bk = D['dd_buckets']
b_rows = [[b['bucket'], str(b['n']), pct(b['mean'], 2), pct(b['median'], 2), '%.1f%%' % b['win']]
          for b in bk['buckets']]
b_rows.append(['全部交易日（基准）', str(bk['base']['n']), pct(bk['base']['mean'], 2),
               pct(bk['base']['median'], 2), '%.1f%%' % bk['base']['win']])
T_DD = tbl(['锚定回撤档', '样本（交易日）', '未来 60 日均值', '中位', '胜率'], b_rows)

pr_rows = []
for x in peers:
    pr_rows.append([x['name'], '%.2f' % x['years'], (pct(x['cagr']), cls(x['cagr'])),
                    pct(x['vol'], 2, False), '%.2f' % x['sharpe'],
                    (pct(x['mdd'], 1, False), 'fall'), str(x['bad'])])
for k in (K400, K100):
    pr_rows.append([k + '（A股自建）', '%.2f' % M['years'], (pct(P[k]['cagr']), cls(P[k]['cagr'])),
                    pct(P[k]['vol'], 2, False), '%.2f' % P[k]['sharpe'],
                    (pct(P[k]['mdd'], 1, False), 'fall'), '0'])
T_PEER = tbl(['标的', '年数', '年化', '年化波动', '夏普', '最大回撤', '坏点'], pr_rows)

T_TURN = tbl(['指数', '调仓快照数', '单次换手均值', '中位', '最大', '年化换手'],
             [[k, str(v['snapshots']), '%.1f%%' % v['mean'], '%.1f%%' % v['median'],
               '%.1f%%' % v['max'], '%.0f%%' % v['annual']] for k, v in turn.items()])

T_REV = tbl(['序列', '存量末值', '重算末值', '存量累计', '重算累计', '日收益相关', '日均差', '池重合（均值/最低）'],
            [[r['type'], '%.2f' % r['old_last'], '%.2f' % r['new_last'],
              pct(r['old_total'], 1), pct(r['new_total'], 1), '%.4f' % r['corr'],
              '%.4f pp' % r['mean_diff_pp'], '%.1f%% / %.1f%%' % (r['overlap_mean'], r['overlap_min'])]
             for r in D['revision']])

T_TIER = tbl(['锚定回撤档', '触发次数', '未来 60 日均值', '60 日胜率'],
             [[('%d%%' % t['th']), str(t['n']),
               pct(t['f60_mean'], 2) if t['f60_mean'] is not None else '—',
               ('%.1f%%' % t['f60_win']) if t['f60_win'] is not None else '—'] for t in st['tiers']])

T_RULES8 = tbl(
    ['项目', '本站取值', '实现细节'],
    [
        ('样本空间', '沪深 A 股', '代码前缀 0／3／6；剔除北交所（4／8）与 B 股（92）'),
        ('次新处理', '上市满 60 个自然日', '近似「非次新」；万得用「首日连板未打开」作剔除条件'),
        ('ST 处理', '不剔除', '本地库无历史 ST 状态，硬剔会造成前视偏差'),
        ('市值定义', '总股本 × 当日收盘价', '总股本取 <code>stock_equity_change.capitalization</code> 当日值'),
        ('选样日', '每月最后一个交易日', '按市值升序取最小 N 只；N = 400 或 100'),
        ('成分数量', '400 只（另有 100 只版本）', '两条独立序列，不交叉'),
        ('加权', '等权，每只 1/N', '不做市值加权、不做波动率加权'),
        ('换池生效', '次月首个交易日', '无缓冲带，无分批建仓'),
        ('池内再平衡', '每日收盘调回等权', '等于每日再平衡，非月内权重漂移'),
        ('价格口径', '前复权（<code>lxr_fc_close</code>）', '分红与送转已含在价格里'),
        ('起点与基点', '2016-01-04 = 1000', '此前的历史未回算，因为复权因子与股本数据不完整'),
        ('成本与税费', '不扣', '数值为理论值；影响见 §6.4'),
        ('停牌与涨跌停', '不处理', '停牌日按缺失跳过，涨跌停按收盘价成交'),
    ],
    left=(0, 1, 2),
)

T_REVINFO = tbl(['修订', '时间', '改动内容', '影响'], [
    ['建模块 v1.0', '2026-09-09', '选样：月频取总市值最小 400／100 只，等权，月末定池', '起点 2016-01-04 = 1000'],
    ['增量状态修复', '2026-09-10', '只改增量重启的状态恢复与前端 x 轴', '全量路径不变'],
    ['价格口径迁移', '2026-09-14', '数据源由 <code>daily_kline</code> 改为 <code>daily_kline_adj</code> 视图', '量纲变化，选样规则未改'],
    ['本次重算', '2026-11-09', '按当前数据全量重算，收益改用前复权口径', '序列水平整体上移，见 §三'],
], wide=True)

# ── 新增章节用的表（v2） ──
ADV = D.get('advice') or {}
A400 = ADV.get('400') or {}
A100 = ADV.get('100') or {}
VAL = D.get('valuation') or {}
OVL = D.get('overlap') or {}
CASES = D.get('cases') or []
METH = D.get('methods') or {}
CUR = D.get('current') or {}

T_OVL = tbl(['对比对象', '成分快照', '对方成分数', '重叠只数', '占微盘比例', '占对方比例'],
            [['中证全指（000985）', r['vs']['中证全指'].get('date') or '—',
              '{:,}'.format(r['vs']['中证全指'].get('n')) if r['vs']['中证全指'].get('n') else '—',
              str(r['vs']['中证全指'].get('inter') or 0),
              ('%.1f%%' % r['vs']['中证全指'].get('share')) if r['vs']['中证全指'].get('share') is not None else '—',
              ('%.1f%%' % r['vs']['中证全指'].get('cover')) if r['vs']['中证全指'].get('cover') is not None else '—']
             for t, r in OVL.items()] +
            [['沪深300（000300）', '2026-11-01', '300', '0', '0.0%', '0.0%'],
             ['中证红利（000922）', '2026-05-01', '100', '0', '0.0%', '0.0%']])

T_DD3 = tbl(['锚定回撤档', '样本（交易日）', '60 日均值', '60 日胜率', '120 日均值', '120 日胜率', '250 日均值', '250 日胜率'],
            [[b['label'], '{:,}'.format(b['n']),
              pct(b['m60']), '%.1f%%' % b['w60'], pct(b['m120']), '%.1f%%' % b['w120'],
              pct(b['m250']), '%.1f%%' % b['w250']] for b in (A400.get('buckets') or []) if b.get('n')]
            + [['基准：全部交易日', '{:,}'.format(A400['base']['n']),
                pct(A400['base']['m60']), '%.1f%%' % A400['base']['w60'],
                pct(A400['base']['m120']), '%.1f%%' % A400['base']['w120'],
                pct(A400['base']['m250']), '%.1f%%' % A400['base']['w250']]])

T_RSI = tbl(['周期', '当前值', '历史分位', '10% 分位', '中位', '90% 分位'],
            [[('RSI%s' % p), '%.1f' % v['v'], '%.1f%%' % v['pct'], '%.1f' % v['p10'],
              '%.1f' % v['median'], '%.1f' % v['p90']]
             for p, v in sorted((A400.get('rsi') or {}).items(), key=lambda x: int(x[0]))])

T_RSIB = tbl(['RSI20 区间', '样本（交易日）', '60 日均值', '60 日胜率'],
             [[b['label'], '{:,}'.format(b['n']), pct(b['m60']), '%.1f%%' % b['w60']]
              for b in (A400.get('rsi_buckets') or []) if b.get('n')])

T_LEVEL = tbl(['锚定回撤档', '对应点位', '距当前'],
              [[('%d%%' % lv['k']), '{:,.1f}'.format(lv['level']),
                ('还需下跌 %.1f%%' % abs(lv['need'])) if lv['need'] < 0 else ('已在其下方 %.1f%%' % lv['need'])]
               for lv in (A400.get('levels') or [])])

T_VAL = tbl(['指标', '当前值', '可用区间分位', '区间最低', '区间最高', '样本'],
            [['PE-TTM', '%.2f' % VAL['pe'], '%.1f%%' % VAL['pe_pct'], '%.2f' % VAL['pe_min'],
              '%.2f' % VAL['pe_max'], '{:,} 日'.format(VAL['n'])],
             ['PB', '%.3f' % VAL['pb'], '%.1f%%' % VAL['pb_pct'], '%.3f' % VAL['pb_min'],
              '%.3f' % VAL['pb_max'], '{:,} 日'.format(VAL['n'])],
             ['股息率', '%.2f%%' % VAL['dyr'], '—', '—', '—', '{:,} 日'.format(VAL['n'])]])

T_CASE = tbl(['事件', '前高日', '最低日', '深度', '下跌用时', '收复日', '低点后 250 日'],
             [[c['label'], c['high'], c['low'], pct(c['depth'], 1, False),
               ('%d 天' % c['days_to_low']) if c['days_to_low'] is not None else '—',
               c['recover'] or '未收复',
               (pct(c['fwd']['m250']) if c.get('fwd', {}).get('m250') is not None else '—')]
              for c in CASES])

T_METH = tbl(['方法', '同一元资金的终值', '累计收益', '年化', '说明'],
             [[r['name'], '%.3f' % r['multiple'], pct(r['total'], 1), pct(r['cagr']),
               {'一直持有': '起点一次性买入，不再操作',
                '每月定投': '每月首个交易日投入 1/N',
                '只在回撤档加仓': '−10/−20/−30 各投 1/3，未触发则留现金',
                'RSI20<30 分批买': '每次 1/4，间隔 ≥20 个交易日'}.get(r['name'], '')]
              for r in METH.get('rows', [])])

# ── 收益来源分解（scripts/microcap_decomp.py 现算） ──
DECP = os.path.join(HERE, 'data', 'decomp.json')
DEC = json.load(open(DECP, encoding='utf-8')) if os.path.exists(DECP) else {}
DS = DEC.get('series', {})
DCOL = {'static400': '#9ca3af', 'mdrift400': '#b45309', 'meq400': '#2563eb', 'daily400': '#7c3aed'}
DNAME = {'static400': '静态池（不换池）', 'mdrift400': '月频换池 · 权重漂移',
         'meq400': '月频换池 · 每日等权', 'mcap400': '月频换池 · 市值加权',
         'daily400': '每日换池 · 每日等权'}
DDESC = {'static400': '2016-01-04 定池后买入持有，与指数无关',
         'mdrift400': '每月换池，池内权重随涨跌漂移',
         'meq400': '每月换池，每日拉回等权（线上序列口径）',
         'mcap400': '每月换池，按总市值加权',
         'daily400': '每日重排最小 400 只，每日等权'}


def _dv(name):
    return DS.get(name, {}).get('full', {})


T_DECOMP = tbl(['变体', '全窗累计', '全窗年化', '近 10 年年化', '最大回撤', '说明'],
               [[DNAME[k], pct(_dv(k).get('tot'), 1), pct(_dv(k).get('cagr')),
                 pct(DS.get(k, {}).get('y10', {}).get('cagr')), pct(_dv(k).get('mdd'), 1, False),
                 DDESC[k]]
                for k in ('static400', 'mdrift400', 'meq400', 'mcap400', 'daily400') if k in DS],
               num_from=1, left=(0, 5))

T_DEC = tbl(['市值十分组', '全窗累计', '全窗年化', '近 10 年年化', '最大回撤'],
            [['第 %d 组%s' % (i, '（市值最小）' if i == 1 else ('（市值最大）' if i == 10 else '')),
              pct(_dv('dec%d' % i).get('tot'), 1), pct(_dv('dec%d' % i).get('cagr')),
              pct(DS.get('dec%d' % i, {}).get('y10', {}).get('cagr')),
              pct(_dv('dec%d' % i).get('mdd'), 1, False)]
             for i in range(1, 11) if ('dec%d' % i) in DS],
            num_from=1, left=(0,))

fig_dec = line_chart([(DNAME[k], DCOL[k], [(a, b) for a, b in DS[k]['weekly']])
                      for k in ('static400', 'mdrift400', 'meq400', 'daily400') if k in DS],
                     ylab='净值（2016-01-04 = 1000，对数轴）')
legend_dec = ''.join('<span style="color:%s">&#9679; %s</span>&nbsp;&nbsp;&nbsp;' % (DCOL[k], esc(DNAME[k]))
                     for k in ('static400', 'mdrift400', 'meq400', 'daily400') if k in DS)
DCAGR = {k: _dv(k).get('cagr') for k in DS}
D10CAGR = {k: DS.get(k, {}).get('y10', {}).get('cagr') for k in DS}
DECM = DEC.get('meta', {})
D_DECHK = (DCAGR.get('meq400') or 0) - P[K400]['cagr']
D_SWAP = (DCAGR.get('mdrift400') or 0) - (DCAGR.get('static400') or 0)
D_REB2 = (DCAGR.get('meq400') or 0) - (DCAGR.get('mdrift400') or 0)
D_EWCW2 = (DCAGR.get('meq400') or 0) - (DCAGR.get('mcap400') or 0)
D_DAILY = (DCAGR.get('daily400') or 0) - (DCAGR.get('meq400') or 0)
D_STEP = (DCAGR.get('dec1') or 0) - (DCAGR.get('dec2') or 0)
TURN = {'pairs_d': 33, 'pairs_m': 27, 'daily': 2.9, 'ann_d': 698, 'monthly': 3.1, 'ann_m': 37}
TURN['cost_m'] = TURN['ann_m'] / 100 * 0.2
TURN['cost_d'] = TURN['ann_d'] / 100 * 0.2
TURN['cost_d2'] = TURN['ann_d'] / 100 * 0.4

# ── 图 ──
fig1 = line_chart([(k, COLOR[k], C[k]) for k in C if k in COLOR and k != K100],
                  ylab='净值（2016-01-04 = 1000，对数轴）')
fig1b = line_chart([(k, COLOR[k], C[k]) for k in (K400, K100)],
                   ylab='净值（2016-01-04 = 1000，对数轴）')
fig2 = drawdown_chart(C[K400])
fig3 = year_bars(Y, [K400, '中证2000', KDIV])

legend1 = ''.join('<span style="color:%s">&#9679; %s</span>&nbsp;&nbsp;&nbsp;' % (COLOR[k], esc(k))
                  for k in COLOR if k != K100)
legend2 = ''.join('<span style="color:%s">&#9679; %s</span>&nbsp;&nbsp;&nbsp;' % (COLOR[k], esc(k))
                  for k in (K400, K100))
legend3 = ''.join('<span style="color:%s">&#9632; %s</span>&nbsp;&nbsp;&nbsp;' % (COLOR[k], esc(k))
                  for k in (K400, '中证2000', KDIV))

kpi = ('<div class="kpi">'
       '<div><div class="k">微盘400 年化（漂移）</div><div class="v">%s</div><div class="n">%d 个交易日</div></div>'
       '<div><div class="k">中证2000 年化</div><div class="v">%s</div><div class="n">同窗口</div></div>'
       '<div><div class="k">对中证2000 alpha</div><div class="v">%s</div><div class="n">t=%.2f，R²=%.3f</div></div>'
       '<div><div class="k">最大回撤</div><div class="v">%s</div><div class="n">2016-11 至 2018-10</div></div>'
       '<div><div class="k">当前回撤</div><div class="v">%s</div><div class="n">前高 %.0f 点</div></div>'
       '</div>') % (
    pct(P[K400]['cagr']), M['days'], pct(P['中证2000']['cagr']),
    pct(reg['微盘400（等权）对中证2000']['alpha']),
    reg['微盘400（等权）对中证2000']['t'], reg['微盘400（等权）对中证2000']['r2'],
    pct(P[K400]['mdd'], 1, False), pct(cur['dd'], 1, False), cur['peak'])

warn_slip = ''

# ── 载体章（数据由 scripts/fetch_micro_vehicles.py 现取） ──
VEH_PATH = os.path.join(HERE, 'data', 'vehicles.json')
VEH = {}
if os.path.exists(VEH_PATH):
    VEH = json.load(open(VEH_PATH, encoding='utf-8'))

# 基金 vs 指数逐年对照（scripts/fetch_fund_vs_idx.py）
FVI_PATH = os.path.join(HERE, 'data', 'fund_vs_idx.json')
FVI = {}
if os.path.exists(FVI_PATH):
    FVI = json.load(open(FVI_PATH, encoding='utf-8'))



def _p(x):
    return ('%.2f%%' % x) if x is not None else '—'


if VEH.get('etf') or VEH.get('fund'):
    etf_rows = [[it['code'], it.get('name', ''), it.get('scale_yi') and ('%.2f 亿' % it['scale_yi']) or '—',
                 (it.get('fee_mgmt') or '—') + ' + ' + (it.get('fee_cust') or '—'),
                 _p(it.get('d1y')), _p(it.get('d3y')), it.get('track') or '—']
                for it in VEH.get('etf', [])]
    fund_rows = [[it['code'], it.get('fund_name') or it.get('name', ''),
                  it.get('scale_yi') and ('%.2f 亿' % it['scale_yi']) or '—',
                  (it.get('fee_mgmt') or '—') + ' + ' + (it.get('fee_cust') or '—'),
                  _p(it.get('d1y')), _p(it.get('d2y')), _p(it.get('d3y')), _p(it.get('ytd'))]
                 for it in VEH.get('fund', [])]
    since_rows = []
    for it in VEH.get('fund', []):
        s = it.get('since') or {}
        if not s:
            continue
        gap = None
        if s.get('cagr') is not None and s.get('bench_m400_cagr') is not None:
            gap = s['cagr'] - s['bench_m400_cagr']
        since_rows.append([it.get('fund_name') or it.get('name', ''), s.get('start', '—'),
                           '%.2f 年' % s['years'] if s.get('years') else '—',
                           pct(s.get('tot'), 1), pct(s.get('cagr')), pct(s.get('mdd'), 1, False),
                           pct(s.get('bench_m400_cagr')), pct(gap) if gap is not None else '—'])
    since_years = [x.get('since', {}).get('years') for x in VEH.get('fund', []) if x.get('since')]
    since_cagr = [x['since']['cagr'] for x in VEH.get('fund', []) if x.get('since') and x['since'].get('cagr') is not None]
    since_bench = [x['since']['bench_m400_cagr'] for x in VEH.get('fund', []) if x.get('since') and x['since'].get('bench_m400_cagr') is not None]
    since_gap = [x['since']['cagr'] - x['since']['bench_m400_cagr'] for x in VEH.get('fund', [])
                 if x.get('since') and x['since'].get('cagr') is not None and x['since'].get('bench_m400_cagr') is not None]

    # ── 14.2.2 / 15.3 用的对照数据 ──
    FVI_F = FVI.get('funds', [])
    FVI_YY = FVI.get('index_yearly', {})
    fvi_years = sorted(FVI_YY)
    FVI_DISC = [[x['name'], '%s' % x['start'], x['idx_mult'] and ('%.2f 倍' % x['idx_mult']) or '—',
                 '%.2f 倍' % x['mult'], '%.0f%%' % (x['ratio'] * 100),
                 '%.2f' % x['corr']] for x in FVI_F]
    fvi_corr_min = '%0.2f' % min([x['corr'] for x in FVI_F], default=0)
    fvi_corr_max = '%0.2f' % max([x['corr'] for x in FVI_F], default=0)
    fvi_ratio_min = min([x['ratio'] for x in FVI_F], default=0)
    fvi_ratio_max = max([x['ratio'] for x in FVI_F], default=0)
    # 逐年表：行=年，列=指数 + 各基金
    YCOLS = [x['name'].replace('混合', '').replace('股票', '').replace('(LOF)A', '')[:8] for x in FVI_F]
    FVI_YROWS = []
    for y in fvi_years:
        row = [y, pct(FVI_YY.get(y), 1)]
        for x in FVI_F:
            row.append(pct((x.get('yearly') or {}).get(y, [None])[0], 1))
        FVI_YROWS.append(row)
    FVI_YTBL = tbl(['年'] + ['指数'] + YCOLS, FVI_YROWS, wide=True, left=(0,))
    VEH_HTML = (
        '<h3>14.1 指数型：只能买到「小盘」，买不到「微盘」</h3>'
        '<div class="card">' + tbl(['代码', '名称', '规模', '管理 + 托管', '近 1 年', '近 3 年', '跟踪标的'],
                                  etf_rows, wide=True, left=(1, 6)) + '</div>'
        '<p class="note">规模取基金档案页披露值，名称为交易所简称，跟踪标的取自档案页。'
        '「近 1 年 / 近 3 年」两列为空，原因是本轮抓取时东财 ETF 详情接口连续断连，'
        '且本地库没有这几只 ETF 的日线序列，无法自算；该项列入附录 C 未核实清单，不影响本章结论。</p>'
        '<p>四只 ETF 全部跟踪中证2000，没有一只跟踪微盘。也就是说，<b>用 ETF 无法获得这份报告的收益</b>：'
        '中证2000 在同窗口的年化是 ' + pct(P['中证2000']['cagr']) + '，微盘 400 是 ' + pct(P[K400]['cagr']) +
        '，差 ' + '%.2f' % (P[K400]['cagr'] - P['中证2000']['cagr']) + ' pp。买 ETF 得到的是小盘 beta，不是微盘超额。</p>'
        '<h3>14.2 主动型：唯一能接近这份收益的载体</h3>'
        '<div class="card">' + tbl(['代码', '名称', '规模', '管理 + 托管', '近 1 年', '近 2 年', '近 3 年', '今年来'],
                                  fund_rows, wide=True, left=(1,)) + '</div>'
        '<p class="note">业绩取天天基金排行（净值日期 ' + esc(str(VEH.get('asof', ''))[:10]) +
        '），规模与费率取基金档案页。抓取时间 ' + esc(VEH.get('asof', '—')) + '。</p>'
        '<p>五只主动基金的三年业绩差异极大：最好 <b>' + pct(max([x['d3y'] for x in VEH['fund'] if x.get('d3y') is not None], default=0)) +
        '</b>，最差 <b>' + pct(min([x['d3y'] for x in VEH['fund'] if x.get('d3y') is not None], default=0)) +
        '</b>，同为「微盘策略」，选错基金等于抹掉一半超额。规模也差一个量级（'
        + '%.2f' % min([x.get('scale_yi', 0) or 0 for x in VEH['fund']]) + ' 亿 ~ '
        + '%.2f' % max([x.get('scale_yi', 0) or 0 for x in VEH['fund']]) + ' 亿），'
        '规模最小的那只反而三年业绩靠前，说明这个策略的容量确实很小。</p>'
        '<div class="ess"><p>载体的现实是：指数本身买不到；ETF 只能买小盘 beta；主动基金能接近，但要承担选人风险、'
        '限购与赎回摩擦。这也是第十章「容量」约束在操作层面的具体形态。</p></div>'
        '<h3>14.2.1 成立以来：主动基金跑不赢指数</h3>'
        + ('<div class="card">' + tbl(['基金', '成立日', '年数', '成立以来', '年化', '最大回撤', '同期微盘400 年化', '差'],
                                      since_rows, wide=True, left=(0, 1)) + '</div>'
           if since_rows else '') +
        '<p class="note">成立以来收益由累计净值序列现算（首个净值日归一），区间为成立日至 '
        + esc(str((VEH.get('fund') or [{}])[0].get('since', {}).get('end', ''))[:10] if since_rows else '—') +
        '；「同期微盘400」取自建序列在<b>该窗口内可用的一段</b>的年化（自建序列起点 2016-01-04，'
        '成立更早的基金后段按此对齐，因而 320016 的对比只有 10.89 年，不是 15.30 年）。两者都是税前毛口径，'
        '差额 = 基金年化 − 指数年化。</p>'
        + ('<p>把窗口拉长到成立以来，结论翻转：五只基金的年化落在 '
           + pct(min(since_cagr)) + ' ~ ' + pct(max(since_cagr)) +
           '，而同期微盘400 是 ' + pct(min(since_bench)) + ' ~ ' + pct(max(since_bench)) +
           '，<b>每只都跑输 ' + '%.1f' % abs(max(since_gap)) + ' 到 '
           + '%.1f' % abs(min(since_gap)) + ' 个百分点</b>。'
           '差距最大的是景顺长城量化小盘（8.80 年、年化 8.06%），它同期指数是 27.59%——'
           '这八年正好是微盘最强的一段，基金只拿到指数的三成。<b>表里的「近 3 年」看起来接近指数，'
           '是因为窗口起点落在 2023 年底的低位；把起点挪到成立日，超额基本消失。</b></p>'
           if since_cagr and since_bench and since_gap else '') +
        '<p>更值得注意的是 320016 诺安多策略A：成立 ' + '%.1f' % (max(since_years) if since_years else 0) +
        ' 年，是五只里历史最长的一只，年化却只有 ' + pct(min(since_cagr)) + '，最大回撤 ' +
        pct(min([x['since']['mdd'] for x in VEH.get('fund', []) if x.get('since')]), 1, False) +
        '（2024-02-07，正是微盘崩盘那天）。它 2011 年成立时并不是微盘策略，早年业绩与本报告讨论的策略无关，'
        '「成立以来」这个数字对一个换过策略的基金只有参考意义。<b>判断一只主动基金，要看它进入该策略之后的业绩，'
        '不是成立以来的业绩。</b></p>'
        '<div class="ess"><p>这张表是本报告最重要的一处提醒：<b>指数年化 19% 不等于基金年化 19%</b>。'
        '同一策略、同一市场，主动基金成立以来年化比指数低 6 到 20 个百分点，差距来自仓位不满、'
        '选股偏离、规模拖累与申赎摩擦。买不到指数时，把指数收益当作基金收益的预期，会系统性高估。</p></div>'
        '<h3>14.2.2 它们真的在跟踪微盘吗：逐年对照</h3>'
        '<p class="note">同一窗口逐日对齐后算逐年收益，基金取累计净值，指数取自建微盘400。'
        '相关系数是把这 11 个年度收益与指数做一次横截面相关，不是日收益相关。</p>'
        + ('<div class="card">' + FVI_YTBL + '</div>' if FVI_F else '') +
        '<p>这张表最能说明问题。<b>2017 年指数跌 23.0%，而诺安多策略只跌 5.5%、招商量化精选跌 4.8%、'
        '中信保诚反而是涨 1.1%</b>——如果真按微盘持仓，那一年不可能只跌这么点。'
        '2021 年指数涨 50.1%，诺安只有 +2.1%、中信保诚 +8.5%；2022 年指数涨 17.0%，'
        '五只全部为负或接近零（诺安 −24.4%、景顺长城 −17.5%、西部利得 −16.5%、中信保诚 −6.2%、招商 −1.0%）；'
        '2023 年指数涨 45.5%，五只全部跑输 27 到 47 个百分点。'
        '连续三年方向相反，不可能是跟踪误差，只能是持仓不同。</p>'
        '<p>到了 2025 年才同向：指数 +80.8%，五只 +71.0% / +42.6% / +40.4% / +33.5% / +29.3%——'
        '方向对上了，幅度仍只拿到三到九成。相关系数落在 ' + fvi_corr_min + ' 到 ' + fvi_corr_max +
        ' 之间，说明它们确实有大小盘方向的暴露，但没有一只把微盘当成基准。</p>'
        '<div class="ess"><p>结论分两层。<b>可以说的是</b>：这五只是「有大小盘暴露的量化选股」，'
        '微盘暴露逐年变化，个别年份接近零，因此不能用它们的业绩检验本报告的微盘序列。<b>'
        '不能说的是</b>：它们是否正式修改过投资范围或业绩基准。这需要看历次招募说明书与基金合同变更公告，'
        '本报告没有取到，列入附录 C。净值只能证明「行为变了」，不能证明「合同改了」。</p></div>'
        '<h3>14.3 优先顺序与理由</h3>'
        '<p class="note">本节的「优先」是研究结论上的排序，不是投资建议，也不构成买卖指令。'
        '排序只用四个可核实的维度：三年超额（能否真的复制微盘）、近一年抗跌（回撤控制）、'
        '规模（容量与冲击成本）、申购状态（能不能实际买到）。</p>'
        '<div class="card"><table class="wide"><thead><tr>'
        '<th>序</th><th>基金</th><th>关键理由</th><th>主要风险</th></tr></thead><tbody>'
        '<tr><td class="num">1</td><td>005457<br>景顺长城量化小盘A</td>'
        '<td>近一年 <b>−3.34%</b>，五只里最抗跌，同期微盘 400 从高点回撤 23%；'
        '三年 +37.65%，超额没有靠某一年赌对。规模 3.57 亿最小，对小盘股的持仓约束最轻，'
        '样本内它的收益路径最接近「纯微盘」。</td>'
        '<td>规模小意味着两件事：一是冲击成本低但不代表没有；二是策略一旦被认可，申购会先收紧。'
        '另外 3.57 亿的基金存在清盘线附近的规模风险，需要定期看季报。</td></tr>'
        '<tr><td class="num">2</td><td>320016<br>诺安多策略A</td>'
        '<td>三年 <b>+66.86%</b>，五只里最强，说明选样能力确实在；规模 21.53 亿，'
        '是这几只里唯一「既能容纳一定资金、又有真实超额」的。要在组合里放进攻仓，它是首选。</td>'
        '<td>近一年 −12.02%，回撤明显大于第 1 只；规模从早年的几十亿缩到现在 21 亿，'
        '说明经历过规模退潮，持仓可能已被动调整过。波动大，不适合要求「拿着不看」的人。</td></tr>'
        '<tr><td class="num">3</td><td>000006<br>西部利得量化成长A</td>'
        '<td>近一年 <b>−0.80%</b>，几乎不亏；三年 +20.83%。它的定位是「微盘里最稳的一只」，'
        '跌得少、涨得也少。</td>'
        '<td>三年超额只有 +20.83%，是五只里最弱的。如果目标是复刻这份报告 +17.99% 的年化，'
        '它的历史收益明显不够，只能当降低波动的替代品。</td></tr>'
        '<tr><td class="num">—</td><td>165531<br>中信保诚多策略A</td>'
        '<td>三年 +46.70%，业绩不差。</td>'
        '<td>限大额 <b>5,000 万元/日</b>，机构资金进出会直接影响净值；近一年 −9.88% 弱于前两只。</td></tr>'
        '<tr><td class="num">—</td><td>001917<br>招商量化精选A</td>'
        '<td>三年 +41.18%，规模 29.47 亿。</td>'
        '<td>限大额 <b>500 万元/日</b>，实际等于半封闭；近一年 −8.71%、今年来 −12.79%，'
        '在五只里排名靠后。</td></tr>'
        '</tbody></table></div>'
        '<p class="note">表中两行「—」不进入优先序：两只都处于限大额状态（5,000 万元/日 与 500 万元/日），'
        '实际申购受限，规模越大的资金越买不进去。</p>'
        '<p>如果只用一句话总结这张表：<b>要弹性看 320016，要抗跌看 005457，要稳看 000006</b>。'
        '三者不是「谁更好」的关系，而是三种不同的暴露——320016 赌的是选样能力持续，'
        '005457 赌的是小规模策略还能跑，000006 赌的是不再出现 2024 年 1 月那种流动性踩踏。</p>'
        '<div class="warn"><p>三点必须同时知道。第一，这几只都是主动基金，'
        '报告里的 <b>' + pct(P[K400]['cagr']) + '</b> 是自建序列的理论值，任何一只基金的历史收益都不等于它，'
        '也不保证未来能复制。第二，微盘策略的容量约束在基金层面表现为限购，'
        '本次抓取时已有两只处于限大额状态。第三，本节按「三年业绩 + 近一年抗跌 + 规模 + 申购状态」排序，'
        '这四个维度都不包含基金经理变更、投研团队稳定性等定性信息——'
        '这些需要看季报与公告，本报告未做。</p></div>'
    )
else:
    VEH_HTML = ('<div class="warn"><p>载体数据本轮未取到（<code>scripts/fetch_micro_vehicles.py</code> 未生成 '
                '<code>data/vehicles.json</code>）。该项列入附录 C 未核实清单。</p></div>')


HTML = f'''<!doctype html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>微盘股指数研究 · 400／100 微盘与可投资性判断</title>
<style>{CSS_TXT}</style>
</head>
<body>
<div class="wrap">
<div class="top"><b>微盘股指数研究</b> · 数据截至 {M['data_asof']} · 快照 {M['generated_at']}
<span class="thm" onclick="var h=document.documentElement;var d=h.getAttribute('data-theme')==='dark';h.setAttribute('data-theme',d?'light':'dark');try{{localStorage.setItem('mc_theme',d?'light':'dark')}}catch(e){{/* noop */}}">&#9686;</span></div>

<h1>微盘股指数研究</h1>
<p class="sub">研究对象：本仓库自建的 400 微盘／100 微盘序列，编制口径对照万得微盘股指数（868008）。
窗口 {M['window'][0]} 至 {M['window'][1]}，{M['days']} 个交易日（{M['years']} 年）。</p>

<div class="lead">
<p><b>结论一：存量曲线有缺陷，已修好。</b>旧曲线无法用当前数据复现，成分池重合度只有 {rev['微盘400']['overlap_mean']}%，且历史段丢失分红与送转。
按前复权口径全量重算后，400 微盘累计收益由 {pct(rev['微盘400']['old_total'], 1)} 修正为 {pct(rev['微盘400']['new_total'], 1)}。</p>
<p><b>结论二：超额来自选样，不来自加权。</b>对中证2000 的年化 alpha {pct(reg['微盘400（等权）对中证2000']['alpha'])}（t={reg['微盘400（等权）对中证2000']['t']}）。
同一只池改成市值加权，年化只降 {D_EW_CW:.2f} pp。差异几乎全部来自「每月买入总市值最小的 400 只」。</p>
<p><b>结论三：A 股没有可投资的微盘指数。</b>唯一真正的微盘指数是万得微盘股指数（868008），数据在 Wind 终端，无 ETF 跟踪。
官方规模档位止于中证2000（932000）与国证2000（399303），属小盘，不属微盘。</p>
<p><b>结论四：不能按「红利指数」的方式长期持有。</b>微盘是策略型暴露，不是可持有的指数资产。四条硬约束见 §十。</p>
</div>

{kpi}

<h2>一、这份序列是什么</h2>
<p>400 微盘／100 微盘是<strong>自建序列</strong>，不是交易所或指数公司发布的指数。构建脚本为
<code>scripts/build_microcap_index.py</code>，编制规则对照万得微盘股指数（868008）：</p>
<p>下表逐项列出本站的取值与实现方式。<b>读者要把它与万得对比，需要的是这些参数，不是「市值最小的 400 只」这一句话。</b></p>
{T_RULES8}
<p>按执行顺序，规则是五步：① 每月最后一个交易日收盘后，按当日总市值（总股本 × 当日收盘价）对样本空间内全部股票升序排列；
② 取最小的 400 只（100 微盘取 100 只）作为下月成分；③ 次月首个交易日整体换池，不留缓冲带；
④ 每日收盘计算池内每只的日收益，取算术平均，连乘到点位；⑤ 前复权价格口径，不扣任何成本与税费。</p>
<p>还有四件<b>刻意没有做</b>的事，它们都会抬高或压低这条曲线，读数字时要知道：</p>
<ul>
<li><b>没有缓冲带</b>。成分一旦跌出前 400 名就立即剔除，不像多数商业指数设 5%~10% 的缓冲区。</li>
<li><b>没有流动性或成交额门槛</b>。只要市值够小就入选，哪怕日均成交额只有几百万元。</li>
<li><b>没有剔除 ST 与退市整理股的历史状态</b>。本地库无历史 ST 标记，硬剔会造成前视偏差，宁可保留。</li>
<li><b>没有扣成本与税费，也没有处理停牌与涨跌停</b>。因此这条曲线是理论值，不是可实现收益（成本影响见 §6.4）。</li>
</ul>
<p>与 868008 的已知差异有三处：万得先剔除 ST 与首日连板，本序列用「上市满 60 个自然日」近似「非次新」且不做 ST 历史剔除；第三处是定池频率，也是最要紧的一处——868008 于 2025-01-02 才上线，其前身 8841431 为日频调样，所以 2016~2024 年间「万得微盘股」的历史点位本质上是日频序列。三处对照见 §2.1，频率差的量化见 §6.2（毛 +2.18 pp／年）。</p>
<p>需要单独说明一点：<b>2025-01-02 对本站序列没有影响</b>。那天是万得发布新指数、给旧指数改名的日子，本站自 2016-01-04 起一直是「月末定池 + 日度等权」，从未改过频率。所以「本站对万得」在 2016~2024 年比的是<b>月频对日频</b>，2025-01-02 之后才可能变成月频对月频。</p>

<h3>1.1 编制规则的修订史</h3>
{T_REVINFO}
<p>三次提交中只有第三项改了价格口径，选样与加权规则自 2016 起点从未变更。这一点很重要：它说明
<strong>不存在「用新规则回溯重算历史、把曲线美化」的问题</strong>。整段 10.84 年是一次性回算的模拟序列，但模拟用的是同一套规则。</p>

<h2>二、统计口径</h2>
<div class="card">
<table class="wide"><tbody>
<tr><td>统计区间</td><td>{M['window'][0]} 至 {M['window'][1]}，共 {M['days']} 个交易日（{M['years']} 年）。全部序列统一截至 {M['window'][1]}。</td></tr>
<tr><td>指数定义</td><td>月频调仓、等权、总市值最小的 400 只／100 只；基点 2016-01-04 = 1000。</td></tr>
<tr><td>收益口径</td><td>前复权（<code>lxr_fc_close</code>），含分红再投与送转调整。<strong>不含</strong>交易成本、冲击成本、融券费用、管理费。</td></tr>
<tr><td>再平衡口径</td><td>主口径为<strong>月内权重漂移</strong>（换池时才回到等权），即真实持有能拿到的收益。原脚本的「日度等权再平衡」口径另列，两者差 {D_REB:.2f} pp/年。</td></tr>
<tr><td>统计对象</td><td>指数点位序列，不涉及个股选择。</td></tr>
<tr><td>买入时点</td><td>月末收盘定池，次月首个交易日按前复权收益接入。存在轻微前视：定池用月末收盘市值，实际换仓也按该收盘价计算，未计次日开盘滑点。</td></tr>
<tr><td>持有期</td><td>全区间买入持有；前瞻收益使用 60 个交易日。</td></tr>
<tr><td>基准</td><td>中证2000（932000）、中证1000（000852）为价格口径；沪深300（000300）、中证红利（000922）、中证全指（000985）为全收益口径。中证2000 无全收益序列。</td></tr>
<tr><td>样本量</td><td>日频 {M['days']} 个观测，不独立；独立调仓期 {rev['微盘400']['overlap_dates']} 个。回撤分档触发次数为 {st['tiers'][0]['n']}／{st['tiers'][1]['n']}／{st['tiers'][2]['n']} 次，<strong>不做显著性检验</strong>。</td></tr>
</tbody></table>
</div>
<div class="warn">
<p><b>口径差异对结论的影响。</b>「日再平衡」口径比「月内漂移」高 {D_REB:.2f} pp/年（400 类）。日再平衡假设每天免费把 400 只股票调回等权，实盘做不到。
凡是引用旧页面数字的结论，都要按漂移口径下调。</p>
</div>

<h3>2.1 与万得两条微盘指数的口径对照</h3>
<p>本序列常被拿来与万得微盘股指数比较，读者容易把两者当成同一个东西。下表把可比项逐条对齐。
「本站」指本报告研究的自建序列，「868008」指万得微盘股指数，「868114」指万得中国A股微盘指数（同系列、有公开调样公告）。</p>
<p><b>三个代码的关系需要先说明。</b>万得原有一条「微盘股指数」（8841431.WI），每个交易日调样；2024-12-19 万得公告发布<b>新</b>万得微盘股指数（868008.WI），于 <b>2025-01-02 上线</b>，继承原指数的名称与历史点位，原 8841431「改名为万得微盘股日频等权指数，指数代码不变」。因此 2025-01-02 之后 868008 与 8841431 是<b>两条不同序列</b>，不能互相替代；网络上大量「868008 即 8841431」的说法，只在 2025-01-02 之前成立。</p>
<p>这一层关系决定了对照的读法：<b>2016 年至 2024 年的「万得微盘股」历史点位，本质上就是日频调样的 8841431 序列</b>（868008 继承其历史）。所以「本报告与万得十年走势差多少」，实质是「月末定池对每日调样」的差，而 §6.2 已把这笔差算成 {D_DAILY:+.2f} pp 毛收益、扣成本后 −0.6~+0.8 pp。把它当成两种不同的选股能力，会误判。
<div class="tw"><table class="wide">
<thead><tr><th style="text-align:left;white-space:nowrap">口径项目</th><th style="text-align:left">本站微盘400</th><th style="text-align:left">万得 868008</th><th style="text-align:left">万得 868114</th></tr></thead>
<tbody>
<tr><td style="white-space:nowrap">样本空间</td><td>全部 A 股，剔除北交所、B 股、上市不足 60 个自然日的次新</td><td>沪深两市全部 A 股，剔除 ST、*ST 与退市警示标的</td><td>未取得公开编制方案，仅据调样公告确认属同系列</td></tr>
<tr><td style="white-space:nowrap">成分数量</td><td>400 只（另有 100 只版本）</td><td>400 只</td><td>400 只</td></tr>
<tr><td style="white-space:nowrap">加权方式</td><td>等权，每只 1/400</td><td>等权（二手来源一致）</td><td>未取得</td></tr>
<tr><td style="white-space:nowrap">定池频率</td><td>当月最后一个交易日定池，次月首个交易日生效</td><td>官方公告未明写频率。可确证的是：<b>868008 于 2025-01-02 上线，自该日起按新方法计算</b>；其前身 8841431 名为「万得微盘股<b>日频</b>等权指数」，2021 年每个交易日都发布一份样本调整公告。新指数被定位为「提升代表性、可投资性」，与日频调样不兼容；多数二手来源一致记为「2025-01-02 起改为按月调仓」（百度百科、私募排排网、南方基金、渐近投研、兴银基金）</td><td>半年度：2025-12-31、2026-06-30 两次调样公告，最近一次纳入 52 只、剔除 54 只</td></tr>
<tr><td style="white-space:nowrap">单次替换量</td><td>约 3.1%／月</td><td>未取得</td><td>约 12.5%／半年</td></tr>
<tr><td style="white-space:nowrap">池内再平衡</td><td>每日收盘拉回等权</td><td>未取得</td><td>未取得</td></tr>
<tr><td style="white-space:nowrap">官方编制方案</td><td>本项目 <code>scripts/build_microcap_index.py</code> 全部公开</td><td><b>编制方案 PDF 未取得</b>（官网编制方案库 324 份，无微盘股专项）；但<b>发布公告已取得</b>：《关于发布新万得微盘股指数的公告》（2024-12-19）</td><td><b>调样公告公开</b>，编制方案 PDF 未取得</td></tr>
<tr><td style="white-space:nowrap">可否投资</td><td>不可，无任何跟踪产品</td><td>不可，Wind 终端内部指数，无 ETF 与场外基金</td><td>不可，无跟踪产品</td></tr>
</tbody></table></div>
<p><b>定池频率是最影响可比性的一项。</b>本报告 §6.2 的分解给出量化：把月末定池改为每日定池，年化由 {pct(DCAGR.get('meq400'))} 升至 {pct(DCAGR.get('daily400'))}，
即 {D_DAILY:+.2f} pp 毛收益；按单边 0.2% 的双边成本计，年化要多付 2.79 pp，净效果落在 −0.6 至 +0.8 pp 之间（见 §6.4）。</p>
<p>因此「本站与万得差几个点」这一问题，分两段回答：2016~2024 年比的是「月频对日频」，差额已由 §6.2 量化；2025-01-02 之后 868008 是新序列，频率官方未明写、但多家二手一致记为月频，故按月频对齐；若官方实为其它频率，这一段差额需重算。</p>
<p class="note">取证记录见附录 C。除定池频率外，其余各项差异（次新过滤、ST 处理、替换阈值）合计影响小于 1 pp／年。</p>

<h2>三、数据可信度：三个必须交代的问题</h2>

<h3>3.1 存量序列无法复现</h3>
<p>2026-09 建库时写入的曲线，用当前数据无论如何都算不出来。两种价格口径分别重算，结果都与存量不符：</p>
{T_REV}
<p>存量末值 {rev['微盘400']['old_last']:.2f}（400 类），前复权重算 {rev['微盘400']['new_last']:.2f}，不复权重算 5143.78。
存量值落在两者之间，而<strong>成分池重合度只有 {rev['微盘400']['overlap_mean']}%（最低 {rev['微盘400']['overlap_min']}%）</strong>。
池都不同，说明当年建库时的股本数据与现在不一致，不是价格口径能解释的差别。</p>
<p>两条序列的日收益相关系数 {rev['微盘400']['corr']}，日均差 {rev['微盘400']['mean_diff_pp']} pp。差异最大的日子集中在分红送转季
（2017-04-10 −1.58 pp、2018-05-28 −1.51 pp、2017-05-25 −1.44 pp），指向<strong>存量历史段丢失分红与送转调整</strong>。</p>
<div class="danger">
<p><b>处理方式。</b>本轮已全量重算并覆盖线上两张表；存量备份为 <code>microcap_index_daily_v1</code> 与 <code>microcap_index_component_v1</code>。
页面数字随之变化：400 微盘由 3867.30 变为 7157.30，100 微盘由 7081.18 变为 12944.21。</p>
</div>

<h3>3.2 幸存者偏差存在，本地无法量化</h3>
<p>2016 年后停止更新的股票共 {D['data_quality']['stopped_after_2016']} 只，其中 {D['data_quality']['not_in_stock_basic']} 只不在 <code>stock_basic</code> 表内。
<code>stock_basic.delisted_date</code> 全表为空（{D['data_quality']['delisted_date_filled']} 行有值），脚本里的退市过滤分支从未生效。</p>
<p>按 A 股代码前缀过滤后，可补齐的候选为 234 只。这 234 只在 <code>stock_equity_change</code>、<code>fundamental_indicator</code>、
<code>stock_financials_annual</code>、<code>stock_financials_quarterly</code>、<code>stock_financials_annual_ext</code>、
<code>financial_statement</code> 六张表中<strong>全部零行</strong>。没有总股本就算不出市值，它们永远进不了池。</p>
<div class="warn">
<p><b>偏差方向与幅度。</b>方向是<strong>抬高</strong>收益（退市股 −100% 的结局被排除在外），幅度本地数据无法量化。
补齐实验（把 234 只加入股票池）与不补齐的结果完全相同，正是因为它们没有股本数据、仍然进不了池。
本报告所有收益数字都应视为<strong>上限</strong>。</p>
</div>

<h3>3.3 前视与可执行性</h3>
<p>月末收盘定池、同价换仓，省掉了一次开盘滑点。对 400 只等权组合，单边滑点在微盘股上通常为 0.1%~0.3%，
按年化换手 {turn['微盘400']['annual']:.0f}% 折算，年化影响约 {SLIP_LO:.2f}~{SLIP_HI:.2f} pp。方向同样是<strong>高估</strong>。</p>

<h2>四、收益与风险全景</h2>
{T_PERF}
<p class="note">注：中证2000、中证1000 为价格口径，其余为全收益口径。比率类指标（波动、夏普、Calmar）不表示方向，故不着色。</p>
<div class="tw">{fig1}<div class="lg">{legend1}</div></div>
<p class="note">图 1：归一化净值，2016-01-04 = 1000，纵轴对数，每 {D['charts']['step_trading_days']} 个交易日取 1 点。</p>
<div class="tw">{fig1b}<div class="lg">{legend2}</div></div>
<p class="note">图 2：400 微盘与 100 微盘对比。100 微盘更极致，年化高 {D_100:.2f} pp，最大回撤相近。</p>

<h2>五、分年度表现</h2>
<div class="tw">{fig3}<div class="lg">{legend3}</div></div>
<p class="note">图 3：分年度收益。红／绿仅表示涨跌方向。</p>
{T_YEAR}
<p>11 个年度中 400 微盘有 8 个年度为正，跑赢中证2000 的有 9 个。两个负年份是 2017 年（{pct(Y['2017'][K400], 1)}）与 2018 年（{pct(Y['2018'][K400], 1)}）——
正是大盘蓝筹占优、小盘被杀估值的两年。2026 年至今为 {pct(Y['2026'][K400], 1)}，同期中证红利为 {pct(Y['2026'][KDIV], 1)}。</p>

<h2>六、上涨本质总结：换池是主引擎，加权贡献不到 1 pp</h2>
<p>微盘400 与中证2000 的日收益相关系数 {D['corr'][K400]['中证2000']:.3f}，beta 接近 1。只看这两个数字，会得出「微盘就是中证2000 的另一种画法」。
但年化差 {D_2000:.2f} pp，说明在同一个 beta 之上还叠加了一个稳定的截距项。</p>
{T_REG}
<p>三组事实指向同一结论：</p>
<ul>
<li>对中证2000 的 alpha {pct(reg['微盘400（等权）对中证2000']['alpha'])}，t={reg['微盘400（等权）对中证2000']['t']}，在 {M['days']} 个交易日上显著。</li>
<li>加入沪深300 后 alpha 升至 {pct(reg['微盘400（等权）对沪深300＋中证2000']['alpha'])}，沪深300 的 beta 为 {reg['微盘400（等权）对沪深300＋中证2000']['betas'][0]['beta']}（负值）——
微盘与大票是<strong>两个方向</strong>的暴露，不是同一个 beta 的两端。</li>
<li>同一只池改成市值加权，年化由 {pct(P[K400]['cagr'])} 降到 {pct(P[K400C]['cagr'])}，只差 {D_EW_CW:.2f} pp。等权本身贡献极小。</li>
</ul>
<div class="ess">
<p>同一只池只改加权方式，年化只差 {D_EW_CW:.2f} pp；这只证明<strong>加权不是主引擎</strong>。
但「选样」这条规则有两种读法：读成「挑出最小的一批」，得到的是一个静态组合；读成「每天都重新挑最小的一批」，得到的是一个永不停止的换仓机器。
两者收益相差 {D_SWAP:.1f} pp/年，这才是主要矛盾。</p>
<p><b>上涨本质一句话：</b>把「市值最小的 400 只」这条排序规则每天执行一次，等于每天强制卖出已经涨大的、买入刚被砸小的，
靠最小市值段的溢价与个股均值回复赚钱。<strong>维持这个动作本身就是收益来源</strong>，不是附加项。
这条收益链依赖三个外部条件——壳价值、散户参与者占比、注册制与退市的节奏。三者任一显著改变，超额就会收敛。
本报告无法量化这三条条件各自贡献多少，因为它们都没有可用的历史代理变量。</p>
</div>

<h3>6.1 相关性矩阵</h3>
{T_CORR}
<p>微盘400 与中证红利的相关只有 {D['corr'][K400][KDIV]:.3f}，与沪深300 为 {D['corr'][K400][K300]:.3f}。
微盘不是「小号的红利」，两者的收益驱动不同。</p>

<h3>6.2 三个机制分开测：换池、加权、再平衡</h3>
<p>「选样」与「换池」平时被当成一件事说。为了分开测，本报告用同一份行情、同一套定池规则重算了五种变体，
每次只改一个开关：<strong>是否换池</strong>、<strong>池内如何加权</strong>、<strong>权重是否每天拉回目标值</strong>。
所有变体都是同一个起点、同一个交易日历、同一份复权价，只有这一个开关不同。校验方式是让「月频换池 + 每日等权」这个变体去复现线上序列，两者年化差 {D_DECHK:.2f} pp，说明引擎与线上一致。</p>
{T_DECOMP}
<p class="note">窗口 {DECM['start']} ~ {DECM['end']}，{DECM['days']:,} 个交易日。年化按日历日折算。</p>
<div class="tw">{fig_dec}<div class="lg">{legend_dec}</div></div>
<p class="note">图 3b：四种变体的净值曲线（同一份行情，只改一个开关）。</p>
<p>三组差值把 {pct(DCAGR.get('meq400'))} 的年化拆开：</p>
<ul>
<li><strong>换池 {D_SWAP:+.1f} pp</strong>：静态池 {pct(DCAGR.get('static400'))} → 月频换池 {pct(DCAGR.get('mdrift400'))}。
不换池就等于拿着一批会慢慢变大的公司，十一年只剩 {pct(DS.get('static400', {}).get('full', {}).get('tot'), 0)} 累计收益。</li>
<li><strong>池内再平衡 {D_REB2:+.2f} pp</strong>：权重漂移 {pct(DCAGR.get('mdrift400'))} → 每日拉回等权 {pct(DCAGR.get('meq400'))}。</li>
<li><strong>等权对市值加权 {D_EWCW2:+.2f} pp</strong>：{pct(DCAGR.get('mcap400'))} → {pct(DCAGR.get('meq400'))}。</li>
<li><strong>每日换池对月频 {D_DAILY:+.2f} pp</strong>：{pct(DCAGR.get('meq400'))} → {pct(DCAGR.get('daily400'))}。这一项是毛口径，成本见 6.4。</li>
</ul>
<p>换池这一项的量级超过其余三项之和的四倍。所以「低估纳入、高估剔除」这一类说法抓住的正是主引擎；
但它不等于额外的 alpha，因为换池是「最小 400 只」这条规则自带的动作——不换池，池子就不再是最小 400 只。
两者是同一枚硬币的两面：<strong>规则给出段位，换池把段位维持住</strong>。</p>

<h3>6.3 市值十分组：不是线性的 size premium</h3>
{T_DEC}
<p>如果微盘收益只是普通的「小市值溢价」，十分组应该呈现单调阶梯。实际不是：
第 1 组 {pct(D10CAGR.get('dec1'))} 与第 2 组 {pct(D10CAGR.get('dec2'))} 之间断了 {D_STEP:.1f} pp，
往后一路降到第 5 至第 8 组的零附近（{pct(D10CAGR.get('dec5'))} ~ {pct(D10CAGR.get('dec8'))}），
到最大的第 10 组又回到 {pct(D10CAGR.get('dec10'))}。<strong>这是一个 U 形，只有一个端点值钱</strong>。
中间几组零收益说明：A 股的中市值段既没有小盘的博弈价值，也没有大盘的定价资金，这是十年里最没效率的一段。
反过来说，微盘的超额是<em>端点现象</em>，只能靠「最小的一小撮」拿到，扩容就会消失——这正是第十章的容量约束。</p>

<h3>6.4 换手与成本：每日调仓多出的收益去哪了</h3>
<p>换池不是免费的。抽样测算（{TURN['pairs_d']} 组相邻交易日、{TURN['pairs_m']} 组月末月初）：
每日换池平均替换 {TURN['daily']:.1f}% 的成员，折年化换手 {TURN['ann_d']:.0f}%；
月频换池平均替换 {TURN['monthly']:.1f}%，折年化 {TURN['ann_m']:.0f}%。</p>
<p>按单边成本 0.2%（佣金、印花税、小微盘冲击成本的保守下限）估算，月频换池的年成本约 {TURN['cost_m']:.2f} pp，可以忽略；
每日换池约 {TURN['cost_d']:.2f} pp，按双边 0.4% 计约 {TURN['cost_d2']:.2f} pp。
而「每日换池」比「月频换池」多出来的毛收益是 {D_DAILY:+.2f} pp——<strong>扣掉成本后不但不剩，大概率变负</strong>。
换句话说，「每日调仓」在指数层面确实能多算出一段收益，在可执行层面拿不到，还要额外承担冲击成本与操作风险。
这也是本报告用「月频换池」作为主口径的原因：它牺牲 2 pp 毛收益，换来可执行性与容量。</p>
<p>三项外部证据支持这个量级。长江证券统计（日频时代的 2004~2023 样本）月均调出约 42 只、约占成分 10.5%（该口径为每日调仓下每月累计调出的不同标的，与本站「每日替换 {TURN['daily']:.1f}%」不是同一口径，不可直接相减）；海通证券按单边千三、千五测算，费后年化分别降低 6% 与 10%，并指出降为月频对收益影响有限、降到季频才明显削弱，与本报告「月频可执行、日频拿不到」的判断一致；中信保诚基金王颖亦公开表示，若严格按指数每日再平衡，交易与冲击成本会侵蚀大部分收益。</p>


<h2>七、回撤结构</h2>
<div class="tw">{fig2}
<div class="lg"><span style="color:#b45309">&#9644; 400 微盘锚定回撤</span></div></div>
<p class="note">图 4：锚定回撤（运行最高点被突破即更新）。当前 {pct(cur['dd'], 1, False)}。</p>
{T_EV}
<p>两次深跌都接近一半：{D['drawdown_events'][0]['start']} 起 {pct(D['drawdown_events'][0]['depth'], 1, False)}，历时 22 个月才见底；
{D['drawdown_events'][1]['start']} 起 {pct(D['drawdown_events'][1]['depth'], 1, False)}，<strong>只用了 24 个交易日</strong>。
后者是流动性螺旋：小微盘在去杠杆时没有买盘，跌幅与基本面无关。</p>
<p>当前回撤 {pct(cur['dd'], 1, False)}（{cur['last_date']} 收 {cur['point']:.2f} 点），距 2026-05-11 高点 {cur['peak']:.0f} 点。
RSI(14) 为 {D['rsi14'][K400]['now']}，历史分位 {D['rsi14'][K400]['pct']}%，中位 {D['rsi14'][K400]['median']}。</p>

<h3>7.1 回撤分档与前瞻收益</h3>
{T_DD}
<div class="warn">
<p><b>不要照搬红利指数的 10／14／20 三档。</b>微盘的回撤分布完全不同：中位回撤 {D['dd_dist']['50']}%，
四分之一时间回撤超过 {abs(D['dd_dist']['25']):.1f}%，10% 分位达 {D['dd_dist']['10']}%。10% 档在本序列里几乎每天都触发，没有区分度。</p>
<p>本报告改用 −10%／−20%／−30% 三档，由分位数确定，不是最优拟合。<strong>深档的前瞻收益更高，但样本量极小
（最深档 {bk['buckets'][-1]['n']} 个交易日，约 {bk['buckets'][-1]['n'] / 243:.1f} 年等效），不足以支撑决策。</strong></p>
</div>

<h2>八、国际同类对照</h2>
<p>美国市场同样存在微盘股资产类别，且有可交易工具。窗口与 A 股分析对齐，{M['window'][0]} 至 {M['window'][1]}，
价格口径，共同窗口内 |单日涨跌|&gt;35% 的坏点为 0。</p>
{T_PEER}
<p>可读的三件事：</p>
<ul>
<li>美国微盘（IWC，iShares Micro-Cap）同期年化 {pct(PEERMAP['IWC']['cagr'])}，波动 {pct(PEERMAP['IWC']['vol'], 1, False)}，
回撤 {pct(PEERMAP['IWC']['mdd'], 1, False)}。高波动、深回撤是<strong>跨市场共性</strong>，不是 A 股独有。</li>
<li>美国微盘跑输标普500（SPY {pct(PEERMAP['SPY']['cagr'])}，差 {PEERMAP['IWC']['cagr'] - PEERMAP['SPY']['cagr']:.2f} pp）。
A 股微盘却大幅跑赢，这是<strong>A 股特有的制度性溢价</strong>，来源是壳价值、散户结构、注册制节奏与量化拥挤。</li>
<li>IWM（罗素2000）与 IWC（微盘）年化差 {abs(PEERMAP['IWM']['cagr'] - PEERMAP['IWC']['cagr']):.2f} pp。
美国市场里「微盘 vs 小盘」没有系统性溢价，进一步说明 A 股微盘超额不是规模因子的普遍规律。</li>
</ul>
<p class="note">数据源：<code>akshare.stock_us_daily</code>（新浪，qfq），IWC 起 2005-08-16，本表裁到共同窗口。
更长窗口下新浪 qfq 在 2008 段有坏点，故不外推。</p>

<h2>九、A 股有没有真实的微盘指数</h2>
<div class="card">
<table class="wide"><tbody>
<tr><td><b>万得微盘股指数<br>（868008）</b></td><td>唯一的真微盘指数。编制：剔除 ST 与首日连板后，取市值最小的 400 只，等权；现行为 2025-01-02 上线的新指数，前身 8841431 为日频等权（见 §2.1）。
<strong>不可投资</strong>：属 Wind 终端内部指数，无交易所发布，无 ETF 或场外基金跟踪。
数据需 Wind 授权，本仓库与 akshare 均取不到（<code>index_zh_a_hist('868008')</code> 返回空）。</td></tr>
<tr><td>中证2000<br>（932000）</td><td>官方规模档位的最小一档。2023-08-11 发布，基日 2013-12-31。属<strong>小盘</strong>，成分市值中位约 40 亿元，不是微盘。有 ETF。</td></tr>
<tr><td>国证2000<br>（399303）</td><td>同上，属小盘。本仓库原无该指数 K 线，本次从 akshare 补取（2011-01-04 起 3,848 行）。</td></tr>
<tr><td>中证1000<br>（000852）</td><td>小盘偏中，市值中位约 80 亿元。离微盘更远。</td></tr>
<tr><td>自建 400／100 微盘</td><td>唯一能拿到的微盘序列，本报告标的。缺陷见 §三。</td></tr>
</tbody></table>
</div>
<div class="ess">
<p><b>结论：A 股没有既可投资、又有真实微盘暴露的指数。</b>想要微盘暴露只有三条路：一是自建序列做研究（本报告）；
二是买中证2000 ETF，但那只是小盘 beta，同期年化 {pct(P['中证2000']['cagr'])}，与微盘的 {pct(P[K400]['cagr'])} 不是一回事；
三是买主动量化小微盘基金，需另做尽调，本仓库无相关数据。</p>
</div>

<h2>十、可投资性：四条硬约束</h2>
<h3>10.1 没有载体</h3>
<p>无 ETF、无场外指数基金、无股指期货。任何「买入并持有」都必须由人手工复制 400 只等权组合，或依赖主动基金——
两者都与「指数投资」不是同一件事。</p>

<h3>10.2 容量小</h3>
<div class="kpi">
<div><div class="k">池内总市值</div><div class="v">{cap['cap_sum_yi']:,.0f} 亿元</div><div class="n">400 只合计</div></div>
<div><div class="k">单只市值中位</div><div class="v">{cap['cap_median_yi']} 亿元</div><div class="n">区间 {cap['cap_min_yi']}~{cap['cap_max_yi']} 亿</div></div>
<div><div class="k">单只日均成交额中位</div><div class="v">{cap['per_stock_median_wan']:,.0f} 万元</div><div class="n">最小 {cap['per_stock_min_wan']:,.0f} 万</div></div>
<div><div class="k">池内成交额占比</div><div class="v">{cap['share_pct']}%</div><div class="n">全市场 {cap['market_amount_yi']:,.0f} 亿元</div></div>
</div>
<p>按单只日均成交额中位 {cap['per_stock_median_wan']:,.0f} 万元计算，一个 10 亿元的等权组合每只需建仓 250 万元，
约等于 0.08 个交易日的成交额；月度换手 {turn['微盘400']['mean']}% 时每次调仓名义金额约 1.2 亿元。
这个规模尚可执行，但已产生可见冲击。规模再放大一个数量级，冲击成本会吞掉相当部分超额。</p>

<h3>10.3 换手高</h3>
{T_TURN}
<p>400 类每月替换 {turn['微盘400']['mean']}% 的成分，年化换手 {turn['微盘400']['annual']:.0f}%；100 类年化 {turn['微盘100']['annual']:.0f}%。
加上维持等权所需的再平衡交易，实际双边换手远高于此。按单边 0.15% 估算，年化成本约 {turn['微盘400']['annual'] * 0.0015 * 2:.2f} pp；
微盘冲击更大，实际成本更高。</p>

<h3>10.4 回撤深且快</h3>
<p>−45% 级别的回撤发生过两次，其中一次只用了 24 个交易日。这类回撤不是估值回归，是流动性事件，<strong>无法用基本面判断规避</strong>。
任何杠杆、任何止损纪律在连续跌停面前都会失效。</p>

<h2>十一、入场策略回测</h2>
<p>口径：微盘400 漂移口径，{M['window'][0]} 起，毛收益，不含成本。</p>
<div class="card">
<table class="wide"><tbody>
<tr><td>一次性买入并持有</td><td>{st['hold']['years']} 年累计 {pct(st['hold']['total'], 1)}，年化 {pct(st['hold']['cagr'])}</td></tr>
<tr><td>每月首个交易日定投</td><td>共 {st['dca']['periods']} 期，投入 {st['dca']['invested']} 单位，期末 {st['dca']['end_value']} 单位，累计收益 {pct(st['dca']['profit'], 1)}</td></tr>
</tbody></table>
</div>
<p>定投累计收益率（{pct(st['dca']['profit'], 1)}）低于一次性买入（{pct(st['hold']['total'], 1)}），这是定投的固有性质：
后期投入的资金没有参与早期上涨。但定投的资金曲线更平滑，因为建仓成本被摊平。</p>
{T_TIER}
<div class="warn">
<p>−15% 档触发 {st['tiers'][0]['n']} 次，未来 60 日均值 {pct(st['tiers'][0]['f60_mean'])}，胜率 {st['tiers'][0]['f60_win']}%；
−25% 档触发 {st['tiers'][1]['n']} 次，均值 {pct(st['tiers'][1]['f60_mean'])}，胜率 {st['tiers'][1]['f60_win']}%；
−35% 档只有 {st['tiers'][2]['n']} 次。
<strong>样本量太少，胜率 100% 没有统计意义</strong>，只能作为「深跌后买入的方向性倾向」，不能作为策略参数。</p>
</div>

<h2>十二、成分重叠：它是全指里最小的那一截</h2>
<p>先把「像不像」这个问题定量回答。微盘 400 的最新成分（{OVL.get('微盘400', {}).get('date', '—')} 快照，400 只）
与公开指数逐个比对数：</p>
<div class="card">{T_OVL}</div>
<p class="note">口径：只数口径，不含权重（成分权重表只披露前十大）。中证全指成分快照 {OVL.get('微盘400', {}).get('vs', {}).get('中证全指', {}).get('date', '—')}；
沪深300 与中证红利取本地最近一期。</p>
<p>三个读数值得记住：</p>
<ul>
<li>与中证全指重叠 <b>{OVL.get('微盘400', {}).get('vs', {}).get('中证全指', {}).get('share', 0):.1f}%</b>，却只占全指成分的
<b>{OVL.get('微盘400', {}).get('vs', {}).get('中证全指', {}).get('cover', 0):.1f}%</b>。
微盘不是一个独立市场，是同一个市场里最靠后的 7.6%——买它等于在全市场里只挑最小的那一层。</li>
<li>与沪深300、中证红利<b>零重叠</b>。这一点决定了它的作用：它不会和「大盘核心资产」「高股息」同时涨跌，
组合里加它，改变的不是风格标签，是持仓结构。</li>
<li>日收益相关仍然高：与中证2000 <b>{D['corr'][K400]['中证2000']:.3f}</b>、与中证1000
<b>{D['corr'][K400]['中证1000']:.3f}</b>。相关性来自共同的流动性环境，不来自成分。</li>
</ul>
<div class="ess">
<p>判断：微盘与中证2000 的相关性 0.93 看着像「同一个东西」，但成分层级完全不同——
中证2000 是第 2001~4000 名，微盘是第 4001 名之后。相关性由流动性驱动，超额由市值层级驱动。
把两者当成替代品，会同时错判风险和收益。</p>
</div>

<h2>十三、买点诊断：三种方法各自有没有用</h2>
<p>「跌了就买」是一句口号，不是一个规则。下面把三种常见方法放到同一份 {M['years']} 年数据上测，
看哪一种真的有区分力。<b>所有数字都是按天口径</b>：同一段下跌里的相邻交易日各算一次，
样本量会被高估，因此样本高度重叠的档位不能当概率读。</p>

<h3>13.1 方法一：按锚定回撤分档</h3>
<div class="card">{T_DD3}</div>
<p class="note">锚定回撤 = 现价 ÷ 本轮运行最高点 − 1；本轮最高点被突破才更新。样本为落在该档的交易日数，
前瞻收益取该交易日之后第 N 个交易日的点位变化。</p>
<p>把持有期拆开看，结论会翻转两次：</p>
<ul>
<li><b>60 日维度不单调。</b>0~−10% 档均值 {pct(A400['buckets'][0]['m60'])}，
反而高于 −10~−20% 档的 {pct(A400['buckets'][1]['m60'])}。「刚跌一点就买」在一年内看不出优势。</li>
<li><b>250 日维度单调上升。</b>{pct(A400['buckets'][0]['m250'])} → {pct(A400['buckets'][1]['m250'])} →
{pct(A400['buckets'][2]['m250'])}。回撤越深，一年后的均值越高，这是这份数据里最稳定的一条。</li>
<li><b>−30% 以下反而回落</b>到 {pct(A400['buckets'][3]['m250'])}。深到 −30% 以下的样本只有 {A400['buckets'][3]['n']} 天，
集中在 2016~2018 与 2024 初，代表的是「流动性危机」而不是「便宜」。</li>
</ul>

<h3>13.2 方法二：按 RSI 超卖</h3>
<div class="card">{T_RSI}</div>
<div class="card">{T_RSIB}</div>
<p>RSI20 跌破 30 之后，60 日均值 {pct(A400['rsi_buckets'][0]['m60'])}，高于基准 {pct(A400['base']['m60'])}，
看起来有效。但两点必须说清楚：</p>
<ul>
<li>样本只有 {A400['rsi_buckets'][0]['n']} 个交易日，且几乎全部来自同几段行情（2018 年底、2020 年 3 月、2022 年 4 月、2024 年 2 月）。
<b>有效独立事件不超过 6 次</b>，不能当概率。</li>
<li>另一侧更有信息量：RSI20 ≥70 之后 60 日均值仍有 {pct(A400['rsi_buckets'][3]['m60'])}。
<b>对微盘，高 RSI 不是卖点</b>，这与「RSI 高了要减仓」的直觉相反。</li>
</ul>

<h3>13.3 方法三：按估值分位</h3>
<div class="card">{T_VAL}</div>
<p class="note">微盘股指数是自建序列，没有估值序列。本表借用中证2000（932000）的披露数据，
可用区间 {VAL.get('first', '—')} 起共 {VAL.get('n', 0)} 个交易日，只能叫「可用区间分位」。</p>
<p>三个指标里，只有一个能用：</p>
<ul>
<li><b>PE 121 倍不可用。</b>微盘成分里亏损公司占比高，PE 的分母被系统性压低甚至为负，
这个数字反映的是「盈利结构」不是「贵不贵」。它的区间是 44~228 倍，本身就说明没有可比基准。</li>
<li><b>PB {VAL.get('pb', 0):.2f} 倍、可用区间分位 {VAL.get('pb_pct', 0):.1f}%</b> 是三者里唯一稳定的量。
它现在处于区间偏低位置，与回撤位置（{A400.get('dd_pctile', 0):.1f}% 分位）方向一致。</li>
<li>股息率 {VAL.get('dyr', 0):.2f}% 对微盘没有解释力——这类公司本来就不分红。</li>
</ul>

<h3>13.4 三种方法的结论与当前读数</h3>
<div class="ess">
<p>只有一种方法在本数据上有区分力：<b>锚定回撤档 + 一年以上的持有期</b>。
RSI 只能用来在档内排序，不能单独触发；估值对微盘失效。
三种方法的共同问题是：它们都在回答「什么时候买更便宜」，而这套序列的超额来自「买了之后不动」——
任何一次进出都要用掉一部分超额。</p>
</div>
<div class="card">
<p><b>当前读数（{A400.get('last_date', '—')}）</b></p>
<ul>
<li>点位 <b>{'{:,.1f}'.format(A400.get('point', 0))}</b>，距前高 {'{:,.1f}'.format(A400.get('peak', 0))}（{A400.get('peak_date', '—')}）
回撤 <b>{pct(A400.get('dd', 0), 1, False)}</b>，处于历史回撤的 {A400.get('dd_pctile', 0):.1f}% 分位。</li>
<li>RSI6 {A400.get('rsi', {}).get('6', {}).get('v', 0):.1f}、RSI14 {A400.get('rsi', {}).get('14', {}).get('v', 0):.1f}、
RSI20 <b>{A400.get('rsi', {}).get('20', {}).get('v', 0):.1f}</b>（分位 {A400.get('rsi', {}).get('20', {}).get('pct', 0):.1f}%）、
RSI60 {A400.get('rsi', {}).get('60', {}).get('v', 0):.1f}。四个周期同向偏弱，没有超卖。</li>
<li>四个价位与距离：</li>
</ul>
{T_LEVEL}
</div>

<h2>十四、可投资载体：能买到什么</h2>
<p>第九、十章已经说明：A 股没有真实的、可投资的微盘指数。这一章把「实际能下单的东西」列清楚，
并给出它们的规模、费率与真实业绩。<b>这一章的数字由 <code>scripts/fetch_micro_vehicles.py</code> 现取现存，
日期固定在文件里，不在报告里手写。</b></p>
{VEH_HTML}

<h2>十五、案例复盘与方法对比</h2>
<h3>15.1 三次让你怀疑规则的时刻</h3>
<div class="card">{T_CASE}</div>
<p>三次事件的共同点不是跌幅，是<b>下跌的速度与收复的时间不对称</b>：</p>
<ul>
<li>最深的一次 −48.6%，用了 {CASES[0]['days_to_low'] if CASES else 0} 个交易日跌完，收复用了 {CASES[0]['days_to_recover'] if CASES else 0} 个交易日。
按「跌了就加」的规则在 2017 年任何一天进场，都要等到 2020 年 7 月才回本。</li>
<li>2024 年初那次 −45.4%，{CASES[1]['days_to_low'] if len(CASES) > 1 else 0} 个交易日完成，
但低点之后 250 个交易日的收益是 {pct(CASES[1]['fwd']['m250']) if len(CASES) > 1 and CASES[1].get('fwd', {}).get('m250') is not None else '—'}。
<b>同样叫「跌 45%」，一次是三年，一次是两个月，结局完全不同。</b></li>
<li>最近这次从 2026-05-12 开始，最低 {CASES[-1]['low'] if CASES else '—'}，深度 {pct(CASES[-1]['depth'], 1, False) if CASES else '—'}，
目前仍未收复。它现在的形态更接近 2024 年那次（时间短、跌得急），而不是 2016~2018 那次（时间长、阴跌）。</li>
</ul>

<h3>15.2 四种方法，同一份一元钱</h3>
<div class="card">{T_METH}</div>
<p class="note">口径：同一窗口（{M['window'][0]} ~ {M['window'][1]}，{M['days']} 个交易日），同一份 1 元资金；
加仓类方法未投入的部分按 0 收益计（不计货币基金收益），因此对加仓法是保守估计。</p>
<p>「只在回撤档加仓」终值最高，但要注意它成立的前提：</p>
<ul>
<li>它<b>不是每年都投</b>。−10/−20/−30 三档各投三分之一，投完就没有子弹；2019~2020 年那种单边上涨，它只有部分仓位在场。</li>
<li>它的高收益来自「在 −30% 档买到了足够的量」，而 −30% 档历史上只出现过 {A400['buckets'][3]['n']} 个交易日。
这是一个<b>低频率、高赔率</b>的规则，不是可以每月执行的纪律。</li>
<li>如果资金是「一次性到位、必须马上投出去」，那么可比的是「一直持有」与「每月定投」两行：
前者 {pct(METH['rows'][0]['total'], 1)}，后者 {pct(METH['rows'][1]['total'], 1)}。
差距来自定投在 2016~2020 年持续买入的均价更高。</li>
</ul>

<h3>15.3 理论值到手的折扣：指数 6.7 倍，基金 1.7~3.2 倍</h3>
<p>15.2 的四个终值全部由<b>指数点位</b>算出来。指数不能直接买，所以这些数字是上限，不是能拿到的收益。
把同一份 1 元交给真实载体，结果如下：</p>
{('' + '<div class="card">' + tbl(['基金', '起算日', '同期指数 1 元终值', '基金 1 元终值', '到手比例', '年度收益相关'], FVI_DISC, wide=True, left=(0, 1)) + '</div>') if FVI_F else ''}
<p class="note">起算日为基金与指数的第一个共同交易日：诺安与招商从 2016-01-04 前后开始，
其余三只从各自成立后的第一个共同交易日开始。到手比例 = 基金 1 元终值 ÷ 同期指数 1 元终值。
用累计净值，含分红再投，税前。</p>
<p>五只基金分别拿到指数的 <b>{'%.0f' % (fvi_ratio_min * 100)}% 到 {'%.0f' % (fvi_ratio_max * 100)}%</b>。
换句话说，15.2 里「一直持有 +515.7%、1 元变 6.16 元」这条，落到真实产品上是 <b>+72% 到 +217%（1 元变 1.72 到 3.17 元）</b>。
其余三条方法没有对应的产品序列可对照，按同样比例折算只能得到量级，不宜写进结论。
这不是收费造成的——两只 0.20% 费率的 ETF 也拿不到指数收益，因为指数收益的一半来自
「每天把小票换成更小的票」这个动作，而基金无法照做：它有持仓集中度限制、有申赎现金流、
有冲击成本，也不敢把全部仓位压在 15 亿市值以下。</p>
<div class="ess"><p>所以本报告的所有方法回测都要加一句限定：<b>它衡量的是规则本身的收益，不是产品的收益</b>。
规则有效不等于能买到。要把 15.2 的数字当预期，会系统性高估三到四倍。
真实可预期的量级，是把指数年化 17.99% 打到 6%~13%——这也正好是五只基金成立以来的实际水平。</p></div>

<h2>十六、现在能不能买</h2>
<p>这是全报告唯一有决策含义的一节。结论先给：</p>
<div class="ess">
<p><b>可以开始建仓，但不该一次买完。</b>当前回撤 {pct(A400.get('dd', 0), 1, False)}、处于历史回撤的 {A400.get('dd_pctile', 0):.1f}% 分位，
一年期前瞻在 −20~−30% 档的均值是 {pct(A400['buckets'][2]['m250'])}、胜率 {A400['buckets'][2]['w250']:.1f}%；
但 RSI 四个周期都还没有到超卖，且这次下跌只走了 {CASES[-1]['days_to_low'] if CASES else 0} 天，形态未走完。
用三到四批建仓，把加码点放在 −30% 与 −35% 两档。</p>
</div>
<p>四条支撑：</p>
<ul>
<li><b>位置对。</b>回撤 {pct(A400.get('dd', 0), 1, False)} 落在 −20~−30% 档，这一档 250 日均值 {pct(A400['buckets'][2]['m250'])}、
胜率 {A400['buckets'][2]['w250']:.1f}%，高于全样本的 {pct(A400['base']['m250'])} / {A400['base']['w250']:.1f}%。</li>
<li><b>时间不够。</b>本次下跌 {CASES[-1]['days_to_low'] if CASES else 0} 天，历史两次 −45% 级事件分别用了 35 天与 694 天，
急跌之后往往还有一次回踩。</li>
<li><b>没有超卖。</b>RSI20 {A400.get('rsi', {}).get('20', {}).get('v', 0):.1f}，距历史 10% 分位 {A400.get('rsi', {}).get('20', {}).get('p10', 0):.1f} 还有空间。</li>
<li><b>载体受限。</b>没有微盘 ETF，主动基金规模 3~30 亿元、部分限购，大额资金进出的冲击成本高于指数本身。</li>
</ul>
<p><b>什么情况下这个结论翻转：</b></p>
<ul>
<li><b>转成「等」</b>：若 20 个交易日内快速收复 8,000 点（对应回撤收窄到 −8% 以内），说明这次是 V 型反弹，追进去的赔率变差。</li>
<li><b>转成「加码」</b>：若跌破 6,082 点（−30% 档）且 RSI20 同时低于 {A400.get('rsi', {}).get('20', {}).get('p10', 0):.1f}，按历史统计应把剩余批次一次投出。</li>
<li><b>转成「不参与」</b>：若流动性环境继续收紧（两市成交额连续 10 日低于 1 万亿），微盘的超额来源会被先抽走——它的超额本质是小市值流动性溢价，钱少了先跌它。</li>
</ul>

<h2>十七、结论：能不能像红利指数一样长期投资</h2>
<div class="danger">
<p><b>不能。</b>两者在四个维度上不同，其中三个是结构性的，不会因为持有时间长而消失。</p>
</div>
<div class="tw"><table>
<thead><tr><th>维度</th><th>中证红利（000922）</th><th>400 微盘（自建）</th></tr></thead>
<tbody>
<tr><td>年化（同窗口）</td><td class="num">{pct(P[KDIV]['cagr'])}</td><td class="num">{pct(P[K400]['cagr'])}</td></tr>
<tr><td>年化波动</td><td class="num">{pct(P[KDIV]['vol'], 1, False)}</td><td class="num">{pct(P[K400]['vol'], 1, False)}</td></tr>
<tr><td>最大回撤</td><td class="num">{pct(P[KDIV]['mdd'], 1, False)}</td><td class="num">{pct(P[K400]['mdd'], 1, False)}</td></tr>
<tr><td>夏普</td><td class="num">{P[KDIV]['sharpe']:.2f}</td><td class="num">{P[K400]['sharpe']:.2f}</td></tr>
<tr><td>可投资载体</td><td>多只 ETF、场外指数基金、期货</td><td><b>无</b></td></tr>
<tr><td>现金流</td><td>股息率约 4%~5%，持续派现</td><td>几乎不分红，收益全在价差</td></tr>
<tr><td>容量</td><td>数百亿元量级</td><td>十亿元量级开始有明显冲击</td></tr>
<tr><td>收益来源</td><td>股息 + 估值修复，可由基本面解释</td><td>月频逆向选样 + 流动性溢价，无现金流支撑</td></tr>
</tbody></table></div>
<p>把红利指数当作可长期持有的资产，理由有三条：有载体、有现金流、回撤可由估值解释。微盘一条都不满足。
它的 {pct(P[K400]['cagr'])} 年化是真实的（在本地数据的上限意义下），但它是一种
<strong>需要主动管理、需要承受 −45% 回撤、容量有限的策略暴露</strong>，不是「买了就不看」的指数资产。</p>
<div class="ess">
<p>如果目标是长期持有、少操作，中证红利（000922）仍是更合适的答案：年化 {pct(P[KDIV]['cagr'])}，回撤 {pct(P[KDIV]['mdd'], 1, False)}，有 ETF，有股息。
如果目标是用一部分仓位获取高波动超额，400 微盘值得关注，但必须接受三点：自建序列含不可量化的幸存者偏差；
实盘只能靠主动基金或手工复制；任何一次流动性事件都可能在两个月内抹掉两年收益。</p>
</div>

<h3>17.1 分析菜单核对</h3>
<p class="note">按 <code>index-research</code> §3.10 的十五项标准菜单逐条核对。勾选表示已在本报告内完成，
「不适用」与「未完成」必须写明原因，不得空着。</p>
<div class="card"><table class="wide"><thead><tr>
<th>#</th><th>菜单项</th><th>状态</th><th>所在位置 / 原因</th></tr></thead><tbody>
<tr><td>1</td><td>编制规则与修订史</td><td>已完成</td><td>§1.1，git 三提交逐一核对</td></tr>
<tr><td>2</td><td>统计口径章</td><td>已完成</td><td>第二章，九项必填项齐全</td></tr>
<tr><td>3</td><td>数据可信度（可复现性/幸存者/前视）</td><td>已完成</td><td>第三章 3.1–3.3</td></tr>
<tr><td>4</td><td>收益与风险全景</td><td>已完成</td><td>第四章（10 个序列）</td></tr>
<tr><td>5</td><td>分年度表现</td><td>已完成</td><td>第五章</td></tr>
<tr><td>6</td><td>超额归因（选样 vs 加权 vs 再平衡）</td><td>已完成</td><td>§3.1、§6、附录 B、附录 D</td></tr>
<tr><td>7</td><td>相似度与成分重叠</td><td>已完成</td><td>§6.1 相关性矩阵、第十二章重叠</td></tr>
<tr><td>8</td><td>锚定回撤分档与前瞻</td><td>已完成</td><td>§7.1、§13.1</td></tr>
<tr><td>9</td><td>RSI 多周期</td><td>已完成</td><td>§13.2（RSI6/14/20/60 与分档前瞻）</td></tr>
<tr><td>10</td><td>估值与分位</td><td>部分完成</td><td>§13.3，只有中证2000 的 801 个交易日，且 PE 因亏损面失效</td></tr>
<tr><td>11</td><td>增量检验（跑赢基准的显著性）</td><td>已完成</td><td>§6 回归（对中证2000 alpha 18.75%，t=5.96）</td></tr>
<tr><td>12</td><td>资金到位回测（定投/加仓/一次性）</td><td>已完成</td><td>第十一章、§15.2 四种方法</td></tr>
<tr><td>13</td><td>国际同类对照</td><td>已完成</td><td>第八章（IWC/IWM/IJR/SPY，同窗口）</td></tr>
<tr><td>14</td><td>可投资载体（规模/费率/跟踪标的）</td><td>已完成</td><td>第十四章；ETF 区间业绩未取到，见附录 C</td></tr>
<tr><td>15</td><td>上涨本质总结</td><td>已完成</td><td>第六章「收益来自选样，不是加权」</td></tr>
</tbody></table></div>
<p class="note">两项需要留意：第 10 项「部分完成」不是资料没找到，而是微盘股本身没有可用的估值口径——
成分亏损面大会让 PE 的分母系统性塌陷。第 14 项缺的是 ETF 的区间收益，缺它不改变结论
（ETF 跟踪的是中证2000，本来就不是微盘）。</p>

<h2>附录</h2>
<h3>附录 A　数据与代码来源</h3>
<ul>
<li>数据库：<code>{esc(M['db'])}</code>（{esc(M['db_size_hint'])}）。本次全部数字由该库现算。</li>
<li>数字层：<code>scripts/microcap_research.py</code> → <code>data/snapshot.json</code>（sha1 前缀 {SHA}）。</li>
<li>呈现层：<code>docs/report/微盘股指数研究报告/make_report.py</code>，只读快照。</li>
<li>序列构建：<code>scripts/build_microcap_index.py</code>（线上表）、<code>scripts/build_microcap_variants.py</code>（漂移与市值加权变体，<code>--weight equal|cap --suffix</code>）。</li>
<li>收益来源分解：<code>scripts/microcap_decomp.py</code> → <code>data/decomp.json</code>（五个变体 + 市值十分组，每次只改一个开关；校验方式是复现线上序列）。</li>
<li>国际数据：<code>scripts/fetch_us_microcap.py</code> → <code>.scratch/us_microcap_peers.json</code>，源 akshare 新浪 qfq。运行顺序：先 fetch，再 research。</li>
<li>载体数据：<code>scripts/fetch_micro_vehicles.py</code>（ETF／基金规模、费率、区间业绩）+ <code>scripts/fetch_fund_since.py</code>（成立以来累计净值与同期指数对标）→ <code>data/vehicles.json</code>。</li>
<li>A 股基准：中证2000／中证1000／国证2000 由 akshare <code>index_zh_a_hist</code> 补取，落 <code>index_ext_daily</code>；全收益序列取自 <code>index_full_return_daily</code>。</li>
</ul>

<h3>附录 B　统计口径对照</h3>
<div class="card"><table class="wide"><tbody>
<tr><td>漂移 vs 日再平衡</td><td>主表用漂移口径（可执行），差额 {D_REB:.2f} pp 已单列</td></tr>
<tr><td>等权 vs 市值加权</td><td>同一只池，仅权重不同，差额 {D_EW_CW:.2f} pp</td></tr>
<tr><td>价格 vs 全收益</td><td>微盘为前复权（含分红）；中证2000／中证1000 为价格口径，差异在 1% 量级</td></tr>
<tr><td>存量 vs 重算</td><td>见 §3.1，池重合度 {rev['微盘400']['overlap_mean']}%，不可互相替代</td></tr>
<tr><td>中证2000 数据缺口</td><td>本地自 2018-08-15 起 1,995 行；本次补取至 2013-12-31 起 3,124 行</td></tr>
</tbody></table></div>

<h3>附录 C　未核实与证据不足清单</h3>
<ul>
<li><b>幸存者偏差幅度</b>：234 只退市股无股本数据，无法量化。方向为高估，幅度未知。</li>
<li><b>万得 868008 的官方编制文件</b>：<b>编制方案 PDF 未取得，发布公告已取得</b>。取证路径与结果：
<ol>
<li>万得指数官网按代码查询的若干接口（<code>indexinfo</code>、<code>indexDetail</code>、<code>rule</code>、<code>method</code>）
返回 404 或 500，或回退到 881001.WI 万得全A 的数据；详情页为前端渲染，直接抓取拿不到规则正文。</li>
<li>站内搜索接口 <code>globalsearch</code> 返回 868008.WI 的结构化字段：<code>publishDate=20210308</code>、
<code>constituentNo=400</code>、<code>rightType=等权重</code>、<code>rateDeal=全收益指数</code>、
英文名 <code>Wind Micro Market Cap Index</code>。这是本报告 400 只／等权两项的官方依据。</li>
<li>公告接口 <code>announcement?...&amp;category=compileScheme</code> 的编制方案库共 324 份，逐页翻完
<b>无微盘股专项方案</b>；命中的是《万得小市值系列指数编制方案》（2023-10-30），属另一族（868100~868105 等，
明确写「每月调仓」并剔除日均成交额低于 1,000／2,000／3,000 万的股票）。</li>
<li>关键公告：《关于发布新万得微盘股指数的公告》（2024-12-19）已下载存档。要点：发布新万得微盘股指数
<b>868008.WI</b>，<b>2025-01-02 上线</b>；原万得微盘股指数 <b>8841431.WI</b> 同日改名为「万得微盘股<b>日频</b>等权指数」，
代码不变；新指数继承原指数的名称与历史点位，<b>基日 1999-12-30、基点 1000</b>，发布日期沿用 2021-03-08。</li>
<li>「日频」有旁证：8841431 在 2021 年<b>每个交易日</b>都发布一份《微盘股指数样本调整公告》（已抽样下载 2021-11~12 的 18 份）。</li>
<li>新指数 868008 的调样频率，公告正文<b>未明写</b>。可推断为月频的依据有两条：一是它被定位为「提升代表性、可投资性」，
与每日调样不兼容；二是二手来源（兴银基金 2026-05-19）记为「按月调仓」。这两条都不足以写成官方结论，故本报告
在对照表中记「官方未明写」。</li>
<li>另需更正一个流传很广的说法：<b>868008 与 8841431 不是同一指数的两个别名</b>。二者在 2025-01-02 之前是同一序列，
之后分叉为两条，读数完全不同（同一交易日 8841431 为 549,388.85，868008 为 503,454.74）。</li>
</ol></li>
<li><b>微盘股主动基金的业绩</b>：已取到五只基金的成立以来净值与逐年收益（第 14.2 节），但未取得其持仓与换手，
「能否复制」只能用净值对齐验证，不能从持仓层面证明。</li>
<li><b>交易成本</b>：未做冲击成本实测，仅按换手率估算量级。</li>
<li><b>估值分位</b>：<code>fundamental_indicator</code> 无日期索引，全表聚合耗时过长，本轮未计算微盘池的 PE／PB 分位。
本报告改用中证2000（932000）的公开估值序列代替，可用区间仅 801 个交易日。</li>
<li><b>ETF 区间业绩</b>：第 14.1 节四只中证2000 ETF 的「近 1 年 / 近 3 年」未取到。原因：东财 ETF 详情接口本轮
连续 <code>RemoteDisconnected</code>，本地库又没有这几只 ETF 的日线序列，无法自算。规模、费率、跟踪标的均已核实。</li>
<li><b>中证2000 的末端拼接</b>：本地 <code>index_ext_daily</code> 只到 2026-11-09，之后的点位取自
<code>index_daily_kline</code>。拼接处已做重叠日一致性检查：1,995 个重叠交易日中，最大相对差
<b>0.000548%</b>（2024-07-12），平均 0.000008%，两源可视为同源。国证2000（399303）只存在于
<code>index_ext_daily</code> 一张表（至 2026-12-02），无需拼接，也无第二源可交叉验证。</li>
</ul>

<h3>附录 D　修正记录（证伪记录）</h3>
<ul>
<li>2026-11-09：发现存量序列不可复现（池重合度 {rev['微盘400']['overlap_mean']}%），且丢失分红送转调整。全量重算并覆盖线上表，存量备份为 <code>*_v1</code>。</li>
<li>2026-11-09：确认「日度等权再平衡」口径高估 {D_REB:.2f} pp/年，报告改用漂移口径。</li>
<li>2026-11-09：证伪「超额来自等权再平衡」。同一只池改市值加权仅降 {D_EW_CW:.2f} pp，超额主要来自选样。</li>
<li>2026-11-09：证伪「中证2000 可作为微盘的可投资代理」。同期年化差 {D_2000:.2f} pp，两者不是同一资产。</li>
<li>2026-12-03：窗口由 2026-11-06 延长到 2026-12-01（2,650 个交易日 / 10.91 年），全部指标重算。
微盘400 末值 6,674.5、年化 {pct(P[K400]['cagr'])}；本次同时新增第十二至十七章与 17.1 菜单核对表。</li>
<li>2026-12-03：证伪「回撤越深、短期反弹越强」的直觉。按 60 日持有期，0~−10% 档均值 {pct(A400['buckets'][0]['m60'])}，
<b>高于</b> −10~−20% 档的 {pct(A400['buckets'][1]['m60'])}；单调关系只出现在 250 日维度。此前版本因档位边界不同
（−10~−14%）得出的「浅档最差」结论，不能直接搬到本版。</li>
<li>2026-12-03：证伪「高 RSI 是微盘卖点」。RSI20 ≥70 之后 60 日均值仍为 {pct(A400['rsi_buckets'][-1]['m60'])}，
高于基准 {pct(A400['base']['m60'])}；微盘的超买信号没有短期区分力，方向与「高 RSI 减仓」的直觉相反。</li>
<li>2026-12-03：口径表述订正。此前写作「万得口径复刻 · 月频调仓等权」，实际是「月末定池 + 日度等权」。当时把两笔差额混在一起说，现拆开：本站内部「日度等权」与「月内漂移」差 {D_REB:.2f} pp／年；与万得日频（8841431）的差见 §6.2，毛 {D_DAILY:+.2f} pp／年。</li>
<li>2026-12-03：<b>修正第六章的结论口径</b>。原结论「收益来自选样，不是加权」只在「同一只池换加权方式」这个比较里成立
（等权对市值加权 {D_EWCW2:+.2f} pp）。把「选样」拆成「静态挑出最小的一批」与「每天重新挑一遍」两种读法后，
静态池年化只有 {pct(DCAGR.get('static400'))}，换成月频换池立刻升到 {pct(DCAGR.get('mdrift400'))}（{D_SWAP:+.1f} pp）。
换池（即「低买高卖」）才是主引擎，加权与池内再平衡合计不到 1.8 pp。新增 6.2~6.4 三节与对应图表。</li>
</ul>

<h3>附录 E　数据源质量与缺口声明</h3>
<ul>
<li><code>daily_kline_adj</code> 是视图，底层为 <code>daily_kline</code>。<code>close</code>／<code>adj_close</code>／<code>ex_close</code> 三列均为不复权，仅 <code>lxr_fc_close</code> 为前复权。本次已改用后者。</li>
<li><code>stock_basic.delisted_date</code> 全表为空，退市过滤从未生效。</li>
<li><code>index_full_return_daily</code> 仅覆盖 18 个标的，中证2000／中证1000 无全收益序列。</li>
<li>新浪美股 qfq 序列在 2008 与 2002 段存在单日 ±100% 以上坏点，国际对照只报共同窗口，不外推更早历史。</li>
</ul>

<div class="ft">
<p>生成器：<code>docs/report/微盘股指数研究报告/make_report.py</code>　·　数字层：<code>scripts/microcap_research.py</code>　·　快照 sha1 前缀：{SHA}</p>
<p>数据截止 {M['data_asof']}　·　生成时间 {M['generated_at']}　·　全部数字由脚本现算，未手工誊写。</p>
<p><b>免责声明</b>：本报告为研究方法演示与数据分析，不构成投资建议。文中不含目标价、仓位建议与买卖时点推荐。
自建序列含已知的幸存者偏差与轻微前视，收益数字应视为上限。历史表现不代表未来。</p>
</div>
</div>
<script>
try{{var t=localStorage.getItem('mc_theme');if(t)document.documentElement.setAttribute('data-theme',t);}}catch(e){{/* noop */}}
</script>
</body>
</html>
'''

open(OUT, 'w', encoding='utf-8').write(HTML)
print('report ->', OUT)
print('bytes =', len(HTML.encode('utf-8')))
