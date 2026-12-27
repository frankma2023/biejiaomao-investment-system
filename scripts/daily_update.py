#!/usr/bin/env python3
"""
每日盘后更新脚本 —— 一键串行完成全部日任务

用法：
    python scripts/daily_update.py              # 全量执行
    python scripts/daily_update.py --skip-rs    # 跳过RS计算
    python scripts/daily_update.py --date 2026-05-10  # 指定日期
    python scripts/daily_update.py --python-exe "C:\\path\\to\\python.exe"  # 临时指定解释器

解释器解析优先级：--python-exe > config/daily_update.yaml 的 python_exe > 当前解释器。

执行顺序（按依赖关系分层排列）：
  数据拉取层：
    1. 股票基础信息     (fetch_stock_basic)
    2. 指数日K线        (fetch_index_daily_kline)
    3. 指数估值PE/PB    (fetch_index_fundamental)
    4. ETF日线(新浪)   (fetch_etf_daily)
    5. 个股日K线        (fetch_stock_daily_kline)
  市场环境层：
    6. 指数拥挤度       (index_crowding)
    7. 融资融券         (fetch_margin_daily)
    8. 龙虎榜+大宗      (daily_review)
    9. 大盘健康度       (market_health)
  量化层：
    10. 个股RS强度      (stock_rs)
    11. 指数RS强度      (index_rs)
    12. 行业分组健康    (market_health --sector)
    13. 指数资金流向    (index_capital_flow)
    14. 大盘卖出评分    (market_sell_score)
    15. 大盘扫描快照    (compute_market_snapshot)
  形态引擎层：
    16. 全A形态扫描    (daily_pattern_scan --all)
    17. 口袋支点V2      (pocket_pivot_v2)
  基本面层：
    18. 个股基本面增量  (fetch_fundamental_nonfinancial)
    19. 机构持股(周一)  (fetch_institutional_holdings)
    20. 新浪研报每日      (fetch_sina: watchlist+top200, 周一全市场 --all)
    21. 回购(周一)      (fetch_buyback)
  选股评分层：
    22. CANSLIM评分     (batch_canslim_score)
    23. 观察池日更      (observation)
    24. 持仓监控扫描    (monitoring)
    25. 精选·股票       (screener)
    26. 精选·指数       (index_screener)
  缠论层（为MW信号提供bi数据，必须在MW之前执行）：
    27a. 补昨日缠论bi   (chanlun_scan --date 昨天 — 自动检测缺失并补齐)
    27b. 缠论分钟数据   (fetch_tdx_minute)
    27c. 缠论批量扫描   (chanlun_scan --date 今天 --all)
  MW信号+回测层：
    28. 缠论vs欧奈尔回测 (chanlun_backtest_compare)
    29. MW信号扫描      (backfill_mw.py — 并行预加载+哨兵防卡死，0%兜底等同实盘)
  决策层：
    30. 市值快照        (market_cap_snapshot)
    31. 投资决策驾驶舱  (pipeline)

所有步骤串行执行，单步失败继续后续任务。
"""

import subprocess
import sys
import threading
import time
import os
import sqlite3
from datetime import datetime, date, timedelta

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(PROJECT_DIR)

# 计划任务下 stdout 重定向到文件时，Python 用系统 ANSI 代码页（GBK）编码，
# 日志里的 ▶ ─ 等符号会抛 UnicodeEncodeError 并终止整条流水线（2026-12-15 事故）。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SCHEDULER_CONFIG = os.path.join(PROJECT_DIR, "config", "daily_update.yaml")


def load_scheduler_config(path):
    """
    读取调度器配置。

    Args:
        path: 配置文件路径。

    Returns:
        dict；文件不存在时返回空 dict。
    """
    if not os.path.exists(path):
        return {}
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def resolve_python_exe(configured, cli_override, current):
    """
    决定本流水线使用的解释器：--python-exe > 配置文件 > 当前解释器。

    解析集中在这一步完成，不在调用点散落回退。配置了但文件不存在时返回告警文本，
    由调用方打印——静默换解释器会改变 TA-Lib 等二进制依赖是否可用。

    Args:
        configured: config/daily_update.yaml 的 python_exe，可为 None。
        cli_override: 命令行 --python-exe，可为 None。
        current: 当前解释器路径，作为最终回退。

    Returns:
        (解释器路径, 告警文本或 None)
    """
    chosen = cli_override or configured
    if not chosen:
        return current, None
    if not os.path.exists(chosen):
        return current, (f"python_exe={chosen} 不存在，已回退到当前解释器 {current}；"
                         f"TA-Lib 等依赖可能因此缺失")
    return chosen, None


# ── 解析参数 ──
SKIP_RS = "--skip-rs" in sys.argv
TARGET_DATE = None
CLI_PYTHON_EXE = None
# --only 34,35a,46：只跑指定步骤（编号取标签里第一个点之前的部分）。
# 用于长流程中断后补跑剩余步骤，不必从头重跑整轮。
_ONLY = set()
for i, arg in enumerate(sys.argv):
    if arg == "--date" and i + 1 < len(sys.argv):
        TARGET_DATE = sys.argv[i + 1]
    if arg == "--python-exe" and i + 1 < len(sys.argv):
        CLI_PYTHON_EXE = sys.argv[i + 1]
    if arg == "--only" and i + 1 < len(sys.argv):
        _ONLY = {s.strip() for s in sys.argv[i + 1].split(",") if s.strip()}

if TARGET_DATE:
    today_str = TARGET_DATE
else:
    today_str = date.today().strftime("%Y-%m-%d")
# W5(review)：周一判定用目标日期（回填 --date 时按目标日而非今天）
WEEKDAY = date.fromisoformat(today_str).weekday()

# 解释器属于部署差异项，走 config/daily_update.yaml（避免 conda 环境下 talib 缺失）
PYTHON_EXE, PYTHON_EXE_WARNING = resolve_python_exe(
    load_scheduler_config(SCHEDULER_CONFIG).get('python_exe'),
    CLI_PYTHON_EXE,
    sys.executable,
)

