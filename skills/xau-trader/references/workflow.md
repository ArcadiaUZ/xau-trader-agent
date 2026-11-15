# Workflow - tick protocol, timers, reporting

## Daily timetable (Asia/Tashkent, UTC+5)

| time | what happens |
|---|---|
| 05:00-11:00 | Asia session builds the box (hi/lo of the range) |
| 11:00 | Asia closes - the day's reference range is fixed |
| 11:00-20:30 | entries allowed (Asia sweep + FVG in London/NY killzones) |
| 20:30 | no new entries |
| 20:45 | forced flat - nothing survives swap/rollover |
| 21:00 | nightly report |

## One tick, step by step

1. `python -m trader.loop` (or MCP `xau_tick`) - analysis, decision, guarded execution.
2. Read `shots/loop-last.json`: `window`, `mtf`, `idea`, `checks`, `decision`,
   `execution`, `next_wake`.
3. Render `H4` and `M5` (MCP `xau_render`) and inspect them as images.
4. Update the H4 "important zones" (draw_rect / draw_trendline / draw_hline) when structure
   changed, then delete stale ones with `drawings_delete`.
5. Decide whether to accept the automated decision. Never bypass a failed check; record the
   reason with `journal_append` when you deviate.
6. Schedule the next wake at `next_wake.at` (one-shot rrule, target = this session).
7. If the daily loss limit or the 5-trade cap is hit: flat only, next wake tomorrow 10:50.

## How the next wake is chosen

`trader/loop.py::next_wake` measures the distance from price to the nearest trigger (idea
entry/SL, Asia hi/lo, active H4-H1 zone edges) in M15 ATR units:

| distance | wake |
|---|---|
| <= 0.35 ATR | 5 minutes |
| <= 0.85 ATR | 15 minutes |
| farther | 30 minutes |
| open position | 15 minutes |
| flat / closed / after 20:30 | next weekday 10:50 |

Everything is clamped to 5..120 minutes and to 20:45 when the clock is close to the flat time.

## Journal format

```markdown
### 2026-11-16 11:05 - TICK [ENTRY_ALLOWED]
- Data: 2026-11-16 11:00 - spread $0.24 - bar_age 5 daq
- MTF: H4 BEARISH - M15 BEARISH - M5 RANGING - M1 BULLISH
- Sweep: SSL 1-Bar 2026-11-16 09:50 - wick 75% - 63.3p - Asia PRIME
- Idea: BUY LIMIT - entry 3883.06 - SL 3872.38 - TP 3936.50 - lot 0.02 - risk $21.38
- Checklar: hammasi OK
- **Qaror: TRADE** - setup OK ...
- Ijro: {"action": "TRADE", "live": true, "ok": true}
```

## Nightly report

`xau_daily_report` collects: account, day PnL vs limits, closed deals table, winrate, risk
usage, last tick decision, tomorrow's active H4/H1 zones. It appends to the journal and writes
`reports/YYYY-MM-DD.md`.

## Failure modes to watch

- MT5 terminal closed -> `connect()` exits with a SystemExit message; the tick aborts and the
  journal records nothing. Schedule a retry in 15 minutes.
- DSH session closed -> timers do not fire. Open positions still carry broker-side SL/TP.
- Duplicate tick on the same sweep -> `traded_sweeps` prevents a second entry.
