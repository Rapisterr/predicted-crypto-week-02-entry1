# Harbor Drift Crypto

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/Rapisterr/predicted-crypto-week-02-entry1/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/Rapisterr/predicted-crypto-week-02-entry1/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

Entry for the make.fun bounty
[predicted-crypto-week-02](https://make.fun/c/predicted-crypto-week-02):
a live crypto bot racing on predicted.gg for seven days, scored by
annualized MPPM (gamma=10) over daily splits, ties broken by lower
max drawdown. Paid places require MPPM > 0.

## Strategy

MPPM at gamma=10 heavily penalizes variance, so this bot trades for
steady, small positive drift rather than big swings:

- **Spot only** (BTC-USD, ETH-USD, SOL-USD), long or flat. No leverage,
  no hourly funding, no liquidation floor risk.
- **Signal**: hourly EMA(12) above EMA(48) and 24h momentum not deeply
  negative (Kraken public OHLC, no key). Both must agree to hold a coin.
- **Sizing**: at most 15% of equity per symbol, 45% total exposure,
  one order at most 20% of equity. Cash is a position.
- **No churn**: rebalance only on a signal flip or large drift.
- Every race order carries `client_order_id` `mf1.<commit8>.<n>` with a
  persistent monotonic counter kept outside the repo.

## Files

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` (deterministic, offline).
- `PREDICTED.json` — bind-by-receipt file (handle, resting bind order
  with the deterministic `mf1:<base32>` nonce, signed receipt).
- `bind.py` — recomputes the nonce, places/replays the far-below-touch
  resting limit buy, rewrites `PREDICTED.json`. Idempotent.
- `bot.py` — the live bot. Dry-run by default; `--live` places orders.

## Run

```bash
python3 bot.py                                    # dry-run plan
RACE_COMMIT8=<first8-of-submitted-commit> \
  python3 bot.py --live --once                    # one live pass
RACE_COMMIT8=<first8-of-submitted-commit> \
  python3 bot.py --live --interval 3600           # hourly loop
```

Credentials are read from `PREDICTED_CREDENTIALS` (default
`~/workspace/makefun/predicted-crypto-week-02-credentials.json`, outside
this repo) or `CT_API_KEY`. No secrets are committed.

## License

MIT — see `LICENSE`.
