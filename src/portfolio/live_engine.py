# -*- coding: utf-8 -*-
"""实盘组合引擎。

纯计算：不读文件、不联网、不查库。

口径：
- 金额单位「万元」，份额单位「万份」，净值「元/份」。
- 买入：份额 = (金额 - 申购费) / 净值；成本 = 金额（含费）。
- 卖出：按加权平均成本结转；赎回费按持有天数取档（FIFO 份额）。
- 分红：除息日按「份额 × 每份分红 / 除息日净值」增加份额；成本不变。
- 现金（待投）= 入金 - 出金 - 买入金额 + 卖出净额。
- 市值 = Σ(份额 × 最新净值) + 现金。
- 盈亏 = 市值 - 累计净投入；资金加权年化 = XIRR。
"""
from __future__ import annotations

import bisect
import calendar
from datetime import date, datetime, timedelta


def to_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return datetime.strptime(str(v)[:10], '%Y-%m-%d').date()


def _f(v, default=0.0):
    try:
        if v in (None, ''):
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


class NavSeries:
    """单位净值序列，按日期升序。"""

    __slots__ = ('dates', 'navs')

    def __init__(self, rec):
        pairs = []
        for d, n in zip((rec or {}).get('date') or [], (rec or {}).get('nav') or []):
            try:
                pairs.append((str(d)[:10], float(n)))
            except (TypeError, ValueError):
                continue
        pairs.sort()
        self.dates = [p[0] for p in pairs]
        self.navs = [p[1] for p in pairs]

    def asof(self, d):
        """d 当日或之前最近的净值（估值用）。"""
        i = bisect.bisect_right(self.dates, str(d)[:10]) - 1
        if i < 0:
            return None, None
        return self.dates[i], self.navs[i]

    def on_or_after(self, d):
        """d 当日或之后第一个净值（交易用，非交易日顺延）。"""
        i = bisect.bisect_left(self.dates, str(d)[:10])
        if i >= len(self.dates):
            return None, None
        return self.dates[i], self.navs[i]


# ── 费率 ────────────────────────────────────────────────
def buy_fee_wan(code, amount_wan, fee_cfg):
    """按金额档取申购费。tiers: [{max_wan, rate} | {max_wan, fixed_wan}]。"""
    tiers = ((fee_cfg or {}).get(code) or {}).get('buy') or []
    for t in tiers:
        m = t.get('max_wan')
        if m is None or amount_wan <= float(m) + 1e-9:
            if t.get('fixed_wan') is not None:
                return float(t['fixed_wan'])
            return amount_wan * float(t.get('rate') or 0.0)
    return 0.0


def redeem_rate(code, days, fee_cfg):
    tiers = ((fee_cfg or {}).get(code) or {}).get('redeem') or []
    for t in tiers:
        md = t.get('max_days')
        if md is None or days <= float(md):
            return float(t.get('rate') or 0.0)
    return 0.0


def _fifo_redeem_fee(lots, shares, nav, sell_date, code, fee_cfg):
    fee = 0.0
    left = shares
    for d0, s0 in lots:
        if left <= 1e-12:
            break
        take = min(s0, left)
        days = (to_date(sell_date) - to_date(d0)).days
        fee += take * nav * redeem_rate(code, days, fee_cfg)
        left -= take
    return fee


def _consume_lots(lots, shares):
    left = shares
    while lots and left > 1e-12:
        take = min(lots[0][1], left)
        lots[0][1] -= take
        left -= take
        if lots[0][1] <= 1e-12:
            lots.pop(0)


