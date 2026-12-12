#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「当日大盘交易总结」页面（market-logic）。

无人值守版：全部事实从本地库现算，叙事按规则拼装，不依赖人工注解。
与 gen_market_logic_report.py 的区别：
  · 后者需要手写 web/market-logic/data/<DATE>.json 注解，只能人工跑；
  · 本脚本零人工输入，可挂在 daily_update.py 末尾每日执行。

用法:
  python scripts/gen_daily_market_summary.py                  # 最新交易日
  python scripts/gen_daily_market_summary.py --date 2026-11-12

输出:
  web/market-logic/index.html          当日总结（用户入口）
  web/market-logic/<DATE>/index.html   同日归档
  web/market-logic/index.json          机器可读索引
"""
import argparse
import html as H
import json
import os
import re
import sqlite3
from datetime import datetime

import yaml

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'data', 'lixinger.db')
GZH_DB = os.path.join(PROJECT, 'data', 'gzh.db')
ROOT = os.path.join(PROJECT, 'web', 'market-logic')
STYLE_YAML = os.path.join(PROJECT, 'config', 'index_style.yaml')

CSS = open(os.path.join(PROJECT, '.agents', 'skills', '_shared',
                        'report-style.css'), encoding='utf-8').read()

# 本页附加样式：表格统一居中（列头与内容同轴，避免错位）；解读块用左侧强调线。
CSS_EXTRA = """
.tw table th,.tw table td{text-align:center}
.tw table th{white-space:nowrap}
.read{margin:12px 0 20px;padding:14px 18px;border-left:3px solid var(--accent);
 background:rgba(127,127,127,.075);border-radius:0 8px 8px 0;
 font-size:14px;line-height:1.9;color:var(--tx)}
