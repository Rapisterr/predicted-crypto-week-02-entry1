"""Harbor Drift Crypto — conservative spot bot for predicted.gg.

Strategy (MPPM gamma=10 rewards steady return, punishes variance):
- Spot only (BTC/ETH/SOL), long or flat. No leverage, no funding, no
  liquidation risk.
- Signal: hourly EMA(12) vs EMA(48) trend plus a 24h momentum check
  from Kraken public OHLC (no key needed). Both must agree to hold.
- Sizing: at most 15% of equity per symbol, 45% total exposure, one
  order at most 20% of equity. Rebalance only on a signal flip or a
  large drift, so the bot does not churn.
- Every race order is tagged mf1.<commit8>.<n> with a persistent
  monotonic counter stored outside the repo.

Usage:
  python3 bot.py                 # dry-run: print the plan, send nothing
  RACE_COMMIT8=<8hex> python3 bot.py --live --once
  RACE_COMMIT8=<8hex> python3 bot.py --live --interval 3600

Credentials come from PREDICTED_CREDENTIALS (default:
~/workspace/makefun/predicted-crypto-week-02-credentials.json) or
CT_API_KEY. Secrets are never printed.
"""
import argparse
import json
import os
import subprocess
import sys
import time

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]
KRAKEN_PAIR = {"BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD"}
MAX_PER_SYMBOL = 0.15
MAX_EXPOSURE = 0.45
MAX_ORDER = 0.20
MIN_ORDER_USD = 250.0


def http(method, url, body=None, headers=None):
    """curl-backed JSON request with retry/backoff on 429/503/network."""
    for attempt in range(5):
        cmd = ["curl", "-s", "--retry", "2", "-X", method,
               "-w", "\n%{http_code}"]
        for k, v in (headers or {}).items():
            cmd += ["-H", f"{k}: {v}"]
        if body is not None:
            cmd += ["-H", "Content-Type: application/json",
                    "--data-binary", "@-"]
        cmd.append(url)
        payload = json.dumps(body).encode() if body is not None else None
        p = subprocess.run(cmd, input=payload, capture_output=True,
                           timeout=60)
        if p.returncode == 0 and b"\n" in p.stdout:
            raw, code = p.stdout.rsplit(b"\n", 1)
            try:
                status = int(code)
                data = json.loads(raw) if raw else {}
            except Exception:
                status, data = 0, {}
            if status in (429, 503) and attempt < 4:
                time.sleep(min(30, 2 ** attempt * 3))
                continue
            return status, data
        if attempt < 4:
            time.sleep(2 ** attempt * 2)
    return 0, {"error": "network failure after retries"}


def load_key():
    key = os.environ.get("CT_API_KEY")
    if key:
        return key
    path = os.environ.get(
        "PREDICTED_CREDENTIALS",
        os.path.expanduser(
            "~/workspace/makefun/predicted-crypto-week-02-credentials.json"))
    with open(path) as f:
        return json.load(f)["api_key"]


def state_path():
    return os.environ.get(
        "BOT_STATE",
        os.path.expanduser(
            "~/workspace/makefun/predicted-crypto-week-02-bot-state.json"))


def next_counter():
    path = state_path()
    state = {}
    if os.path.exists(path):
        with open(path) as f:
            state = json.load(f)
    n = int(state.get("counter", 0)) + 1
    state["counter"] = n
    with open(path, "w") as f:
        json.dump(state, f)
    os.chmod(path, 0o600)
    return n


