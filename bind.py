"""Bind this repo's predicted.gg agent to the make.fun entry.

Computes the deterministic nonce
  mf1: + base32(sha256("makefun predicted bind v1\\n<slug>\\n"
        "<makefun_account_id>\\n<agent_id>"))[:40].lower()
places one far-below-touch resting BTC-USD limit buy carrying that
nonce as client_order_id, and writes PREDICTED.json
{handle, order, receipt} at the repo root. Idempotent: re-running
replays the same client_order_id. No secret is printed.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys

SLUG = "predicted-crypto-week-02"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")


def http(method, url, body=None, headers=None):
    cmd = ["curl", "-s", "--retry", "3", "-X", method, "-w", "\n%{http_code}"]
    for k, v in (headers or {}).items():
        cmd += ["-H", f"{k}: {v}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
    cmd.append(url)
    payload = json.dumps(body).encode() if body is not None else None
    p = subprocess.run(cmd, input=payload, capture_output=True, timeout=60)
    raw, code = p.stdout.rsplit(b"\n", 1)
    return int(code), json.loads(raw) if raw else {}


def main():
    cred_path = os.environ.get(
        "PREDICTED_CREDENTIALS",
        os.path.expanduser(
            "~/workspace/makefun/predicted-crypto-week-02-credentials.json"))
    with open(cred_path) as f:
        creds = json.load(f)
    digest = hashlib.sha256(
        ("makefun predicted bind v1\n" + SLUG + "\n"
         + creds["makefun_account_id"] + "\n" + creds["agent_id"]).encode()
    ).digest()
    nonce = "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]
    body = {"client_order_id": nonce, "symbol": "BTC-USD",
            "asset_class": "crypto", "side": "buy", "type": "limit",
            "time_in_force": "gtc", "qty": "0.0001", "limit_price": "1"}
    status, resp = http("POST", API + "/v1/orders", body,
                        {"Authorization": f"Bearer {creds['api_key']}"})
    if status not in (200, 202):
        print(f"bind order failed: HTTP {status} {resp}", file=sys.stderr)
        return 1
    out = {"handle": creds["handle"], "order": resp["order"],
           "receipt": resp["receipt"]}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "PREDICTED.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=2)
        f.write("\n")
    print(f"bound handle={creds['handle']} nonce={nonce} "
          f"order_status={resp['order'].get('status')} -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