.read p{margin:0 0 8px}
.read p:last-child{margin-bottom:0}
.read .lb{color:var(--accent);font-weight:600}
.pts{font-size:12.5px;color:var(--mut);margin:-6px 0 14px}
"""

JS = """
(function(){var K='ml-theme';
try{var s=localStorage.getItem(K);if(s)document.documentElement.dataset.theme=s;}catch(e){}
window.toggleTheme=function(){var c=document.documentElement.dataset.theme==='dark'?'light':'dark';
document.documentElement.dataset.theme=c;try{localStorage.setItem(K,c);}catch(e){}};})();
"""

BROAD = [('000001', '上证指数'), ('399001', '深证成指'), ('399006', '创业板指'),
         ('000688', '科创50'), ('000300', '沪深300'), ('000905', '中证500'),
         ('000852', '中证1000'), ('000985', '中证全指'), ('000510', '中证A500'),
         ('000922', '中证红利'), ('931848', '800红利低波'), ('932000', '中证2000')]

# 辅助指标（参与健康评分）的读数口径说明
SUB_METRICS = [
    ('ma50_above', '50 日均线上方占比', '%', '越高越健康'),
    ('hl_ratio', '新高/新低比', '倍', '>1 多头占优'),
    ('ad_ratio', '涨跌家数比（AD）', '倍', '>1 上涨家数多'),
    ('vol_breakout', '放量突破数', '只', '越多做多动能越强'),
    ('margin_5d', '融资余额 5 日变化', '%', '转为下降是去杠杆信号'),
    ('sector_rot', '板块轮动强度', '分', '高=轮动活跃'),
    ('fear_greed', '恐贪读数', '分', '0 极恐 / 100 极贪'),
]

SELL_SIGNALS = [
    ('dist_days_25d', 'dist_score', '抛盘日（25 日内）'),
    ('ftd_failed', 'ftd_score', '追盘日失效'),
    ('leader_top_fallen', 'leader_score', '龙头见顶'),
    ('junk_rally', 'junk_score', '垃圾股补涨'),
    ('divergence_count', 'divergence_score', '指数背离'),
    ('ma50_broken', 'ma50_score', '跌破 50 日线'),
    ('ma200_broken', 'ma200_score', '跌破 200 日线'),
    ('death_cross', 'death_cross_score', '均线死亡交叉'),
    ('ad_ratio_low5', 'ad_low5_score', 'AD 低位（5 日）'),
    ('ad_ratio_crash', 'ad_crash_score', 'AD 骤降'),
    ('hlnl_ratio_low', 'hlnl_score', '新高新低比走低'),
    ('vol_dry_up', 'vol_dry_score', '上涨无量'),
]

KEYWORDS = ['科技', '半导体', '芯片', '算力', 'AI', '军工', '新能源', '光伏',
            '白酒', '医药', '证券', '银行', '煤炭', '化工', '黄金', '红利',
            '港股', '美股', '债', '汇率', '地产', '汽车']

# 关键词 → 指数名别名。文章说的是「科技」「AI」「债」这类口语词，
# 指数名里往往不含这些字，直接子串匹配会大面积「未找到对应指数」。
KW_ALIAS = {
    '科技': ['科创50', '科创200', '科技', '科创', '创业板指'],
    '半导体': ['半导体', '芯片'],
    '芯片': ['半导体', '芯片'],
    '算力': ['算力', '人工智能', '数据中心', '云计算'],
    'AI': ['人工智能', '算力', '机器人', 'AI'],
    '军工': ['军工', '国防'],
    '新能源': ['新能源', '电池', '锂电'],
    '光伏': ['光伏'],
    '白酒': ['白酒', '食品饮料'],
    '医药': ['医药', '生物', '医疗', '创新药'],
    '证券': ['证券', '券商'],
    '银行': ['银行'],
    '煤炭': ['煤炭'],
    '化工': ['化工', '基础化工'],
    '黄金': ['黄金', '有色'],
    '红利': ['中证红利', '红利低波', '红利质量', '红利'],
    '港股': ['港股通', '恒生', 'H股'],
    '美股': ['纳斯达克', '标普', '道琼斯'],
    '债': ['国债', '债券', '政金债'],
    '汇率': ['外汇', '人民币'],
    '地产': ['地产', '房地产'],
    '汽车': ['汽车', '乘用车', '智能车'],
}

BULL_WORDS = ['涨', '反弹', '新高', '走强', '上行', '上攻', '拉升', '回暖']
BEAR_WORDS = ['跌', '回落', '走弱', '下调', '下跌', '跳水', '走低', '杀跌', '调整']


# ── 小工具 ────────────────────────────────────────────
def esc(s):
    return H.escape(str(s)) if s is not None else ''


def pct(v, nd=2):
    return '—' if v is None else f'{v:+.{nd}f}%'


def num(v, nd=0):
    return '—' if v is None else f'{v:,.{nd}f}'


def cls(v):
    if v is None:
        return ''
    return 'rise' if v >= 0 else 'fall'


def rating_label(score, rating):
    if rating in ('A', 'B'):
        return '偏强'
    if rating == 'C':
        return '中性'
    if rating == 'D':
        return '偏弱'
    return '很弱' if rating == 'E' else '—'


def sparkline(vals, w=430, h=96, color='var(--blue)', first_label='', last_label=''):
    """极简折线：只用 .chart 的样式类，不引外部库。

    上下界不画在图内（会压在曲线上），改为图下方的区间说明行；
    图内只标首尾两个点，帮助读方向。
    """
    raw = list(vals)
    vals = [v for v in raw if v is not None]
    if len(vals) < 2:
        return '<p style="font-size:12px;color:var(--mut)">序列不足，无法作图</p>'
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1.0
    pad = 8
    pts = []
    for i, v in enumerate(vals):
        x = pad + i * (w - 2 * pad) / (len(vals) - 1)
        y = h - pad - (v - lo) / rng * (h - 2 * pad)
        pts.append(f'{x:.1f},{y:.1f}')
    cap = f'区间 {lo:,.0f} ~ {hi:,.0f}'
    if first_label and last_label:
        cap = f'{first_label} {vals[0]:,.0f} → {last_label} {vals[-1]:,.0f} ｜ ' + cap
    return (f'<svg class="chart" viewBox="0 0 {w} {h}" preserveAspectRatio="none">'
            f'<polyline class="ln" style="stroke:{color}" points="{" ".join(pts)}"/>'
            f'</svg>'
            f'<div class="pts" style="text-align:center;margin:6px 0 0">{cap}</div>')


def strip_tags(s):
    """只把块级标签换成换行，行内标签直接删除，避免段落被切成单句。"""
    s = re.sub(r'<script.*?</script>', ' ', s or '', flags=re.S | re.I)
    s = re.sub(r'<style.*?</style>', ' ', s, flags=re.S | re.I)
    s = re.sub(r'</(p|div|h[1-6]|li|blockquote|tr)\s*>', '\n', s, flags=re.I)
    s = re.sub(r'<br\s*/?>', '\n', s, flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    s = H.unescape(s)
    s = re.sub(r'[ \t\u3000]+', ' ', s)
    s = re.sub(r' *\n *', '\n', s)
    s = re.sub(r'\n{2,}', '\n', s)
    return s.strip()


# ── 数据层 ────────────────────────────────────────────
def load_style():
    cfg = yaml.safe_load(open(STYLE_YAML, encoding='utf-8'))
    cats = cfg['categories']
    names, etf_codes, cat_of = {}, set(), {}
    for key in ('market', 'sector_l1', 'sector_l2', 'thematic', 'strategy', 'etf'):
        for it in cats.get(key, []) or []:
            names.setdefault(it['code'], it['name'])
            cat_of.setdefault(it['code'], key)
            if key == 'etf':
                etf_codes.add(it['code'])
    return names, cats.get('sector_l1', []) or [], etf_codes, cat_of


def q1(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return r


def gather(con, date):
    names, sector_l1, etf_codes, cat_of = load_style()
    d = {'date': date}

    # 1) 宽度：涨跌家数 / 成交额 / 平均涨幅
    d['breadth'] = q1(con, """
        SELECT SUM(CASE WHEN change_pct>0 THEN 1 ELSE 0 END),
               SUM(CASE WHEN change_pct<0 THEN 1 ELSE 0 END),
               COUNT(*), AVG(change_pct)*100, SUM(amount)/1e8
          FROM daily_kline_adj WHERE date=?""", (date,)) or (None,) * 5

    # 1b) 成交额近 5 / 20 日均值（判断当日是放量还是缩量）
    amt_rows = con.execute(
        "SELECT date, SUM(amount)/1e8 FROM daily_kline_adj WHERE date<=? "
        "GROUP BY date ORDER BY date DESC LIMIT 20", (date,)).fetchall()
    amts = [r[1] for r in amt_rows if r[1]]
    d['amt_ma5'] = (sum(amts[:5]) / 5) if len(amts) >= 5 else None
    d['amt_ma20'] = (sum(amts[:20]) / 20) if len(amts) >= 20 else None
    # 近 20 日里上涨家数占比的均值，用来判断当日是普跌还是结构分化
    d['ad_hist'] = con.execute(
        "SELECT date, SUM(CASE WHEN change_pct>0 THEN 1 ELSE 0 END), COUNT(*) "
        "FROM daily_kline_adj WHERE date<=? GROUP BY date ORDER BY date DESC LIMIT 20",
        (date,)).fetchall()

    # 2) 指数涨跌：库里的 change 字段只保留两位小数（0.02 / -0.01），
    #    低于 0.5% 的变动会被抹成 0.00%，故一律用收盘价对比前一交易日重算。
    prev_date = (q1(con, "SELECT MAX(date) FROM index_daily_kline "
                       "WHERE kline_type='normal' AND date<?", (date,)) or [None])[0]
    close_now, close_prev = {}, {}
    if prev_date:
        for dt, mp in ((date, close_now), (prev_date, close_prev)):
            for code, cl in con.execute(
                    "SELECT stock_code, close FROM index_daily_kline "
                    "WHERE date=? AND kline_type='normal'", (dt,)):
                if cl:
                    mp[code] = cl

    def chg_of(code):
        a, b = close_now.get(code), close_prev.get(code)
        if not a or not b:
            return None
        return (a / b - 1) * 100

    # 2.1) 主要指数
    broad = []
    for code, nm in BROAD:
        v = chg_of(code)
        if v is not None:
            broad.append((nm, code, v))
    d['broad'] = broad

    # 3) 指数池涨跌（用于关键词对照）：只取风格配置里的指数，剔除 ETF 与脏数据
    pool = []
    for code in names:
        if code in etf_codes:
            continue
        v = chg_of(code)
        if v is None or abs(v) > 12:   # 单日涨跌幅超过 12% 的指数行视为脏数据
            continue
        pool.append((names[code], v))
    seen, ranked = set(), []
    for nm, chg in sorted(pool, key=lambda x: -x[1]):
        if nm in seen:
            continue
        seen.add(nm)
        ranked.append((nm, chg))
    d['ranked'] = ranked

    # 4) 大盘健康分
    d['health'] = q1(con, "SELECT * FROM market_health_daily WHERE date=?", (date,))

    # 5) 卖出评分
    d['sell'] = q1(con, "SELECT * FROM market_sell_score_daily WHERE date=?", (date,))

    # 6) 行业分组健康分
    d['sectors'] = con.execute(
        "SELECT group_name, group_label, total_score, rating, position, stocks_count "
        "FROM market_health_sector_daily WHERE date=? ORDER BY total_score DESC",
        (date,)).fetchall()

    # 7) 资金活跃度 TOP10
    flows = con.execute("SELECT * FROM index_capital_flow_daily WHERE date=?", (date,)).fetchall()
    d['flow'] = {}
    for key, sk in (('10d', 'score_10d'), ('65d', 'score_65d'), ('250d', 'score_250d')):
        top = sorted(flows, key=lambda r: r[sk] or 0, reverse=True)[:10]
        d['flow'][key] = [{'code': r['stock_code'],
                           'name': names.get(r['stock_code'], r['stock_code']),
                           'score': r[sk], 'label': r['flow_label'] or '000',
                           'cat': cat_of.get(r['stock_code'], '')} for r in top]

    # 7b) 三个窗口的结构差异：短线与长线榜单的重叠、类别分布
    def _names(k):
        return [x['name'] for x in d['flow'][k]]
    sh, md, lg = _names('10d'), _names('65d'), _names('250d')
    d['flow_stats'] = {
        'short_long_overlap': len(set(sh) & set(lg)),
        'short_mid_overlap': len(set(sh) & set(md)),
        'short_only': [x for x in sh if x not in set(lg)],
        'long_only': [x for x in lg if x not in set(sh)],
        'cat_short': {},
        'cat_long': {},
    }
    for k, dst in (('10d', 'cat_short'), ('250d', 'cat_long')):
        bucket = d['flow_stats'][dst]
        for x in d['flow'][k]:
            bucket[x['cat']] = bucket.get(x['cat'], 0) + 1

    # 8) 两融聚合趋势
    # 用 daily_margin_history：daily_review_margin 的 date 装的是前一交易日数据
    # （理杏仁 mtasl 接口当日抓取，交易所 T+1 才公布余额），且有过冻结段。
    # history 可能比 K 线晚一天，故取 <= date 的最新一天，并把实际日期写进页面。
    mrow = con.execute("SELECT MAX(date) FROM daily_margin_history WHERE date<=?",
                       (date,)).fetchone()
    mdate = mrow[0] if mrow and mrow[0] else date
    tr = con.execute("""
        SELECT date, SUM(financing_balance)/1e8, SUM(securities_balance)/1e8,
               SUM(net_purchase)/1e8
          FROM daily_margin_history WHERE date<=? GROUP BY date ORDER BY date DESC
         LIMIT 61""", (mdate,)).fetchall()
    tr = list(reversed(tr))
    d['margin_trend'] = tr
    d['margin'] = ({'date': tr[-1][0], 'fb': tr[-1][1], 'sb': tr[-1][2], 'net': tr[-1][3]}
                   if tr else None)
    if len(tr) >= 6:
        d['margin']['fb_5d'] = (tr[-1][1] / tr[-6][1] - 1) * 100 if tr[-6][1] else None
        d['margin']['sb_5d'] = (tr[-1][2] / tr[-6][2] - 1) * 100 if tr[-6][2] else None
    if len(tr) >= 21:
        d['margin']['fb_20d'] = (tr[-1][1] / tr[-21][1] - 1) * 100 if tr[-21][1] else None
    if len(tr) >= 61:
        d['margin']['fb_60d'] = (tr[-1][1] / tr[0][1] - 1) * 100 if tr[0][1] else None
        pk = max(tr, key=lambda r: r[1] or 0)
        d['margin']['peak'] = pk[1]
        d['margin']['peak_date'] = pk[0]
        d['margin']['peak_dd'] = ((tr[-1][1] / pk[1] - 1) * 100) if pk[1] else None
        d['margin']['peak_days'] = sum(1 for r in tr if r[0] > pk[0])
    fb = [r[1] for r in tr if r[1]]
    # 连续走平：5 日累计变动小于 0.5% 记为走平；另算「多少天没出现单日 0.5% 以上的变动」
    flat = 0
    for i in range(len(fb) - 1, 0, -1):
        if fb[i - 1] and abs(fb[i] / fb[i - 1] - 1) * 100 < 0.5:
            flat += 1
        else:
            break
    d['margin']['flat_days'] = flat
    # 近 10 日融资净买入方向
    d['margin']['net10'] = sum((r[3] or 0) for r in tr[-10:])

    # 9) 个股融资净买入 TOP / BOTTOM
    def flow_top(asc):
        return con.execute(f"""
            SELECT m.stock_code, b.name, m.net_purchase/1e8
              FROM daily_margin_history m LEFT JOIN stock_basic b ON m.stock_code=b.stock_code
             WHERE m.date=? AND m.net_purchase IS NOT NULL
             ORDER BY m.net_purchase {'ASC' if asc else 'DESC'} LIMIT 10""", (mdate,)).fetchall()
    d['net_in'] = flow_top(False)
    d['net_out'] = flow_top(True)

    # 10) L1 行业融资余额分解（含 10 / 30 / 60 日变化）
    # 做法：先把各行业成分股映射成 code→行业，再按需要的交易日一次性取全市场融资余额，
    # 在内存里分行业汇总。比逐行业 IN(...) 查询少两个数量级的参数绑定。
    mem2sec, sec_members = {}, {}
    for sec in sector_l1:
        code = sec['code']
        snap = q1(con, "SELECT MAX(date) FROM index_constituents WHERE index_code=?", (code,))
        if not snap or not snap[0]:
            continue
        ms = [r[0] for r in con.execute(
            "SELECT stock_code FROM index_constituents WHERE index_code=? AND date=?",
            (code, snap[0]))]
        if not ms:
            continue
        sec_members[code] = ms
        for m in ms:
            mem2sec.setdefault(m, code)

    mdates = [r[0] for r in con.execute(
        "SELECT DISTINCT date FROM daily_margin_history WHERE date<=? "
        "ORDER BY date DESC LIMIT 61", (mdate,))]
    mdates = list(reversed(mdates))
    lag = {'t': 0, '10': 10, '30': 30, '60': 60}
    bal_by_date, net_by_date = {}, {}
    for tag, step in lag.items():
        if len(mdates) <= step:
            continue
        dt = mdates[-1 - step]
        fb_sum, nb_sum = {}, {}
        for code, fb, nb in con.execute(
                "SELECT stock_code, financing_balance, net_purchase FROM daily_margin_history "
                "WHERE date=?", (dt,)):
            sc = mem2sec.get(code)
            if not sc:
                continue
            fb_sum[sc] = fb_sum.get(sc, 0) + (fb or 0)
            nb_sum[sc] = nb_sum.get(sc, 0) + (nb or 0)
        bal_by_date[tag] = {k: v / 1e8 for k, v in fb_sum.items()}
        net_by_date[tag] = {k: v / 1e8 for k, v in nb_sum.items()}

    s1 = []
    for sec in sector_l1:
        code = sec['code']
        if code not in sec_members:
            continue
        bal = bal_by_date.get('t', {}).get(code)
        if not bal:
            continue
        row = {'name': sec['name'].replace('全指', ''), 'code': code,
               'balance': bal, 'net': net_by_date.get('t', {}).get(code),
               'n': len(sec_members[code])}
        for tag in ('10', '30', '60'):
            prev = bal_by_date.get(tag, {}).get(code)
            row['chg' + tag] = ((bal / prev - 1) * 100) if prev else None
        s1.append(row)
    d['sector_margin'] = sorted(s1, key=lambda x: -(x['balance'] or 0))[:8]

    # 11) 龙虎榜
    lhb = con.execute("""
        SELECT stock_code, stock_name, reason, net_amount, inst_net
          FROM daily_review_lhb WHERE date=? ORDER BY net_amount DESC""", (date,)).fetchall()
    d['lhb'] = {
        'count': len(lhb),
        'net': sum(r[3] or 0 for r in lhb) / 1e8 if lhb else None,
        'inst': sum(r[4] or 0 for r in lhb) / 1e8 if lhb else None,
        'top': [(r[1], r[2], (r[3] or 0) / 1e8, (r[4] or 0) / 1e8) for r in lhb[:8]],
        'up': sum(1 for r in lhb if (r[3] or 0) > 0),
        'down': sum(1 for r in lhb if (r[3] or 0) < 0),
        'inst_positive': sum(1 for r in lhb if (r[4] or 0) > 0),
    }

    # 11b) 科技类指数（用于与指汇盈文章里的科技主题对照）
    TECH_KEYS = ('科创', '半导', '芯片', 'TMT', '科技', '电子', '通信', '软件',
                 '算力', '人工智能', '机器人', '云')
    d['tech'] = [(nm, v) for nm, v in ranked if any(k in nm for k in TECH_KEYS)][:12]

    # 11c) 融资净买入的行业归属（用 10) 的 成分→行业 映射）
    sec_name = {s['code']: s['name'].replace('全指', '') for s in sector_l1}
    d['net_in_sum'] = sum((r[2] or 0) for r in d['net_in'])
    d['net_out_sum'] = sum((r[2] or 0) for r in d['net_out'])
    cnt = {}
    for r in d['net_in']:
        s = sec_name.get(mem2sec.get(r[0]), '其他')
        cnt[s] = cnt.get(s, 0) + 1
    d['net_in_sec'] = sorted(cnt.items(), key=lambda x: -x[1])

    # 12) 指汇盈当日文章
    d['cons_date'] = (q1(con, "SELECT MAX(date) FROM index_constituents") or [None])[0]
    # 指数 EOD 到位率：数据源对指数收盘价的发布晚于股票，当日可能只有部分代码齐全
    d['idx_cov'] = (
        (q1(con, "SELECT COUNT(DISTINCT stock_code) FROM index_daily_kline WHERE date=?", (date,)) or [0])[0],
        (q1(con, "SELECT COUNT(DISTINCT stock_code) FROM index_daily_kline "
                 "WHERE date=(SELECT MAX(date) FROM index_daily_kline WHERE date<?)",
            (date,)) or [0])[0],
    )
    d['val_date'] = (q1(con, "SELECT MAX(date) FROM index_fundamental_daily WHERE date<=?",
                        (date,)) or [None])[0]
    d['articles'], d['article_date'] = gzh_articles(date)
    d['kw'] = keyword_check(d['articles'], ranked)
    d['us'] = parse_us(d['articles'])
    return d


def gzh_articles(date):
    """取当日的指汇盈文章。当日还没发布时，回退到最近一篇，并带回实际日期。

    返回 (articles, article_date)。article_date 可能早于 date —— 公众号一般
    晚上 22 点后才发，而日更在收盘后跑，所以早跑时拿到的是昨天那篇。
    """
    if not os.path.exists(GZH_DB):
        return [], None
    try:
        c = sqlite3.connect(f'file:{GZH_DB}?mode=ro', uri=True)
        cols = [r[1] for r in c.execute('PRAGMA table_info(gzh_articles)')]
        # 正文优先取纯文本 body；body_html 只有导出过 HTML 的文章才有，
        # 新文章在导出之前 body_html 为 NULL，只认它会拿不到任何正文（2026-12-02 踩过）。
        cand = [x for x in ('body', 'body_html') if x in cols]
        body_expr = ('COALESCE(NULLIF(TRIM(' + cand[0] + "), ''), "
                     + ('NULLIF(TRIM(' + cand[1] + "), '')" if len(cand) > 1 else 'NULL')
                     + ')') if cand else 'NULL'
        sel = f"title, url, publish_at, brief, {body_expr}"
        rows = c.execute(
            f"SELECT {sel} FROM gzh_articles WHERE substr(publish_at,1,10)=? "
            f"ORDER BY publish_at DESC", (date,)).fetchall()
        used = date
        if not rows:
            used = c.execute(
                "SELECT MAX(substr(publish_at,1,10)) FROM gzh_articles "
                "WHERE substr(publish_at,1,10)<=?", (date,)).fetchone()[0]
            if used:
                rows = c.execute(
                    f"SELECT {sel} FROM gzh_articles WHERE substr(publish_at,1,10)=? "
                    f"ORDER BY publish_at DESC", (used,)).fetchall()
        c.close()
    except Exception:
        return [], None
    out = []
    for title, url, pub, brief, body in rows:
        text = strip_tags(body or '')
        paras = [p.strip() for p in text.split('\n') if len(p.strip()) >= 30]
        out.append({'title': title, 'url': url, 'pub': pub, 'brief': brief or '',
                    'paras': paras[:4], 'text': text})
    return out, (used if out else None)


def parse_us(articles):
    """从文中抓美股隔夜涨跌数字，用于判断 A 股与美股的联动。

    只认「指数名 + 涨跌动词 + 数字%」这种紧邻结构，且数值必须在 ±12% 以内 ——
    指数单日涨跌超过 12% 几乎不会发生，超出的一律视为文中其它数字（例如
    个股跌幅、板块回撤、历史极值）被误抓。这一步防的是把「费半成分股跌 39%」
    当成「费城半导体指数跌 39%」，进而得出错误的联动判定。
    """
    if not articles:
        return []
    text = '\n'.join(a['text'] for a in articles)
    pats = [(r'(?:费城半导体|费半)', '费城半导体'),
            (r'(?:纳斯达克(?:100)?|纳指)', '纳斯达克'),
            (r'(?:道琼斯|道指)', '道琼斯'),
            (r'(?:标普500|标普)', '标普500')]
    out, seen = [], set()
    origin = {}
    BEAR = ('跌', '下挫', '走低', '收跌', '下跌', '大跌')
    BULL = ('涨', '走高', '收涨', '上涨', '大涨', '飙')
    for pat, label in pats:
        # 紧邻结构：指数名 → 12 字内出现涨跌动词（可选「幅」）→ 数字%
        hits = []
        for m in re.finditer(pat + r'[^。；;\n]{0,12}?'
                                     r'(飙涨|大涨|上涨|收涨|涨|大跌|下跌|下挫|走低|收跌|跌)'
                                     r'(?:幅|至)?[^0-9%]{0,6}?([+\-−]?\d+(?:\.\d+)?)\s*%', text):
            v = float(m.group(2).replace('−', '-'))
            if abs(v) > 12:
                continue
            hits.append((m.group(1), v))
        if not hits:
            continue
        # 隔夜总结常同时写「盘中一度涨 X%」和「收盘跌 Y%」，收盘值才是隔夜结果，
        # 因此优先取跌方向的命中，没有跌方向才用涨方向。
        bear = [h for h in hits if any(w in h[0] for w in BEAR)]
        pick = bear[0] if bear else hits[0]
        if label not in seen:
            out.append((label, pick[1]))
            origin[label] = 'bear' if bear else 'bull'
            seen.add(label)
    # 兜底：文中常用「美股三大指数由涨转跌，均跌 2%」这类合计表述，
    # 此时没有单个指数名，单独记一条，避免联动判定因为抓不到而变成背离。
    m3 = re.search(r'(?:美股)?三大指数[^。；\n]{0,12}?(?:均|全部|悉数)?'
                   r'(跌|涨)(?:幅)?[^0-9%]{0,4}(\d+(?:\.\d+)?)\s*%', text)
    if m3 and '三大指数' not in seen:
        v = float(m3.group(2))
        if abs(v) <= 12:
            agg = -v if m3.group(1) == '跌' else v
            # 合计值优先：单个指数那边的「盘中一度飙涨 +2%」不是隔夜收盘，
            # 和合计值并列会把均值拉回 0，联动判定随之失效。
            out = [(lb, x) for lb, x in out if origin.get(lb) != 'bull']
            out.append(('三大指数', agg))
    return out


def keyword_check(articles, ranked):
    """对文中提到的板块，用当日指数涨跌做一次方向核对。"""
    if not articles or not ranked:
        return []
    text = '\n'.join(a['text'] for a in articles)
    out = []
    for kw in KEYWORDS:
        idx = text.find(kw)
        if idx < 0:
            continue
        seg = text[max(0, idx - 60): idx + 60]
        bull = sum(seg.count(w) for w in BULL_WORDS)
        bear = sum(seg.count(w) for w in BEAR_WORDS)
        tone = '偏多' if bull > bear else ('偏空' if bear > bull else '中性')
        hit = next(((nm, ch) for nm, ch in ranked if kw in nm), None)
        if not hit:
            for alias in KW_ALIAS.get(kw, []):
                hit = next(((nm, ch) for nm, ch in ranked if alias in nm), None)
                if hit:
                    break
        if not hit:
            out.append((kw, tone, '（未找到对应指数）', None, '无法判定'))
            continue
        nm, ch = hit
        if tone == '中性':
            verdict = '无法判定'
        else:
            same = (tone == '偏多' and ch >= 0) or (tone == '偏空' and ch < 0)
            verdict = '一致' if same else '相反'
        out.append((kw, tone, nm, ch, verdict))
    return out[:10]


# ── LLM 叙事层：把当日全部事实压成 JSON，交给模型写判断 ──
SECTION_KEYS = ['health', 'broad', 'subs', 'sector', 'flow', 'margin',
                'netin', 'sector_margin', 'lhb',
                'article_points', 'article_check', 'article_trade']

PROMPT_SYS = """你是一名 A 股盘面复盘分析师，服务对象是做红利与指数研究的个人投资者。
每天早上你要写一份「当日大盘交易总结」，读者已经能看到全部数据表格，所以你不要复述数字。