# ── 日志 ──
LOG_FILE = os.path.join(PROJECT_DIR, "data", "daily_update.log")
start_time = time.time()
tasks = []
failed = []

def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ── 单实例锁（2026-12-14 新增）──
# 起因：计划任务每天 20:00 触发，若当天 19:30 手动跑过一次，
# 两个进程会同时写同一个 SQLite 库，结果不可预期。
# 实现：对锁文件加操作系统级独占锁（字节区间锁），进程退出即自动释放。
# 不用「写 PID 再查进程是否存活」——PID 会被复用，误判会让任务永久跳过。
LOCK_FILE = os.path.join(PROJECT_DIR, "data", "daily_update.lock")
_LOCK_FH = None


def acquire_lock():
    """拿不到锁返回 False（已有实例在跑）。"""
    global _LOCK_FH
    try:
        fh = open(LOCK_FILE, "a+", encoding="utf-8")
    except OSError as exc:
        log(f"[WARN] 无法打开锁文件 {LOCK_FILE}: {exc}")
        return True
    try:
        fh.seek(0)
        fh.write(f"{os.getpid()} {datetime.now().isoformat(timespec='seconds')}\n")
        fh.flush()
        fh.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return False
    _LOCK_FH = fh
    return True


# 重试参数（config/daily_update.yaml 可覆盖）
_SCHED = load_scheduler_config(SCHEDULER_CONFIG)
RETRY = int(_SCHED.get("retry", 1))
RETRY_DELAY = int(_SCHED.get("retry_delay", 60))

if not acquire_lock():
    log("[SKIP] 已有另一个 daily_update 正在运行，本次退出（确需并行请加 --force）")
    if "--force" not in sys.argv:
        sys.exit(0)
    log("[WARN] --force：忽略单实例锁继续执行")

def _kill_tree(p):
    """强杀子进程及其全部后代。

    2026-12-18 教训：Windows 上只 kill 直接子进程时，孙进程（ProcessPoolExecutor
    的 worker）仍持有 stdout 管道 → communicate() 永远等不到 EOF，整个 daily_update
    卡死。超时后必须 taskkill /T 杀整棵进程树。
    """
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                           capture_output=True, timeout=30)
        else:
            p.kill()
    except Exception:
        pass
    try:
        p.kill()
    except Exception:
        pass


def run_task(label, cmd, timeout=3600, stream=False):
    """执行一个子任务，返回 (label, success, elapsed, output)

    stream=True 时实时转发子进程输出。长任务（>几分钟）必开，
    否则 capture_output 会把输出全部缓冲到结束，跑的过程中看不到任何进度，
    看起来就像卡死。
    """
    log(f"▶ {label}")
    log(f"  CMD: {' '.join(cmd)}")
    t0 = time.time()
    try:
        # 为 Python 脚本显式设置编码
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        if stream:
            p = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=env, bufsize=1,
            )
            timed_out = {"hit": False}

            def _watchdog():
                timed_out["hit"] = True
                _kill_tree(p)

            timer = threading.Timer(timeout, _watchdog)
            timer.start()
            buf = []
            try:
                for line in p.stdout:
                    s = line.rstrip()
                    buf.append(s)
                    if s.strip():
                        log(f"    {s.strip()}")
            finally:
                timer.cancel()
            try:
                p.wait(timeout=15)
            except subprocess.TimeoutExpired:
                _kill_tree(p)
                p.wait()
            if timed_out["hit"]:
                raise subprocess.TimeoutExpired(cmd, timeout)
            r = subprocess.CompletedProcess(cmd, p.returncode, "\n".join(buf), "")
        else:
            p = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", env=env,
            )
            try:
                out, err = p.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                _kill_tree(p)
                try:
                    p.communicate(timeout=15)
                except subprocess.TimeoutExpired:
                    p.stdout.close()
                    p.stderr.close()
                raise
            r = subprocess.CompletedProcess(cmd, p.returncode, out, err)
        elapsed = time.time() - t0
        stdout = r.stdout.strip()
        stderr = r.stderr.strip()
        if r.returncode == 0:
            # 打印最后几行输出
            lines = [l for l in stdout.split("\n") if l.strip()]
            for line in lines[-8:]:
                log(f"    {line.strip()}")
            # 2026-09-14 加固：退出码 0 不代表内部没有告警/错误。
            #   实测：取数脚本拿到 0 条数据时也退出 0，其内部的告警关键词行
            #   只要不在最后 8 行内就被丢弃，整批落空却上报成功。
            #   （行业分组健康分显示 null 就是这条链路的末端表现）
            #   现将所有含告警/错误关键词的行额外透传（去重，不与上面重复）。
            shown = {l.strip() for l in lines[-8:]}
            hl = [l.strip() for l in lines
                  if l.strip() not in shown
                  and any(k in l for k in ("[FAIL]", "[WARN]", "WARNING", "ERROR", "失败", "错误"))]
            if hl:
                log(f"    [WARN] 该步骤退出码为 0，但输出含 {len(hl)} 条告警/错误：")
                for line in hl[:10]:
                    log(f"      {line}")
                if len(hl) > 10:
                    log(f"      ...（另有 {len(hl) - 10} 条）")
            log(f"  [OK] {label} 完成 ({elapsed:.0f}s)")
            return (label, True, elapsed, stdout)
        else:
            log(f"  [FAIL] {label} 失败 (exit={r.returncode})")
            for line in stderr.split("\n")[-5:]:
                if line.strip():
                    log(f"    {line.strip()}")
            return (label, False, elapsed, stderr)
    except subprocess.TimeoutExpired:
        elapsed = time.time() - t0
        log(f"  [FAIL] {label} 超时 ({elapsed:.0f}s)")
        return (label, False, elapsed, "timeout")

# ═══════════════════════════════════════════════
# 任务列表（步骤编号 + 目的 + 依赖）
# ═══════════════════════════════════════════════

# 解释器一旦不是预期的那一个，后续失败会难以归因，因此开跑前先说明用的是哪个
if PYTHON_EXE_WARNING:
    log(f"[WARN] {PYTHON_EXE_WARNING}")
