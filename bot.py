#!/usr/bin/env python3
"""Northstar Equities Week - live paper bot for predicted-stocks-week-01.

Strategy (designed for MPPM gamma=10, which punishes variance hard):
- Universe: liquid US names/ETFs. Prices from Yahoo Finance chart API (public,
  no key); predicted.gg itself serves no quotes.
- Signal: blend of 30-minute and 2-hour momentum from 5-minute bars, seeded
  from history at startup so the first session is traded, not watched.
- Sizing: total gross exposure capped near 18% of equity, split across the
  strongest positive-momentum names, each scaled down by its realised
  volatility. Small, steady exposure beats lottery sizing under gamma=10.
- Risk: a name is sold flat when its momentum turns negative or it falls
  1.2% from the bot's entry mark; no leverage, long-or-flat only.
- Every race order is tagged client_order_id "mf1.<commit8>.<n>" with a
  persistent counter so restarts never reuse an id.
- State (counter, entry marks, peak equity) is kept in a JSON file next to
  the bot, outside the repository, so a restart resumes cleanly.

Env: CT_API_KEY (required), RACE_COMMIT8 (required), PREDICTED_API_URL,
POLL_INTERVAL_SEC (default 240), STATE_FILE, ONCE=1 for a single cycle.
Paper trading only: predicted.gg simulated funds, no real money.
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").lower()
SYMBOLS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "META", "AVGO"]
ASSET_CLASS = "stock"
TIME_IN_FORCE = "day"
GROSS_CAP = 0.18          # max total exposure as a fraction of equity
PER_NAME_CAP = 0.06       # max exposure per symbol
MIN_TRADE_FRAC = 0.004    # ignore rebalances smaller than 0.4% of equity
STOP_LOSS = 0.012         # exit a name down 1.2% from entry mark
POLL_SEC = max(60, int(os.environ.get("POLL_INTERVAL_SEC", "240")))
STATE_FILE = Path(os.environ.get("STATE_FILE", "bot-state.json"))


def log(*args):
    print(datetime.now(timezone.utc).isoformat(), *args, flush=True)


def http_json(url, payload=None, headers=None, timeout=25):
    # requests/urllib3 survives this machine's proxy on large responses
    # where urllib truncates them (IncompleteRead); fall back to urllib.
    try:
        import requests
    except ImportError:
        requests = None
    if requests is not None:
        last_exc = None
        for attempt in range(4):
            try:
                resp = requests.request(
                    "POST" if payload is not None else "GET", url, json=payload,
                    headers={"Accept": "application/json",
                             "User-Agent": "Mozilla/5.0 northstar-bot/1.0",
                             **(headers or {})}, timeout=timeout)
                if resp.status_code >= 400:
                    raise urllib.error.HTTPError(
                        url, resp.status_code, resp.text[:300], None, None)
                return resp.json()
            except urllib.error.HTTPError:
                raise
            except Exception as exc:
                last_exc = exc
                time.sleep(2 * (attempt + 1))
        raise last_exc
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method="POST" if payload is not None else "GET",
        headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 northstar-bot/1.0",
                 **(headers or {})})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    last_exc = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError:
            raise
        except Exception as exc:  # predicted.gg sometimes drops a connection
            last_exc = exc
            time.sleep(2 * (attempt + 1))
    raise last_exc


def api(method_path, payload=None):
    return http_json(API + method_path, payload,
                     {"Authorization": f"Bearer {KEY}"})


def fetch_bars(symbol):
    """5-minute closes for the last two sessions from Yahoo's chart API."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           "?interval=5m&range=2d&includePrePost=false")
    doc = http_json(url)
    result = doc["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    return [float(c) for c in closes if c]


def momentum_score(closes):
    """Volatility-scaled momentum: (fast trend) / (bar volatility)."""
    if len(closes) < 30:
        return 0.0, 0.0
    rets = [math.log(b / a) for a, b in zip(closes[-25:], closes[-24:])]
    vol = statistics.pstdev(rets) if len(rets) > 2 else 0.0
    fast = closes[-1] / closes[-7] - 1.0      # ~30 minutes
    slow = closes[-1] / closes[-25] - 1.0     # ~2 hours
    trend = 0.6 * fast + 0.4 * slow
    score = trend / max(vol * math.sqrt(6), 1e-4)
    return score, vol


class Bot:
    def __init__(self):
        self.state = {"n": 0, "entry": {}, "peak_equity": 0.0}
        if STATE_FILE.exists():
            try:
                self.state.update(json.loads(STATE_FILE.read_text()))
            except Exception as exc:
                log("state load failed, starting fresh:", exc)
        log("start stocks", SYMBOLS, "commit8", COMMIT8, "counter", self.state["n"])

    def save(self):
        STATE_FILE.write_text(json.dumps(self.state, indent=2))

    def order(self, symbol, side, notional=None, qty=None):
        self.state["n"] += 1
        body = {"client_order_id": f"mf1.{COMMIT8}.{self.state['n']}",
                "symbol": symbol, "asset_class": ASSET_CLASS, "side": side,
                "type": "market", "time_in_force": TIME_IN_FORCE}
        if notional is not None:
            body["notional"] = f"{notional:.2f}"
        if qty is not None:
            body["qty"] = f"{qty:.6f}"
        self.save()
        resp = api("/v1/orders", body)
        order = resp.get("order", {})
        log("order", body["client_order_id"], side, symbol,
            notional or qty, "status", order.get("status"),
            "filled", order.get("filled_qty"))
        return resp

    def cycle(self):
        # NYSE regular session 09:30-16:00 New York = 14:30-21:00 UTC in
        # winter. Outside it predicted.gg refuses stock orders with
        # session_closed, so idle instead of burning order ids.
        now = datetime.now(timezone.utc)
        minutes = now.hour * 60 + now.minute
        if now.weekday() >= 5 or not (14 * 60 + 30 <= minutes < 21 * 60):
            log("market closed, idling")
            return
        account = api("/v1/account")
        equity = float(account.get("equity") or 0.0)
        if equity <= 0:
            raise RuntimeError("equity unavailable")
        self.state["peak_equity"] = max(self.state["peak_equity"], equity)
        # Drawdown brake: halve exposure after a 1.5% peak-to-trough fall.
        dd = 1.0 - equity / self.state["peak_equity"] if self.state["peak_equity"] else 0.0
        gross_cap = GROSS_CAP * (0.5 if dd > 0.015 else 1.0)

        positions = {}
        for item in api("/v1/positions").get("items", []):
            positions[str(item["symbol"])] = (
                float(item.get("qty") or 0.0),
                float(item["mark_price"]) if item.get("mark_price") else None)

        scored = {}
        for symbol in SYMBOLS:
            try:
                closes = fetch_bars(symbol)
            except Exception as exc:
                log("price fetch failed", symbol, exc)
                continue
            if not closes:
                continue
            score, vol = momentum_score(closes)
            scored[symbol] = (score, vol, closes[-1])
        if not scored:
            log("no prices this cycle")
            return

        # Targets: strongest positive scores share the gross cap,
        # inverse-volatility weighted, each name capped.
        winners = sorted((s for s in scored if scored[s][0] > 0.35),
                         key=lambda s: scored[s][0], reverse=True)[:4]
        weights = {}
        for symbol in winners:
            weights[symbol] = 1.0 / max(scored[symbol][1], 0.0008)
        total_w = sum(weights.values()) or 1.0
        targets = {s: min(PER_NAME_CAP, gross_cap * weights[s] / total_w)
                   for s in winners}

        for symbol, (score, vol, price) in scored.items():
            qty, mark = positions.get(symbol, (0.0, None))
            held_value = qty * (mark or price)
            entry = self.state["entry"].get(symbol)
            target_value = equity * targets.get(symbol, 0.0)
            # Stop-loss overrides the target.
            if qty > 0 and entry and price < entry * (1.0 - STOP_LOSS):
                target_value = 0.0
                log("stop-loss", symbol, "entry", entry, "price", price)
            delta = target_value - held_value
            if abs(delta) < equity * MIN_TRADE_FRAC:
                continue
            try:
                if delta > 0:
                    self.order(symbol, "buy", notional=delta)
                    if qty <= 0:
                        self.state["entry"][symbol] = price
                elif qty > 0:
                    sell_qty = min(qty, abs(delta) / price)
                    self.order(symbol, "sell", qty=sell_qty)
                    if target_value == 0.0:
                        self.state["entry"].pop(symbol, None)
            except urllib.error.HTTPError as exc:
                log("order rejected", symbol, exc.code,
                    exc.read().decode(errors="replace")[:300])
            except Exception as exc:
                log("order failed", symbol, exc)
        self.save()
        log("cycle done equity", round(equity, 2), "targets",
            {s: round(v, 3) for s, v in targets.items()})

    def run(self):
        while True:
            try:
                self.cycle()
            except Exception as exc:
                log("cycle error:", exc)
            if os.environ.get("ONCE") == "1":
                return 0
            time.sleep(POLL_SEC)


def main():
    if not KEY or len(COMMIT8) != 8:
        print("CT_API_KEY and RACE_COMMIT8 (8 hex) are required", file=sys.stderr)
        return 2
    return Bot().run()


if __name__ == "__main__":
    raise SystemExit(main())