硬性要求：
1. 只能使用用户提供的 JSON 里的事实。不得引入 JSON 之外的数据、新闻、传闻或你自己的记忆。
2. 允许对 JSON 里的数字做简单比较（加减、算差值、占比），但不得虚构新数字。
3. 每个区块写 1~3 段，每段 50~130 字。先给结论，再给依据。
4. 不写「表格显示」「如上表」这类指代，直接讲判断。
5. 一句话一个意思。不用分号把两句话连起来。不堆「可能 / 也许 / 或许」。
6. 不给具体个股的买卖指令，不给目标价，不给仓位百分比。可以描述仓位状态、条件与观察点。
7. 第七章的目标是「从最新文章提取观点，验证这些观点，再找可能的方向与操作手段」，分三段写：
   - article_points（观点提取）：**逐篇覆盖，每篇文章至少 1 条**（articles 里有 2 篇就写 2 篇的
     观点，不得只写最新那篇）。每篇取 2~4 条，总数 4~10 条。每条一句话，只写文章明确说过的
     判断，不改写、不补充、不评价。文章讲的是逻辑就写逻辑，讲的是资金就写资金。
     每条结尾用「（《篇名》）」标注出处篇名，篇名取 articles 里的 title，不要缩写到看不出是哪篇。
   - article_check（逐条验证）：**条数必须与 article_points 相同、顺序一一对应**，逐条判断
     「成立 / 部分成立 / 不成立」，用 JSON 里的当日盘面、行业分组健康分、资金活跃度、两融、
     龙虎榜去核对，说清哪一部分被兑现、哪一部分没有。
     文章讲的是商品、海外、政策等当日盘面根本没有的标的（例如油价、美债）时，判为
     「当日无法验证」，并说明缺哪类数据，不要硬套 A 股涨跌。
     articles 里 pub 的日期早于统计日时，用发布日到统计日这段走势来验证，
     并在文中点明这一点。不要写 "date" 这种占位符，直接写具体日期。
   - article_trade（交易方向与操作手段）：给 1~3 个可执行方向。每个方向写
     「方向 → 依据（引用前面的数据或验证结论）→ 工具类型（板块指数、宽基、ETF 类别，不点名
     具体基金代码）→ 触发条件 → 失效条件」。最后必须写反方风险：什么情况下这些方向会失败。
8. chapter 7 不逐段摘抄文章。文章里的数字只作为观点出处，不要当成行情数据。
9. 只输出 JSON 对象，不要 markdown 代码块，不要解释。

