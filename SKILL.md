---
name: 10u-warrior-eth-option-guard
description: Guard a small USDT-margined ETH option position on Gate (options, 1 contract = 0.01 ETH). Watches spot ETH, applies price-based stop, partial take-profit, trailing stop, and a time-based exit. Dry-run by default; only sends reduce-only close orders when dry_run=false.
---

# 10U 战神 · ETH 期权守护（10u-warrior-eth-option-guard）

Use this skill when a user wants to **hold a small long option position on Gate** (e.g. "10U
challenge") with rule-based exits instead of gut-feel selling.

## What it does
1. Reads your Gate options position for a contract (e.g. `ETH_USDT-20270108-1600-C`).
2. Checks spot ETH every 20 seconds.
3. Applies the rules in `config.json`:
   - **stop**: close all if ETH <= `stop_eth`
   - **TP1**: sell `tp1_fraction` (default half) if ETH >= `tp1_eth`
   - **trail**: after TP1, remember the highest ETH; close remaining on a drawdown of `trail_pct`
   - **mark TP**: (optional) if option mark >= `mark_tp`, sell half of what is left
   - **time exit**: close everything before `last_exit_utc` (default: 48h before expiry)
4. Logs every action to `guard.log` and saves state to `.guard_state.json`.

## Safety
- **Dry-run by default** (`"dry_run": true`). It will only print what it *would* do.
- Only uses `reduce_only: true` orders — it can never open a new position.
- It never touches wallet keys; it only needs a Gate API key with trading permission.
- Options are risky; the buyer can lose the whole premium. Not financial advice.

## Install / run
```bash
pip install requests   # or none: this script uses urllib only
set GATE_API_KEY=...
set GATE_API_SECRET=...
cp templates/config.example.json config.json   # edit contract / thresholds
python scripts/guard.py --config config.json
```

## Files
- `scripts/guard.py` — the guard loop (stdlib only, urllib)
- `templates/config.example.json` — thresholds
- `templates/ledger.example.json` — public 10U track record template
- `templates/tradelog.example.csv` — one-line-per-trade journal
- `README.md` — full Chinese description & disclaimer