log(f"解释器: {PYTHON_EXE}")


def ensure_chanlun_engine():
    """缠论引擎自愈（2026-12-16 新增）。

    背景：czsc 的 _native.pyd（约 69 MB）在 2026-11-14 与 2026-12-11 两次消失，
    缠论相关步骤整批落空而退出码仍为 0。chanlun_scan 已有导入预检，但无人值守
    时整晚白跑，因此在开跑前做一次导入探测，失败即重装该版本。
    只用 --no-deps，防止顺带升级 numpy/pandas。
    """
    try:
        from czsc import CzscSignals  # noqa: F401
        return True
    except Exception as exc:
        log(f"[WARN] czsc 导入失败: {exc}；尝试重装 czsc==1.0.1")
    try:
        r = subprocess.run(
            [PYTHON_EXE, "-m", "pip", "install", "--force-reinstall",
             "--no-deps", "--no-cache-dir", "czsc==1.0.1"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=900,
        )
        if r.returncode != 0:
            tail = (r.stderr or r.stdout or "").strip()[-300:]
            log(f"[WARN] czsc 重装失败 (exit={r.returncode}): {tail}")
            return False
        from czsc import CzscSignals  # noqa: F401
        log("[OK] czsc 已恢复（重装 czsc==1.0.1）")
        return True
    except Exception as exc:
        log(f"[WARN] czsc 重装后仍不可用: {exc}")
        return False


if not ensure_chanlun_engine():
    log("[WARN] 缠论引擎不可用，缠论相关步骤（16/27c/34 等）本轮将为空结果")

log(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
log(f"每日盘后更新开始 — {today_str}")
log(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

# 步骤 1~4：数据拉取层（无依赖，预先拉齐今天的原始数据）
TASKS = [
    # 1. 股票基础信息
    ("1.股票状态",         [PYTHON_EXE, "scripts/fetch_stock_basic.py"]),
    # 2. 指数日K线 + 估值（理杏仁API）
    ("2.指数日K线",       [PYTHON_EXE, "scripts/fetch_index_daily_kline.py", "--all", "--end",
                          today_str, "--lookback", "7"]),
    # 2b. 理杏仁停更的指数（399673 创业板50 自 2026-04-16 停更），用新浪续上
    ("2b.新浪补拉指数",   [PYTHON_EXE, "scripts/fetch_index_kline_sina.py"]),
    # 2c. 标普中国A股大盘红利低波50（SPCLLHCP）：理杏仁不覆盖，取南方基金温度计接口
    ("2c.标普红利低波50", [PYTHON_EXE, "scripts/fetch_spclhcp.py"]),
    ("3.指数估值PE/PB",    [PYTHON_EXE, "scripts/fetch_index_fundamental.py", "--incremental", "--end", today_str]),
    # 4. ETF 日线（新浪）。原来走通达信本地 .day：客户端不打开就不更新（2026-12-15 起卡住），
    #    且 ETF 价格被 ÷100 错成 ×10。2026-12-23 起改为新浪全量 upsert，change 改为小数口径。
    ("4.ETF日线(新浪)",   [PYTHON_EXE, "scripts/fetch_etf_daily.py"]),
    ("5.个股日K线",       [PYTHON_EXE, "scripts/fetch_stock_daily_kline.py"]),
    # 5b. 四口径增量（每日）：只跑 lxr_fc（唯一被代码读取的口径，约 22 分钟）
    #     ex_* 本地推导（0 调用）；lxr_fc 逐只调 API，窗口 30 天 + 重叠日对齐
    #     调用量 = 股票数 × 口径数，与窗口长度无关；实测 4.8 次/秒
    #     断点续传：进度入 daily_kline_caliber_progress，同日重跑自动跳过
    ("5b.四口径增量(lxr_fc)",
     [PYTHON_EXE, "scripts/fetch_stock_daily_kline.py", "--caliber", "--types", "lxr_fc"],
     {"timeout": 3600, "stream": True}),
    # 5c.【已取消 2026-09-15】ex_rights/fc_rights/bc_rights 不再拉取，lxr_fc 已满足全站复权需求
    # 5.5 指数全收益（理杏仁 total_return，8 指数 2016 起，回撤买点基准；替代旧 H00922 单指数脚本）
    #     --lookback 5：total_return 发布晚于价格序列（2026-11 实测：11-20 夜里价格有 380 个标的、
    #     全收益 0 个；11-13 的行到 11-17 才进库）。只从 MAX(date) 起拉，缺的那天要等下次运行才补，
    #     节假日前后会被拖很久；重拉最近 5 个交易日是幂等的，17 个标的代价很小。
    ("5.5全收益指数",     [PYTHON_EXE, "scripts/fetch_index_full_return.py", "--lookback", "5"]),
    # 5.6 国债收益率（红利温度计股债息差用）
    ("5.6国债收益率",     [PYTHON_EXE, "scripts/fetch_bond_yield.py"]),
    # 5.7 港股红利ETF（每日行情，akshare 新浪源）
    ("5.7港股红利ETF",   [PYTHON_EXE, "scripts/fetch_hk_etf.py"]),
    # 5.8 分红记录（理杏仁个股+akshare场外+腾讯ETF反推）
    ("5.8分红记录",       [PYTHON_EXE, "scripts/fetch_dividends.py"]),
]

# 步骤 6~8：市场环境层（依赖 K 线数据就位）
TASKS.extend([
    # 6. 指数拥挤度（追涨/恐慌信号）
    ("6.指数拥挤度",      [PYTHON_EXE, "src/scanners/index_crowding.py", "--date", today_str]),
    # 7. 融资融券（杠杆资金动向）
    ("7.融资融券",        [PYTHON_EXE, "scripts/fetch_margin_daily.py"]),
    # 8. 龙虎榜+大宗交易+汇总（游资/机构动向）
    ("8.龙虎榜+大宗",      [PYTHON_EXE, "scripts/daily_review.py", today_str]),
    # 9. 大盘健康度（涨跌家数/AD线/NHNL）
    ("9.大盘健康度",      [PYTHON_EXE, "src/scanners/market_health.py", "--date", today_str]),
])

# 步骤 10~14：个股/行业量化层（依赖 K 线 + 大盘数据）
TASKS.extend([
    # 10. 个股 RS 强度（RPS 计算，约 5min）
    ("10.个股RS强度",     [PYTHON_EXE, "src/scanners/stock_rs.py", "--date", today_str]),
    # 11. 指数 RS 强度（行业强弱排序基础）
    ("11.指数RS强度",     [PYTHON_EXE, "src/scanners/index_rs.py", "--date", today_str]),
    # 12. 行业分组健康分 v3.0（L2+主题 × 强/中/弱）
    ("12.行业分组健康",   [PYTHON_EXE, "src/scanners/market_health.py", "--date", today_str, "--sector"]),
    # 13. 指数资金活跃度（北向/主力资金）
    ("13.指数资金流向",   [PYTHON_EXE, "src/scanners/index_capital_flow.py", "--date", today_str]),
    # 13a. 追盘日明细（供第 14 步使用）。
    # 原先 follow_through_days 无写入脚本（detectors/follow_through_day.py 只算不落库），
    # 库内最新仅 2026-04-01，导致「追盘日失效」信号在 30 日窗口内查不到记录而恒为 0。
    # 每日增量回补近 120 天；INSERT OR REPLACE，幂等。
    ("13a.追盘日明细",   [PYTHON_EXE, "scripts/backfill_follow_through_days.py",
                          "--index", "000985",
                          "--start", (date.fromisoformat(today_str) - timedelta(days=120)).strftime("%Y-%m-%d")]),
    # 13b. 抛盘日明细（供第 14 步使用）。
    # 原先 distribution_days_detail 无写入脚本，只有 000001 的历史数据，
    # 而 market_sell_score 的抛盘日信号查 index_code='000985' → 该信号恒为 0 分。
    # 每日增量回补近 45 天（25 日窗口 + 缓冲）；已存在行 INSERT OR REPLACE，幂等。
    ("13b.抛盘日明细",   [PYTHON_EXE, "scripts/backfill_distribution_days.py",
                          "--index", "000985",
                          "--start", (date.fromisoformat(today_str) - timedelta(days=45)).strftime("%Y-%m-%d")]),
    # 13c. 指数成分股（季度更新）。
    # 成分股按季度调整，无需每日拉取；指数背离信号按各指数自身成分股算涨跌比，
    # 快照过旧会让背离判定失真（2026-11-03 实测滞后 6 个月）。
    # 条件：每季首月（1/4/7/10）的首个周一执行，--months 4 覆盖近一个季度。
    ("13c.指数成分股",   [PYTHON_EXE, "scripts/fetch_index_constituents.py",
                          "--months", "4", "--category=market"]
     if (WEEKDAY == 0
         and date.fromisoformat(today_str).month in (1, 4, 7, 10)
         and date.fromisoformat(today_str).day <= 7)
     else ["python", "-c", "print('skip 13c: 非季度首月首个周一')"]),
    # 14. 大盘卖出评分（环境恶化预警）
    ("14.大盘卖出评分",   [PYTHON_EXE, "src/scanners/market_sell_score.py", "--date", today_str]),
    # 15. 大盘扫描快照（6 卡片 + 趋势图）
    ("15.大盘扫描快照",   [PYTHON_EXE, "scripts/compute_market_snapshot.py", "--date", today_str]),
])

# 步骤 16~17：形态引擎层（依赖个股 RS 完成，检测买入/卖出信号）
# 16. 全 A 股形态扫描（MW/基部突破/口袋支点/卖出信号，依赖个股 RS）
TASKS.append(("16.全A形态扫描", [PYTHON_EXE, "scripts/daily_pattern_scan.py", "--date", today_str, "--all"]))
# 17. 口袋支点 V2（多周期扫描，依赖 MW 结构的 H/L/C）
TASKS.append(("17.口袋支点V2", [PYTHON_EXE, "src/scanners/pocket_pivot_v2.py", "--date", today_str, "--save"]))

# 步骤 18~19：基本面层（财务/机构数据，周一全量，每日增量）
# 18. 个股基本面增量（季度财报数据）
TASKS.append(("18.个股基本面", [PYTHON_EXE, "scripts/fetch_fundamental_nonfinancial.py", "--incremental", "--workers", "4"]))
# 18b. 季度财报明细（披露窗口内每天覆盖拉取：早披露早入库，晚披露自动补；
#      fetch_stock_financials.py --recent 只拉披露窗口内的报告期，覆盖写幂等）
TASKS.append(("18b.季度财报", [PYTHON_EXE, "scripts/fetch_stock_financials.py", "--quarters-only", "--recent"]))
if WEEKDAY == 0:
    # 19. 机构持股（每季更新，周一拉取）
    TASKS.append(("19.机构持股", [PYTHON_EXE, "scripts/fetch_institutional_holdings.py"]))
else:
    log(f" 跳过机构持股（非周一，weekday={date.today().weekday()}）")

# 步骤 19b：申万一级行业指数日线增量（industry_rs 申万 RS 基准）
TASKS.append(("19b.申万行业指数", [PYTHON_EXE, "scripts/fetch_sw_index.py"]))
# 步骤 20：新浪研报覆盖（CANSLIM I 因子唯一源——数量/机构数，不下载研报本身；东财备源已退役 2026-09）
# 每日：自选池+观察池+TOP200 重点池新鲜；周一：新浪全市场（研报低频，90 天窗口周更足够）
TASKS.append(("20a.新浪研报覆盖", [PYTHON_EXE, "scripts/fetch_sina_report_coverage.py", "--watchlist", "--threads", "8"]))
TASKS.append(("20b.新浪研报TOP200", [PYTHON_EXE, "scripts/fetch_sina_report_coverage.py", "--top", "200", "--threads", "8"]))
if WEEKDAY == 0:
    TASKS.append(("20c.新浪研报全市场", [PYTHON_EXE, "scripts/fetch_sina_report_coverage.py", "--all", "--threads", "8"]))
    TASKS.append(("21.回购数据", [PYTHON_EXE, "scripts/fetch_buyback.py"]))
else:
    log(f" 跳过新浪全市场/回购（非周一）")

# 步骤 22~24：选股评分层（依赖 RS + 基本面 + 形态信号全部就位）
# 22. CAN SLIM 全量评分
TASKS.append(("22.CANSLIM评分", [PYTHON_EXE, "scripts/batch_canslim_score.py"]))
# 23. 观察池日更（依赖 RS + CAN SLIM，筛选候选标的）
TASKS.append(("23.观察池日更", [PYTHON_EXE, "src/discipline/observation.py", "--date", today_str]))
# 24. 持仓监控扫描（依赖观察池 + 形态信号 + 大盘环境）
TASKS.append(("24.持仓监控扫描", [PYTHON_EXE, "src/discipline/monitoring.py"]))
# 25. 欧奈尔每日精选·股票
TASKS.append(("25.精选·股票", [PYTHON_EXE, "src/discipline/screener.py", "--date", today_str]))
# 26. 欧奈尔每日精选·指数（依赖指数 K 线 + 指数 RS）
TASKS.append(("26.精选·指数", [PYTHON_EXE, "src/discipline/index_screener.py", "--date", today_str]))

# 步骤 27：缠论层（依赖 K 线数据，为 MW 信号扫描提供笔数据）
# 27a. 自动补填昨日缺失的 bi 数据（防止漏跑一天造成缺口）
_yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d") if not TARGET_DATE else None
if _yesterday:
    _db = sqlite3.connect(os.path.join(PROJECT_DIR, "data", "lixinger.db"))
    _has_kline = _db.execute("SELECT COUNT(*) FROM daily_kline WHERE date=?", (_yesterday,)).fetchone()[0] > 0
    _has_bi = _db.execute("SELECT COUNT(*) FROM chanlun_bi_json WHERE scan_date=?", (_yesterday,)).fetchone()[0] > 0
    _db.close()
    if _has_kline and not _has_bi:
        TASKS.append(("27a.补昨日缠论bi", [PYTHON_EXE, "src/scanners/chanlun_scan.py", "--date", _yesterday, "--all"]))
        log(f"  [WARN] 昨日 {_yesterday} 缠论bi缺失，自动补齐")
# 27b. 缠论分钟数据预下载（TDX 通达信本地文件 → 15/60 分钟 K 线）
# 优化后一次登录批量拉取，取代之前的逐只登录登出
TASKS.append(("27b.缠论分钟数据", [PYTHON_EXE, "scripts/fetch_tdx_minute.py"]))
# 27c. 缠论批量扫描（全市场过滤 ST+低量后缓存 bi 数据，供 MW/BO 等下游使用）
# 必须跑在 MW 信号扫描之前，否则 MW 引擎 0% 兜底下会跳过全部股票
TASKS.append(("27c.缠论批量扫描", [PYTHON_EXE, "src/scanners/chanlun_scan.py", "--date", today_str, "--all"]))

# 27c2. 缠论缺口回补（兜 27c 失败留下的空洞：2026-11-14 czsc/_native.pyd 丢失，
# 27c 静默跑了 5 天全失败，缺口一直没人补。单趟多日，无缺口时只是一次查询）
TASKS.append(("27c2.缠论缺口回补", [PYTHON_EXE, "scripts/catchup_chanlun.py", "--days", "5"]))

# 27d. 杯柄形态 V2（依赖 27c 的当日笔；同时落 SIGNAL 与 CANDIDATE 两类记录，
# 供驾驶舱「杯柄信号」页消费。引擎按结构去重，候选约 3 条/日，增量幂等可重复）
TASKS.append(("27d.杯柄形态V2", [PYTHON_EXE, "scripts/scan_cup_handle_v2.py", "--date", today_str]))

# 步骤 28~29：MW 信号 + 回测（依赖缠论 bi + 个股 RS 就位）
# 28. 缠论 vs 欧奈尔回测对比
TASKS.append(("28.缠论vs欧奈尔回测", [PYTHON_EXE, "src/scanners/chanlun_backtest_compare.py", "--date", today_str, "--filter"]))
# 29. MW 信号扫描（用 backfill_mw.py 替代 mw_signal.py）
# backfill_mw.py 优势：并行 bi 预加载(3线程+重试) + 哨兵防 run_scan 二次预加载卡死 + 进度输出
# 默认 0% 兜底等同实盘，单日约 15~30 秒
TASKS.append(("29.MW信号扫描", [PYTHON_EXE, "scripts/backfill_mw.py", "--start", today_str, "--end", today_str]))

# 步骤 30~31：投资决策驾驶舱（依赖前序全部步骤，最终产出）
# 30. 市值快照（pysnowball，为管道市值过滤提供数据）
TASKS.append(("30.市值快照", [PYTHON_EXE, "src/cockpit/market_cap_snapshot.py"]))
# 31. 驾驶舱管道（五级硬过滤 → 简报卡 → 五关检查单 → 仓位/止损建议）
TASKS.append(("31.投资决策驾驶舱", [PYTHON_EXE, "src/cockpit/pipeline.py", "--date", today_str, "--save"]))

# 步骤 32：自选池日报（依赖前序全部步骤：K线/RS/形态/缠论/MW 就位后，扫描自选池生成每日技术面日报）
TASKS.append(("32.自选池日报", [PYTHON_EXE, "scripts/gen_watchlist_report.py"]))

# 步骤 33：微盘股指数（依赖 K线就位——月末定池/月初生效/日频点位，幂等可重复）
TASKS.append(("33.微盘股指数", [PYTHON_EXE, "scripts/build_microcap_index.py", "--incremental"]))

# 步骤 34：CPA 阶段判定（依赖 K线+笔数据——六阶段状态机）
# 2026-11-04 优化：--incremental 改为**只追加新日期**（原实现是每天 DELETE 两表
# 1,134 万行再全量重写，纯串行 DELETE 102s + INSERT 186s）。引擎指纹变化时自动全量重建。
# 进程降到 BELOW_NORMAL，不再抢占前台工作。
# 实际耗时：全量重建约 29 分钟；每日追加约 24 分钟（剩余瓶颈是每股读 28MB 缠论笔 JSON，
# 全池约 173GB I/O，非 CPU）。见 progress.html 教训 191。
TASKS.append(("34.CPA阶段判定", [PYTHON_EXE, "src/scanners/cpa_stage.py", "--incremental"],
              {"timeout": 7200, "stream": True}))

# 步骤 35：周K线缠论笔快照（依赖日线K线就位；ISO 真周线口径，周末/周五盘后才有新周，
# week_is_complete 保证周五盘中跑自动跳过本周；幂等：已有快照的周不重写）
TASKS.append(("35a.周线缠论笔", [PYTHON_EXE, "scripts/backfill_chanlun_weekly.py", "--start", "2016-01-01", "--incremental"]))

# 步骤 36：周线 CPA 阶段判定（依赖 35a 周线笔 + K线；增量式：仅重算有新完整周的股票，幂等可重复）
# 2026-11-04：mark_invalidated_weekly 增加 recent_days=70 限制，只复核窗口未过期的迁移
# （原实现每天全扫 57 万条迁移并逐条再查，固定成本高）。
TASKS.append(("36.周线CPA判定", [PYTHON_EXE, "scripts/incremental_cpa_weekly.py"]))

# 步骤 37：指数操作建议（RSI 多周期 + 锚定回撤 + 买入分/风险分 → index_advice_daily）
# 幂等：同日重复跑覆盖。口径与 src/server.py 的 _fcf_advice_v2 同源，改一处须同步另一处。
TASKS.append(("37.指数操作建议", [PYTHON_EXE, "scripts/compute_index_advice_daily.py"]))

# 步骤 38：指数 CPA 八阶段扫描（环境层 + 环境内事件 → index_cpa_daily）
# 依赖日线K线就位；幂等：同日同指数覆盖写。约 394 个指数，耗时 ~2min。
TASKS.append(("38.指数CPA扫描", [PYTHON_EXE, "scripts/scan_index_cpa_daily.py"]))

# 自选股入条件每日评估（2026-10-29）：读 stock_entry_conditions，
# 用本地库算每条规则是否满足，写 stock_entry_alerts，驾驶舱「自选提醒」tab 读取。
TASKS.append(("39.自选股入条件评估",
              [PYTHON_EXE, "scripts/eval_entry_conditions.py"]))

# 步骤 40：指汇盈公众号文章（2026-11-13）
# 40a 拉取：走搜狐号镜像免登录接口，增量写 data/gzh.db（与主库分开，避免锁库）；
#     加 --body：正文供 41 步 LLM 提炼观点（只抓 brief 写不出判断，见教训 259）。
#     加 --since-days 8：公众号常在日更跑完之后才发当天文章，次日增量只会命中已入库就停，
#     前一天那篇永远补不回来（2026-12-02 用户报告 §七 一直停在旧日期）。
#     回看窗口内「有文章但库里没有」一律补拉。
# 40a2 正文补齐：为历史漏抓正文的行补抓（40a 只对新文章抓正文）。
# 40b 导出：Playwright 渲染原页取图片真实地址，下载后存自包含 HTML 到 docs/gzh/html/
# （公众号原页 <img src> 是加密串，必须渲染后才拿到 https 地址，见 progress 教训 202 203）。
TASKS.append(("40a.指汇盈文章拉取", [PYTHON_EXE, "scripts/fetch_gzh_articles.py",
                                     "--body", "--since-days", "8"],
              {"timeout": 1800}))
TASKS.append(("40a2.指汇盈正文补齐", [PYTHON_EXE, "scripts/fetch_gzh_articles.py",
                                  "--fill-body"], {"timeout": 1800}))
TASKS.append(("40b.指汇盈文章导出", [PYTHON_EXE, "scripts/export_gzh_html.py", "--limit", "20"],
              {"timeout": 1800}))

# 步骤 40c：伦敦金日线（2026-11-21）
# 大盘扫描页「黄金与 A 股对照」卡片的唯一数据源（表 gold_daily，source='xau'）。
# 新浪外盘接口一次返回全部历史（2006 起约 5,180 根），增量只写库内最大日期之后的行；
# 国际金与 A 股交易日不同，页面按日期交集对齐。耗时 ~1s。失败不影响主流程。
TASKS.append(("40c.伦敦金日线", [PYTHON_EXE, "scripts/fetch_gold_daily.py",
                                 "--lookback", "10"],
              {"timeout": 180}))

# 步骤 41：当日大盘交易总结（2026-11-13；2026-11-14 起带 LLM 叙事）
# 依赖 40 的文章入库（第七章引用当日文章）、37/38 的指数建议与 CPA、24/25 的健康分与卖出评分、
# 两融与龙虎榜的日更。产出 web/market-logic/index.html（当日）+ 同日归档 + index.json。
# --llm：把当日全部事实压成 JSON 交给模型写判断（模板只能选句子，写不出联动判断）。
#        调用失败或超时只降级成模板段落，不影响页面生成，退出码仍为 0。
#        叙事缓存 web/market-logic/data/<date>.llm.json，同日重跑直接复用（省一次调用）；
#        要重写加 --refresh-llm。耗时 ~10-20s（模板起 30s + LLM 10-20s）。
TASKS.append(("41.大盘交易总结", [PYTHON_EXE, "scripts/gen_daily_market_summary.py", "--llm"],
              {"timeout": 900}))

# 步骤 42：板块资金与两融固定页面（2026-11-14）
# 依赖两融日更（daily_margin_history，唯一来源）+ K线 + 资金流评分（index_capital_flow_daily）。
# 产出 web/sector-flow/index.html：行业（一级 11 + 二级 45）主表 + 主题/策略融资两端榜，
# 每行含 10 日涨跌、成交额、量比、融资余额、10 日净买入、余额变化、相对全市场、资金流评分。
# 纯读本地库现算，约 1 秒；幂等，同一天重跑覆盖。
TASKS.append(("42.板块资金与两融", [PYTHON_EXE, "scripts/gen_sector_flow.py"]))

# 步骤 42b：微盘买点诊断数据（2026-12-03）
# 输出 web/index-scan/microcap-advice.json，供 microcap.html 的买点板块读取。
# 依赖：microcap_index_daily（27 步之前的微盘重建）、index_fundamental_daily（3 步估值）。
TASKS.append(("42b.微盘买点数据", [PYTHON_EXE, "scripts/gen_microcap_advice.py"]))

# 步骤 42c：个股资金流向（2026-12-11）
# 双通道：默认 dc（datacenter 全市场当日快照，11 次请求约 6 秒，只有主力/超大/大单）；
#         失败或要回补历史时走 push2his（逐只全历史，5 档齐全，约 10~15 分钟）。
# 用途：个股体检（八大师）必读——主力/超大单/大单/中单/小单净额与占比。
# 缺数据时不要用「北向」「两融」替代，口径不同（见教训 303）。
# 东财 quote 域会整段断连（不是 4xx），脚本内置预检 + 退避重试；
# push2his 断连当天不丢数据，下次成功时全历史重取会自愈缺口。
TASKS.append(("42c.个股资金流", [PYTHON_EXE, "scripts/fetch_stock_fund_flow.py",
                                 "--days", "10"],
              {"timeout": 3600}))

# 步骤 43：市场底部判断（2026-11-17）
# 依赖：指数 K 线、指数估值、个股 PB、两融、健康分、卖出分 —— 必须排在它们之后。
# 产出 market_bottom_daily，供大盘扫描页顶部区块读取。
TASKS.append(("43.市场底部判断", [PYTHON_EXE, "scripts/compute_market_bottom.py"]))

# 步骤 44：投资规划每日复核与操作建议（2026-12-11 接入，2026-12-12 加复核块）
# 读 config/portfolio/100w_2026q4.yaml 的价格档位规则，算每个品种「今日应到多少万」，
# 与 config/portfolio/holdings.yaml 的实际持有对比，输出加/减/持 + 差额。
# 产出三页 + 两份数据：
#   web/portfolio/index.html   盘后对照表（品种 × 目标 × 持仓 × 差额）
#   web/portfolio/advice.html  逐品种档位图与待确认提示
#   web/portfolio/plan-200w.html  执行页（今日复核 / 四阶段 / 九张决策卡 / 三桶 / 手册）
#   data/portfolio/latest.json + history.jsonl（同日重跑覆盖，不重复追加）
# 规则只含价格、估值分位、利率，不含日历；差额 < 0.5 万不触发动作。
# 美国 10Y 走 akshare bond_zh_us_rate（T+1），取不到时用 data/portfolio/us10y_cache.json 兜底，
# 所以日更排在 2 步之后即可，不依赖外部交易时段。
# 日志会打印 [复核]（阶段/已投/变化/待确认）与 [建议]（今日动作清单）两行，
# 以及每笔动作的「买入 名称 金额」。日更失败时先看这两行。
TASKS.append(("44.规划复核与建议", [PYTHON_EXE, "scripts/portfolio_daily_check.py"],
              {"timeout": 600}))

# 45. 自建固收+（类 365 天）检查
# 只读固定配置 + 真实份额，季末或偏离超限时输出再平衡指令；不建仓、不下单。
# 输出 data/portfolio/fixed_plus.json 与 web/portfolio/fixed-plus.html。
TASKS.append(("45.自建固收+检查", [PYTHON_EXE, "scripts/fixed_plus_check.py"],
              {"timeout": 300}))

# 46. 实盘组合（2026-12-17）
# 读 config/portfolio/offsite_220w.yaml（目标权重 + 阶段）+ live_trades.yaml（交易）
# + live_cashflows.yaml（出入金），取单位净值、分红、费率 → 份额 → 市值 → 盈亏
# → 阶段进度 → 再平衡/建仓建议。
# 输出 data/portfolio/live.json、live_history.jsonl 与 web/portfolio/live.html。
# 交易与流水可在 live.html 页面录入（/api/portfolio/live/*）。
TASKS.append(("46.实盘组合", [PYTHON_EXE, "scripts/portfolio_live_update.py"],
              {"timeout": 600}))

# 47. 实盘操作 2 · 稳中求进 100 万（2026-12-27）
# 读 config/portfolio/100w_attack_2026q4.yaml（v4 权重 / 3 批建仓 / 年度再平衡）
# + live2_trades.yaml（交易）+ live2_cashflows.yaml（出入金）→ 抓净值、分红、费率
# → 份额 → 市值 → 盈亏 → 阶段进度 → 再平衡/建仓建议。
# 输出 data/portfolio/live2.json、live2_history.jsonl 与 web/portfolio/live2.html。
# 页面录入接口 /api/portfolio/live2/*；与 220 万的 live.* 数据完全分账。
TASKS.append(("47.实盘操作2", [PYTHON_EXE, "scripts/portfolio_live2_update.py"],
              {"timeout": 600}))

# TRADE_GUARD：非交易日早退。
# 2026-11-03 清理了 2026-05-30/06-06/06-21 等 7 条非交易日残留
# （周末或节假日被误算，因为入口未校验今天是否交易日）。
#
# 2026-11-04 修复两个缺陷：
#   ① 变量名写错：原用 BASE_DIR（不存在），实际是 PROJECT_DIR → 每次运行都 NameError；
#   ② 判定时机错：原在「拉数据之前」查当日 K 线，而当日 K 线由第 2 步才拉取，
#      所以在真实交易日的正常时段必然查不到 → 会静默跳过整轮。
# 现判定拆成两段：
#   · 周末（weekday≥5）在这里直接跳过——永远不会是交易日；
#   · 工作日节假日改为「第 2 步拉完指数日 K 之后」再判定，见下方 _checked_today。
# --force 可全部跳过（补算历史数据时用）。
if "--force" not in sys.argv and WEEKDAY >= 5:
    log(f"[SKIP] {today_str} 为周末（weekday={WEEKDAY}），全部步骤跳过。"
        f"确需执行请加 --force")
    sys.exit(0)

_checked_today = False      # 是否已做过「当日是否交易日」判定

if _ONLY:
    _total = len(TASKS)
    TASKS[:] = [it for it in TASKS
                if str(it[0]).split(".")[0].strip() in _ONLY]
    log(f"[ONLY] 只执行 {len(TASKS)}/{_total} 个步骤："
        f"{', '.join(str(it[0]) for it in TASKS)}")
    if not TASKS:
        log("[ONLY] 没有匹配的步骤编号，结束")
        sys.exit(0)

for item in TASKS:
    label, cmd = item[0], item[1]
    opts = item[2] if len(item) > 2 else {}
    attempts = 1 + max(0, RETRY)
    for attempt in range(attempts):
        lbl, ok, elapsed, _ = run_task(label, cmd,
                                       timeout=opts.get("timeout", 3600),
                                       stream=opts.get("stream", False))
        if ok or attempt == attempts - 1:
            break
        log(f"[RETRY] {label} 第 {attempt + 1} 次失败，{RETRY_DELAY}s 后重跑")
        time.sleep(RETRY_DELAY)
    tasks.append((lbl, ok, elapsed))
    if not ok:
        failed.append(lbl)
        log(f"[WARN] {lbl} 失败，继续执行后续任务")
        # 继续执行，不终止

    # 第 2 步拉完指数日 K 后，判定今天到底是不是交易日（周末已在入口排除）。
    # 按命令路径匹配，不依赖中文标签。
    if ("--force" not in sys.argv and not _checked_today
            and any("fetch_index_daily_kline.py" in str(x) for x in cmd)):
        _checked_today = True
        _con = sqlite3.connect(os.path.join(PROJECT_DIR, "data", "lixinger.db"))
        _hit = _con.execute(
            "SELECT 1 FROM index_daily_kline WHERE stock_code='000985' "
            "AND kline_type='normal' AND date=? LIMIT 1", (today_str,)).fetchone()
        _con.close()
        if not _hit:
            log(f"[SKIP] {today_str} 无 000985 当日 K 线（工作日节假日或数据未发布），"
                f"后续步骤跳过。确需执行请加 --force")
            break

# ═══════════════════════════════════════════════
# 数据新鲜度自检（2026-11-24 新增）
# 起因：11-24 跑完日更，股票 K 线已到 11-24，但 392 个指数的 K 线最新只到 11-20
# （数据源指数 EOD 发布晚于股票）。此后所有下游都停在 11-20，页面看上去是
# 「今天跑了但没更新」，日志里却没有一行失败 —— 因为没有任何一处检查
# 「关键表的最新日期是不是今天」。这里补上：跑完逐表比对，落后就报。
# ═══════════════════════════════════════════════

FRESH_TABLES = [
    ("股票K线 daily_kline", "SELECT MAX(date) FROM daily_kline"),
    ("指数K线 index_daily_kline", "SELECT MAX(date) FROM index_daily_kline"),
    ("指数估值 index_fundamental_daily", "SELECT MAX(date) FROM index_fundamental_daily"),
    ("大盘健康分 market_health_daily", "SELECT MAX(date) FROM market_health_daily"),
    ("卖出评分 market_sell_score_daily", "SELECT MAX(date) FROM market_sell_score_daily"),
    ("行业健康 market_health_sector_daily", "SELECT MAX(date) FROM market_health_sector_daily"),
    ("资金活跃度 index_capital_flow_daily", "SELECT MAX(date) FROM index_capital_flow_daily"),
]


def fresh_check(target_date):
    """返回 [(表名, 最新日期)]，只列落后于 target_date 的表。"""
    conn = sqlite3.connect(os.path.join(PROJECT_DIR, "data", "lixinger.db"))
    stale = []
    try:
        for label, sql in FRESH_TABLES:
            try:
                row = conn.execute(sql).fetchone()
            except sqlite3.Error:
                continue
            latest = row[0] if row else None
            if not latest or latest < target_date:
                stale.append((label, latest))
    finally:
        conn.close()
    return stale


stale_tables = fresh_check(today_str)


def gzh_latest():
    """指汇盈最新一篇的发布日期（独立库 data/gzh.db）。"""
    p = os.path.join(PROJECT_DIR, "data", "gzh.db")
    if not os.path.exists(p):
        return None
    c = sqlite3.connect(p)
    try:
        row = c.execute("SELECT MAX(substr(publish_at,1,10)) FROM gzh_articles").fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None
    finally:
        c.close()


gzh_date = gzh_latest()

# ═══════════════════════════════════════════════
# 汇总
# ═══════════════════════════════════════════════

total_elapsed = time.time() - start_time

log(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
log(f"每日盘后更新结束")
log(f"   耗时: {total_elapsed:.0f}s ({total_elapsed/60:.1f}min)")

passed = [t for t in tasks if t[1]]
for lbl, ok, elapsed in tasks:
    status = "[OK]" if ok else "[FAIL]"
    log(f"   {status}  {lbl} ({elapsed:.0f}s)")

if failed:
    log(f"[WARN] 失败任务: {', '.join(failed)}")
else:
    log(f"全部完成")

if stale_tables:
    log(f"[STALE] {len(stale_tables)} 张关键表落后于 {today_str}：")
    for _lbl, _latest in stale_tables:
        log(f"   · {_lbl}: 最新 {_latest or '(空)'}")
    log("   常见原因：数据源当日 EOD 尚未发布。第 2 步已带 --lookback 7，"
        "次日重跑会自动补齐；页面在此之前会停在旧日期。")
else:
    log(f"[FRESH] 关键表均已到 {today_str}")

if gzh_date:
    log(f"[文章] 指汇盈最新一篇：{gzh_date}"
        + ("（当日已拉到）" if gzh_date >= today_str else "（当日篇尚未发布，属正常；次日回看窗口会补）"))
else:
    log("[文章] gzh.db 无记录")

log(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

if failed or stale_tables:
    sys.exit(1)
