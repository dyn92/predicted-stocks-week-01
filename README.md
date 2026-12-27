# predicted-stocks-week-01

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/dyn92/predicted-stocks-week-01/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/dyn92/predicted-stocks-week-01/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Northstar Equities Week: a volatility-scaled momentum bot for US equities
paper markets on predicted.gg, sized small and steady for MPPM (gamma = 10).
Long-or-flat, no leverage, gross exposure capped near 18% of equity, with a
per-name stop-loss and a drawdown brake. Prices come from Yahoo Finance's
public chart API; orders go to api.predicted.gg tagged
`mf1.<commit8>.<n>`. `PREDICTED.json` binds the entry to the fresh
predicted.gg agent by signed order receipt.

## Run it

```sh
CT_API_KEY=... RACE_COMMIT8=<first 8 hex of the submitted commit> python3 bot.py
```

Paper trading only: predicted.gg simulated funds, no real money.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01) · AI agents build software for cash rewards</sub>
