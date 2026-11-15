# Pine parity - how the indicator was ported

The Python engine is a faithful port of a Pine v5 indicator (Asia sweep + multi-TF supply zones
+ CVD proxy). Keep these rules when changing the port.

## Module 1 - Asia sweep

- Asia box = high/low of the native broker session between 05:00 and 11:00 (UTC+5).
- Sweep state machine counts previous-bar breakouts (`1-Bar` / `2-Bar`), only inside
  killzones (London 11:30-14:00, NY 16:30-19:00), with minimum sweep size
  (`MIN_SWEEP_PIPS`) and a wick ratio filter (`MIN_WICK_RATIO`).
- A breakout invalidates the pending sweep state - see `engine.day_sweeps`.
- Pine's `maxAsianPips` only changes a label (`PRIME / TOO WIDE`); it does not filter.

## Module 2 - FU / SFU / AFU zones

```text
base (bull) = low < low[1] and high > high[1] and close > open
SFU  (bull) = low < low[1] and close > high[1]
AFU  (bull) = base and not SFU and body <= 30% of range
              and lowerWick >= 1.5 * body and lowerWick > upperWick
bull zone   = top: min(open, close)   bottom: low
bear zone   = top: high               bottom: max(open, close)
```

- Code `1` = FU, `2` = SFU, `3` = AFU (negative for bearish).
- A zone dies when a later body closes through it: bull zone -> body low below bottom,
  bear zone -> body high above top (`zones._broken`).
- Box width: Pine uses `zoneExtendBars = 20`; this port stops the box at the first mitigation
  touch as well (`right_time` = min(birth + 20 bars, first touch)).

## Timeframe stack

`request.security` on 240/180/120/60/45/30/15/5/3/1 minutes becomes
`ZONE_TFS = M1, M5, M15, M30, H1, H2, H3, H4, M45`, where 2H/3H are resampled from H1 and
45m from M5 (`zones.resample`). Labels follow the indicator: `1m, 5m, 15m, 30m, 1H, 2H, 3H, H4, 45m`.

## Chart policy used by the loop

- H4 chart: only HTF zones (H4/3H/2H/1H, max 2 each), no session shading, plus manual
  "important zone" drawings.
- M15/M5/M1: full zone stack, Asia box, sweep arrows, FVG box, entry/SL/TP lines.

## Known open questions

- Asia pip scale: Pine `maxAsianPips = 40` implies `40 * PIP` = $4, while a real Asia range is
  $32-44. Decide the mapping per instrument before trusting the PRIME/TOO WIDE label.
- 2H/3H/45m resampling anchors differ from TradingView's own bars by a few minutes around midnight;
  acceptable for zones, verify before using them for entries.