输出 JSON 结构（所有键都必须有，值为字符串数组）：
{"lead": "一句话结论，60~90 字，含当日最关键的一组数字与判断",
 "health": [], "broad": [], "subs": [], "sector": [], "flow": [],
 "margin": [], "netin": [], "sector_margin": [], "lhb": [],
 "article_points": [], "article_check": [], "article_trade": []}
"""


def facts(d):
    """把 gather() 的结果压成纯 JSON（喂给 LLM，不发原始 sqlite Row）。"""
    up, dn, n, avg, amt = list(d['breadth'])
    hz, sx = d['health'], d['sell']
    out = {
        'date': d['date'],
        'market': {
            'up': up, 'down': dn, 'total': n,
            'avg_chg_pct': round(avg, 2),
            'amount_yi': round(amt, 1),
            'amount_ma5_yi': round(d['amt_ma5'], 1) if d.get('amt_ma5') else None,
            'amount_ma20_yi': round(d['amt_ma20'], 1) if d.get('amt_ma20') else None,
        },
        'breadth_20d': [{'date': r['date'],
                         'up': list(r)[1], 'total': list(r)[2]} for r in d['ad_hist']],
        'health': None,
        'sell': None,
        'broad': [{'name': nm, 'code': code,
                   'chg_pct': round(v, 2) if v is not None else None}
                  for nm, code, v in d['broad']],
        'sub_metrics': [],
        'sectors': [{'group': r['group_label'], 'score': r['total_score'],
                     'rating': r['rating'], 'position': r['position'],
                     'stocks': r['stocks_count']} for r in d['sectors']],
        'flow': {k: [{'name': x['name'], 'score': x['score'], 'label': x['label']}
                     for x in v] for k, v in d['flow'].items()},
        'flow_stats': d['flow_stats'],
        'margin': None,
        'margin_trend_10d': [
            {'date': r['date'], 'balance_yi': round(list(r)[1], 1),
             'short_balance_yi': round(list(r)[2], 1),
             'net_yi': round(list(r)[3], 1)} for r in d['margin_trend'][-10:]],
        'net_in_top10': [{'name': r['name'],
                          'net_yi': round(list(r)[2], 2)} for r in d['net_in']],
        'net_out_top10': [{'name': r['name'],
                           'net_yi': round(list(r)[2], 2)} for r in d['net_out']],
        'net_in_sum_yi': round(d['net_in_sum'], 2),
        'net_out_sum_yi': round(d['net_out_sum'], 2),
        'net_in_by_sector': d['net_in_sec'],
        'sector_margin': [{'sector': r['name'], 'balance_yi': round(r['balance'], 1),
                           'net_yi': round(r['net'], 1), 'stocks': r['n'],
                           'chg10_pct': round(r['chg10'], 1) if r.get('chg10') is not None else None,
                           'chg30_pct': round(r['chg30'], 1) if r.get('chg30') is not None else None,
                           'chg60_pct': round(r['chg60'], 1) if r.get('chg60') is not None else None}
                          for r in d['sector_margin']],
        'lhb': {'count': d['lhb'].get('count'), 'net_yi': round(d['lhb'].get('net') or 0, 2),
                'inst_net_yi': round(d['lhb'].get('inst') or 0, 2),
                'up': d['lhb'].get('up'), 'down': d['lhb'].get('down'),
                'inst_positive': d['lhb'].get('inst_positive'),
                'examples': [list(x) for x in (d['lhb'].get('top') or [])[:5]]},
        'tech_today': [{'name': nm, 'chg_pct': round(ch, 2)} for nm, ch in d['tech']],
        'article_keyword_check': [
            {'keyword': k[0], 'tone': k[1], 'index': k[2],
             'index_chg_pct': round(k[3], 2) if k[3] is not None else None,
             'verdict': k[4]} for k in d['kw']],
        'us_overnight': [{'name': nm, 'chg_pct': ch} for nm, ch in d['us']],
        'articles': [],
        'data_notes': {
            'margin_date': (d['margin'] or {}).get('date'),
            'constituent_snapshot': d.get('cons_date'),
            'amount_unit': '亿元',
            'index_eod_codes_today': (d.get('idx_cov') or (0, 0))[0],
            'index_eod_codes_prev': (d.get('idx_cov') or (0, 0))[1],
            'valuation_date': d.get('val_date'),
        },
    }
    if hz:
        out['health'] = {'score': hz['total_score'], 'rating': hz['rating']}
        for key, label, unit, note in SUB_METRICS:
            if key + '_value' in hz.keys():
                out['sub_metrics'].append({
                    'metric': label, 'value': hz[key + '_value'],
                    'score': hz[key + '_score'], 'unit': unit, 'meaning': note})
    if sx:
        trig = [{'signal': lb, 'score': sx[sc] if sc in sx.keys() else None}
                for col, sc, lb in SELL_SIGNALS if sx[col] not in (None, 0, False)]
        out['sell'] = {'score': sx['total_score'],
                       'action': sx['position_advice'],
                       'triggered': trig, 'triggered_count': len(trig),
                       'total_signals': len(SELL_SIGNALS)}
    if d['margin']:
        m = d['margin']
        out['margin'] = {k: (round(v, 2) if isinstance(v, float) else v)
                         for k, v in dict(m).items() if k != 'date'}
    for a in d['articles']:
        out['articles'].append({
            'title': a['title'], 'publish': a['pub'], 'url': a['url'],
            'brief': (a.get('brief') or '')[:200],
            'text': (a.get('text') or '')[:2600],
        })
    # 文章日期与当日是否同日：不同日时，验证要用「发布日到当日」这段走势
    out['article_date'] = d.get('article_date')
    if d.get('article_date') and d.get('article_date') != d.get('date'):
        out['article_note'] = (f"文章发布于 {d['article_date']}，早于统计日 {d.get('date')}；"
                               f"验证时请说明这一点，并用发布日之后到当日的走势核对。")
    return out


def ask_llm(f, provider=None):
    """把 facts 交给模型，返回清洗后的叙事 dict；失败返回 (None, 错误信息)。"""
    try:
        import llm_client
    except ImportError:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import llm_client
    user = ('以下是 %s 的当日盘面事实（JSON）：\n```json\n%s\n```\n\n'
            '请按系统提示的结构输出 JSON。记住：数字只能来自上面的 JSON。'
            '第七章三段各有分工：article_points 逐篇覆盖文章观点（每篇 2~4 条、总 4~10 条，'
            '每条标注「（《篇名》）」，不评价），'
            'article_check 逐条判成立/部分成立/不成立并引用当日数据核对，'
            'article_trade 给 1~3 个「方向 → 依据 → 工具类型 → 触发条件 → 失效条件」并附反方风险。'
            % (f['date'], json.dumps(f, ensure_ascii=False)))
    try:
        txt = llm_client.chat(
            [{'role': 'system', 'content': PROMPT_SYS},
             {'role': 'user', 'content': user}],
            provider=provider, json_mode=True, temperature=0.4, timeout=300)
        raw = llm_client.parse_json(txt)
    except Exception as e:  # noqa: BLE001
        return None, f'{type(e).__name__}: {str(e)[:300]}'

    if not isinstance(raw, dict):
        return None, '模型未返回 JSON 对象'
    out = {}
    lead = str(raw.get('lead') or '').strip()
    if len(lead) >= 20:
        out['lead'] = lead

    def pick(obj, key, min_len=10, cap=4):
        vals = obj.get(key) or []
        if isinstance(vals, str):
            vals = [vals]
        vals = [str(x).strip() for x in vals if isinstance(x, (str, int, float))]
        return [x for x in vals if len(x) >= min_len][:cap]

    for k in SECTION_KEYS:
        # 观点提取要多留几条：文章常点名多个标的，截到 4 条会把次要但实质的观点挤掉；
        # 且要逐篇覆盖，上限随文章数放大（2026-12-09 两篇只写了最新那篇，见教训 299）
        cap = 4
        if k == 'article_points':
            cap = max(6, 3 * len(f.get('articles') or []))
        vals = pick(raw, k, cap=cap)
        if vals:
            out[k] = vals

    # 逐篇覆盖校验：某篇文章的标题在 article_points 里一句都没出现 → 单独补问这几篇。
    # 判据用标题的 4 字滑窗，比整串标题更耐模型的改写（2026-12-09 漏掉油价那篇）。
    def _covered(title, pts):
        t = re.sub(r'[\s\W_]+', '', title or '')
        if len(t) < 4:
            return True
        grams = {t[i:i + 4] for i in range(len(t) - 3)}
        blob = re.sub(r'[\s\W_]+', '', ''.join(pts))
        return any(g in blob for g in grams)

    missing_arts = [a for a in (f.get('articles') or [])
                    if not _covered(a.get('title'), out.get('article_points') or [])]
    if missing_arts:
        ask = ('article_points 漏了下面这几篇文章，请只输出 {"article_points": [...]}：'
               '每篇补 2~4 条一句话观点，只写文章明确说过的判断，'
               '每条结尾用「（《篇名》）」标注出处。\n'
               + '\n'.join(f"- 篇名：{a.get('title')}\n  正文：{(a.get('text') or '')[:1800]}"
                           for a in missing_arts[:3]))
        try:
            txt3 = llm_client.chat(
                [{'role': 'system', 'content': PROMPT_SYS},
                 {'role': 'user', 'content': user + '\n\n' + ask}],
                provider=provider, json_mode=True, temperature=0.3, timeout=240)
            add = pick(llm_client.parse_json(txt3), 'article_points', cap=8)
        except Exception:  # noqa: BLE001
            add = []
        for x in add:
            if x not in (out.get('article_points') or []):
                out.setdefault('article_points', []).append(x)

    # 验证段要跟上观点段：条数对不上说明模型只验了一部分，按观点条数再要一次。
    if out.get('article_points') and len(out.get('article_check') or []) < len(out['article_points']):
        ask = ('请只输出 {"article_check": [...]}：条数与 article_points 相同（共 %d 条）、顺序一一对应，'
               '逐条判断「成立 / 部分成立 / 不成立 / 当日无法验证」，引用 JSON 里的当日数据核对。'
               % len(out['article_points']))
        try:
            txt4 = llm_client.chat(
                [{'role': 'system', 'content': PROMPT_SYS},
                 {'role': 'user', 'content': user + '\n\n' + ask}],
                provider=provider, json_mode=True, temperature=0.3, timeout=240)
            vals = pick(llm_client.parse_json(txt4), 'article_check',
                        cap=len(out['article_points']))
        except Exception:  # noqa: BLE001
            vals = []
        if len(vals) == len(out['article_points']):
            out['article_check'] = vals

    # 模型偶尔会漏掉某个键（2026-12-02 漏了 article_check，7.3 只能退回模板）。
    # 缺哪个就单独补问一次，只要求那一段。
    if f.get('articles'):
        for key, ask in (
            ('article_check', '请只输出 {"article_check": [...]}：逐条验证 article_points 里的观点，'
                              '每条判断「成立 / 部分成立 / 不成立」，并用 JSON 里的当日数据核对。'),
            ('article_trade', '请只输出 {"article_trade": [...]}：给 1~3 个方向，每个写'
                              '「方向 → 依据 → 工具类型 → 触发条件 → 失效条件」，最后写反方风险。'),
        ):
            if out.get(key):
                continue
            try:
                txt2 = llm_client.chat(
                    [{'role': 'system', 'content': PROMPT_SYS},
                     {'role': 'user', 'content': user + '\n\n' + ask}],
                    provider=provider, json_mode=True, temperature=0.3, timeout=240)
                vals = pick(llm_client.parse_json(txt2), key)
            except Exception:  # noqa: BLE001
                vals = []
            if vals:
                out[key] = vals

    if not out:
        return None, '模型输出为空'
    return out, ''


# ── 呈现层 ────────────────────────────────────────────
def render(d):

    date = d['date']
    up, dn, n, avg, amt = d['breadth']
    hz, sx = d['health'], d['sell']

    # 一句话结论
    lead = []
    lead.append(f'沪深两市 {num(up)} 家上涨、{num(dn)} 家下跌，成交 {num(amt)} 亿元，'
                f'平均涨幅 {pct(avg)}')
    if hz:
        lead.append(f'大盘健康分 {hz["total_score"]:.0f}（评级 {hz["rating"] or "—"}，'
                    f'{rating_label(hz["total_score"], hz["rating"])}）')
    if sx:
        lead.append(f'卖出评分 {sx["total_score"]} 分，对应动作「{sx["position_advice"] or "—"}」')
    if d['sectors']:
        b = d['sectors'][0]
        w = d['sectors'][-1]
        lead.append(f'行业组最强 {b["group_label"]}（{b["total_score"]} 分）、'
                    f'最弱 {w["group_label"]}（{w["total_score"]} 分）')
    if d['margin']:
        m = d['margin']
        lead.append(f'融资余额 {num(m["fb"])} 亿元（5 日 {pct(m.get("fb_5d"), 1)}），'
                    f'当日融资净买入 {num(m["net"])} 亿元')
    if d['flow']['10d']:
        tops = '、'.join(x['name'] for x in d['flow']['10d'][:3])
        lead.append(f'短线资金活跃度前三为 {tops}')
    lead_txt = '；'.join(lead) + '。'

    # 主要指数
    broad_rows = ''.join(
        f'<tr><td>{esc(nm)}</td><td class="num" style="color:var(--mut)">{code}</td>'
        f'<td class="num {cls(v)}">{pct(v)}</td></tr>' for nm, code, v in d['broad'])

    # 参与健康评分
    sub_rows = ''
    sub_list = []
    if hz:
        for key, label, unit, note in SUB_METRICS:
            val = hz[key + '_value'] if key + '_value' in hz.keys() else None
            sc = hz[key + '_score'] if key + '_score' in hz.keys() else None
            if val is None:
                continue
            uv = f'{val:,.2f}{unit}' if unit in ('倍', '分') else f'{val:,.1f}{unit}'
            sub_list.append((label, val, sc, uv))
            sub_rows += (f'<tr><td>{label}</td><td class="num">{uv}</td>'
                         f'<td class="num">{num(sc) if sc is not None else "—"}</td>'
                         f'<td style="color:var(--mut)">{note}</td></tr>')

    # 卖出评分明细
    sell_rows = ''
    trig = 0
    trig_list = []
    if sx:
        for col, scol, label in SELL_SIGNALS:
            try:
                flag = sx[col]
            except (IndexError, KeyError):
                flag = None
            score = sx[scol] if scol in sx.keys() else None
            if flag in (None, 0, False):
                state, c = '未触发', 'var(--mut)'
            else:
                state, c = '触发', 'var(--up)'
                trig += 1
                trig_list.append((label, score))
            detail = ''
            if col == 'dist_days_25d' and flag:
                detail = f'{flag} 个'
            elif col == 'divergence_count' and flag:
                detail = f'{flag} 只指数'
            sell_rows += (f'<tr><td>{label}</td><td style="color:{c}">{state}'
                          f'{" " + detail if detail else ""}</td>'
                          f'<td class="num">{num(score) if score is not None else "—"}</td></tr>')

    # 行业组
    sec_rows = ''.join(
        f'<tr><td>{esc(r[1])}</td><td class="num">{r[2]}</td>'
        f'<td class="num">{esc(r[3] or "—")}</td><td class="num">{num(r[4])}%</td>'
        f'<td class="num" style="color:var(--mut)">{num(r[5])}</td></tr>'
        for r in d['sectors'])

    # 资金活跃度三表
    def flow_tbl(key):
        rows = ''
        for i, it in enumerate(d['flow'][key], 1):
            lbl = ''.join(
                f'<span style="color:{"var(--up)" if ch == "+" else ("var(--down)" if ch == "-" else "var(--mut)")}">{ch}</span>'
                for ch in it['label'])
            sc = it['score']
            sc_w = '600' if sc and sc >= 80 else '400'   # 评分为中性指标，只用字重不用颜色
            rows += (f'<tr><td class="num">{i}</td><td>{esc(it["name"])}</td>'
                     f'<td class="num" style="font-weight:{sc_w}">{num(sc)}</td>'
                     f'<td class="num">{lbl}</td></tr>')
        return rows

    # 两融
    fb_series = [r[1] for r in d['margin_trend']]
    sb_series = [r[2] for r in d['margin_trend']]
    mtrend_d0 = d['margin_trend'][0][0] if d['margin_trend'] else ''
    mtrend_d1 = d['margin_trend'][-1][0] if d['margin_trend'] else ''
    margin_kpi = ''
    if d['margin']:
        m = d['margin']
        margin_kpi = f"""