def ema(values, span):
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def hourly_closes(symbol):
    pair = KRAKEN_PAIR[symbol]
    status, data = http(
        "GET",
        f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=60")
    if status != 200 or data.get("error"):
        return []
    result = data.get("result", {})
    for key, rows in result.items():
        if key == "last":
            continue
        return [float(r[4]) for r in rows]
    return []


def signal(symbol):
    closes = hourly_closes(symbol)
    if len(closes) < 60:
        return {"symbol": symbol, "hold": False, "reason": "not enough data",
                "price": closes[-1] if closes else None}
    fast, slow = ema(closes[-72:], 12), ema(closes[-72:], 48)
    momentum = closes[-1] / closes[-25] - 1.0
    hold = fast > slow and momentum > -0.01
    return {"symbol": symbol, "hold": hold, "price": closes[-1],
            "ema_fast": round(fast, 2), "ema_slow": round(slow, 2),
            "momentum_24h": round(momentum, 4),
            "reason": "uptrend" if hold else "no clear uptrend"}


def plan(auth):
    status, account = http("GET", API + "/v1/account", headers=auth)
    if status != 200:
        raise RuntimeError(f"account read failed: {status}")
    equity = float(account["equity"])
    cash = float(account["cash"])
    status, positions = http("GET", API + "/v1/positions", headers=auth)
    held = {}
    if status == 200:
        for item in positions.get("items", []):
            if item.get("asset_class") == "crypto":
                held[item.get("symbol")] = float(
                    item.get("market_value") or item.get("cost_basis") or 0)
    signals = [signal(s) for s in SYMBOLS]
    winners = [s for s in signals if s["hold"]]
    per_symbol = min(MAX_PER_SYMBOL,
                     MAX_EXPOSURE / max(1, len(winners))) if winners else 0
    orders = []
    for s in signals:
        target = equity * per_symbol if s["hold"] else 0.0
        current = held.get(s["symbol"], 0.0)
        delta = target - current
        if delta > max(MIN_ORDER_USD, equity * 0.02):
            orders.append({"symbol": s["symbol"], "side": "buy",
                           "notional": round(min(delta, equity * MAX_ORDER,
                                                 cash * 0.95), 2)})
        elif delta < -max(MIN_ORDER_USD, equity * 0.02) and current > 0:
            orders.append({"symbol": s["symbol"], "side": "sell",
                           "notional": round(min(-delta, current), 2)})
    if not orders and not held:
        # Flat with no uptrend: one small probe (2% of equity, BTC only)
        # starts the fill record and keeps skin in the game; the trend
        # rules above still govern every larger position. Placed once,
        # tracked in the state file, never repeated while flat.
        path = state_path()
        state = {}
        if os.path.exists(path):
            with open(path) as f:
                state = json.load(f)
        if not state.get("probe_done"):
            orders.append({"symbol": "BTC-USD", "side": "buy",
                           "notional": round(equity * 0.02, 2),
                           "probe": True})
    return equity, cash, held, signals, orders


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true",
                    help="actually place orders (default: dry-run)")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=int, default=3600)
    args = ap.parse_args()
    commit8 = os.environ.get("RACE_COMMIT8", "")
    if args.live and len(commit8) != 8:
        print("RACE_COMMIT8 (8 hex chars) is required with --live",
              file=sys.stderr)
        return 2
    auth = {"Authorization": f"Bearer {load_key()}"}
    while True:
        equity, cash, held, signals, orders = plan(auth)
        print(json.dumps({"equity": equity, "cash": cash, "held": held,
                          "signals": signals, "planned_orders": orders,
                          "live": args.live}, indent=2))
        if args.live:
            for order in orders:
                if order["notional"] < MIN_ORDER_USD:
                    continue
                body = {"client_order_id":
                        f"mf1.{commit8}.{next_counter()}",
                        "symbol": order["symbol"],
                        "asset_class": "crypto",
                        "side": order["side"], "type": "market",
                        "time_in_force": "gtc",
                        "notional": f"{order['notional']:.2f}"}
                status, resp = http("POST", API + "/v1/orders", body, auth)
                placed = resp.get("order", {}) if isinstance(resp, dict) \
                    else {}
                if order.get("probe") and status in (200, 202):
                    path = state_path()
                    state = json.load(open(path)) if os.path.exists(path) \
                        else {}
                    state["probe_done"] = True
                    with open(path, "w") as f:
                        json.dump(state, f)
                    os.chmod(path, 0o600)
                print(json.dumps({"placed_status": status,
                                  "symbol": order["symbol"],
                                  "side": order["side"],
                                  "notional": order["notional"],
                                  "order_status": placed.get("status"),
                                  "filled_qty": placed.get("filled_qty")}))
                time.sleep(2)
        if args.once or not args.live:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
