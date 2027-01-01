# -*- coding: utf-8 -*-
"""高潮见顶基准点（_find_baseline）第一优先级：接到现有形态信号数据源。"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.scanners.climax_top import _find_baseline


def _db(tmp_path):
    p = str(tmp_path / "t.db")
    conn = sqlite3.connect(p)
    conn.execute(
        "CREATE TABLE pattern_scan_signals("
        "stock_code TEXT NOT NULL, date TEXT NOT NULL, signals_json TEXT, "
        "PRIMARY KEY(stock_code, date))")
    conn.execute(
        "CREATE TABLE pocket_pivot_daily("
        "id INTEGER PRIMARY KEY, date TEXT, stock_code TEXT, "
        "engine_version TEXT, pivot_type TEXT, close REAL, vol_ratio REAL)")
    conn.commit()
    conn.close()
    return p


def _weekly():
    return [{"low": 10.0} for _ in range(52)]


def _insert(conn, date, signals, code="000001"):
    conn.execute(
        "INSERT OR REPLACE INTO pattern_scan_signals VALUES (?,?,?)",
        (code, date, json.dumps(signals)))


def test_base_breakout_uses_buy_point(tmp_path):
    p = _db(tmp_path)
    conn = sqlite3.connect(p)
    _insert(conn, "2026-12-11", [{
        "source": "base_breakout", "signal_date": "2026-12-11",
        "buy_point": 24.81, "breakout_vol_ratio": 2.92}])
    _insert(conn, "2026-12-02", [{
        "source": "base_breakout", "signal_date": "2026-12-02",
        "buy_point": 20.0, "breakout_vol_ratio": 6.71}])
    conn.commit()
    conn.close()
    assert _find_baseline(_weekly(), [], "2026-12-31", p, "000001") == 24.81


def test_same_day_takes_larger_volume_ratio(tmp_path):
    p = _db(tmp_path)
    conn = sqlite3.connect(p)
    _insert(conn, "2026-12-11", [
        {"source": "base_breakout", "signal_date": "2026-12-11",
         "buy_point": 20.0, "breakout_vol_ratio": 2.0},
        {"source": "pocket_pivot", "date": "2026-12-11",
         "close": 30.0, "vol_ratio": 3.0}])
    conn.commit()
    conn.close()
    assert _find_baseline(_weekly(), [], "2026-12-31", p, "000001") == 30.0


def test_same_day_base_wins_when_ratio_larger(tmp_path):
    p = _db(tmp_path)
    conn = sqlite3.connect(p)
    _insert(conn, "2026-12-11", [
        {"source": "base_breakout", "signal_date": "2026-12-11",
         "buy_point": 20.0, "breakout_vol_ratio": 4.0},
        {"source": "pocket_pivot", "date": "2026-12-11",
         "close": 30.0, "vol_ratio": 3.0}])
    conn.commit()
    conn.close()
    assert _find_baseline(_weekly(), [], "2026-12-31", p, "000001") == 20.0


def test_pocket_pivot_daily_uses_latest(tmp_path):
    p = _db(tmp_path)
    conn = sqlite3.connect(p)
    _insert(conn, "2026-12-11", [{
        "source": "base_breakout", "signal_date": "2026-12-11",
        "buy_point": 24.81, "breakout_vol_ratio": 2.92}])
    conn.execute(
        "INSERT INTO pocket_pivot_daily VALUES (1,'2026-12-29','000001','V2','base',58.8,1.01)")
    conn.commit()
    conn.close()
    assert _find_baseline(_weekly(), [], "2026-12-31", p, "000001") == 58.8


def test_future_signal_is_ignored_and_falls_back_to_52w_low(tmp_path):
    p = _db(tmp_path)
    conn = sqlite3.connect(p)
    _insert(conn, "2027-01-05", [{
        "source": "base_breakout", "signal_date": "2027-01-05",
        "buy_point": 24.81, "breakout_vol_ratio": 2.92}])
    conn.commit()
    conn.close()
    assert _find_baseline(_weekly(), [], "2026-12-31", p, "000001") == 10.0


def test_no_signal_falls_back_to_52w_low(tmp_path):
    p = _db(tmp_path)
    conn = sqlite3.connect(p)
    _insert(conn, "2026-12-11", [{"source": "talib", "x": 1}])
    conn.commit()
    conn.close()
    assert _find_baseline(_weekly(), [], "2026-12-31", p, "000001") == 10.0
