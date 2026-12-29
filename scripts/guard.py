#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""10U Warrior — ETH option guard for Gate (USDT-margined options).

Reads spot ETH + your option position, applies price-based rules, and (only if
dry_run=false) sends reduce-only close orders.

Default is DRY RUN: it prints what it would do, sends no order.
Requires: GATE_API_KEY / GATE_API_SECRET env vars (or config fields).

Rules (config.json):
  stop_eth        close all if ETH <= stop_eth (before TP1)
  tp1_eth         sell tp1_fraction of position when ETH >= tp1_eth
  trail_pct       after TP1: remember peak ETH, close rest on drawdown from peak
  mark_tp         (optional) if mark >= mark_tp, sell half of remaining
  last_exit_utc   close all at/after that UTC time (default: 48h before expiry)
"""
import argparse
import datetime
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse
import urllib.request

API = 'https://api.gateio.ws/api/v4'
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def now_utc():
    return datetime.datetime.utcnow()


def log(path, msg):
    line = '[%s] %s' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), msg)
    print(line)
    try:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


class Gate:
    def __init__(self, key='', secret=''):
        self.key, self.secret = key, secret

    def _signed(self, method, path, query=None, body=None):
        qs = urllib.parse.urlencode(query) if query else ''
        body_str = json.dumps(body) if body is not None else ''
        ts = str(int(time.time()))
        msg = '\n'.join([method, '/api/v4' + path, qs, body_str, ts])
        sign = hmac.new(self.secret.encode(), msg.encode(), hashlib.sha512).hexdigest()
        url = API + path + ('?' + qs if qs else '')
        headers = {'KEY': self.key, 'Timestamp': ts, 'SIGN': sign, 'Accept': 'application/json'}
        data = None
        if body is not None:
            headers['Content-Type'] = 'application/json'
            data = body_str.encode('utf-8')
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode('utf-8'))

    def public(self, path, query=None):
        qs = urllib.parse.urlencode(query) if query else ''
        url = API + path + ('?' + qs if qs else '')
        req = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': '10u-warrior'})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode('utf-8'))

    def positions(self, underlying):
        return self._signed('GET', '/options/positions', {'underlying': underlying})

    def order(self, contract, size_neg, price):
        return self._signed('POST', '/options/orders', body={
            'contract': contract, 'size': int(size_neg), 'price': str(price),
            'tif': 'gtc', 'reduce_only': True,
        })


def load_cfg(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_state(path, st):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def load_state(path):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {'tp1_done': False, 'peak': 0.0, 'mark_done': False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', default=os.path.join(BASE, 'config.json'))
    ap.add_argument('--once', action='store_true', help='check once and exit')
    ap.add_argument('--dry-run', action='store_true', help='force dry run')
    args = ap.parse_args()

    cfg = load_cfg(args.config)
    logfile = cfg.get('log', os.path.join(BASE, 'guard.log'))
    statefile = cfg.get('state_file', os.path.join(BASE, '.guard_state.json'))
    contract = cfg['contract']
    underlying = cfg.get('underlying', 'ETH_USDT')
    dry = bool(cfg.get('dry_run', True)) or args.dry_run
    interval = int(cfg.get('interval_sec', 20))

    key = os.environ.get('GATE_API_KEY') or cfg.get('api_key', '')
    secret = os.environ.get('GATE_API_SECRET') or cfg.get('api_secret', '')
    g = Gate(key, secret)

    stop_eth = float(cfg.get('stop_eth', 1515))
    tp1_eth = float(cfg.get('tp1_eth', 1600))
    tp1_fraction = float(cfg.get('tp1_fraction', 0.5))
    trail_pct = float(cfg.get('trail_pct', 0.03))
    mark_tp = float(cfg.get('mark_tp', 95))
    last_exit_s = cfg.get('last_exit_utc')  # 'YYYY-MM-DD HH:MM:SS'
    last_exit = datetime.datetime.strptime(last_exit_s, '%Y-%m-%d %H:%M:%S') if last_exit_s else None

    st = load_state(statefile)
    log(logfile, 'guard started | contract=%s dry_run=%s stop=%s tp1=%s trail=%.1f%% last_exit=%s' % (
        contract, dry, stop_eth, tp1_eth, trail_pct * 100, last_exit_s))

    while True:
        try:
            if last_exit and now_utc() >= last_exit:
                pos0 = g.positions(underlying)
                mine0 = [p for p in pos0 if p.get('contract') == contract and int(p.get('size', 0)) > 0]
                if not mine0:
                    log(logfile, 'no position left; exit')
                    return
                size0 = int(mine0[0]['size'])
                log(logfile, 'TIME EXIT: close %s' % size0)
                if do_close(g, contract, size0, dry, logfile):
                    log(logfile, 'guardian done')
                    return
                if args.once:
                    return
                time.sleep(interval)
                continue

            positions = g.positions(underlying)
            mine = [p for p in positions if p.get('contract') == contract and int(p.get('size', 0)) > 0]
            if not mine:
                log(logfile, 'position gone; exit')
                return
            size = int(mine[0]['size'])
            mark = float(mine[0].get('mark_price') or 0)
            eth = float(g.public('/spot/tickers', {'currency_pair': 'ETH_USDT'})[0]['last'])
            log(logfile, 'alive: ETH=%s mark=%s size=%s tp1=%s peak=%s' % (
                eth, mark, size, st['tp1_done'], round(st['peak'], 2)))

            # 1) stop (before TP1)
            if not st['tp1_done'] and eth <= stop_eth:
                log(logfile, 'TRIGGER STOP: ETH %s <= %s' % (eth, stop_eth))
                if do_close(g, contract, size, dry, logfile):
                    return
                if args.once:
                    return
                time.sleep(interval)
                continue

            # 2) TP1: sell a fraction
            if not st['tp1_done'] and eth >= tp1_eth and size >= 4:
                part = max(1, int(round(size * tp1_fraction)))
                log(logfile, 'TRIGGER TP1: ETH %s >= %s sell %s' % (eth, tp1_eth, part))
                if do_close(g, contract, part, dry, logfile):
                    st['tp1_done'] = True
                    st['peak'] = eth
                    save_state(statefile, st)
                if args.once:
                    return
                time.sleep(interval)
                continue

            # 3) trailing after TP1
            if st['tp1_done']:
                if eth > st['peak']:
                    st['peak'] = eth
                    save_state(statefile, st)
                if eth <= st['peak'] * (1 - trail_pct):
                    log(logfile, 'TRIGGER TRAIL: ETH %s <= peak %s*(1-%.3f)' % (eth, st['peak'], trail_pct))
                    if do_close(g, contract, size, dry, logfile):
                        return
                    if args.once:
                        return
                    time.sleep(interval)
                    continue
                # 4) mark TP: sell half of remaining
                if mark >= mark_tp and not st.get('mark_done') and size >= 2:
                    part = size // 2
                    log(logfile, 'TRIGGER MARK TP: mark %s >= %s sell %s' % (mark, mark_tp, part))
                    if do_close(g, contract, part, dry, logfile):
                        st['mark_done'] = True
                        save_state(statefile, st)
                    if args.once:
                        return
                    time.sleep(interval)
                    continue
        except Exception as e:  # noqa
            log(logfile, 'loop err: %r' % (e,))
        if args.once:
            return
        time.sleep(interval)


def do_close(g, contract, size, dry, logfile):
    try:
        ob = g.public('/options/order_book', {'contract': contract, 'limit': '1'})
        bid = float(ob['bids'][0]['p'])
        price = round(max(0.1, bid - 0.2), 1)
    except Exception as e:
        log(logfile, 'orderbook err: %r' % (e,))
        return False
    if dry:
        log(logfile, '[DRY RUN] would sell %s @ %s (bid %s)' % (size, price, bid))
        return True
    try:
        r = g.order(contract, -int(size), price)
        log(logfile, 'ORDER SENT: %s' % json.dumps(r)[:200])
        return True
    except Exception as e:
        log(logfile, 'order err: %r' % (e,))
        return False


if __name__ == '__main__':
    main()
