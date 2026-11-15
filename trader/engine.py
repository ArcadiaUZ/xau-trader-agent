# -*- coding: utf-8 -*-
"""Asia Sweep + FU/FVG + CVD engine (Pine -> Python port v2, aniqroq state machine)."""
import numpy as np, pandas as pd
from . import config as C
from . import mt5_io as io
from . import zones as Z

PIP = C.PIP
EXT = (11 * 60, 21 * 60)                  # postAsian 11:00-21:00
KZ = ((11 * 60 + 30, 14 * 60), (16 * 60 + 30, 19 * 60))   # London / NY killzone

def in_kz(m):
    return any(s <= m < e for s, e in KZ)

def session_mask(df, start, end):
    s = start[0] * 60 + start[1]; e = end[0] * 60 + end[1]
    m = df["min"].values
    return (m >= s) & (m < e) if e > s else ((m >= s) | (m < e))

def asia_boxes(df, start=(5, 0), end=(11, 0), min_bars=6):
    out = []
    for d, g in df.groupby("date", sort=True):
        a = g[session_mask(g, start, end)]
        if len(a) >= min_bars:
            hi = float(a["high"].max()); lo = float(a["low"].min())
            out.append(dict(date=str(d), i0=int(a.index[0]), i1=int(a.index[-1]), hi=hi, lo=lo,
                            range_pips=round((hi - lo) / PIP, 1),
                            status="PRIME" if (hi - lo) / PIP <= C.MAX_ASIA_PIPS else "TOO_WIDE"))
    return out

# ---------- sweep state machine (Pine: STRICT 1-2 CANDLE SWEEP) ----------
def day_sweeps(df, box):
    day = box["date"]; hi = box["hi"]; lo = box["lo"]
    g = df[(df["date"].astype(str) == day) & (df["min"] >= EXT[0]) & (df["min"] < EXT[1])]
    ev = []
    hs = hb = ls = lb = False
    hmax = lmin = None
    hcnt = lcnt = 0
    prev_h = prev_l = None
    for i, r in g.iterrows():
        o, c, h, l = float(r["open"]), float(r["close"]), float(r["high"]), float(r["low"])
        rng = max(h - l, 1e-9)
        uw = h - max(o, c); lw = min(o, c) - l
        kz = in_kz(int(r["min"]))
        ph_out, pl_out = hcnt, lcnt
        can_h, can_l = (not hs and not hb), (not ls and not lb)

        v1h = can_h and kz and ph_out == 0 and (h - hi) >= C.MIN_SWEEP_PIPS * PIP and c < hi and (c < o or uw / rng >= C.MIN_WICK_RATIO)
        v2h = can_h and kz and ph_out == 1 and c < hi
        v1l = can_l and kz and pl_out == 0 and (lo - l) >= C.MIN_SWEEP_PIPS * PIP and c > lo and (c > o or lw / rng >= C.MIN_WICK_RATIO)
        v2l = can_l and kz and pl_out == 1 and c > lo

        if v1h:
            hmax = h
        elif v2h:
            hmax = max(prev_h if prev_h is not None else h, h)
        elif can_h and ph_out == 0 and h > hi:
            hmax = h
        if v1l:
            lmin = l
        elif v2l:
            lmin = min(prev_l if prev_l is not None else l, l)
        elif can_l and pl_out == 0 and l < lo:
            lmin = l

        if v1h or v2h:
            hs = True
            ev.append(dict(kind="BSL", side="SELL", i=int(i), time=str(r["dt"]),
                           level=round(hi, 3), extreme=round(float(hmax), 3),
                           close=round(c, 3), wick=round(uw / rng, 2),
                           sweep_type="2-Bar" if v2h else "1-Bar",
                           sweep_pips=round((float(hmax) - hi) / PIP, 1),
                           sl_pips=round((float(hmax) - c) / PIP, 1),
                           box_date=day, box_range_pips=box["range_pips"], box_status=box["status"]))
        if v1l or v2l:
            ls = True
            ev.append(dict(kind="SSL", side="BUY", i=int(i), time=str(r["dt"]),
                           level=round(lo, 3), extreme=round(float(lmin), 3),
                           close=round(c, 3), wick=round(lw / rng, 2),
                           sweep_type="2-Bar" if v2l else "1-Bar",
                           sweep_pips=round((lo - float(lmin)) / PIP, 1),
                           sl_pips=round((c - float(lmin)) / PIP, 1),
                           box_date=day, box_range_pips=box["range_pips"], box_status=box["status"]))

        hcnt = (ph_out + 1) if c >= hi else 0
        lcnt = (pl_out + 1) if c <= lo else 0
        if can_h and hcnt >= 2:
            hb = True
        if hs and not hb and hmax is not None and c > hmax:
            hb = True
        if can_l and lcnt >= 2:
            lb = True
        if ls and not lb and lmin is not None and c < lmin:
            lb = True
        prev_h, prev_l = h, l
    return ev

