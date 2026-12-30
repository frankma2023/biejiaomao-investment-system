"""
追盘日 (Follow-Through Day) 检测引擎 v4.0
依据 docs/product/追盘日_v4.md（2026-04-30）。

时间编号以 Day 1 为第 1 天（day_number = i - day1_idx + 1）。
  输出同时保留 days_from_d1（Day 1 之后的交易日数，即 D+N）供看板显示。

规则：
  Day 1（反弹尝试日）: 最低价 < 前 20 个交易日最低价（严格），且收盘强势
                       （收盘涨幅 > 0.01% 或 收盘 > (最高+最低)/2）。
  重置: 第 2~10 天内出现更低低点 + 收盘强势 → 新的 Day 1；
        第 4~10 天内没有出现追盘日 → 反弹尝试失败。
  FTD（第 4~10 天）: 涨幅 > 1.0%，成交量 > 前一日，
        结构完整（Day 1 至当日每日最低价 ≥ Day 1 最低价），
        且当天不能同时是抛盘日。
  失效:
        破位失效 — 之后 5 个交易日内收盘 < FTD 最低价
        无力上涨 — 之后 10 个交易日内，从 FTD 收盘起的最大涨幅 < 2%
        抛盘覆盖 — 之后 20 个交易日内，抛盘日数（加权）≥ 3
        回撤过深 — 之后 15 个交易日内，从最高点回撤 > 迄今最大涨幅的 50%
  确认（不影响 is_valid）:
        涨幅确认 — 之后 10 个交易日内最大涨幅 ≥ 4%
        均线确认 — 之后 15 个交易日内 5 日线上穿 10 日线，且 10 日线上穿 20 日线

窗口未走完的失效条件不提前判定：无力上涨要等到第 10 天；
其余三条只在触发当天起判。输出里没有触发 → 视为仍有效（active）。
返回: (rally_attempts, active_ftds, failed_ftds)
"""


