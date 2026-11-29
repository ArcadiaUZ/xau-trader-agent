# SMC engine (`trader/smc.py`)

Symbol-agnostic Smart Money Concepts analysis on MT5 data. No orders are ever sent.

## Pipeline

1. `mt5_io.rates(symbol, tf, n)` -> tz-aware frame (`dt`, `open/high/low/close/tick_volume`, `min`, `date`).
2. `structure(df, k)`:
   - confirmed fractal pivots (`k` bars each side; a pivot is known only at `i+k`)
   - zigzag alternates H/L, same-kind pivots keep the extreme
   - bar-by-bar close break of the last confirmed swing -> `BOS` (continuation) or `CHoCH` (reversal)
   - returns `bias`, last 8 events, last 12 zigzag points, `live_break`
3. `order_blocks(df, st)`: last opposing candle before the break impulse; tracks
   `fresh` / `mitigated` / `invalidated` (close beyond the far edge).
4. `fair_value_gaps(df, atr)`: 3-candle imbalance, size >= 0.12 ATR; `fill_pct` and
   `open` / `partial` / `filled`.
5. `equal_levels`: EQH/EQL clusters of zigzag pivots within `max(0.10 ATR, 2 pips)`.
6. `session_levels(d1, h1)`: PDH/PDL from the last closed broker daily bar, PWH/PWL from the
   last 5 daily bars, Asia range from H1 UTC 00:00-06:00.
7. `dealing_range`: last 6 zigzag extremes -> equilibrium, premium/discount, OTE bands.
8. `zone_map` + `_cluster_zones`: H4/H1/M15 OB+FVG split above/below price, grouped by
   midpoint (2 pips) so each band is one tradable level.
9. `build_plan`: continuation + sweep-reversal + range-edge scenarios, each with entry, SL,
   TP1/TP2, RR, risk in pips, lot for 0.5% risk and a confluence score (0-6).

## Rules baked into the plan

- A scenario needs an M15 `CHoCH`/`BOS` trigger; the engine never says "market enter".
- SL sits beyond the zone edge + `max(0.35 * ATR(M15), 3 pips)`.
- TP1 is the nearest opposing liquidity; TP2 is the next level at least 15 pips away.
- `htf_bias` = D1+H4 agreement; disagreement reports `RANGING` and the plan fades edges.
- Weekly-high/low sweeps use a wider `max(0.8 * ATR(H1), 8 pips)` stop.

## Output

`analyze()` returns JSON: `price`, `mtf`, `liquidity`, `key_levels`, `timeframes` (per TF:
events, OBs, FVGs, range, equal levels), `plan` (`htf_bias`, `intraday_bias`, `scenarios`).

CLI:

```powershell
.\.venv\Scripts\python.exe -m trader.smc_cli EURUSD --render H4,H1,M15 --bars 220 `
    --json shots/eurusd-smc.json --report reports/eurusd-smc.md
```

MCP: `smc_analyze(symbol, render, bars)` and `smc_scan(symbols)`.
