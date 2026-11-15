# -*- coding: utf-8 -*-
"""MODULE 2 porti: FU / SFU / AFU zonalari (ko'p timeframe stack, Pine'ga mos)."""
import numpy as np, pandas as pd
from . import config as C
from . import mt5_io as io

TICK = 0.001
ZONE_TFS = [("M1", "M1", 2000), ("M5", "M5", 2000), ("M15", "M15", 800), ("M30", "M30", 600),
            ("H1", "H1", 600), ("H2", "H1", 600), ("H3", "H1", 600), ("H4", "H4", 500), ("M45", "M5", 1500)]
LABEL = {"M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "1H", "H2": "2H", "H3": "3H", "H4": "H4", "M45": "45m"}
CODE_TXT = {1: "FU", 2: "SFU", 3: "AFU", -1: "FU", -2: "SFU", -3: "AFU"}
CODE_COL = {1: "#4c6ef5", 2: "#fa5252", 3: "#f1c415", -1: "#4c6ef5", -2: "#fa5252", -3: "#f1c415"}

def resample(df, rule):
    g = df.set_index("dt").resample(rule, label="left", closed="left").agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"),
        close=("close", "last"), tick_volume=("tick_volume", "sum")).dropna().reset_index()
    return g

def zone_events(df, afu_body_max=0.30, afu_wick_mult=1.5):
    o = df["open"].values; h = df["high"].values; l = df["low"].values; c = df["close"].values
    out = []
    for i in range(1, len(df)):
        po, ph, pl, pc = o[i-1], h[i-1], l[i-1], c[i-1]
        base_bull = l[i] < pl and h[i] > ph and c[i] > o[i]
        base_bear = h[i] > ph and l[i] < pl and c[i] < o[i]
        sfu_bull = l[i] < pl and c[i] > ph
        sfu_bear = h[i] > ph and c[i] < pl
        rng = max(h[i] - l[i], TICK)
        body = abs(c[i] - o[i]); bp = body / rng
        lw = min(o[i], c[i]) - l[i]; uw = h[i] - max(o[i], c[i])
        afu_bull = base_bull and not sfu_bull and bp <= afu_body_max and lw >= body * afu_wick_mult and lw > uw
        afu_bear = base_bear and not sfu_bear and bp <= afu_body_max and uw >= body * afu_wick_mult and uw > lw
        bull = 2 if sfu_bull else (3 if afu_bull else (1 if (base_bull and not sfu_bull and not afu_bull) else 0))
        bear = -2 if sfu_bear else (-3 if afu_bear else (-1 if (base_bear and not sfu_bear and not afu_bear) else 0))
        if bull:
            out.append(dict(i=i, time=df["dt"].iloc[i], code=bull, side="bull",
                            top=float(min(o[i], c[i])), bottom=float(l[i])))
        if bear:
            out.append(dict(i=i, time=df["dt"].iloc[i], code=bear, side="bear",
                            top=float(h[i]), bottom=float(max(o[i], c[i]))))
    return out

def _broken(df, ev, side):
    """Pine f_zonePack: bull zona body-low pastga tushsa buziladi, bear zona body-high tepaga."""
    o = df["open"].values; c = df["close"].values
    body_lo = np.minimum(o, c); body_hi = np.maximum(o, c)
    i = ev["i"]
    if i + 1 >= len(df):
        return False
    if side == "bull":
        return bool(body_lo[i+1:].min() < ev["bottom"])
    return bool(body_hi[i+1:].max() > ev["top"])

def tf_state(df, tf_label, keep=40):
    ev = zone_events(df)
    if not ev:
        return dict(tf=tf_label, active=dict(bull=None, bear=None), zones=[])
    bull = [e for e in ev if e["side"] == "bull"]
    bear = [e for e in ev if e["side"] == "bear"]
    act_b = bull[-1] if bull else None
    act_s = bear[-1] if bear else None
    if act_b and _broken(df, act_b, "bull"):
        act_b = None
    if act_s and _broken(df, act_s, "bear"):
        act_s = None
    h = df["high"].values; l = df["low"].values
    zones = []
    for e in ev[-keep:]:
        z = dict(time=str(e["time"]), top=e["top"], bottom=e["bottom"], code=e["code"],
                 tf=tf_label, active=False)
        if act_b and e["i"] == act_b["i"] and e["side"] == "bull":
            z["active"] = True
        if act_s and e["i"] == act_s["i"] and e["side"] == "bear":
            z["active"] = True
        # Pine: box right = birth + zoneExtendBars(20) chart-bar.
        # Qo'shimcha: narx zonaga birinchi marta tegsa -> o'sha joyda to'xtaydi (mitigation).
        i = e["i"]; touch = None
        for j in range(i + 1, min(len(df), i + 60)):
            if h[j] >= e["bottom"] and l[j] <= e["top"]:
                touch = j
                break
        right_i = (i + 20) if touch is None else min(i + 20, touch)
        right_i = min(max(i + 2, right_i), len(df) - 1)
        z["right_time"] = str(df["dt"].iloc[right_i])
        z["len_bars"] = int(right_i - i)
        zones.append(z)
    return dict(tf=tf_label, active=dict(bull=dict(time=str(act_b["time"]), top=act_b["top"], bottom=act_b["bottom"], code=act_b["code"]) if act_b else None,
                                         bear=dict(time=str(act_s["time"]), top=act_s["top"], bottom=act_s["bottom"], code=act_s["code"]) if act_s else None),
                zones=zones)

def stack(symbol, keep=12):
    out = {}
    cache = {}
    for tf, src, count in ZONE_TFS:
        if src not in cache:
            cache[src] = io.rates(symbol, src, count)
        df = cache[src]
        if tf == "H2":
            df = resample(df, "120min")
        elif tf == "H3":
            df = resample(df, "180min")
        elif tf == "M45":
            df = resample(df, "45min")
        out[tf] = tf_state(df, LABEL[tf], keep=keep)
    return out
