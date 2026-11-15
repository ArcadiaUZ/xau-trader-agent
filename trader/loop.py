# -*- coding: utf-8 -*-
"""Bir tick: cycle -> qaror -> ijro -> journal -> keyingi uyg'onish vaqti.
Qollanish: python -m trader.loop [--live] [--no-render]
"""
import argparse, json, os, datetime
from . import config as C
from . import mt5_io as io
from . import cycle as CY
from . import auto as A
from . import journal as J

def _now():
    return datetime.datetime.now(C.TZ)

def next_weekday_open(now):
    d = now
    while d.weekday() >= 5:
        d = d + datetime.timedelta(days=1)
    cand = d.replace(hour=10, minute=50, second=0, microsecond=0)
    if cand <= now:
        d = d + datetime.timedelta(days=1)
        while d.weekday() >= 5:
            d = d + datetime.timedelta(days=1)
        cand = d.replace(hour=10, minute=50, second=0, microsecond=0)
    return cand

def next_wake(cyc, dec):
    now = _now()
    win = cyc.get("window") or {}
    state = win.get("state")
    if state in ("MARKET_CLOSED", "FLAT_ONLY"):
        t = next_weekday_open(now)
        return dict(at=t.strftime("%Y-%m-%dT%H:%M"), minutes=int((t - now).total_seconds() // 60),
                    reason="bozor yopiq / flat - keyingi savdo kuni 10:50")
    if state == "PRE_ASIA":
        t = now.replace(hour=10, minute=50, second=0, microsecond=0)
        if t <= now:
            t = now + datetime.timedelta(minutes=15)
        return dict(at=t.strftime("%Y-%m-%dT%H:%M"), minutes=int((t - now).total_seconds() // 60),
                    reason="Asia sessiyasi - 10:50 tayyorgarlik (entry 11:00 dan boshlanadi)")
    mtf = cyc.get("mtf") or {}
    m15 = mtf.get("M15") or {}
    price = m15.get("close")
    atr = m15.get("atr") or 0.0
    tg = []
    idea = cyc.get("idea")
    if idea:
        tg.append(("idea_entry", idea.get("entry")))
        tg.append(("sl", idea.get("sl")))
    box = (cyc.get("asia_boxes_last") or [])
    if box:
        tg.append(("asia_hi", box[-1].get("hi")))
        tg.append(("asia_lo", box[-1].get("lo")))
    for z in cyc.get("zone_edges") or []:
        if z.get("tf") in ("H4", "H3", "H2", "H1"):
            tg.append(("zone_top_" + str(z.get("tf")), z.get("top")))
            tg.append(("zone_bot_" + str(z.get("tf")), z.get("bottom")))
    near = None
    if price and tg:
        for name, p in tg:
            try:
                d = abs(float(price) - float(p))
            except (TypeError, ValueError):
                continue
            if near is None or d < near[1]:
                near = (name, d)
    minutes = C.TIMER_DEFAULT_MINUTES
    reason = "standart %s daq" % C.TIMER_DEFAULT_MINUTES
    if cyc.get("open_positions"):
        minutes, reason = 15, "ochiq pozitsiya - boshqarish"
    elif near is not None and atr:
        r = near[1] / float(atr)
        if r <= 0.35:
            minutes, reason = 5, "narx %s ga juda yaqin (%.2f ATR)" % (near[0], r)
        elif r <= 0.85:
            minutes, reason = 15, "narx %s yaqin (%.2f ATR)" % (near[0], r)
        else:
            minutes, reason = 30, "narx uzoq (%.2f ATR)" % r
    minutes = int(max(C.TIMER_MIN_MINUTES, min(C.TIMER_MAX_MINUTES, minutes)))
    at = now + datetime.timedelta(minutes=minutes)
    hf = now.replace(hour=C.HARD_FLAT[0], minute=C.HARD_FLAT[1], second=0, microsecond=0)
    if now < hf < at:
        at = hf
        minutes = int(round((hf - now).total_seconds() / 60.0))
        reason = reason + " -> 20:45 flat oldidan"
    return dict(at=at.strftime("%Y-%m-%dT%H:%M"), minutes=minutes, reason=reason,
                nearest=(near[0] if near else None),
                nearest_dist=(round(near[1], 2) if near else None))

def tick(live=None, render=True, quiet=True):
    a = CY.build_args(no_render=not render, execute=False)
    cyc = CY.run(a, quiet=quiet)
    st = A.load_state()
    if live is None:
        live = bool(st.get("live", False))
    live = bool(live)
    dec = A.decide(cyc, st)
    ex = None
    if dec["action"] in ("TRADE", "CLOSE_ALL"):
        sym = io.connect()
        try:
            ex = A.execute(dec, cyc, live=live)
        finally:
            io.shutdown()
    A.update_state(st, cyc, dec, ex)
    nw = next_wake(cyc, dec)
    st.setdefault("loop", {})
    st["loop"]["next_wake"] = nw["at"]
    st["loop"]["next_wake_reason"] = nw["reason"]
    st["loop"]["live"] = live
    A.save_state(st)
    try:
        J.log_cycle(cyc, dec, ex)
    except Exception:
        pass
    out = dict(tick=_now().strftime("%Y-%m-%d %H:%M:%S"), symbol=cyc.get("symbol"),
               window=cyc.get("window"), account=cyc.get("account"), risk=cyc.get("risk"),
               idea=cyc.get("idea"), checks=cyc.get("checks"), warnings=cyc.get("warnings"),
               decision=dec, execution=ex, next_wake=nw, shots=cyc.get("shots"),
               data_through=cyc.get("data_through"), live=live)
    p = os.path.join(C.SHOTS_DIR, "loop-last.json")
    os.makedirs(C.SHOTS_DIR, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="haqiqiy demo order (default: dry-run)")
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args()
    r = tick(live=(True if args.live else False), render=not args.no_render)
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))

if __name__ == "__main__":
    main()
