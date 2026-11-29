# Architecture

```text
MT5 terminal (demo)
      |  copy_rates / order_send
      v
mt5_io.py        read-only data + guarded execution (demo whitelist, blocked logins)
      |
      +--> engine.py    Asia boxes, sweep state machine, FVG, bias, ATR, CVD, idea builder
      +--> zones.py     FU / SFU / AFU zone stack across M1..H4 (Pine module 2 port)
      +--> render.py    TradingView-style PNG charts + manual drawings
      |
      v
cycle.py         one full snapshot: window, checks, idea, MTF, charts -> JSON
      |
      v
auto.py          decision (TRADE / MANAGE / CLOSE_ALL / BLOCK / NONE) + execution
      |
      v
loop.py          tick = cycle + decision + execution + state + journal + next_wake
      |
      +--> journal.py  JOURNAL.md blocks + 21:00 report (reports/YYYY-MM-DD.md)
      +--> mcp_server.py  19 MCP tools over stdio
      +--> drawings.py    manual zone drawings store (JSON per timeframe)
```

## Modules

| file | responsibility |
|---|---|
| `config.py` | every rule and path; environment overrides |
| `mt5_io.py` | MT5 connection, rates, account, guard, lot sizing, order helpers |
| `engine.py` | Asia box, sweep state machine (1-Bar/2-Bar, killzones, wick/range filters), FVG, bias, ATR, CVD proxy, idea builder |
| `zones.py` | Pine module-2 port: zone events, invalidation, box width with mitigation stop, multi-TF stack |
| `render.py` | dark TV-style candles, sessions, Asia box, zones, sweeps, FVG, idea lines, drawings, dashboard |
| `cycle.py` | one snapshot of everything + 4 rendered charts + `cycle-last.json` |
| `auto.py` | decision matrix, guarded execution, state bookkeeping |
| `loop.py` | tick orchestration, next-wake heuristic, `loop-last.json` |
| `journal.py` | journal blocks and the nightly report |
| `drawings.py` | persistent manual drawings store |
| `smc.py` | symbol-agnostic SMC: structure (BOS/CHoCH), order blocks, FVG, liquidity, premium/discount, entry plan |
| `smc_render.py` | dark SMC chart: candles, OB/FVG, BOS labels, PDH/PDL/PWH/PWL, entry/SL/TP |
| `smc_cli.py` | `python -m trader.smc_cli <symbol>` — JSON, markdown report, PNG charts |
| `mcp_server.py` | FastMCP server exposing the tools |

## Decision state machine

```text
            +------------------+
            | window_state()   |
            +--------+---------+
                     |
   MARKET_CLOSED ----+--> CLOSE_ALL (if positions/pending)
   FLAT_ONLY --------+--> CLOSE_ALL
   (loss limit hit) -+--> CLOSE_ALL + BLOCK
   MANAGE_ONLY ------+--> MANAGE (no new entries)
   ENTRY_ALLOWED ----+--> positions? -> MANAGE
                          pending?   -> MANAGE
                          no idea?   -> NONE
                          check fail -> BLOCK
                          sweep done -> NONE
                          else       -> TRADE
```

## Data flow of one tick

1. `mt5_io.rates` pulls M5 (3500 bars) + H4/M15/M1 slices.
2. `engine.analysis` builds Asia boxes, sweeps, zones, MTF, idea.
3. `cycle.run` applies per-timeframe chart policy, renders PNGs, writes `shots/cycle-last.json`.
4. `auto.decide` applies the matrix above with `state.json` memory (traded sweeps, open idea).
5. `auto.execute` calls the guard and builds/sends the request (`dry_run` unless live).
6. `journal.log_cycle` appends the tick block; `loop` writes `shots/loop-last.json`.
7. `next_wake` picks the next wake time from trigger distance in ATR units.

## Guards

- login whitelist (`XAU_TRADER_LOGINS`, empty by default = nothing trades)
- blocked logins (`XAU_TRADER_BLOCKED`) raise before order_send
- trade mode must be `DEMO`
- broker `trade_allowed` must be true
- `live=false` keeps the whole path dry-run

## Notes

- The `mcp` Python package must stay `<2`; FastMCP lives in `mcp.server.fastmcp`.
- Timestamps are tz-aware (`Asia/Tashkent`, offset configurable).
- Charts and journals are ignored by git - trading data stays local.