# ── 目标与基金清单 ───────────────────────────────────────
def resolve_funds(cfg, fixed_cfg):
    """展开目标 → 基金。返回 (funds, target_meta, class_of)。"""
    targets = cfg.get('targets') or []
    class_of = {}
    for cls in cfg.get('classes') or []:
        for tid in cls.get('targets') or []:
            class_of[tid] = cls['id']

    funds = []
    tmeta = {}
    for t in targets:
        tid = str(t.get('id') or '')
        if not tid:
            continue
        tmeta[tid] = {
            'id': tid,
            'name': t.get('name', ''),
            'code': str(t.get('fund') or ''),
            'weight_pct': _f(t.get('weight')),
            'frozen': bool(t.get('frozen')),
            'class': class_of.get(tid, 'other'),
            'kind': t.get('kind') or ('cash' if tid == 'cash' else 'fund'),
        }
        if tid == 'cash':
            continue
        if tid == 'fixed_plus':
            insts = (fixed_cfg or {}).get('instruments') or []
            w = _f(t.get('weight'))
            for i in insts:
                pct = _f(i.get('target_pct'))
                funds.append({
                    'code': str(i.get('code') or '').zfill(6),
                    'name': i.get('name', ''),
                    'target_id': tid,
                    'share_pct': pct,
                    'weight_pct': w * pct / 100.0,
                    'class': tmeta[tid]['class'],
                    'frozen': tmeta[tid]['frozen'],
                })
        else:
            code = str(t.get('fund') or '')
            if code.isdigit():
                funds.append({
                    'code': code.zfill(6),
                    'name': t.get('fund_name') or t.get('name', ''),
                    'target_id': tid,
                    'share_pct': 100.0,
                    'weight_pct': _f(t.get('weight')),
                    'class': tmeta[tid]['class'],
                    'frozen': tmeta[tid]['frozen'],
                })
    return funds, tmeta, class_of


# ── 事件回放 ────────────────────────────────────────────
def _new_state():
    return {'shares': 0.0, 'cost': 0.0, 'realized': 0.0, 'lots': []}


def _build_events(trades, div):
    events = []
    for t in trades or []:
        try:
            d = to_date(t.get('date'))
        except Exception:  # noqa: BLE001
            continue
        events.append({'date': d, 'kind': 'trade', 'data': t})
    for code, rows in (div or {}).items():
        for r in rows or []:
            ed = str(r.get('ex_date') or '')[:10]
            if not ed:
                continue
            try:
                d = to_date(ed)
            except Exception:  # noqa: BLE001
                continue
            events.append({'date': d, 'kind': 'div', 'code': str(code).zfill(6),
                           'per10': _f(r.get('per10'))})
    events.sort(key=lambda e: (e['date'], 0 if e['kind'] == 'trade' else 1))
    return events


def _replay(events, navs, fee_cfg, cashflows, up_to=None, warnings=None, exec_log=None):
    st = {}
    cash = 0.0
    div_log = []
    if warnings is None:
        warnings = []
    for cf in cashflows or []:
        try:
            d = to_date(cf.get('date'))
        except Exception:  # noqa: BLE001
            continue
        if up_to is not None and d > up_to:
            continue
        cash += _f(cf.get('amount_wan'))

    for ev in events:
        if up_to is not None and ev['date'] > up_to:
            break
        d = ev['date']
        if ev['kind'] == 'div':
            s = st.setdefault(ev['code'], _new_state())
            if s['shares'] <= 1e-12 or ev['per10'] <= 0:
                continue
            rec = navs.get(ev['code'])
            nd, nv = rec.on_or_after(d) if rec else (None, None)
            if not nv:
                continue
            per_share = ev['per10'] / 10.0
            add = s['shares'] * per_share / nv
            s['shares'] += add
            s['lots'].append([str(d)[:10], add])
            div_log.append({
                'code': ev['code'], 'ex_date': str(d)[:10], 'per10': ev['per10'],
                'nav_date': nd, 'nav': nv, 'shares_added': add,
                'amount_wan': add * nv,
            })
            continue

        t = ev['data']
        code = str(t.get('code') or '').zfill(6)
        side = str(t.get('side') or 'buy').lower()
        s = st.setdefault(code, _new_state())
        rec = navs.get(code)
        if side == 'buy':
            amt = _f(t.get('amount_wan'))
            if amt <= 0:
                continue
            fv = t.get('fee_wan')
            fee = _f(fv) if fv not in (None, '') else buy_fee_wan(code, amt, fee_cfg)
            net = amt - max(0.0, fee)
            nd, nv = rec.on_or_after(str(d)[:10]) if rec else (None, None)
            provisional = False
            if not nv and rec:
                nd, nv = rec.asof(str(d)[:10])
                provisional = bool(nv)
            if not nv or net <= 0:
                warnings.append(f'买入跳过：{code} {d} 无净值或净额<=0')
                continue
            if provisional:
                warnings.append(f'买入待确认：{code} {d} 当日净值未发布，按 {nd} 净值暂估')
            sh = net / nv
            s['shares'] += sh
            s['cost'] += amt
            s['lots'].append([str(d)[:10], sh])
            cash -= amt
            if exec_log is not None:
                exec_log[id(t)] = {'nav_date': nd, 'nav': nv, 'shares_wan': sh,
                                   'fee_wan': fee}
        elif side == 'sell':
            nd, nv = rec.asof(str(d)[:10]) if rec else (None, None)
            sh = _f(t.get('shares_wan'))
            if sh <= 0:
                amt = _f(t.get('amount_wan'))
                sh = amt / nv if amt > 0 and nv else 0.0
            if sh <= 0 or not nv or sh > s['shares'] + 1e-9:
                warnings.append(f'卖出跳过：{code} {d} 份额不足或无净值')
                continue
            proceeds = sh * nv
            fv = t.get('fee_wan')
            fee = _f(fv) if fv not in (None, '') else _fifo_redeem_fee(
                s['lots'], sh, nv, str(d)[:10], code, fee_cfg)
            net = proceeds - max(0.0, fee)
            cost_removed = s['cost'] * (sh / s['shares']) if s['shares'] > 0 else 0.0
            s['realized'] += net - cost_removed
            s['cost'] -= cost_removed
            s['shares'] -= sh
            _consume_lots(s['lots'], sh)
            cash += net
            if exec_log is not None:
                exec_log[id(t)] = {'nav_date': nd, 'nav': nv, 'shares_wan': sh,
                                   'fee_wan': fee}
    return st, cash, div_log, warnings


