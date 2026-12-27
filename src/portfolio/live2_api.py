# -*- coding: utf-8 -*-
"""实盘操作 2（稳中求进 100 万）API。与 220 万 live API 分账、互不影响。

  GET    /api/portfolio/live2/snapshot   返回 data/portfolio/live2.json
  POST   /api/portfolio/live2/trades     追加交易 → 写 live2_trades.yaml → 重算
  DELETE /api/portfolio/live2/trades/<id>
  POST   /api/portfolio/live2/cashflows  追加入金/出金
  DELETE /api/portfolio/live2/cashflows/<id>
  POST   /api/portfolio/live2/target     改目标总额，记历史
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import yaml
from flask import Blueprint, jsonify, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(os.path.dirname(BASE_DIR))

TRADES_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'live2_trades.yaml')
CASHFLOWS_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'live2_cashflows.yaml')
TARGET_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2_target.json')
TARGET_HIST = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2_targets.jsonl')
SNAPSHOT_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'live2.json')
UPDATE_SCRIPT = os.path.join(PROJECT_DIR, 'scripts', 'portfolio_live2_update.py')

live2_bp = Blueprint('live2', __name__, url_prefix='/api/portfolio/live2')

DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _load_yaml(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f) or {}


def _save_yaml(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        yaml.safe_dump(obj, f, allow_unicode=True, sort_keys=False)


def _load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def _new_id(items, prefix, day):
    base = prefix + day.replace('-', '')
    used = {str(it.get('id', '')) for it in items}
    for c in 'abcdefghijklmnopqrstuvwxyz':
        cand = base + c
        if cand not in used:
            return cand
    i = 1
    while f'{base}{i}' in used:
        i += 1
    return f'{base}{i}'


def _run_update():
    """用缓存重算快照与页面。"""
    try:
        r = subprocess.run(
            [sys.executable, UPDATE_SCRIPT, '--no-fetch'],
            cwd=PROJECT_DIR, capture_output=True, text=True, timeout=300,
            encoding='utf-8', errors='replace')
        if r.returncode != 0:
            return False, (r.stderr or r.stdout or '')[-500:]
        return True, ''
    except Exception as e:  # noqa: BLE001
        return False, f'{type(e).__name__}: {e}'


def _bad(msg):
    return jsonify({'ok': False, 'error': msg}), 400


def _commit(fail_msg):
    """保存后重算；成功返回 None，失败返回 JSON 响应。"""
    ok, err = _run_update()
    if not ok:
        return jsonify({'ok': False, 'error': fail_msg + err}), 500
    return None


@live2_bp.route('/snapshot')
def snapshot():
    return jsonify(_load_json(SNAPSHOT_PATH, {}))


# ── 交易 ────────────────────────────────────────────────
@live2_bp.route('/trades', methods=['POST'])
def add_trade():
    body = request.get_json(silent=True) or {}
    date = str(body.get('date') or '')[:10]
    if not DATE_RE.match(date):
        return _bad('日期格式应为 YYYY-MM-DD')
    code = str(body.get('code') or '').strip()
    if not (code.isdigit() and len(code) == 6):
        return _bad('基金代码应为 6 位数字')
    side = str(body.get('side') or 'buy').lower()
    if side not in ('buy', 'sell'):
        return _bad('方向只能是 buy 或 sell')
    rec = {'date': date, 'code': code, 'side': side}
    if side == 'buy':
        try:
            amt = float(body.get('amount_wan'))
        except (TypeError, ValueError):
            return _bad('买入需填金额')
        if not amt > 0:
            return _bad('买入金额必须大于 0')
        rec['amount_wan'] = round(amt, 4)
    else:
        try:
            sh = float(body.get('shares_wan'))
        except (TypeError, ValueError):
            return _bad('卖出需填份额')
        if not sh > 0:
            return _bad('卖出份额必须大于 0')
        rec['shares_wan'] = round(sh, 4)
    fee = body.get('fee_wan')
    if fee not in (None, ''):
        try:
            fee = float(fee)
        except (TypeError, ValueError):
            return _bad('费用不是数字')
        if fee < 0:
            return _bad('费用不能为负')
        rec['fee_wan'] = round(fee, 4)
    rec['note'] = str(body.get('note') or '').strip()[:200]

    doc = _load_yaml(TRADES_PATH) or {}
    trades = doc.get('trades') or []
    rec = {'id': _new_id(trades, 't', date), **rec}
    trades.append(rec)
    doc['trades'] = trades
    _save_yaml(TRADES_PATH, doc)
    fail = _commit('已保存，但重算失败：')
    if fail:
        return fail
    return jsonify({'ok': True, 'id': rec['id']})


@live2_bp.route('/trades/<tid>', methods=['DELETE'])
def delete_trade(tid):
    doc = _load_yaml(TRADES_PATH) or {}
    trades = doc.get('trades') or []
    left = [t for t in trades if str(t.get('id')) != str(tid)]
    if len(left) == len(trades):
        return _bad('找不到这笔交易')
    doc['trades'] = left
    _save_yaml(TRADES_PATH, doc)
    fail = _commit('已删除，但重算失败：')
    if fail:
        return fail
    return jsonify({'ok': True})


# ── 资金流水 ────────────────────────────────────────────
@live2_bp.route('/cashflows', methods=['POST'])
def add_cashflow():
    body = request.get_json(silent=True) or {}
    date = str(body.get('date') or '')[:10]
    if not DATE_RE.match(date):
        return _bad('日期格式应为 YYYY-MM-DD')
    try:
        amt = float(body.get('amount_wan'))
    except (TypeError, ValueError):
        return _bad('金额不是数字')
    if amt == 0:
        return _bad('金额不能为 0')
    rec = {'date': date, 'amount_wan': round(amt, 4),
           'note': str(body.get('note') or '').strip()[:200]}

    doc = _load_yaml(CASHFLOWS_PATH) or {}
    cfs = doc.get('cashflows') or []
    rec = {'id': _new_id(cfs, 'c', date), **rec}
    cfs.append(rec)
    doc['cashflows'] = cfs
    _save_yaml(CASHFLOWS_PATH, doc)
    fail = _commit('已保存，但重算失败：')
    if fail:
        return fail
    return jsonify({'ok': True, 'id': rec['id']})


@live2_bp.route('/cashflows/<cid>', methods=['DELETE'])
def delete_cashflow(cid):
    doc = _load_yaml(CASHFLOWS_PATH) or {}
    cfs = doc.get('cashflows') or []
    left = [c for c in cfs if str(c.get('id')) != str(cid)]
    if len(left) == len(cfs):
        return _bad('找不到这条流水')
    doc['cashflows'] = left
    _save_yaml(CASHFLOWS_PATH, doc)
    fail = _commit('已删除，但重算失败：')
    if fail:
        return fail
    return jsonify({'ok': True})


# ── 目标总额 ────────────────────────────────────────────
@live2_bp.route('/target', methods=['POST'])
def set_target():
    body = request.get_json(silent=True) or {}
    try:
        v = float(body.get('total_wan'))
    except (TypeError, ValueError):
        return _bad('目标总额不是数字')
    if not v > 0:
        return _bad('目标总额必须大于 0')
    cur = _load_json(TARGET_PATH, {})
    old = cur.get('total_wan')
    os.makedirs(os.path.dirname(TARGET_PATH), exist_ok=True)
    with open(TARGET_PATH, 'w', encoding='utf-8') as f:
        json.dump({'total_wan': v, 'updated': str(body.get('date') or '')[:10] or None},
                  f, ensure_ascii=False)
    with open(TARGET_HIST, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'total_wan': v, 'old_wan': old,
                            'note': str(body.get('note') or '')[:200]},
                           ensure_ascii=False) + '\n')
    fail = _commit('已保存，但重算失败：')
    if fail:
        return fail
    return jsonify({'ok': True})