<div class="kpi">
<div><div class="k">融资余额</div><div class="v">{num(m['fb'])} 亿</div>
<div class="n">5 日 {pct(m.get('fb_5d'), 1)} · 20 日 {pct(m.get('fb_20d'), 1)}</div></div>
<div><div class="k">融券余额</div><div class="v">{num(m['sb'], 1)} 亿</div>
<div class="n">5 日 {pct(m.get('sb_5d'), 1)}</div></div>
<div><div class="k">当日融资净买入</div><div class="v" style="color:{'var(--up)' if (m['net'] or 0) >= 0 else 'var(--down)'}">{num(m['net'])} 亿</div>
<div class="n">数据日 {m['date']}</div></div>
</div>"""

    net_in_rows = ''.join(
        f'<tr><td>{esc(r[1] or r[0])}</td><td class="num" style="color:var(--mut)">{r[0]}</td>'
        f'<td class="num">{r[2]:+.2f}</td></tr>' for r in d['net_in'])
    net_out_rows = ''.join(
        f'<tr><td>{esc(r[1] or r[0])}</td><td class="num" style="color:var(--mut)">{r[0]}</td>'
        f'<td class="num">{r[2]:+.2f}</td></tr>' for r in d['net_out'])

    sec_m_rows = ''.join(
        f'<tr><td>{esc(x["name"])}</td><td class="num">{num(x["balance"])}</td>'
        f'<td class="num {cls(x.get("chg60"))}">{pct(x.get("chg60"), 1)}</td>'
        f'<td class="num {cls(x.get("chg30"))}">{pct(x.get("chg30"), 1)}</td>'
        f'<td class="num {cls(x.get("chg10"))}">{pct(x.get("chg10"), 1)}</td>'
        f'<td class="num {cls(x["net"])}">{num(x["net"], 2)}</td>'
        f'<td class="num" style="color:var(--mut)">{x["n"]}</td></tr>'
        for x in d['sector_margin'])

    lhb = d['lhb']
    lhb_rows = ''.join(
        f'<tr><td>{esc(nm)}</td><td>{esc((rs or "")[:18])}</td>'
        f'<td class="num" style="color:{cls(net)}">{net:+.2f}</td>'
        f'<td class="num" style="color:{cls(inst)}">{inst:+.2f}</td></tr>'
        for nm, rs, net, inst in lhb['top'])

    # 指汇盈：只列标题与要点，不贴全文（分析在 7.3 的解读块里）
    art_html = ''
    if d['articles']:
        rows = ''
        for a in d['articles']:
            brief = (a['brief'] or (a['paras'][0] if a['paras'] else '')).strip()
            if len(brief) > 62:
                brief = brief[:62] + '…'
            rows += (f'<tr><td style="white-space:nowrap">{esc(a["pub"])}</td>'
                     f'<td>{esc(a["title"])}</td>'
                     f'<td style="color:var(--mut);text-align:left">{esc(brief)}</td>'
                     f'<td style="white-space:nowrap"><a href="{esc(a["url"])}" '
                     f'target="_blank" rel="noopener">原文</a></td></tr>')
        art_html = ('<div class="tw"><table class="wide"><tr><th>发布时间</th><th>标题</th>'
                    f'<th>开篇要点</th><th>链接</th></tr>{rows}</table></div>')
    else:
        art_html = ('<p style="color:var(--mut)">当日未抓到指汇盈文章（或该日为视频稿，'
                    '正文只有标题）。抓取器在 daily_update.py 倒数第二步执行。</p>')

    kw_rows = ''.join(
        f'<tr><td>{esc(kw)}</td><td>{esc(tone)}</td><td>{esc(nm)}</td>'
        f'<td class="num {cls(ch)}">{pct(ch) if ch is not None else "—"}</td>'
        f'<td><span class="done {"ok" if v == "一致" else ("no" if v == "相反" else "lag")}">{esc(v)}</span></td></tr>'
        for kw, tone, nm, ch, v in d['kw'])

    # ── 各块解读（数据来自上面的表，不重复罗列数字，只给判断） ──
    def rbox(*paras):
        body = ''.join(f'<p>{p}</p>' for p in paras if p)
        return f'<div class="read">{body}</div>' if body else ''

    bmap = {nm: v for nm, code, v in d['broad']}
    big = bmap.get('沪深300')
    small = bmap.get('中证2000')
    cyb = bmap.get('创业板指')
    dvd = bmap.get('中证红利')

    # 一、健康分与卖出评分
    h_paras = []
    if hz:
        sc_h = hz['total_score']
        if sc_h < 30:
            tone = '属于「很弱」区间，历史上对应的是下跌中继而不是底部，做多需要等右侧信号'
        elif sc_h < 45:
            tone = ('属于「偏弱」区间。这一档既不是崩盘也没有修复迹象，'
                    '最典型的特征是反弹一日游、跟随买进容易被套')
        elif sc_h < 60:
            tone = '属于「中性」区间，可以选股但不适合加杠杆或重仓'
        else:
            tone = '属于健康区间，量价配合正常'
        h_paras.append(f'健康分 <b>{sc_h:.0f}</b> 分{tone}。')
    if sx:
        h_paras.append(
            f'卖出评分 <b>{sx["total_score"]}</b> 分，动作是「{esc(sx["position_advice"] or "—")}」，'
            f'12 条信号触发 <b>{trig}</b> 条。')
    if trig_list:
        items = '、'.join(f'{lb}（{num(sc)} 分）' for lb, sc in trig_list)
        h_paras.append(
            f'触发的是 {items}。其中跌破 50 日线与跌破 200 日线两条是趋势性质，'
            f'说明指数已经回到中期均线下方，而不是单日情绪波动。')
        h_paras.append(
            '这组信号的共同含义是：抛压来自已持仓者的减仓，不是新增资金撤离。'
            '在没有放量收复 50 日线之前，评分不会快速回落，仓位也就不用急着加回来。')
    read_health = rbox(*h_paras)

    # 二、主要指数
    b_paras = []
    if big is not None and small is not None:
        spread = small - big
        if spread < -0.5:
            b_paras.append(
                f'小盘跑输大盘 <b>{abs(spread):.2f}</b> 个百分点（中证2000 {pct(small)} vs '
                f'沪深300 {pct(big)}），说明当日是资金撤出小市值、往权重里躲的结构。')
        elif spread > 0.5:
            b_paras.append(
                f'小盘跑赢大盘 <b>{spread:.2f}</b> 个百分点（中证2000 {pct(small)} vs '
                f'沪深300 {pct(big)}），说明调整里资金还在做小票，风险偏好没有明显下台阶。')
        else:
            b_paras.append(f'大小盘基本同步（差值 {spread:+.2f} 个百分点），没有明显的风格切换。')
    if cyb is not None and dvd is not None:
        b_paras.append(
            f'成长与价值的分化：创业板指 {pct(cyb)}、中证红利 {pct(dvd)}，'
            f'差值 <b>{cyb - dvd:+.2f}</b> 个百分点'
            + ('——跌的时候红利抗跌，说明卖出的是弹性品种。' if cyb < dvd else
               '——红利没起到避风港作用，这轮下跌不分风格。'))
    if n and up is not None:
        ratio = up / n * 100
        if d.get('amt_ma5') and amt:
            vol_note = ('放量' if amt > d['amt_ma5'] * 1.1 else
                        ('缩量' if amt < d['amt_ma5'] * 0.9 else '量能持平'))
            b_paras.append(
                f'上涨家数占比 <b>{ratio:.1f}%</b>（{num(up)} / {num(n)}），成交 {num(amt)} 亿元，'
                f'相对近 5 日均值 {num(d["amt_ma5"])} 亿元属{vol_note}。'
                + ('放量下跌是资金主动减仓，比缩量阴跌更需要防守。' if vol_note == '放量'
                   else '缩量下跌说明抛压没有扩大，但也没有承接。'))
    read_broad = rbox(*b_paras)

    # 三、辅助指标
    s_paras = []
    graded = [(lb, val, sc, uv) for lb, val, sc, uv in sub_list if sc is not None]
    if graded:
        weak = sorted(graded, key=lambda x: x[2])[:3]
        strong = sorted(graded, key=lambda x: -x[2])[:2]
        s_paras.append('得分最低的三项是 ' + '、'.join(
            f'{lb}（{uv}，{num(sc)} 分）' for lb, val, sc, uv in weak)
            + '，这是当日盘面最直接的短板。')
        s_paras.append('相对占优的是 ' + '、'.join(
            f'{lb}（{num(sc)} 分）' for lb, val, sc, uv in strong)
            + '，说明并非所有维度都在恶化。')
        mrow = next(((lb, val, sc, uv) for lb, val, sc, uv in graded if '融资' in lb), None)
        if mrow:
            s_paras.append(
                f'融资余额 5 日变化 {mrow[1]:+.2f}%，'
                + ('杠杆资金在减仓；这一项通常领先指数 3~5 个交易日。' if mrow[1] < 0 else
                   '杠杆资金基本按兵不动，没有跟着指数一起撤，说明被动持仓多、主动降杠杆少。'))
    read_subs = rbox(*s_paras)

    # 四、行业分组
    g_paras = []
    if d['sectors']:
        rows = d['sectors']
        best, worst = rows[0], rows[-1]
        low = [r for r in rows if r[4] and ('低' in str(r[4]) or '空' in str(r[4]))]
        g_paras.append(
            f'最强 {esc(best[1])}（{best[2]} 分）与最弱 {esc(worst[1])}（{worst[2]} 分）'
            f'相差 <b>{best[2] - worst[2]}</b> 分。'
            + (f'{len(low)} 个分组给的是低仓或空仓建议，说明分化不是个别现象，'
               '而是多数行业同时转弱。' if low else
               '没有分组给出低仓建议，弱势集中在少数板块。'))
        g_paras.append(
            '分组分的用法是「找相对强」而不是「找绝对安全」：'
            '整体环境偏弱时，最强组的作用是回撤更小，不是逆势上涨。')
    read_sector = rbox(*g_paras)

    # 五、资金活跃度
    f_paras = []
    fs = d['flow_stats']
    if d['flow']['10d']:
        f_paras.append(
            f'短线前十与长线前十只有 <b>{fs["short_long_overlap"]}</b> 只重叠'
            + ('，说明资金是在换方向，不是在原来的主线上加仓；这种换方向的行情通常持续性差。'
               if fs['short_long_overlap'] <= 3 else
               '，说明短线热点仍是中长线资金的主线，行情的延续性相对好。'))
        if fs['short_only']:
            f_paras.append('只在短线榜、不在长线榜的是 ' + '、'.join(
                esc(x) for x in fs['short_only'][:6]) + '，属于短期博弈品种。')
        if fs['long_only']:
            f_paras.append('只在长线榜、不在短线榜的是 ' + '、'.join(
                esc(x) for x in fs['long_only'][:6]) + '，资金在撤但底子还在。')
        f_paras.append(
            '评分只反映资金活跃度，不区分流入流出方向；方向看三字符标签。'
            '当日三张表的评分普遍不高，说明是存量资金在少数板块里来回做，不是增量入场。')
    read_flow = rbox(*f_paras)

    # 六、两融
    m_paras = []
    if d['margin']:
        m = d['margin']
        flat = m.get('flat_days') or 0
        m_paras.append(
            f'融资余额 {num(m["fb"])} 亿元，5 日 {pct(m.get("fb_5d"), 2)}、'
            f'20 日 {pct(m.get("fb_20d"), 2)}、60 日 {pct(m.get("fb_60d"), 2)}。'
            + (f'最近 <b>{flat}</b> 个交易日没有出现单日 0.5% 以上的变动，'
               '说明连续大额减仓的阶段已经结束，余额进入平台期。' if flat >= 3 else
               '单日波动仍在 0.5% 以上，杠杆资金还在调整仓位，没有进入平台期。'))
        if m.get('peak') and m.get('peak_dd') is not None:
            m_paras.append(
                f'余额距 60 日高点 {num(m["peak"])} 亿元（{esc(m["peak_date"])}）'
                f'回落 <b>{abs(m["peak_dd"]):.2f}%</b>，已连续 {m.get("peak_days", 0)} 个交易日'
                '没回到那个水平。'
                + ('回撤幅度在 1% 以内，属于正常换手。' if abs(m['peak_dd']) < 1 else
                   '回撤超过 1%，说明这一轮减仓是有规模的，不是零星调仓。'))
        m_paras.append(
            f'近 10 个交易日融资累计净买入 <b>{num(m.get("net10"), 1)}</b> 亿元，'
            f'当日 <b>{num(m["net"])}</b> 亿元。'
            + ('累计为正，杠杆资金整体还在净流入，只是速度慢了。'
               if (m.get('net10') or 0) > 0 else
               '累计为负，杠杆资金在这两周是净流出状态，反弹缺乏融资盘配合。'))
        m_paras.append(
            '融资余额的用法是看斜率不看绝对水平：余额走平意味着卖压释放接近尾声，'
            '但走平本身不构成买入信号，需要指数同步止跌。')
    read_margin = rbox(*m_paras)

    # 6.2 个股净买入
    ni_paras = []
    if d['net_in']:
        total_in = d['net_in_sum']
        pool_net = d['margin']['net'] if d['margin'] else None
        share = (total_in / pool_net * 100) if pool_net else None
        ni_paras.append(
            '净买入前十合计 <b>' + f'{total_in:.1f}' + '</b> 亿元'
            + (f'，相当于全市场融资净买入的 <b>{share:.0f}%</b>。'
               if share and share > 0 else '。'))
        if share and share > 100:
            ni_paras.append('前十只的净买入已经超过全市场合计，说明其余个股是净卖出，'
                            '资金高度集中在少数标的。')
        if d['net_in_sec']:
            secs = '、'.join(f'{esc(s)} {c} 只' for s, c in d['net_in_sec'][:4])
            top_sec, top_n = d['net_in_sec'][0]
            ni_paras.append(f'行业归属：{secs}。'
                            + (f'前十有 {top_n} 只集中在{esc(top_sec)}，'
                               '是围绕单一主题的买入，不具备板块扩散性。'
                               if top_n >= 6 else
                               f'占比最高的是{esc(top_sec)}（{top_n} 只），'
                               '其余分散在多个行业，属于分散式仓位回补，'
                               '没有形成集中主线。'))
        ni_paras.append(
            f'净卖出前十合计 {abs(d["net_out_sum"]):.1f} 亿元，'
            '看买卖两侧的行业是否对称：如果卖的是前期强势股、买的是低位品种，就是高低切换。')
    read_netin = rbox(*ni_paras)

    # 6.3 行业融资
    sm_paras = []
    if d['sector_margin']:
        with60 = [x for x in d['sector_margin'] if x.get('chg60') is not None]
        if with60:
            worst60 = min(with60, key=lambda x: x['chg60'])
            sm_paras.append(
                f'60 日降幅最大的是 {esc(worst60["name"])}（{pct(worst60["chg60"], 1)}），'
                f'30 日 {pct(worst60.get("chg30"), 1)}、10 日 {pct(worst60.get("chg10"), 1)}。')
            easing = [x for x in with60
                      if x.get('chg30') is not None and x.get('chg10') is not None
                      and x['chg10'] > x['chg30']]
            sm_paras.append(
                f'{len(easing)} / {len(with60)} 个行业的 10 日变化好于 30 日变化，'
                + ('即流出速度在放缓，这是止跌的前置条件之一。' if len(easing) * 2 >= len(with60)
                   else '即流出仍在加速，融资盘还没有稳下来。'))
            up60 = [x for x in with60 if x['chg60'] > 0]
            if up60:
                sm_paras.append('60 日仍为正增长的是 ' + '、'.join(
                    f'{esc(x["name"])}（{pct(x["chg60"], 1)}）' for x in up60[:4])
                    + '，属于这轮调整里融资盘还在加的行业。')
            sm_paras.append(
                '口径：按各行业指数最新成分股（季度快照）汇总个股融资余额，'
                '与交易所按行业分类统计略有差异，看趋势不看绝对值。')
    read_sector_margin = rbox(*sm_paras)

    # 6.4 龙虎榜
    l_paras = []
    if lhb['count']:
        l_paras.append(
            f'上榜 {lhb["count"]} 只，净买入为正 {lhb["up"]} 只、为负 {lhb["down"]} 只，'
            f'合计净额 {num(lhb["net"], 2)} 亿元，机构席位 {num(lhb["inst"], 2)} 亿元'
            f'（{lhb["inst_positive"]} 只机构净买）。')
        l_paras.append(
            '龙虎榜的样本只覆盖异动股，作用是看游资与机构的方向是否一致：'
            + ('两侧都是净卖出，说明连短线资金也在撤。' if (lhb['net'] or 0) < 0 and (lhb['inst'] or 0) < 0
               else '机构与游资方向不一致时，以机构为准。'))
    read_lhb = rbox(*l_paras)

    # 七、文章要点与联动判断
    a_paras = []
    us = d['us']
    tech = d['tech']
    if tech:
        tv = [v for nm, v in tech]
        tavg = sum(tv) / len(tv)
        pos = sum(1 for v in tv if v > 0)
        a_paras.append(
            f'A 股科技类指数当日 {pos} / {len(tv)} 只上涨，平均 <b>{tavg:+.2f}%</b>，'
            f'最强 {esc(max(tech, key=lambda x: x[1])[0])}（{pct(max(tv))}）、'
            f'最弱 {esc(min(tech, key=lambda x: x[1])[0])}（{pct(min(tv))}）。'
            + ('在全市场平均下跌的背景下，科技是唯一逆势方向。'
               if tavg > 0 and avg is not None and avg < -0.5 else ''))
        if us:
            usavg = sum(v for lb, v in us) / len(us)
            a_paras.append('文中提到的美股隔夜：' + '、'.join(
                f'{esc(lb)} {v:+.2f}%' for lb, v in us) + f'，均值 {usavg:+.2f}%。')
            if usavg > 0.5 and tavg < -0.5:
                a_paras.append(
                    f'<b>联动判定：背离。</b>美股科技隔夜平均涨 {usavg:.2f}%，'
                    f'A 股科技当日平均跌 {abs(tavg):.2f}%，外围的利好没有传导进来。'
                    '两种解释：一是 A 股在跌自己的流动性问题，二是外资没有参与这轮反弹。'
                    '前者要等指数止跌，后者要等成交额回升，两者都不支持当天追。')
            elif usavg > 0.5 and tavg > 0.5:
                ratio = tavg / usavg * 100
                a_paras.append(
                    f'<b>联动判定：同向但幅度衰减。</b>美股科技隔夜均值 {usavg:+.2f}%，'
                    f'A 股科技均值 {tavg:+.2f}%，只兑现了 <b>{ratio:.0f}%</b>。'
                    + ('外围涨幅打了对折以上，说明买盘是脉冲式的：'
                       '开盘高开、盘中靠本地资金接力，接力不够就回落。'
                       if ratio < 60 else '传导基本充分。'))
            elif usavg < -0.5 and tavg > 0.5:
                a_paras.append(
                    f'<b>联动判定：A 股独立走强。</b>美股科技隔夜 {usavg:+.2f}%，'
                    f'A 股科技反而 {tavg:+.2f}%，说明当日买盘来自本地逻辑，'
                    '要看有没有对应的政策或产业消息，否则这种独立性很难持续。')
            elif usavg < -0.5 and tavg < -0.5:
                a_paras.append(
                    f'<b>联动判定：同步下跌。</b>美股科技 {usavg:+.2f}%、'
                    f'A 股科技 {tavg:+.2f}%，风险偏好在两个市场同时收缩，'
                    '这类同步下跌通常要等美股先稳住。')
            else:
                a_paras.append(
                    f'<b>联动判定：都不强。</b>美股科技均值 {usavg:+.2f}%、'
                    f'A 股科技 {tavg:+.2f}%，两个市场都在等方向，A 股走自己的资金面逻辑。')
    # 用融资数据交叉验证科技这波上涨有没有杠杆资金参与
    sec_bal = {x['name']: x for x in d['sector_margin']}
    if tech and tavg > 0:
        hot = [sec_bal[n] for n in ('信息', '电信') if n in sec_bal]
        if hot:
            a_paras.append(
                '交叉验证：' + '、'.join(
                    f'{esc(x["name"])}行业融资余额 10 日 {pct(x.get("chg10"), 1)}、'
                    f'当日净买入 {num(x["net"], 1)} 亿元' for x in hot)
                + ('。科技上涨的同时融资盘仍在净流出，说明这波是存量资金在题材内轮动，'
                   '不是杠杆资金新开仓——这种上涨通常一根阴线就会还回去。'
                   if all((x.get('chg10') or 0) < 0 for x in hot) else
                   '。融资盘与股价同向，说明有杠杆资金参与，延续性相对好一些。'))
    if d['kw']:
        hit = [k for k in d['kw'] if k[4] == '一致']
        miss = [k for k in d['kw'] if k[4] == '相反']
        if hit or miss:
            a_paras.append(
                '文中主题与当日盘面：'
                + (f'{len(hit)} 个方向一致' if hit else '没有方向一致的')
                + (f'、{len(miss)} 个方向相反（' + '、'.join(esc(k[0]) for k in miss[:4]) + '）'
                   if miss else '')
                + '。方向相反的主题，说明文章讲的是逻辑、盘面走的是资金，两者还没合上。')
    read_article = rbox(*a_paras)

    # ── §7.2 观点提取（模板兜底：标题 + 开篇要点，只陈列不改写） ──
    pts_paras = []
    for a in d['articles'][:4]:
        br = re.sub(r'\s+', ' ', (a['brief'] or '')).strip()
        head = f'《{esc(a["title"])}》'
        pts_paras.append(head + (f'：{esc(br[:110])}' if br else ''))
    if not pts_paras:
        pts_paras.append('当日没有可用正文，观点提取跳过。启用 LLM（--llm）后这一节会由模型从正文提炼。')
    read_points = rbox(*pts_paras)

    # ── §7.4 交易方向（模板兜底：只给观察方向与失效条件，不给操作手段） ──
    trade_paras = []
    short3 = d['flow']['10d'][:3]
    long3 = d['flow']['250d'][:3]
    if short3:
        trade_paras.append(
            '<b>方向一：短线资金停留处。</b>当日短线活跃度前三为 '
            + '、'.join(esc(x['name']) for x in short3)
            + '。成立条件是次日同一批板块继续留在前十，失效条件是一夜之间全部换掉。')
    if long3:
        trade_paras.append(
            '<b>方向二：长线资金仍在的方向。</b>长线活跃度前三为 '
            + '、'.join(esc(x['name']) for x in long3)
            + '。这类方向的变化慢，适合当观察名单，不适合当当日买点。')
    trade_paras.append(
        '模板兜底只给观察方向，不给具体操作手段。启用 LLM（--llm）后，'
        '这一节会按「方向 → 依据 → 工具类型 → 触发条件 → 失效条件」逐条写，并附反方风险。')
    read_trade = rbox(*trade_paras)

    # 文章日期提示：公众号晚上才发，收盘后跑日更时拿到的是最近一篇
    art_date_note = ''
    ad = d.get('article_date')
    if ad and ad != date:
        art_date_note = (f'（{esc(ad)}；{date} 的文章尚未发布，'
                         f'以下判断基于最近一篇）')
    elif not d['articles']:
        art_date_note = '（本周尚无文章）'

    # 指数 EOD 到位率说明（数据源对指数收盘价的发布晚于股票）
    idx_today, idx_prev = (d.get('idx_cov') or (0, 0))
    if idx_prev and idx_today < idx_prev * 0.95:
        idx_gap_note = (f'，比上一交易日少 <b>{idx_prev - idx_today}</b> 个；'
                        '缺少的指数在「主要指数表现」里显示为 —，'
                        '行业分组与资金活跃度也按库内已有数据计算')
    else:
        idx_gap_note = ''

    # ── LLM 生成的叙事（有则覆盖模板段落，只覆盖文字，不动表格与数字） ──
    llm = d.get('llm') or {}
    # 无 LLM 缓存时这三段没有模板来源，必须先给占位，否则渲染报 UnboundLocalError
    read_points = read_check = read_trade = rbox('本章依赖 LLM 观点提取，本次未生成。')
    if llm:
        def llm_box(key, default, cap=4):
            paras = [str(x).strip() for x in (llm.get(key) or [])
                     if isinstance(x, str) and len(str(x).strip()) >= 10]
            return rbox(*paras[:cap]) if paras else default

        read_health = llm_box('health', read_health)
        read_broad = llm_box('broad', read_broad)
        read_subs = llm_box('subs', read_subs)
        read_sector = llm_box('sector', read_sector)
        read_flow = llm_box('flow', read_flow)
        read_margin = llm_box('margin', read_margin)
        read_netin = llm_box('netin', read_netin)
        read_sector_margin = llm_box('sector_margin', read_sector_margin)
        read_lhb = llm_box('lhb', read_lhb)
        # 观点与验证两段要逐篇覆盖，上限必须大于文章数 × 每条数，
        # 否则后追加的那篇文章的观点会被 [:4] 截掉（2026-12-10 踩过，见教训 299）
        _n_pts = len([x for x in (llm.get('article_points') or []) if isinstance(x, str)])
        read_points = llm_box('article_points', read_points, cap=max(4, _n_pts))
        read_check = llm_box('article_check', read_article, cap=max(4, _n_pts))
        read_trade = llm_box('article_trade', read_trade)
        lead_llm = (llm.get('lead') or '').strip()
        if len(lead_llm) >= 20:
            lead_txt = lead_llm if lead_llm.endswith(('。', '！', '？')) else lead_llm + '。'

    hist = history_items()
    hist_rows = ''.join(
        f'<tr><td style="white-space:nowrap"><a href="{esc(it["date"])}/index.html">'
        f'{esc(it["date"])}</a></td>'
        f'<td>{esc(it["headline"])}</td></tr>' for it in hist[:30])

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<link rel="icon" href="/images/favicon.svg" type="image/svg+xml">
<title>{date} 大盘交易总结</title><style>{CSS}{CSS_EXTRA}</style></head><body><div class="wrap">
<div class="top"><span class="thm" onclick="toggleTheme()">◐</span>
<b>大盘交易总结 · {date}</b> ｜ 口径：EOD 收盘 ｜ 两融数据日 {esc((d['margin'] or {}).get('date', '—'))} ｜
<a href="../market-scan/index.html">大盘扫描</a></div>
<h1>{date} 大盘交易总结</h1>
<div class="lead">{esc(lead_txt)}</div>

<h2>一、大盘健康分与卖出评分</h2>
<div class="kpi">
<div><div class="k">大盘健康分</div><div class="v">{f"{hz['total_score']:.0f}" if hz else '—'}</div>
<div class="n">评级 {esc((hz['rating'] if hz else None) or '—')} · {rating_label(hz['total_score'], hz['rating']) if hz else '—'}</div></div>
<div><div class="k">卖出评分</div><div class="v">{sx['total_score'] if sx else '—'}</div>
<div class="n">{esc((sx['position_advice'] if sx else None) or '—')}</div></div>
<div><div class="k">触发信号</div><div class="v">{trig} / {len(SELL_SIGNALS)}</div>
<div class="n">信号越多环境越差</div></div>
<div><div class="k">涨跌家数</div><div class="v"><span class="rise">{num(up)}</span> / <span class="fall">{num(dn)}</span></div>
<div class="n">样本 {num(n)} 只</div></div>
</div>
<h3>卖出评分信号明细</h3>
<div class="tw"><table class="wide"><tr><th style="width:42%">信号</th><th>状态</th><th style="width:14%">得分</th></tr>{sell_rows}</table></div>
{read_health}

<h2>二、主要指数表现</h2>
<div class="tw"><table><tr><th>指数</th><th>代码</th><th>涨跌</th></tr>{broad_rows}</table></div>
{read_broad}

<h2>三、辅助指标 · 参与健康评分</h2>
<div class="tw"><table class="wide"><tr><th>指标</th><th>读数</th><th>得分</th><th>含义</th></tr>{sub_rows}</table></div>
{read_subs}

<h2>四、行业分组健康分</h2>
<div class="tw"><table><tr><th>分组</th><th>健康分</th><th>评级</th><th>仓位建议</th><th>成分数</th></tr>{sec_rows}</table></div>
{read_sector}

<h2>五、资金活跃度 TOP 10</h2>
<p style="font-size:13px;color:var(--mut)">评分 0–100；三字符依次是短线(10日)/中线(65日)/长线(250日)方向，
<span class="rise">+</span> 净流入、<span class="fall">−</span> 净流出、0 中性。</p>
<h3>短线（10 日）</h3>
<div class="tw"><table><tr><th>#</th><th>指数</th><th>评分</th><th>方向</th></tr>{flow_tbl('10d')}</table></div>
<h3>中线（65 日）</h3>
<div class="tw"><table><tr><th>#</th><th>指数</th><th>评分</th><th>方向</th></tr>{flow_tbl('65d')}</table></div>
<h3>长线（250 日）</h3>
<div class="tw"><table><tr><th>#</th><th>指数</th><th>评分</th><th>方向</th></tr>{flow_tbl('250d')}</table></div>
{read_flow}

<h2>六、资金情绪</h2>
<h3>6.1 融资与融券余额趋势（近 60 个交易日）</h3>
{margin_kpi}
<div class="tw"><table><tr><th>融资余额走势</th></tr><tr><td>{sparkline(fb_series, color='var(--up)', first_label=mtrend_d0, last_label=mtrend_d1)}</td></tr></table></div>
<div class="tw"><table><tr><th>融券余额走势</th></tr><tr><td>{sparkline(sb_series, color='var(--accent)', first_label=mtrend_d0, last_label=mtrend_d1)}</td></tr></table></div>
{read_margin}

<h3>6.2 个股融资净买入（当日流向，亿元）</h3>
<div class="tw"><table><tr><th>净买入前十</th><th>代码</th><th>净买入</th></tr>{net_in_rows}</table></div>
<div class="tw"><table><tr><th>净卖出前十</th><th>代码</th><th>净买入</th></tr>{net_out_rows}</table></div>
{read_netin}

<h3>6.3 L1 行业融资余额分解（亿元）</h3>
<div class="tw"><table class="wide"><tr><th>行业</th><th>融资余额</th><th>60 日</th><th>30 日</th><th>10 日</th><th>当日净买入</th><th>成分股</th></tr>{sec_m_rows}</table></div>
{read_sector_margin}

<h3>6.4 龙虎榜</h3>
<div class="tw"><table><tr><th>个股</th><th>上榜原因</th><th>净额</th><th>机构净额</th></tr>{lhb_rows}</table></div>
{read_lhb}

<h2>七、指汇盈观点：提取、验证与交易方向</h2>
<h3>7.1 最新文章{art_date_note}</h3>
{art_html}
<h3>7.2 文章说了什么（观点提取）</h3>
{read_points}
<h3>7.3 逐条验证（当日盘面对照）</h3>
<div class="tw"><table><tr><th>关键词</th><th>文中语气</th><th>对应指数</th><th>当日涨跌</th><th>判定</th></tr>{kw_rows}</table></div>
<p class="pts">判定规则：取关键词前后 60 字，数「涨/反弹/新高」与「跌/回落/走弱」出现次数定语气；
语气与对应指数当日涨跌同向记「一致」，反向记「相反」。这是粗筛，不替代人工阅读。</p>
{read_check}
<h3>7.4 可见的交易方向与操作手段</h3>
{read_trade}

<h2>八、口径与数据缺口</h2>
<ul style="font-size:13.5px;color:var(--tx)">
<li>交易日 {date}；行情与指数为 EOD 收盘数据，两融与龙虎榜为
{esc((d['margin'] or {}).get('date', '—'))} 数据（两个源发布时间不同，页面分别标明）。</li>
<li>健康分、卖出评分、行业分组分、资金活跃度均来自本地日更库；资金活跃度评分口径见
<code>src/scanners/index_capital_flow.py</code>。</li>
<li>指汇盈文章以搜狐号镜像为主（公众号原页需订阅号后台，见 progress 教训 202）；镜像不覆盖的图文，用微信原文链接单篇导入（scripts/import_gzh_url.py，source=wechat）。视频稿无正文段落，不入库。</li>
<li>行业组成分快照日 {esc(d.get('cons_date') or '—')}，季度更新，非当日实时成分。</li>
<li>指数 EOD 到位率：当日 <b>{idx_today}</b> / 上一交易日 {idx_prev} 个代码有收盘价{idx_gap_note}；
指数估值（PE/PB/股息率）最新到 <b>{esc(d.get('val_date') or '—')}</b>。</li>
</ul>

<h2>九、历史</h2>
<div class="tw"><table class="wide"><tr><th>日期</th><th>一句话结论</th></tr>{hist_rows}</table></div>

<div class="ft">生成器 <code>scripts/gen_daily_market_summary.py</code>（daily_update.py 末两步自动执行）
｜ 数据源：本地 <code>lixinger.db</code> + <code>gzh.db</code> ｜
本页为盘面事实的规则化汇总，不构成买卖建议、目标价或仓位建议。</div>
</div><script>{JS}</script></body></html>"""


