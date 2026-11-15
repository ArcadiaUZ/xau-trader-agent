# Rules, config and environment

## Hard risk rules

| rule | value | enforced in |
|---|---|---|
| risk per trade | 0.5% of balance | `mt5_io.lot_for_risk` |
| daily loss stop | 2% | `mt5_io.risk_state / auto.decide` |
| total loss stop | 4% | `auto.decide` |
| max trades per day | 5 | `auto.decide` |
| RR | 1:5 | `engine.build_idea` |
| entries | 11:00-20:30 | `cycle.window_state` |
| forced flat | 20:45 | `auto.decide` (FLAT_ONLY) |

## Decision matrix

```
state        positions  conditions                      -> action
MARKET_CLOSED  any      -                               -> CLOSE_ALL
FLAT_ONLY      any      -                               -> CLOSE_ALL
any            any      daily_pnl <= -2% or <= -4%      -> CLOSE_ALL, then BLOCK
MANAGE_ONLY    any      -                               -> MANAGE (no entries)
ENTRY_ALLOWED  none     idea + all checks + trades left -> TRADE
ENTRY_ALLOWED  none     any check failed                -> BLOCK
ENTRY_ALLOWED  open     -                               -> MANAGE
any            none     sweep already traded            -> NONE
```

## Environment variables

| variable | default | meaning |
|---|---|---|
| `XAU_TRADER_LOGINS` | *(empty)* | comma separated DEMO logins allowed to trade |
| `XAU_TRADER_BLOCKED` | `12140048` | logins that must never trade (prop/real) |
| `XAU_TRADER_SYMBOLS` | `XAUUSDm,XAUUSD,XAUUSD247m` | symbol candidates in priority order |
| `XAU_TRADER_DATA` | repo root | where `state.json`, journal, shots, reports live |
| `XAU_TRADER_RISK_PCT` | `0.5` | per-trade risk percent |
| `XAU_TRADER_DAILY_LOSS_PCT` | `2.0` | daily stop |
| `XAU_TRADER_MAX_LOSS_PCT` | `4.0` | total stop |
| `XAU_TRADER_MAX_TRADES` | `5` | trades per day |
| `XAU_TRADER_RR` | `5.0` | take-profit multiple |
| `XAU_TRADER_MAX_SPREAD` | `1.20` | max spread in USD |
| `XAU_TRADER_TZ_OFFSET` | `5` | broker/local offset from UTC |

A `.env` file in the repo root (or `XAU_TRADER_DATA`) is loaded automatically when
`python-dotenv` is installed.

## Journal rules

- One block per tick, appended automatically by `trader/journal.py`.
- Manual notes: MCP `journal_append(text, title)`.
- The nightly report is a `## KUNLIK HISOBOT` section plus `reports/YYYY-MM-DD.md`.

## State file

`trader/state.json` keeps `loop.phase`, `loop.live` (dry-run flag), `loop.open_idea`,
`loop.traded_sweeps`, `loop.next_wake` and the safety lists. It is the loop's memory: do not
delete it while a position is open.