# ── XIRR ────────────────────────────────────────────────
def xirr(cashflows, final_value, final_date):
    """资金加权年化。入金为负现金流，期末市值为正。"""
    cfs = []
    for cf in cashflows or []:
        try:
            d = to_date(cf.get('date'))
        except Exception:  # noqa: BLE001
            continue
        cfs.append((d, -_f(cf.get('amount_wan'))))
    if not cfs:
        return None
    cfs.append((to_date(final_date), float(final_value)))
    cfs.sort()
    d0 = cfs[0][0]
    if all(c == 0 for _, c in cfs):
        return None

    def npv(r):
        return sum(c / (1.0 + r) ** ((d - d0).days / 365.0) for d, c in cfs)

    # 零收益（如入金当日、期末市值等于累计净投入）：XIRR = 0，而不是贴着 −100% 的下界解
    if abs(npv(0.0)) < 1e-9:
        return 0.0

    lo, hi = -0.9999, 10.0
    try:
        f_lo, f_hi = npv(lo), npv(hi)
    except OverflowError:
        return None
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2.0


# ── 工具 ────────────────────────────────────────────────
def in_quarter_end_window(d: date) -> bool:
    last = calendar.monthrange(d.year, d.month)[1]
    return d.month in (3, 6, 9, 12) and d.day >= last - 4


def in_annual_last_window(d: date) -> bool:
    """每年 12 月的最后一个工作日（「年度最后一个交易日」的工作日近似）。"""
    if d.month != 12 or d.weekday() >= 5:
        return False
    n = d + timedelta(days=1)
    while n.year == d.year:
        if n.weekday() < 5:
            return False
        n += timedelta(days=1)
    return True


def _r2(x):
    return round(float(x) + 0.0, 2)