def history_items():
    items = []
    if not os.path.isdir(ROOT):
        return items
    for name in sorted(os.listdir(ROOT), reverse=True):
        p = os.path.join(ROOT, name, 'index.html')
        if not (os.path.isdir(os.path.join(ROOT, name)) and os.path.exists(p)):
            continue
        head = ''
        meta_p = os.path.join(ROOT, 'data', f'{name}.json')
        if os.path.exists(meta_p):
            try:
                head = json.load(open(meta_p, encoding='utf-8')).get('headline', '')
            except Exception:
                head = ''
        items.append({'date': name, 'headline': head})
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None)
    ap.add_argument('--llm', action='store_true',
                    help='调用 LLM 生成叙事并覆盖模板段落（失败则回退模板）')
    ap.add_argument('--refresh-llm', action='store_true',
                    help='忽略当日已缓存的 LLM 结果，重新调用')
    ap.add_argument('--force-index', action='store_true',
                    help='即使不是最新交易日，也把这次生成的页面写到首页（修完旧日后要重发首页时用）')
    ap.add_argument('--provider', default=None,
                    help='LLM 提供商：deepseek / zhipu，默认 deepseek')
    a = ap.parse_args()

    con = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    date = a.date or con.execute(
        "SELECT MAX(date) FROM daily_kline_adj").fetchone()[0]

    hz = q1(con, "SELECT total_score FROM market_health_daily WHERE date=?", (date,))
    if not hz:
        print(f'[SKIP] {date} 无大盘健康分记录，不生成总结')
        con.close()
        return 0

    d = gather(con, date)
    con.close()

    # ── LLM 叙事（可选，失败只降级，不中断日更） ──
    if a.llm:
        cache = os.path.join(ROOT, 'data', f'{date}.llm.json')
        cached = None
        if not a.refresh_llm and os.path.exists(cache):
            try:
                with open(cache, encoding='utf-8') as fh:
                    cached = json.load(fh)
                cached['_source'] = 'cache'
            except (OSError, ValueError):
                cached = None
        if cached:
            d['llm'] = cached.get('sections') or {}
            if cached.get('lead'):
                d['llm']['lead'] = cached['lead']
            print(f'[LLM] 复用缓存 {os.path.basename(cache)}')
        else:
            f = facts(d)
            os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
            with open(os.path.join(ROOT, 'data', f'{date}.facts.json'), 'w',
                      encoding='utf-8', newline='\n') as fh:
                json.dump(f, fh, ensure_ascii=False, indent=1)
            t0 = datetime.now()
            narration, err = ask_llm(f, provider=a.provider)
            cost = (datetime.now() - t0).total_seconds()
            if narration:
                d['llm'] = narration
                with open(cache, 'w', encoding='utf-8', newline='\n') as fh:
                    json.dump({'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                               'provider': a.provider or 'deepseek',
                               'seconds': round(cost, 1),
                               'lead': narration.get('lead', ''),
                               'sections': {k: v for k, v in narration.items()
                                            if k != 'lead'}},
                              fh, ensure_ascii=False, indent=1)
                print(f'[LLM] 已生成叙事（{cost:.1f}s，{sum(len(v) for v in narration.values() if isinstance(v, list))} 段）')
            else:
                print(f'[LLM][WARN] 调用失败，回退模板段落：{err}')

    html = render(d)
    os.makedirs(os.path.join(ROOT, date), exist_ok=True)
    with open(os.path.join(ROOT, date, 'index.html'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(html)
    con2 = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    latest = con2.execute("SELECT MAX(date) FROM daily_kline_adj").fetchone()[0]
    con2.close()
    if date == latest or a.force_index:
        with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(html)
    else:
        print(f'[SKIP] {date} 不是最新交易日（{latest}），只写归档页，不动首页')

    items = history_items()
    with open(os.path.join(ROOT, 'index.json'), 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)

    # 让历史条目带上当日结论（供索引页显示）
    head = re.sub(r'\s+', ' ', (d['articles'][0]['title'] if d['articles'] else ''))
    if head:
        os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
        with open(os.path.join(ROOT, 'data', f'{date}.json'), 'w',
                  encoding='utf-8', newline='\n') as fh:
            json.dump({'headline': head, 'generated_at':
                       datetime.now().strftime('%Y-%m-%d %H:%M:%S')},
                      fh, ensure_ascii=False, indent=1)

    print(f'已生成 {date} 大盘交易总结（{len(html)/1024:.1f} KB）'
          f'｜历史 {len(items)} 期｜文章 {len(d["articles"])} 篇'
          f'{("（" + d["article_date"] + "）") if d.get("article_date") not in (None, date) else ""}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
