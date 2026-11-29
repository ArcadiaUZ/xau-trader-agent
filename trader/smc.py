# -*- coding: utf-8 -*-
"""Symbol-agnostic SMC (Smart Money Concepts) engine.

Works for FX, metals and indices: market structure (BOS/CHoCH), order blocks,
fair value gaps, liquidity pools, premium/discount and a data-driven entry plan.

Everything is computed from closed bars; the last bar is flagged as live so the
agent never plans on a forming candle.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd

from . import config as C
from . import mt5_io as io

DEFAULT_TFS = {"D1": (400, 3), "H4": (600, 3), "H1": (800, 3), "M15": (900, 3), "M5": (900, 2)}
TFS = ("D1", "H4", "H1", "M15", "M5")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def pip_size(symbol: str) -> float:
    import MetaTrader5 as mt5
    si = mt5.symbol_info(symbol)
    if si is None:
        return 0.0001
    # 3/5-digit FX quotes: pip = 10 points, else 1 point (gold, indices)
    return si.point * 10 if si.digits in (3, 5) else si.point


def atr(df: pd.DataFrame, n: int = 14) -> float:
    if len(df) < n + 1:
        return float(df["high"].max() - df["low"].min()) or 1e-9
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.rolling(n).mean().iloc[-1])


def _pivots(df: pd.DataFrame, k: int) -> list[dict]:
    """Confirmed fractal pivots. A pivot at i is only known at i+k."""
    h = df["high"].to_numpy()
    l = df["low"].to_numpy()
    n = len(df)
    out: list[dict] = []
    for i in range(k, n - k):
        if h[i] == h[i - k:i + k + 1].max():
            out.append(dict(i=i, confirm=i + k, kind="H", price=float(h[i])))
        if l[i] == l[i - k:i + k + 1].min():
            out.append(dict(i=i, confirm=i + k, kind="L", price=float(l[i])))
    return out


def _zigzag(pivots: list[dict]) -> list[dict]:
    """Alternating H/L swing sequence; same-kind pivots keep the extreme."""
    zz: list[dict] = []
    for p in pivots:
        if not zz:
            zz.append(p)
            continue
        last = zz[-1]
        if p["kind"] == last["kind"]:
            more = (p["price"] >= last["price"]) if p["kind"] == "H" else (p["price"] <= last["price"])
            if more:
                zz[-1] = p
        else:
            zz.append(p)
    return zz


# --------------------------------------------------------------------------- #
# structure
# --------------------------------------------------------------------------- #
def structure(df: pd.DataFrame, k: int = 2) -> dict:
    """Close-confirmed BOS/CHoCH with the broken level and the impulse leg."""
    piv = _pivots(df, k)
    zz = _zigzag(piv)
    highs = [p for p in zz if p["kind"] == "H"]
    lows = [p for p in zz if p["kind"] == "L"]
    closes = df["close"].to_numpy()
    n = len(df)

    events: list[dict] = []
    trend = None
    hi_ptr = lo_ptr = 0
    active_h = active_l = None

    for j in range(n):
        while hi_ptr < len(highs) and highs[hi_ptr]["confirm"] <= j:
            active_h = highs[hi_ptr]
            hi_ptr += 1
        while lo_ptr < len(lows) and lows[lo_ptr]["confirm"] <= j:
            active_l = lows[lo_ptr]
            lo_ptr += 1

        if active_h is not None and closes[j] > active_h["price"]:
            kind = "CHoCH" if trend == "bear" else "BOS"
            events.append(dict(kind=kind, dir="bull", i=j, time=str(df["dt"].iloc[j]),
                               level=round(active_h["price"], 5),
                               swing_i=active_h["i"], close=float(closes[j])))
            trend = "bull"
            active_h = None
        if active_l is not None and closes[j] < active_l["price"]:
            kind = "CHoCH" if trend == "bull" else "BOS"
            events.append(dict(kind=kind, dir="bear", i=j, time=str(df["dt"].iloc[j]),
                               level=round(active_l["price"], 5),
                               swing_i=active_l["i"], close=float(closes[j])))
            trend = "bear"
            active_l = None

    last_close = float(closes[-1])
    live_break = None
    last_h = next((p for p in reversed(zz) if p["kind"] == "H"), None)
    last_l = next((p for p in reversed(zz) if p["kind"] == "L"), None)
    if last_h and last_close > last_h["price"]:
        live_break = dict(kind="break", dir="bull", level=round(last_h["price"], 5))
    elif last_l and last_close < last_l["price"]:
        live_break = dict(kind="break", dir="bear", level=round(last_l["price"], 5))

    bias = trend
    if bias is None and len(highs) >= 2 and len(lows) >= 2:
        hh = highs[-1]["price"] > highs[-2]["price"]
        hl = lows[-1]["price"] > lows[-2]["price"]
        lh = highs[-1]["price"] < highs[-2]["price"]
        ll = lows[-1]["price"] < lows[-2]["price"]
        bias = "bull" if hh and hl else "bear" if lh and ll else "range"

    return dict(bias=bias, events=events[-8:], zigzag=zz[-12:], live_break=live_break,
                last_swing_high=round(last_h["price"], 5) if last_h else None,
                last_swing_low=round(last_l["price"], 5) if last_l else None)


# --------------------------------------------------------------------------- #
# order blocks / FVG
# --------------------------------------------------------------------------- #
def order_blocks(df: pd.DataFrame, st: dict, max_zones: int = 8) -> list[dict]:
    """Last opposing candle before each structure break (mitigation tracked)."""
    o = df["open"].to_numpy(); h = df["high"].to_numpy()
    l = df["low"].to_numpy(); c = df["close"].to_numpy()
    n = len(df)
    zz = st["zigzag"]
    out: list[dict] = []

    for ev in st["events"]:
        j = ev["i"]
        if ev["dir"] == "bull":
            leg = [p for p in zz if p["kind"] == "L" and p["i"] < j]
            if not leg:
                continue
            start = leg[-1]["i"]
            rng = range(start + 1, j + 1)
            cand = [i for i in rng if c[i] < o[i]] or [min(rng, key=lambda i: l[i])]
            i = cand[-1]
            top, bot, side = float(h[i]), float(l[i]), "bull"
        else:
            leg = [p for p in zz if p["kind"] == "H" and p["i"] < j]
            if not leg:
                continue
            start = leg[-1]["i"]
            rng = range(start + 1, j + 1)
            cand = [i for i in rng if c[i] > o[i]] or [max(rng, key=lambda i: h[i])]
            i = cand[-1]
            top, bot, side = float(h[i]), float(l[i]), "bear"

        touch_i = None
        invalid = False
        for t in range(j + 1, n):
            if side == "bull":
                if h[t] >= bot and touch_i is None:
                    touch_i = t
                if c[t] < bot:
                    invalid = True
                    break
            else:
                if l[t] <= top and touch_i is None:
                    touch_i = t
                if c[t] > top:
                    invalid = True
                    break

        out.append(dict(side=side, i=i, time=str(df["dt"].iloc[i]), event_i=j,
                        event=ev["kind"], event_time=ev["time"],
                        top=round(top, 5), bottom=round(bot, 5),
                        mid=round((top + bot) / 2, 5),
                        status="invalidated" if invalid else ("mitigated" if touch_i is not None else "fresh"),
                        touch_time=str(df["dt"].iloc[touch_i]) if touch_i is not None else None))

    out.sort(key=lambda z: z["event_i"], reverse=True)
    keep: list[dict] = []
    for z in out:
        if any(k["side"] == z["side"] and abs(k["mid"] - z["mid"]) < (z["top"] - z["bottom"]) * 0.5
               for k in keep):
            continue
        keep.append(z)
        if len(keep) >= max_zones:
            break
    return keep


def fair_value_gaps(df: pd.DataFrame, a: float, max_zones: int = 8,
                    min_atr: float = 0.12) -> list[dict]:
    h = df["high"].to_numpy(); l = df["low"].to_numpy(); c = df["close"].to_numpy()
    n = len(df)
    out: list[dict] = []
    for i in range(2, n):
        bull = l[i] > h[i - 2] and c[i - 1] > h[i - 2]
        bear = h[i] < l[i - 2] and c[i - 1] < l[i - 2]
        if not (bull or bear):
            continue
        top = float(l[i]) if bull else float(l[i - 2])
        bot = float(h[i - 2]) if bull else float(h[i])
        size = top - bot
        if size < a * min_atr:
            continue
        filled = 0.0
        for t in range(i + 1, n):
            if bull:
                filled = max(filled, (top - min(l[t], top)) / size)
            else:
                filled = max(filled, (max(h[t], bot) - bot) / size)
        out.append(dict(side="bull" if bull else "bear", i=i, time=str(df["dt"].iloc[i]),
                        top=round(top, 5), bottom=round(bot, 5), mid=round((top + bot) / 2, 5),
                        size=round(size, 5), size_atr=round(size / a, 2) if a else None,
                        fill_pct=round(min(1.0, filled) * 100, 0),
                        status="filled" if filled >= 0.95 else ("partial" if filled > 0.05 else "open")))
    out = [z for z in out if z["status"] != "filled"]
    out.sort(key=lambda z: z["i"], reverse=True)
    return out[:max_zones]


# --------------------------------------------------------------------------- #
# liquidity
# --------------------------------------------------------------------------- #
def equal_levels(df: pd.DataFrame, st: dict, a: float, pip: float, tol_atr: float = 0.10) -> dict:
    tol = max(a * tol_atr, pip * 2)
    highs = [p for p in st["zigzag"] if p["kind"] == "H"]
    lows = [p for p in st["zigzag"] if p["kind"] == "L"]

    def cluster(points: list[dict], side: str) -> list[dict]:
        res: list[dict] = []
        used: set[int] = set()
        for idx, p in enumerate(points):
            if idx in used:
                continue
            group = [p] + [q for q in points[idx + 1:] if abs(q["price"] - p["price"]) <= tol]
            if len(group) >= 2:
                used.update(points.index(g) for g in group)
                level = max(g["price"] for g in group) if side == "EQH" else min(g["price"] for g in group)
                res.append(dict(kind=side, level=round(level, 5), touches=len(group),
                                first=str(df["dt"].iloc[group[0]["i"]]),
                                last=str(df["dt"].iloc[group[-1]["i"]])))
        return res

    return dict(eqh=cluster(highs, "EQH")[-4:], eql=cluster(lows, "EQL")[-4:])


def session_levels(d1: pd.DataFrame, h1: pd.DataFrame, closed_market: bool = True) -> dict:
    """PDH/PDL, weekly extremes and the Asia range, from broker daily bars."""
    d = d1.reset_index(drop=True)
    idx = -1 if closed_market else -2
    last, prev = d.iloc[idx], d.iloc[idx - 1]
    last_date = pd.Timestamp(last["dt"]).tz_convert("UTC").date()

    wk = d.iloc[max(0, len(d) - 5):]
    pwh, pwl = float(wk["high"].max()), float(wk["low"].min())

    utc = h1["dt"].dt.tz_convert("UTC")
    a = h1[(utc.dt.date == last_date) & (utc.dt.hour < 6)]
    asia = dict(high=round(float(a["high"].max()), 5), low=round(float(a["low"].min()), 5),
                bars=int(len(a))) if len(a) else None

    recent = [dict(date=str(pd.Timestamp(r.dt).tz_convert("UTC").date()),
                   high=round(float(r.high), 5), low=round(float(r.low), 5))
              for r in d.iloc[max(0, len(d) - 6):].itertuples()]

    return dict(pdh=round(float(last["high"]), 5), pdl=round(float(last["low"]), 5),
                prev_high=round(float(prev["high"]), 5), prev_low=round(float(prev["low"]), 5),
                pwh=round(pwh, 5), pwl=round(pwl, 5), asia=asia,
                last_session=str(last_date), recent_days=recent)


# --------------------------------------------------------------------------- #
# premium / discount
# --------------------------------------------------------------------------- #
def dealing_range(st: dict, price: float, swings: int = 6) -> dict:
    zz = st["zigzag"]
    if not zz:
        return {}
    highs = [p["price"] for p in zz if p["kind"] == "H"][-swings:]
    lows = [p["price"] for p in zz if p["kind"] == "L"][-swings:]
    if not highs or not lows:
        return {}
    hi, lo = max(highs), min(lows)
    if hi <= lo:
        return {}
    eq = (hi + lo) / 2
    pos = (price - lo) / (hi - lo)
    zone = "PREMIUM" if pos > 0.62 else "DISCOUNT" if pos < 0.38 else "EQUILIBRIUM"
    return dict(high=round(hi, 5), low=round(lo, 5), equilibrium=round(eq, 5),
                position=round(pos, 3), zone=zone,
                ote_buy=dict(from_=round(hi - (hi - lo) * 0.79, 5), to=round(hi - (hi - lo) * 0.62, 5)),
                ote_sell=dict(from_=round(lo + (hi - lo) * 0.62, 5), to=round(lo + (hi - lo) * 0.79, 5)))


# --------------------------------------------------------------------------- #
# zone map
# --------------------------------------------------------------------------- #
def zone_map(tfs: dict, price: float, pip: float) -> dict:
    """Collect live OB/FVG zones from H4/H1/M15 and split them by side of price."""
    zones: list[dict] = []
    for tf, weight in (("H4", 3), ("H1", 2), ("M15", 1)):
        t = tfs[tf]
        for z in t["order_blocks"]:
            if z["status"] == "invalidated":
                continue
            zones.append(dict(z, tf=tf, kind="OB", weight=weight))
        for z in t["fvgs"]:
            zones.append(dict(z, tf=tf, kind="FVG", weight=weight))
    for z in zones:
        z["dist_pips"] = round((z["mid"] - price) / pip, 1)
    above = sorted([z for z in zones if z["bottom"] >= price], key=lambda z: z["bottom"])
    below = sorted([z for z in zones if z["top"] <= price], key=lambda z: z["top"], reverse=True)
    return dict(all=zones, above=above, below=below)


def _cluster_zones(zones: list[dict], side: str, tol: float) -> list[dict]:
    """Group zones whose midpoints sit within `tol` (no chaining, no mega-bands)."""
    if not zones:
        return []
    zones = sorted(zones, key=lambda z: z["mid"])
    groups: list[list[dict]] = [[zones[0]]]
    anchor = zones[0]["mid"]
    for z in zones[1:]:
        if abs(z["mid"] - anchor) <= tol:
            groups[-1].append(z)
        else:
            groups.append([z])
            anchor = z["mid"]
    out = []
    for g in groups:
        top = max(x["top"] for x in g)
        bot = min(x["bottom"] for x in g)
        out.append(dict(side=side, top=round(top, 5), bottom=round(bot, 5),
                        mid=round((top + bot) / 2, 5),
                        kinds=sorted({x["kind"] for x in g}),
                        tfs=sorted({x["tf"] for x in g}, key=lambda t: TFS.index(t)),
                        status="fresh" if any(x["status"] == "fresh" for x in g) else "mitigated",
                        weight=sum(x["weight"] for x in g),
                        members=len(g)))
    out.sort(key=lambda z: z["bottom"] if side == "bear" else -z["top"])
    return out


# --------------------------------------------------------------------------- #
# entry plan
# --------------------------------------------------------------------------- #
def _rr(entry: float, sl: float, tp: float) -> float:
    risk = abs(entry - sl)
    return round(abs(tp - entry) / risk, 2) if risk > 0 else 0.0


def _nearest_below(levels: list[float], price: float) -> float | None:
    c = [x for x in levels if x and x < price]
    return max(c) if c else None


def _nearest_above(levels: list[float], price: float) -> float | None:
    c = [x for x in levels if x and x > price]
    return min(c) if c else None


def build_plan(sym: str, tfs: dict, liq: dict, price: float, pip: float, zmap: dict) -> dict:
    d1, h4, h1, m15 = tfs["D1"], tfs["H4"], tfs["H1"], tfs["M15"]
    a15 = m15["atr"]
    buf = max(a15 * 0.35, pip * 3)

    d_bias, h_bias = d1["bias"], h4["bias"]
    if d_bias == h_bias and d_bias in ("bull", "bear"):
        htf = d_bias
    elif d_bias in ("bull", "bear") and h_bias in ("bull", "bear"):
        htf = "range"          # D1/H4 conflict -> range, trade edges
    else:
        htf = d_bias if d_bias != "range" else h_bias

    above = _cluster_zones(zmap["above"], "bear", tol=pip * 2)
    below = _cluster_zones(zmap["below"], "bull", tol=pip * 2)

    scenarios: list[dict] = []
    h4_range = h4.get("range") or {}
    up = [liq.get("pdl"), liq.get("prev_low"), liq.get("pdh"), liq.get("prev_high"),
          liq.get("pwh"), h4_range.get("high"), h1["last_swing_high"], m15["last_swing_high"]]
    dn = [liq.get("pdh"), liq.get("prev_high"), liq.get("pdl"), liq.get("prev_low"),
          liq.get("pwl"), h4_range.get("low"), h1["last_swing_low"], m15["last_swing_low"]]

    def targets(levels, entry, above_side):
        pool = sorted({round(x, 5) for x in levels if x and ((x > entry) if above_side else (x < entry))},
                      reverse=not above_side)
        if not pool:
            return None, None
        tp1 = pool[0]
        min_gap = pip * 15
        tp2 = next((x for x in pool[1:] if abs(x - tp1) >= min_gap), None)
        return tp1, tp2

    def add_sell(band, name, trigger, counter=False):
        entry = band["mid"]
        sl = band["top"] + buf
        tp1, tp2 = targets(dn, entry, above_side=False)
        if tp1 is None:
            return
        scenarios.append(dict(
            name=name, side="SELL", mode="LIMIT",
            zone=dict(kind="+".join(band["kinds"]), tf="+".join(band["tfs"]),
                      top=band["top"], bottom=band["bottom"], status=band["status"]),
            entry=round(entry, 5), sl=round(sl, 5), tp1=round(tp1, 5),
            tp2=round(tp2, 5) if tp2 else None,
            rr_tp1=_rr(entry, sl, tp1), rr_tp2=_rr(entry, sl, tp2) if tp2 else None,
            risk_pips=round((sl - entry) / pip, 1), trigger=trigger,
            invalid=f"M15 close above {round(sl, 5)}",
            counter=counter, score=0))

    def add_buy(band, name, trigger, counter=False):
        entry = band["mid"]
        sl = band["bottom"] - buf
        tp1, tp2 = targets(up, entry, above_side=True)
        if tp1 is None:
            return
        scenarios.append(dict(
            name=name, side="BUY", mode="LIMIT",
            zone=dict(kind="+".join(band["kinds"]), tf="+".join(band["tfs"]),
                      top=band["top"], bottom=band["bottom"], status=band["status"]),
            entry=round(entry, 5), sl=round(sl, 5), tp1=round(tp1, 5),
            tp2=round(tp2, 5) if tp2 else None,
            rr_tp1=_rr(entry, sl, tp1), rr_tp2=_rr(entry, sl, tp2) if tp2 else None,
            risk_pips=round((entry - sl) / pip, 1), trigger=trigger,
            invalid=f"M15 close below {round(sl, 5)}",
            counter=counter, score=0))

    # 1) primary continuation: nearest premium band(s) in a bearish tape
    if htf == "bear":
        for band in above[:2]:
            add_sell(band, "Sell premium retest (trend continuation)",
                     "price taps the band, M15 bearish CHoCH, enter on the retest")
        if below:
            add_buy(below[0], "Counter-trend discount bounce (only with CHoCH)",
                    "M15 bullish CHoCH inside the band", counter=True)
    elif htf == "bull":
        for band in below[:2]:
            add_buy(band, "Buy discount retest (trend continuation)",
                    "price taps the band, M15 bullish CHoCH, enter on the retest")
        if above:
            add_sell(above[0], "Counter-trend premium fade (only with CHoCH)",
                     "M15 bearish CHoCH inside the band", counter=True)
    else:  # D1/H4 conflict -> range: both edges are valid, no trend continuation
        for band in above[:2]:
            add_sell(band, "Range high fade (premium edge)",
                     "sweep of the band + M15 bearish CHoCH")
        for band in below[:2]:
            add_buy(band, "Range low fade (discount edge)",
                    "sweep of the band + M15 bullish CHoCH")

    # 2) liquidity sweep reversal at the weekly extremes
    swing_buf = max(h1["atr"] * 0.8, pip * 8)
    if liq.get("pwl") and liq["pwl"] < price:
        band = dict(top=liq["pwl"], bottom=liq["pwl"] - swing_buf * 2, mid=liq["pwl"] - swing_buf,
                    kinds=["liquidity"], tfs=["D1"], status="pool")
        add_buy(band, "Weekly-low sweep reversal (SSL grab)",
                "wick below weekly low, M15 bullish CHoCH, enter on the retest", counter=True)
    if liq.get("pwh") and liq["pwh"] > price:
        band = dict(top=liq["pwh"] + swing_buf * 2, bottom=liq["pwh"], mid=liq["pwh"] + swing_buf,
                    kinds=["liquidity"], tfs=["D1"], status="pool")
        add_sell(band, "Weekly-high sweep reversal (BSL grab)",
                 "wick above weekly high, M15 bearish CHoCH, enter on the retest", counter=True)

    # 3) confluence score
    for s in scenarios:
        score = 0
        side = s["side"]
        if not s["counter"]:
            if (htf == "bear" and side == "SELL") or (htf == "bull" and side == "BUY"):
                score += 2
        if (h1["bias"] == "bear" and side == "SELL") or (h1["bias"] == "bull" and side == "BUY"):
            score += 1
        if s["zone"]["status"] == "fresh":
            score += 1
        if len(s["zone"]["kind"].split("+")) >= 2:
            score += 1
        if side == "SELL" and h4_range.get("zone") == "PREMIUM":
            score += 1
        if side == "BUY" and h4_range.get("zone") == "DISCOUNT":
            score += 1
        if s["rr_tp1"] and s["rr_tp1"] >= 2:
            score += 1
        s["score"] = score

    scenarios.sort(key=lambda s: (s["score"], -abs(s["entry"] - price) / pip, s["rr_tp1"] or 0), reverse=True)

    balance = io.account()["balance"]
    for s in scenarios:
        lot, risk_usd = io.lot_for_risk(sym, s["entry"], s["sl"], balance)
        s["lot"] = lot
        s["risk_usd"] = risk_usd

    return dict(htf_bias={"bear": "BEARISH", "bull": "BULLISH"}.get(htf, "RANGING"),
                intraday_bias={"bear": "BEARISH", "bull": "BULLISH"}.get(h1["bias"], "RANGING"),
                scenarios=scenarios,
                notes=["Entries are plans for the next session; wait for the M15 trigger.",
                       "Never enter against an unmitigated H4 OB without a CHoCH.",
                       "Weekend gap risk: Monday open can jump a level - use limits, not market orders.",
                       "If the M15 trigger does not print, there is no trade."])


# --------------------------------------------------------------------------- #
# analysis
# --------------------------------------------------------------------------- #
def analyze(symbol: str = "EURUSD", tfs: dict | None = None, bars: int | None = None) -> dict:
    import MetaTrader5 as mt5
    tfs = tfs or DEFAULT_TFS
    sym = symbol
    if not mt5.initialize():
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    if mt5.symbol_info(sym) is None:
        raise SystemExit(f"symbol {sym} not found on this account")
    mt5.symbol_select(sym, True)

    pip = pip_size(sym)
    out_tf: dict[str, dict] = {}
    frames: dict[str, pd.DataFrame] = {}
    for tf, (count, k) in tfs.items():
        df = io.rates(sym, tf, count)
        frames[tf] = df
        a = atr(df)
        st = structure(df, k)
        out_tf[tf] = dict(bars=len(df), last_bar=str(df["dt"].iloc[-1]),
                          close=round(float(df["close"].iloc[-1]), 5),
                          atr=round(a, 5), atr_pips=round(a / pip, 1),
                          bias=st["bias"], events=st["events"], live_break=st["live_break"],
                          last_swing_high=st["last_swing_high"], last_swing_low=st["last_swing_low"],
                          order_blocks=order_blocks(df, st),
                          fvgs=fair_value_gaps(df, a),
                          range=dealing_range(st, float(df["close"].iloc[-1])),
                          liquidity=equal_levels(df, st, a, pip))

    tick = io.symbol_info_tick_price(sym)
    price = float(tick["bid"] or out_tf["H1"]["close"])
    now_utc = pd.Timestamp.now(tz="UTC")
    tick_ts = pd.Timestamp(int(tick["time"] or 0), unit="s", tz="UTC")
    closed = (now_utc - tick_ts) > pd.Timedelta(minutes=10)
    liq = session_levels(frames["D1"], frames["H1"], closed_market=closed)
    spec = io.symbol_spec(sym)
    zmap = zone_map(out_tf, price, pip)
    plan = build_plan(sym, out_tf, liq, price, pip, zmap)

    return dict(symbol=sym, generated=datetime.now(C.TZ).strftime("%Y-%m-%d %H:%M %Z"),
                market_closed=bool(closed),
                price=dict(bid=tick["bid"], ask=tick["ask"],
                           spread_pips=round((float(tick["ask"] or 0) - float(tick["bid"] or 0)) / pip, 2)),
                spec=dict(digits=spec["digits"], pip=pip, min_lot=spec["min_lot"]),
                mtf={tf: out_tf[tf]["bias"] for tf in out_tf},
                liquidity=liq,
                key_levels=dict(above=[dict(top=z["top"], bottom=z["bottom"], kinds=z["kinds"],
                                            tfs=z["tfs"], status=z["status"]) for z in
                                       _cluster_zones(zmap["above"], "bear", pip * 2)],
                                below=[dict(top=z["top"], bottom=z["bottom"], kinds=z["kinds"],
                                            tfs=z["tfs"], status=z["status"]) for z in
                                       _cluster_zones(zmap["below"], "bull", pip * 2)]),
                timeframes=out_tf, plan=plan)