def detect_sweeps(df, boxes):
    out = []
    for b in boxes:
        out.extend(day_sweeps(df, b))
    return out

# ---------- post-sweep FVG (Pine 5-qism) ----------
def post_sweep_fvg(df, sweep, look=80):
    side = sweep["side"]
    start = sweep["i"]
    for j in range(start, min(len(df) - 1, start + look)):
        if int(df.loc[j, "min"]) >= EXT[1] or not in_kz(int(df.loc[j, "min"])):
            continue
        if side == "BUY" and float(df.loc[j, "low"]) > float(df.loc[j - 2, "high"]) \
                and float(df.loc[j - 1, "close"]) > float(df.loc[j - 2, "high"]):
            top = float(df.loc[j, "low"]); bot = float(df.loc[j - 2, "high"])
            body = abs(float(df.loc[j, "close"]) - float(df.loc[j, "open"]))
            rng = max(float(df.loc[j, "high"]) - float(df.loc[j, "low"]), 1e-9)
            return dict(kind="bull", top=round(top, 3), bottom=round(bot, 3), i=int(j),
                        time=str(df.loc[j, "dt"]), size=round(top - bot, 3),
                        body_pct=round(body / rng, 2), cls="SFU" if body / rng > 0.6 else "AFU")
        if side == "SELL" and float(df.loc[j, "high"]) < float(df.loc[j - 2, "low"]) \
                and float(df.loc[j - 1, "close"]) < float(df.loc[j - 2, "low"]):
            top = float(df.loc[j - 2, "low"]); bot = float(df.loc[j, "high"])
            body = abs(float(df.loc[j, "close"]) - float(df.loc[j, "open"]))
            rng = max(float(df.loc[j, "high"]) - float(df.loc[j, "low"]), 1e-9)
            return dict(kind="bear", top=round(top, 3), bottom=round(bot, 3), i=int(j),
                        time=str(df.loc[j, "dt"]), size=round(top - bot, 3),
                        body_pct=round(body / rng, 2), cls="SFU" if body / rng > 0.6 else "AFU")
    return None

# ---------- structure / bias / atr / cvd ----------
def pivots(df, k=2):
    h = df["high"].values; l = df["low"].values
    hs, ls = [], []
    for i in range(k, len(df) - k):
        if h[i] == max(h[i-k:i+k+1]):
            hs.append((i, float(h[i])))
        if l[i] == min(l[i-k:i+k+1]):
            ls.append((i, float(l[i])))
    return hs, ls

def bias(df, k=2):
    hs, ls = pivots(df, k)
    if len(hs) < 2 or len(ls) < 2:
        return dict(bias="NEUTRAL", last_high=None, last_low=None)
    hh = hs[-1][1] > hs[-2][1]; hl = ls[-1][1] > ls[-2][1]
    lh = hs[-1][1] < hs[-2][1]; ll = ls[-1][1] < ls[-2][1]
    b = "BULLISH" if (hh and hl) else "BEARISH" if (lh and ll) else "RANGING"
    return dict(bias=b, last_high=hs[-1][1], last_low=ls[-1][1],
                prev_high=hs[-2][1], prev_low=ls[-2][1])

def atr(df, n=14):
    if len(df) < n + 1:
        return None
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return round(float(tr.rolling(n).mean().iloc[-1]), 3)

def cvd_series(df):
    rng = (df["high"] - df["low"]).replace(0, np.nan)
    ratio = ((df["close"] - df["open"]) / rng).fillna(0.0)
    return (df["tick_volume"].astype(float) * ratio).cumsum()