def detect(klines, config, distribution_signals=None):
    """
    klines:   [{'date','open','close','high','low','volume'[, 'change_pct','prev_close']}, ...]
    config:   追盘日配置字典（config/market/follow_through_day.yaml）
    distribution_signals: [{'date', 'weight'}, ...]，weight 为抛盘日权重（重抛盘日=2）

    Returns: (rally_attempts, active_ftds, failed_ftds)
    """
    if not klines:
        return [], [], []

    klines = list(klines)
    n = len(klines)

    # ── 读取配置 ──────────────────────────────────────
    rc = config.get('rally', {}) or {}
    new_low_days = rc.get('new_low_days', 20)
    close_strength = rc.get('close_strength', 'either')
    rally_min_gain = rc.get('min_gain_pct', 0.01)       # 百分数，>0.01%
    protection_days = rc.get('protection_days', 0)     # PRD v4 无此条，默认关闭

    fc = config.get('ftd', {}) or {}
    window_start = fc.get('window_start', 4)             # 第 N 天（1 起）
    window_end = fc.get('window_end', 10)
    min_gain_pct = fc.get('min_gain_pct', 1.0)           # 百分数，>1.0%
    min_vol_ratio = fc.get('min_vol_ratio_prev', 1.0)
    vol_ma10_enabled = fc.get('vol_ratio_ma10_enabled', False)
    vol_ma10_threshold = fc.get('vol_ratio_ma10', 0.0)
    close_pos_min = fc.get('close_position_min', 0)

    rfc = config.get('rally_failure', {}) or {}
    reset_start = rfc.get('reset_window_start', 2)
    reset_end = rfc.get('reset_window_end', 10)
    no_ftd_days = rfc.get('no_ftd_days', 10)

    fac = config.get('failure', {}) or {}
    breakdown_days = fac.get('breakdown_days', 5)
    weak_days = fac.get('weak_continuation_days', 10)
    weak_min_gain = fac.get('weak_continuation_min_gain', 2.0)
    retrace_enabled = fac.get('retracement_enabled', True)
    retrace_days = fac.get('retracement_days', 15)
    retrace_ratio = fac.get('retracement_ratio', 0.5)
    min_retrace_pct = fac.get('min_retracement_pct', 0.0)
    dist_days = fac.get('distribution_cover_days', 20)
    dist_count = fac.get('distribution_cover_count', 3)

    sc = config.get('success', {}) or {}
    gain_confirm_days = sc.get('gain_confirm_days', 10)
    gain_confirm_pct = sc.get('gain_confirm_pct', 4.0)
    ma_confirm_days = sc.get('ma_confirm_days', 15)

    # ── 索引抛盘日 ────────────────────────────────────
    dist_by_date = {}
    if distribution_signals:
        for ds in distribution_signals:
            d = ds.get('date')
            if not d:
                continue
            try:
                w = float(ds.get('weight', 1) or 1)
            except (TypeError, ValueError):
                w = 1
            # 同一天多条信号只取一次（按日期去重）
            dist_by_date[d] = max(dist_by_date.get(d, 0), w)
    dist_set = set(dist_by_date)

    # ── 辅助函数 ──────────────────────────────────────
    def prev_close_of(idx):
        pc = klines[idx].get('prev_close')
        if pc:
            return pc
        if idx > 0:
            return klines[idx - 1]['close']
        return None

    def change_pct(idx):
        pc = prev_close_of(idx)
        if not pc:
            return 0.0
        return (klines[idx]['close'] / pc - 1) * 100

    def close_strong(idx):
        """收盘强势：涨幅 > rally_min_gain 或 收盘 > (最高+最低)/2"""
        k = klines[idx]
        gain_ok = change_pct(idx) > rally_min_gain
        mid_ok = k['close'] > (k['low'] + k['high']) * 0.5
        if close_strength == 'either':
            return gain_ok or mid_ok
        return gain_ok and mid_ok

    def is_rally_day(idx):
        """Day 1：最低价 < 前 new_low_days 个交易日的最低价（严格），且收盘强势"""
        if idx < new_low_days:
            return False
        k = klines[idx]
        prior_low = min(klines[j]['low'] for j in range(idx - new_low_days, idx))
        return k['low'] < prior_low and close_strong(idx)

    def is_ftd_day(idx, d1_idx):
        """FTD 单日条件（窗口、结构完整性由调用方检查）"""
        k = klines[idx]
        if not change_pct(idx) > min_gain_pct:
            return False
        prev = klines[idx - 1] if idx > 0 else None
        if not prev or not prev.get('volume'):
            return False
        if k['volume'] <= prev['volume'] * min_vol_ratio:
            return False
        if vol_ma10_enabled and vol_ma10_threshold > 0:
            vols = [klines[j]['volume'] for j in range(max(0, idx - 9), idx + 1)]
            ma10 = sum(vols) / len(vols)
            if ma10 > 0 and k['volume'] / ma10 < vol_ma10_threshold:
                return False
        if close_pos_min > 0:
            tr = k['high'] - k['low']
            pos = (k['close'] - k['low']) / tr * 100 if tr > 0 else 100
            if pos < close_pos_min:
                return False
        # 结构完整：Day 1 到当日每一天的最低价都不跌破 Day 1 最低价
        d1_low = klines[d1_idx]['low']
        if any(klines[j]['low'] < d1_low for j in range(d1_idx, idx + 1)):
            return False
        # 追盘日当天不能同时是抛盘日
        if k['date'] in dist_set:
            return False
        return True

    def _close_pos(idx):
        k = klines[idx]
        tr = k['high'] - k['low']
        if tr <= 0:
            return 100.0
        return round((k['close'] - k['low']) / tr * 100, 1)

    def _evaluate_failure(di):
        """按 PRD v4 §3.3 评估失效条件。返回 (失效日期, 原因) 或 (None, '')。

        只使用已经走完的窗口，不提前判定。
        """
        k0 = klines[di]
        ftd_low = k0['low']
        ftd_close = k0['close']
        candidates = []   # (date, priority, reason)

        # 1) 破位失效：之后 breakdown_days 个交易日内收盘 < FTD 最低价
        if breakdown_days > 0:
            for j in range(di + 1, min(di + breakdown_days, n - 1) + 1):
                if klines[j]['close'] < ftd_low:
                    candidates.append((
                        klines[j]['date'], 1,
                        f'破位失效: {klines[j]["date"]} 收盘{round(klines[j]["close"], 2)} '
                        f'< FTD最低{round(ftd_low, 2)}'))
                    break

        # 2) 无力上涨：之后 weak_days 个交易日内最大涨幅 < weak_min_gain（需等窗口走完）
        if weak_days > 0 and di + weak_days <= n - 1:
            mg = max((klines[j]['close'] - ftd_close) / ftd_close * 100
                     for j in range(di + 1, di + weak_days + 1))
            if mg < weak_min_gain:
                candidates.append((
                    klines[di + weak_days]['date'], 2,
                    f'无力上涨: FTD后{weak_days}天最大涨幅{round(mg, 2)}% < {weak_min_gain}%'))

        # 3) 抛盘覆盖：之后 dist_days 个交易日内抛盘日数（加权）≥ dist_count
        if dist_days > 0 and dist_count > 0:
            cnt = 0.0
            for j in range(di + 1, min(di + dist_days, n - 1) + 1):
                d = klines[j]['date']
                if d in dist_by_date:
                    cnt += dist_by_date.get(d, 1)
                if cnt >= dist_count:
                    candidates.append((
                        d, 3,
                        f'抛盘覆盖: FTD后{dist_days}天内抛盘日累计{round(cnt, 1)}个 ≥ {dist_count}'))
                    break

        # 4) 回撤过深：之后 retrace_days 个交易日内，从最高点回撤 > 最大涨幅 × ratio
        if retrace_enabled and retrace_days > 0 and ftd_close > 0:
            peak_close = ftd_close
            peak_date = k0['date']
            for j in range(di + 1, min(di + retrace_days, n - 1) + 1):
                c = klines[j]['close']
                if c > peak_close:
                    peak_close = c
                    peak_date = klines[j]['date']
                if peak_close > ftd_close:
                    dd = round((peak_close - c) / peak_close * 100, 2)
                    if min_retrace_pct and dd < min_retrace_pct:
                        continue
                    mg = round((peak_close - ftd_close) / ftd_close * 100, 2)
                    if mg > 0 and dd > retrace_ratio * mg:
                        candidates.append((
                            klines[j]['date'], 4,
                            f'回撤过深: {klines[j]["date"]} 从{peak_date}高点回撤{dd}% '
                            f'> 最大涨幅{mg}%的{int(round(retrace_ratio * 100))}%'))
                        break

        if not candidates:
            return None, ''
        # 以失效日期先后为准；同一天按 PRD 所列顺序（破位 > 无力 > 抛盘 > 回撤）
        candidates.sort(key=lambda x: (x[0], x[1]))
        return candidates[0][0], candidates[0][2]

    # ── 均线 ─────────────────────────────────────────
    def _ma(j, length):
        if j + 1 < length:
            return None
        return sum(klines[x]['close'] for x in range(j - length + 1, j + 1)) / length

    def _evaluate_success(di):
        """PRD v4 §3.4 追盘成功确认（不影响失效状态）。返回 (类型, 日期) 或 (None, None)。"""
        ftd_close = klines[di]['close']
        # 涨幅确认：之后 gain_confirm_days 个交易日内最大涨幅 ≥ gain_confirm_pct
        if gain_confirm_days > 0 and ftd_close > 0:
            for j in range(di + 1, min(di + gain_confirm_days, n - 1) + 1):
                g = (klines[j]['close'] - ftd_close) / ftd_close * 100
                if g >= gain_confirm_pct:
                    return 'gain', klines[j]['date']
        # 均线确认：之后 ma_confirm_days 个交易日内 MA5 上穿 MA10 且 MA10 上穿 MA20
        if ma_confirm_days > 0:
            for j in range(di + 1, min(di + ma_confirm_days, n - 1) + 1):
                a5, a10, a20 = _ma(j, 5), _ma(j, 10), _ma(j, 20)
                if a5 is None or a20 is None:
                    continue
                aligned = a5 > a10 > a20
                p5, p10, p20 = _ma(j - 1, 5), _ma(j - 1, 10), _ma(j - 1, 20)
                prev_aligned = (p5 is not None and p20 is not None and p5 > p10 > p20)
                if aligned and not prev_aligned:
                    return 'ma', klines[j]['date']
        return None, None

    # ── 状态机主循环 ─────────────────────────────────
    rally_attempts = []
    active_ftds = []
    failed_ftds = []

    day1_idx = None
    day1_date = None
    day1_low = None
    last_ftd_idx = None       # PRD 3.2：连续两天都触发追盘日时取第一天

    i = 0
    while i < n:
        k = klines[i]
        date = k['date']

        if day1_idx is not None:
            day_no = i - day1_idx + 1

            # ① 追盘日窗口（同一天若同时满足两条件，优先判为追盘日）
            if window_start <= day_no <= window_end and is_ftd_day(i, day1_idx):
                if last_ftd_idx is not None and i == last_ftd_idx + 1:
                    # 连续追盘日去重（相邻两天都触发取第一天）：忽略本次
                    day1_idx = None
                    day1_date = None
                    day1_low = None
                    i += 1
                    continue
                gain = round(change_pct(i), 2)
                ftd = {
                    'date': date,
                    'ftd_type': 'normal',
                    'rally_date': day1_date,
                    'days_from_d1': i - day1_idx,      # D+N（Day 1 为 D+0）
                    'day_number': day_no,              # 第 N 天（Day 1 为第 1 天）
                    'gain_pct': gain,
                    'close': k['close'],
                    'close_position': _close_pos(i),
                    'volume': k.get('volume'),
                    'prev_volume': klines[i - 1].get('volume') if i > 0 else None,
                    'volume_ratio': round(k.get('volume', 0) / klines[i - 1]['volume'], 2)
                                    if i > 0 and klines[i - 1].get('volume') else None,
                    'failed': False,
                    'failure_reason': '',
                    'invalidated_date': None,
                }

                inv_date, reason = _evaluate_failure(i)
                if inv_date:
                    ftd['failed'] = True
                    ftd['failure_reason'] = reason
                    ftd['invalidated_date'] = inv_date
                confirm_type, confirm_date = _evaluate_success(i)
                ftd['confirmed'] = confirm_type is not None
                ftd['confirm_type'] = confirm_type
                ftd['confirm_date'] = confirm_date

                (failed_ftds if ftd['failed'] else active_ftds).append(ftd)

                # FTD 触发后，本轮 Day 1 结束
                last_ftd_idx = i
                day1_idx = None
                day1_date = None
                day1_low = None
                i += 1
                continue

            # ② 窗口内没有 FTD：到第 no_ftd_days 天结束（PRD：第 4~10 天）
            if day_no > no_ftd_days:
                day1_idx = None
                day1_date = None
                day1_low = None
                # 不 continue：当天仍可能成为新的 Day 1
            elif (reset_start <= day_no <= reset_end
                    and k['low'] < day1_low and close_strong(i)):
                # ③ 重置：第 2~10 天内出现更低低点 + 收盘强势 → 当天成为新的 Day 1
                tr = k['high'] - k['low']
                pos = round((k['close'] - k['low']) / tr * 100, 1) if tr > 0 else 100.0
                day1_idx = i
                day1_date = date
                day1_low = k['low']
                rally_attempts.append({
                    'date': date,
                    'low': k['low'],
                    'close': k['close'],
                    'gain_pct': round(change_pct(i), 2),
                    'close_position': pos,
                    'new_n_day_low': True,
                    'n_days': new_low_days,
                    'reset': True,
                })
                i += 1
                continue
            else:
                # ④ 保护期（非 PRD 条款，默认 protection_days=0 关闭）
                if protection_days > 0 and 2 <= day_no <= protection_days + 1 \
                        and k['close'] < day1_low:
                    day1_idx = None
                    day1_date = None
                    day1_low = None
                else:
                    i += 1
                    continue

        # ⑤ 新反弹尝试日 Day 1
        if day1_idx is None and is_rally_day(i):
            tr = k['high'] - k['low']
            pos = round((k['close'] - k['low']) / tr * 100, 1) if tr > 0 else 100
            day1_idx = i
            day1_date = date
            day1_low = k['low']
            rally_attempts.append({
                'date': date,
                'low': k['low'],
                'close': k['close'],
                'gain_pct': round(change_pct(i), 2),
                'close_position': pos,
                'new_n_day_low': True,
                'n_days': new_low_days,
            })

        i += 1

    return rally_attempts, active_ftds, failed_ftds
