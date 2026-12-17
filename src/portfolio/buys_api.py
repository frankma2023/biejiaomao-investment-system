# -*- coding: utf-8 -*-
"""场外 220 万台账 API（Flask Blueprint）。

端点：
  GET  /api/portfolio/offsite       当前快照（data/portfolio/offsite_220w.json）
  POST /api/portfolio/offsite/buys  保存买入台账 → 写 offsite_buys.yaml → 重算 plan.html
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date

import yaml
from flask import Blueprint, jsonify, request

portfolio_bp = Blueprint('portfolio', __name__, url_prefix='/api/portfolio')

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CFG_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'offsite_220w.yaml')
BUYS_PATH = os.path.join(PROJECT_DIR, 'config', 'portfolio', 'offsite_buys.yaml')
SNAP_PATH = os.path.join(PROJECT_DIR, 'data', 'portfolio', 'offsite_220w.json')
SCRIPT = os.path.join(PROJECT_DIR, 'scripts', 'offsite_plan_check.py')


def _target_ids():
    cfg = yaml.safe_load(open(CFG_PATH, encoding='utf-8')) or {}
    return {t['id'] for t in (cfg.get('targets') or []) if t.get('id') != 'cash'}


@portfolio_bp.route('/offsite', methods=['GET', 'OPTIONS'])
def offsite_snapshot():
    if request.method == 'OPTIONS':
        return '', 204
    if not os.path.exists(SNAP_PATH):
        return jsonify({'ok': False, 'error': '尚无快照，先运行 scripts/offsite_plan_check.py'}), 404
    with open(SNAP_PATH, encoding='utf-8') as f:
        snap = json.load(f)
    return jsonify({'ok': True, 'snapshot': snap})


@portfolio_bp.route('/offsite/buys', methods=['POST', 'OPTIONS'])
def save_buys():
    if request.method == 'OPTIONS':
        return '', 204
    data = request.get_json(silent=True) or {}
    try:
        capital = float(data.get('capital_wan'))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': '累计投入必须是数字'}), 400
    if capital <= 0:
        return jsonify({'ok': False, 'error': '累计投入必须大于 0'}), 400

    ids = _target_ids()
    buys, total = [], 0.0
    for i, b in enumerate(data.get('buys') or []):
        d = str(b.get('date') or '')
        tid = str(b.get('target') or '')
        try:
            date.fromisoformat(d)
        except ValueError:
            return jsonify({'ok': False, 'error': f'第 {i + 1} 行日期无效：{d}'}), 400
        if tid not in ids:
            return jsonify({'ok': False, 'error': f'第 {i + 1} 行标的无效：{tid}'}), 400
        try:
            amt = float(b.get('amount_wan') or 0)
        except (TypeError, ValueError):
            return jsonify({'ok': False, 'error': f'第 {i + 1} 行金额无效'}), 400
        if amt <= 0:
            return jsonify({'ok': False, 'error': f'第 {i + 1} 行金额必须大于 0'}), 400
        total += amt
        buys.append({'date': d, 'target': tid, 'amount_wan': round(amt, 2),
                     'note': str(b.get('note') or '')})
    if total > capital + 0.01:
        return jsonify({'ok': False,
                        'error': f'已买入合计 {total:.2f} 万，超过累计投入 {capital:.2f} 万'}), 400

    doc = {
        'asof': date.today().isoformat(),
        'capital_wan': round(capital, 2),
        'buys': buys,
    }
    with open(BUYS_PATH, 'w', encoding='utf-8') as f:
        f.write('# 场外 220 万：已买入台账（plan.html 页面录入，脚本只读）\n')
        f.write('# 规则：可用现金 = capital_wan − Σbuys.amount_wan\n')
        yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False)

    try:
        env = dict(os.environ, PYTHONIOENCODING='utf-8')
        r = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', cwd=PROJECT_DIR,
                           timeout=600, env=env)
    except Exception as e:  # noqa: BLE001
        return jsonify({'ok': False, 'error': f'重算失败：{type(e).__name__} {e}'}), 500
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or '')[-400:]
        return jsonify({'ok': False, 'error': f'重算失败：{tail}'}), 500

    snap = {}
    if os.path.exists(SNAP_PATH):
        snap = json.load(open(SNAP_PATH, encoding='utf-8'))
    return jsonify({
        'ok': True,
        'capital_wan': snap.get('capital_wan'),
        'value_wan': snap.get('value_wan'),
        'pnl_wan': snap.get('pnl_wan'),
        'pnl_pct': snap.get('pnl_pct'),
        'cash_wan': snap.get('cash_wan'),
        'orders': snap.get('orders', []),
        'log': (r.stdout or '').strip(),
    })