def cvd_divergence(df, k=2):
    c = cvd_series(df)
    hs, ls = pivots(df, k)
    if len(ls) >= 2:
        p1, p2 = ls[-2][0], ls[-1][0]
        if df.loc[p2, "low"] < df.loc[p1, "low"] and c.iloc[p2] > c.iloc[p1]:
            return dict(kind="bullish", at="lows")
    if len(hs) >= 2:
        p1, p2 = hs[-2][0], hs[-1][0]
        if df.loc[p2, "high"] > df.loc[p1, "high"] and c.iloc[p2] < c.iloc[p1]:
            return dict(kind="bearish", at="highs")
    return dict(kind="none")

# ---------- idea ----------
def build_idea(df, sweep, balance, symbol, bid, ask):
    side = sweep["side"]
    fvg = post_sweep_fvg(df, sweep)
    extreme = float(sweep["extreme"])
    buf = 0.15
    if side == "BUY":
        sl = round(extreme - buf, 3)
        if fvg and fvg["bottom"] < bid:
            entry = round((fvg["top"] + fvg["bottom"]) / 2.0, 3)
            mode = "LIMIT"
        else:
            entry = round(ask, 3); mode = "MARKET"
        risk = round(entry - sl, 3)
        tp = round(entry + C.RR * risk, 3)
    else:
        sl = round(extreme + buf, 3)
        if fvg and fvg["top"] > ask:
            entry = round((fvg["top"] + fvg["bottom"]) / 2.0, 3)
            mode = "LIMIT"
        else:
            entry = round(bid, 3); mode = "MARKET"
        risk = round(sl - entry, 3)
        tp = round(entry - C.RR * risk, 3)
    lot, risk_usd = io.lot_for_risk(symbol, entry, sl, balance)
    return dict(side=side, kind=sweep["kind"], sweep_type=sweep.get("sweep_type"),
                sweep_time=sweep["time"], sweep_level=sweep["level"], sweep_extreme=sweep["extreme"],
                sweep_pips=sweep["sweep_pips"], wick=sweep["wick"], fvg=fvg, mode=mode,
                entry=entry, sl=sl, tp=tp, risk_price=risk, lot=lot, risk_usd=risk_usd,
                rr_planned=round(abs(tp - entry) / max(risk, 1e-9), 2))

def mtf_summary(symbol, tfs=("H4", "M15", "M5", "M1")):
    out = {}
    for tf in tfs:
        df = io.rates(symbol, tf, 600)
        b = bias(df, 2)
        out[tf] = dict(bars=len(df), last_bar=str(df["dt"].iloc[-1]), close=float(df["close"].iloc[-1]),
                       bias=b["bias"], last_high=b["last_high"], last_low=b["last_low"],
                       atr=atr(df), cvd_div=cvd_divergence(df)["kind"])
    return out

def analysis(symbol, lookback_days=10):
    a = io.account()
    m5 = io.rates(symbol, "M5", 3500)
    boxes = asia_boxes(m5)
    sweeps = detect_sweeps(m5, boxes[-lookback_days:] if boxes else [])
    latest = sweeps[-1] if sweeps else None
    today = pd.Timestamp.now(tz=C.TZ).strftime("%Y-%m-%d")
    fresh = bool(latest) and str(latest.get("time"))[:10] == today
    if latest is not None:
        latest = dict(latest, stale=not fresh, sweep_date=str(latest.get("time"))[:10])
    si = io.symbol_info_tick_price(symbol) if hasattr(io, "symbol_info_tick_price") else dict(bid=None, ask=None)
    bid = si.get("bid") or float(m5["close"].iloc[-1])
    ask = si.get("ask") or bid
    # Savdo faqat BUGUNGI sweep asosida: eski (kechagi) sweep -> idea yo'q
    idea = build_idea(m5, latest, a["balance"], symbol, bid, ask) if (latest and fresh) else None
    return dict(account=a, symbol_spec=io.symbol_spec(symbol), spread_usd=io.spread_usd(symbol),
                zones=Z.stack(symbol), mtf=mtf_summary(symbol), asia_boxes_last=boxes[-4:] if boxes else [],
                sweeps_last=len(sweeps), latest_sweep=latest, sweeps_tail=sweeps[-4:],
                idea=idea, cvd=cvd_divergence(m5), data_through=str(m5["dt"].iloc[-1]),
                bid=bid, ask=ask)
