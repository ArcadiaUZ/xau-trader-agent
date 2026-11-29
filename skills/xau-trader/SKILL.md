---
name: xau-trader
description: XAUUSD (gold) analysis and an agentic demo-trading loop on MetaTrader 5, plus symbol-agnostic SMC analysis (BOS/CHoCH, order blocks, FVG, liquidity, premium/discount, entry plans) for EURUSD/GBPUSD/indices. Load when the user asks to analyse or trade XAUUSD or EURUSD, wants SMC structure/entry levels, or wants the autonomous demo loop started, paused, reviewed or reported.
whenToUse: The user mentions XAUUSD / XAUUSDm / gold, EURUSD, SMC / smart money / order blocks / BOS / CHoCH / FVG, Asia-session sweeps, multi-timeframe supply zones (FU/SFU/AFU), chart screenshots, or wants the demo trading loop started, paused, reviewed or reported.
---

# XAU Trader

Agentic XAUUSD workflow on a MetaTrader 5 **demo** account. The `xau-trader` MCP server owns
data, analysis, rendering and guarded order placement. This skill owns the loop protocol, the
rules and the reporting.

## Non-negotiables

1. **Demo only.** `mt5_io.guard()` raises for any login outside the whitelist and for any
   trade mode other than `DEMO`. Never relax `ALLOWED_TRADE_MODES`.
2. **Blocked logins** (`XAU_TRADER_BLOCKED`, default `12140048`) never receive an order.
   Keep prop / real account numbers there.
3. Risk per trade 0.5% of balance, daily stop 2%, total stop 4%, max 5 trades per day, RR 1:5.
4. No new entry after 20:30 (Asia/Tashkent, UTC+5); everything is flat by 20:45.
5. Every decision lands in `trader/JOURNAL.md` - the tick writes it automatically; add your
   own reasoning whenever you override the default decision.

## MCP tools (server `xau-trader`)

| group | tools |
|---|---|
| data / analysis | `xau_status`, `xau_candles`, `xau_analyze`, `xau_mtf`, `xau_risk_state` |
| SMC (any symbol) | `smc_analyze(symbol, render, bars)`, `smc_scan(symbols)` |
| charts | `xau_render(tf, bars, width, height)` |
| manual drawings | `draw_rect`, `draw_trendline`, `draw_hline`, `draw_vline`, `draw_text`, `drawings_list`, `drawings_delete`, `drawings_clear` |
| loop | `xau_tick(live)`, `xau_loop_state`, `xau_flat(live)` |
| journal | `journal_append`, `xau_daily_report` |

`xau_analyze` returns Asia boxes, the latest sweep, FU/SFU/AFU zone stack, MTF bias, CVD
divergence and a ready idea (`entry / sl / tp / lot / risk_usd`). `xau_tick` runs a whole
tick and returns `decision`, `execution` and `next_wake`.

`smc_analyze` is the symbol-agnostic engine (`trader/smc.py`): D1/H4/H1/M15/M5 structure
(BOS/CHoCH), fresh/mitigated order blocks, open/partial FVGs, PDH/PDL/PWH/PWL/Asia levels,
equal highs/lows, premium/discount with OTE, and a ranked entry plan (`entry / sl / tp1 / tp2 /
rr / lot / risk_usd`). It renders H4/H1/M15 PNGs into `shots/`. Use `smc_scan` for a quick
multi-symbol table. `smc_*` never places orders - analysis only.

## One tick

```powershell
cd <repo>
.\.venv\Scripts\python.exe -m trader.loop --no-render   # or MCP xau_tick(live=false)
```

The tick: cycle analysis -> `auto.decide` -> `auto.execute` (guard + dry-run unless
`live=true`) -> `state.json` -> journal -> `next_wake`. Read `shots/loop-last.json`
for the result, then:

- look at the charts (`xau_render("H4")` and `xau_render("M5")`)
- refresh the H4 "important zones" with `draw_rect` / `draw_trendline` when structure changes
- schedule the next wake at `next_wake.at` (see the timer chain in `references/workflow.md`)

## Decision rules (implemented in `trader/auto.py`)

| window / condition | action |
|---|---|
| `MARKET_CLOSED` or `FLAT_ONLY` with positions | `CLOSE_ALL` |
| daily loss 2% or total loss 4% | `CLOSE_ALL` and no new entries |
| `MANAGE_ONLY` (after 20:30) | no new entries |
| `ENTRY_ALLOWED` + idea + all checks pass + trades left + sweep not traded yet | `TRADE` |
| any failed check (spread, wick, sweep, lot, window, trades, daily) | `BLOCK` |
| open position / pending order / duplicate sweep | `MANAGE` or `NONE` |

## Journal and nightly report

- `trader/JOURNAL.md` - rules table, timeline, one block per tick, manual notes.
- `xau_daily_report` writes the 21:00 report to the journal and `reports/YYYY-MM-DD.md`:
  account, day PnL, trades table, winrate, risk usage, last decision, tomorrow's H4/H1 zones.

## Timer chain

DSH schedules deliver a message into the session that runs the loop. Create them with
`schedule_create` / `schedule_edit`:

| time (UTC+5) | purpose |
|---|---|
| 04:05 | market-open check (one shot after the weekend) |
| 11:05 Mon-Fri | main cycle after Asia close (recurring) |
| after every tick | next wake from `next_wake.at`, one shot |
| 20:45 Mon-Fri | forced flat (recurring) |
| 21:00 Mon-Fri | nightly report (recurring) |

A one-shot wake is `DTSTART;TZID=Asia/Tashkent:<YYYYMMDDTHHMMSS>` plus
`RRULE:FREQ=DAILY;COUNT=1`. If the planned time already passed, use now + 2 minutes.

## Safety operations

- Pause: `state.json → {"loop": {"live": false}}` (dry-run keeps running).
- Emergency flat: `xau_flat(live=true)` (demo guard still applies).
- Kill all timers: `schedule_list` then `schedule_edit(active=false)`.

## Pitfalls

- The `MetaTrader5` package needs Windows + the MT5 terminal installed and logged in.
- `mcp` Python SDK must stay below 2.x: `mcp==1.30.0` (FastMCP moved in 2.x).
- All timestamps are tz-aware `Asia/Tashkent`; naive datetimes silently break drawing lookups.
- With the market closed the spread is stale and `window.state` is `MARKET_CLOSED` - that is
  not an error; schedule the next wake for the next trading day 10:50.
- Zone boxes stop at the first mitigation touch (`right_time`) by design - do not "fix" that.
- Pine's `maxAsianPips` is a label only; the Asia range is a warning, not a blocker.
- Drawings persist in `trader/drawings.json` per timeframe; clear them with `drawings_clear`.

## References

- `references/workflow.md` - full tick protocol, timer chain, daily timetable, journal format.
- `references/rules.md` - risk rules, decision matrix, config keys, environment variables.
- `references/pine-parity.md` - how the Pine indicator (Asia sweep, FU/SFU/AFU) was ported.