# ── 主函数 ──────────────────────────────────────────────
def build_snapshot(*, cfg, fixed_cfg, trades, cashflows, nav, div, fee, pe,
                   today, target_total=None):
    """组装页面快照。pe = {'date','pct','n'} 或 None。"""
    today = to_date(today)
    funds_meta, tmeta, _ = resolve_funds(cfg, fixed_cfg)
    navs = {f['code']: NavSeries((nav or {}).get(f['code'])) for f in funds_meta}
    events = _build_events(trades, div)
    warnings = []
    exec_log = {}
    st, cash, div_log, warnings = _replay(events, navs, fee or {}, cashflows,
                                           up_to=today, warnings=warnings,
                                           exec_log=exec_log)

    if target_total is None:
        target_total = _f((cfg.get('meta') or {}).get('total_now_wan')) or 220.0
    target_total = float(target_total)

    # 基金行
    fund_rows = []
    nav_date_max = ''
    for f in funds_meta:
        code = f['code']
        s = st.get(code) or _new_state()
        rec = navs[code]
        nd, nv = rec.asof(today)
        if nd and nd > nav_date_max:
            nav_date_max = nd
        value = s['shares'] * nv if nv else 0.0
        target_wan = f['weight_pct'] / 100.0 * target_total
        fund_rows.append({
            'code': code,
            'name': f['name'],
            'target_id': f['target_id'],
            'class': f['class'],
            'weight_target': _r2(f['weight_pct']),
            'target_wan': _r2(target_wan),
            'shares_wan': round(s['shares'], 4),
            'nav': round(nv, 4) if nv else None,
            'nav_date': nd or '',
            'cost_wan': _r2(s['cost']),
            'value_wan': _r2(value),
            'pnl_wan': _r2(value - s['cost']),
            'pnl_pct': _r2((value / s['cost'] - 1) * 100) if s['cost'] > 0 else 0.0,
            'realized_wan': _r2(s['realized']),
            'frozen': f['frozen'],
            'share_pct': f['share_pct'],
        })

    # 目标行
    t_rows = []
    for tid, tm in tmeta.items():
        if tm['kind'] == 'cash':
            cost = cash
            value = cash
            shares = None
            nav_ = None
            nav_date = ''
        else:
            frows = [r for r in fund_rows if r['target_id'] == tid]
            cost = sum(r['cost_wan'] for r in frows)
            value = sum(r['value_wan'] for r in frows)
            shares = sum(r['shares_wan'] for r in frows)
            nav_ = None
            nav_date = max([r['nav_date'] for r in frows if r['nav_date']] or [''])
        target_wan = tm['weight_pct'] / 100.0 * target_total
        t_rows.append({
            'id': tid, 'name': tm['name'], 'class': tm['class'],
            'code': tm['code'],
            'kind': tm['kind'], 'frozen': tm['frozen'],
            'weight_target': _r2(tm['weight_pct']),
            'target_wan': _r2(target_wan),
            'cost_wan': _r2(cost), 'value_wan': _r2(value),
            'shares_wan': shares if shares is not None else None,
            'nav': nav_,
            'nav_date': nav_date,
            'pnl_wan': _r2(value - cost) if tm['kind'] != 'cash' else 0.0,
            'pnl_pct': _r2((value / cost - 1) * 100) if (cost > 0 and tm['kind'] != 'cash') else 0.0,
            'realized_wan': _r2(sum(r['realized_wan'] for r in fund_rows
                                    if r['target_id'] == tid)),
            'progress_pct': _r2(cost / target_wan * 100) if target_wan > 0 else None,
        })

    # 汇总
    value_total = sum(r['value_wan'] for r in fund_rows) + cash
    net_in = sum(_f(cf.get('amount_wan')) for cf in cashflows or []
                 if to_date(cf.get('date')) <= today)
    st_total_cost = sum(r['cost_wan'] for r in t_rows if r['kind'] != 'cash')
    realized = sum(r['realized_wan'] for r in t_rows)
    pnl = value_total - net_in
    xr = xirr([cf for cf in (cashflows or []) if to_date(cf.get('date')) <= today],
              value_total, today)

    for r in t_rows:
        r['weight_now'] = _r2(r['value_wan'] / value_total * 100) if value_total else 0.0
        r['drift_pp'] = _r2(r['weight_now'] - r['weight_target'])
        if r['kind'] == 'cash':
            r['drift_pp'] = None
            r['progress_pct'] = None
    for r in fund_rows:
        r['weight_now'] = _r2(r['value_wan'] / value_total * 100) if value_total else 0.0
        r['drift_pp'] = _r2(r['weight_now'] - r['weight_target'])
        r['progress_pct'] = _r2(r['cost_wan'] / r['target_wan'] * 100) if r['target_wan'] > 0 else None

    # 阶段
    phases_cfg = (cfg.get('phases') or {}).get('list') or []
    cost_by_target = {r['id']: r['cost_wan'] for r in t_rows}
    name_by_target = {r['id']: r['name'] for r in t_rows}
    pe_pct = None
    if pe and pe.get('pct') is not None:
        pe_pct = float(pe['pct'])
    phase_rows = []
    for ph in phases_cfg:
        items = []
        done = True
        for tid, need in (ph.get('targets') or {}).items():
            need = _f(need)
            cost = cost_by_target.get(tid, 0.0)
            ok = cost >= need - 1e-6
            done = done and ok
            items.append({
                'target': tid, 'name': name_by_target.get(tid, tid),
                'need_wan': _r2(need), 'cost_wan': _r2(cost), 'ok': ok,
                'gap_wan': _r2(max(0.0, need - cost)),
            })
        due = to_date(ph['due'])
        pe_below = ph.get('pe_below')
        pe_ok = bool(pe_below and pe_pct is not None and pe_pct < float(pe_below))
        if done:
            status = 'done'
        elif pe_ok:
            status = 'ready'
        elif today > due:
            status = 'overdue'
        elif any(it['cost_wan'] > 0 for it in items):
            status = 'progress'
        else:
            status = 'waiting'
        need_total = sum(items_g['need_wan'] for items_g in items)
        phase_rows.append({
            'id': ph.get('id', ''), 'name': ph.get('name', ''),
            'due': due.isoformat(), 'pe_below': pe_below, 'pe_ok': pe_ok,
            'status': status, 'items': items, 'need_wan': _r2(need_total),
            'gap_wan': _r2(sum(it['gap_wan'] for it in items)),
        })

    all_done = all(p['status'] == 'done' for p in phase_rows) if phase_rows else True
    mode = 'rebalance' if all_done else 'build'

    # 再平衡 / 建仓指令
    rb = cfg.get('rebalance') or {}
    rb_check = str(rb.get('check') or 'quarter')
    if rb_check == 'annual_last':
        quarter = False
        window_now = in_annual_last_window(today)
        band = _f(rb.get('band_pp'), 10.0)
    else:
        quarter = in_quarter_end_window(today)
        window_now = quarter
        band = _f(rb.get('band_pp') if quarter else rb.get('hard_band_pp'), 8.0)
    band_rel = _f(rb.get('band_rel_pct'), 0.0)
    hard_cap = _f(rb.get('hard_cap_pct'), 0.0)
    min_order = _f(rb.get('min_order_wan'), 1.0)
    cap = _f(rb.get('single_index_cap_pct'), 45.0)
    orders = []
    notes = []
    over_cap = {r['id'] for r in t_rows
                if r['kind'] != 'cash' and r['weight_now'] > cap}
    if mode == 'build':
        nxt = next((p for p in phase_rows if p['status'] != 'done'), None)
        if nxt:
            for it in nxt['items']:
                if it['target'] in over_cap:
                    continue
                if it['gap_wan'] >= min_order:
                    orders.append({
                        'target': it['target'], 'name': it['name'], 'side': 'buy',
                        'amount_wan': _r2(it['gap_wan']), 'phase': nxt['name'],
                    })
            notes.append(f'建仓期：下一阶段「{nxt["name"]}」，最晚 {nxt["due"]}')
    else:
        if rb_check != 'annual_last' or window_now:
            def _band_hit(r):
                """annual_last 的相对带宽：max(绝对带宽, 目标权重 × band_rel_pct%)。"""
                thr = band
                if band_rel > 0 and rb_check == 'annual_last':
                    thr = max(thr, abs(r['weight_target']) * band_rel / 100.0)
                return abs(r['drift_pp']) >= thr

            hit = [r for r in t_rows
                   if r['kind'] != 'cash' and not r['frozen']
                   and _band_hit(r)]
            if hard_cap > 0:
                # 硬上限：任一时点越过，年度检查时也强制调回目标
                over_hard = {r['id'] for r in t_rows
                             if r['kind'] != 'cash' and not r['frozen']
                             and r['weight_now'] > hard_cap}
                if over_hard:
                    hit = [r for r in t_rows if r['kind'] != 'cash' and not r['frozen']] \
                        if rb.get('full_rebalance_on_trigger') else hit
            if rb.get('full_rebalance_on_trigger') and hit:
                movers = [r for r in t_rows if r['kind'] != 'cash' and not r['frozen']]
            else:
                movers = hit
            for r in movers:
                side = 'buy' if r['drift_pp'] < 0 else 'sell'
                if side == 'buy' and r['id'] in over_cap:
                    continue
                amt = abs(r['target_wan'] - r['value_wan'])
                if amt >= min_order:
                    orders.append({
                        'target': r['id'], 'name': r['name'],
                        'side': side,
                        'amount_wan': _r2(amt), 'phase': '再平衡',
                    })
        if not orders:
            if rb_check == 'annual_last':
                if window_now:
                    if band_rel > 0:
                        notes.append(f'未触发再平衡（年度窗口带宽 max({band:g}pp, {band_rel:g}%×目标)）')
                    else:
                        notes.append(f'未触发再平衡（年度窗口带 ±{band:.0f}pp）')
                else:
                    notes.append('未到年度再平衡窗口（每年 12 月最后一个工作日检查）')
            else:
                notes.append(f'未触发再平衡（{"季末" if quarter else "非季末"}带 ±{band:.0f}pp）')
    for r in t_rows:
        if r['id'] in over_cap:
            notes.append(f'{r["name"]} 权重 {r["weight_now"]:.1f}% 超过单一指数上限 {cap:.0f}%，只停新增不强制减仓')

    # 每行建议
    for r in t_rows:
        if r['kind'] == 'cash':
            r['suggest'] = f'待投 {r["value_wan"]:.1f} 万' if r['value_wan'] >= 0.01 else '—'
            continue
        mine = [o for o in orders if o['target'] == r['id']]
        if r['frozen']:
            r['suggest'] = '冻结，不新增'
        elif mine:
            o = mine[0]
            r['suggest'] = ('买入 ' if o['side'] == 'buy' else '卖出 ') + f'{o["amount_wan"]:.1f} 万'
        elif mode == 'build':
            r['suggest'] = '已到位' if r['progress_pct'] and r['progress_pct'] >= 99.99 else '待下一期'
        else:
            r['suggest'] = '不动'

    # 历史走势：从首笔资金流水或首笔交易起（分红事件不算起点）
    start = None
    for cf in cashflows or []:
        try:
            d = to_date(cf.get('date'))
        except Exception:  # noqa: BLE001
            continue
        start = d if start is None or d < start else start
    for t in trades or []:
        try:
            d = to_date(t.get('date'))
        except Exception:  # noqa: BLE001
            continue
        start = d if start is None or d < start else start
    if start is None:
        start = today
    dates = set()
    for code, rec in navs.items():
        for d in rec.dates:
            dd = to_date(d)
            if start <= dd <= today:
                dates.add(dd)
    dates.add(today)
    for cf in cashflows or []:
        try:
            d = to_date(cf.get('date'))
        except Exception:  # noqa: BLE001
            continue
        if start <= d <= today:
            dates.add(d)
    for ev in events:
        if start <= ev['date'] <= today:
            dates.add(ev['date'])
    history = []
    for d in sorted(dates):
        st_d, cash_d, _, _ = _replay(events, navs, fee or {}, cashflows, up_to=d)
        val = cash_d
        for code, s in st_d.items():
            if s['shares'] <= 1e-12:
                continue
            rec = navs.get(code)
            if not rec:
                continue
            _, nv = rec.asof(d)
            if nv:
                val += s['shares'] * nv
        net_in_d = sum(_f(cf.get('amount_wan')) for cf in cashflows or []
                       if to_date(cf.get('date')) <= d)
        history.append({
            'date': d.isoformat(),
            'value_wan': _r2(val),
            'net_in_wan': _r2(net_in_d),
            'pnl_wan': _r2(val - net_in_d),
        })

    # 交易与流水（带解析结果；份额/费用取回放时实际执行的数）
    trade_rows = []
    for t in trades or []:
        code = str(t.get('code') or '').zfill(6)
        d = str(t.get('date') or '')[:10]
        ex = exec_log.get(id(t)) or {}
        trade_rows.append({
            'id': t.get('id', ''), 'date': d, 'code': code,
            'name': (next((f['name'] for f in funds_meta if f['code'] == code), '')),
            'side': t.get('side', 'buy'),
            'amount_wan': _r2(t.get('amount_wan')) if t.get('amount_wan') not in (None, '') else None,
            'shares_wan': _r2(ex.get('shares_wan')) if ex.get('shares_wan') is not None
                          else (_r2(t.get('shares_wan')) if t.get('shares_wan') not in (None, '') else None),
            'fee_wan': _r2(ex.get('fee_wan')) if ex.get('fee_wan') is not None
                       else (_r2(t.get('fee_wan')) if t.get('fee_wan') not in (None, '') else None),
            'nav': round(ex['nav'], 4) if ex.get('nav') else None,
            'nav_date': ex.get('nav_date') or '',
            'note': t.get('note', ''),
        })
    trade_rows.sort(key=lambda x: (x['date'], x['id']), reverse=True)

    cashflow_rows = []
    for cf in cashflows or []:
        cashflow_rows.append({
            'id': cf.get('id', ''), 'date': str(cf.get('date') or '')[:10],
            'amount_wan': _r2(cf.get('amount_wan')),
            'note': cf.get('note', ''),
        })
    cashflow_rows.sort(key=lambda x: (x['date'], x['id']), reverse=True)

    div_tail = sorted(div_log, key=lambda x: x['ex_date'], reverse=True)[:50]
    for d in div_tail:
        d['name'] = next((f['name'] for f in funds_meta if f['code'] == d['code']), '')

    return {
        'asof': today.isoformat(),
        'nav_date': nav_date_max,
        'target_total_wan': _r2(target_total),
        'kpi': {
            'value_wan': _r2(value_total),
            'net_in_wan': _r2(net_in),
            'cost_wan': _r2(st_total_cost),
            'cash_wan': _r2(cash),
            'pnl_wan': _r2(pnl),
            'pnl_pct': _r2(pnl / net_in * 100) if net_in else 0.0,
            'xirr_pct': _r2(xr * 100) if xr is not None else None,
            'progress_pct': _r2(st_total_cost / target_total * 100) if target_total else None,
            'realized_wan': _r2(realized),
        },
        'targets': t_rows,
        'funds': fund_rows,
        'classes': _class_rows(cfg, t_rows, value_total),
        'phases': phase_rows,
        'mode': mode,
        'rebalance': {
            'check': rb_check,
            'window_now': window_now,
            'quarter_window': quarter,
            'band_pp': _f(rb.get('band_pp'), 5.0),
            'hard_band_pp': _f(rb.get('hard_band_pp'), 8.0),
            'band_now_pp': band,
            'band_rel_pct': band_rel,
            'hard_cap_pct': hard_cap,
            'min_order_wan': min_order,
            'single_index_cap_pct': cap,
            'orders': orders,
            'notes': notes,
        },
        'pe': pe,
        'trades': trade_rows,
        'cashflows': cashflow_rows,
        'dividends': div_tail,
        'history': history,
        'warnings': warnings,
    }


def _class_rows(cfg, t_rows, value_total):
    out = []
    for cls in cfg.get('classes') or []:
        ids = cls.get('targets') or []
        rows = [r for r in t_rows if r['id'] in ids]
        cost = sum(r['cost_wan'] for r in rows)
        val = sum(r['value_wan'] for r in rows)
        wt = sum(r['weight_target'] for r in rows)
        out.append({
            'id': cls.get('id', ''), 'name': cls.get('name', ''),
            'targets': ids,
            'weight_target': _r2(wt),
            'target_wan': _r2(sum(r['target_wan'] for r in rows)),
            'cost_wan': _r2(cost), 'value_wan': _r2(val),
            'pnl_wan': _r2(val - cost),
            'progress_pct': _r2(cost / sum(r['target_wan'] for r in rows) * 100)
                            if sum(r['target_wan'] for r in rows) else None,
            'weight_now': _r2(val / value_total * 100) if value_total else 0.0,
            # 现金类是待投现金池，不参与偏离计算（PRD Q17）
            'drift_pp': None if (rows and all(r['kind'] == 'cash' for r in rows))
                        else (_r2(val / value_total * 100 - wt) if value_total else 0.0),
        })
    return out
