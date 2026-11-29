# -*- coding: utf-8 -*-
"""BTCUSDm watcher for PAPER TRADE #1: edge-triggered SL/TP notifications. No orders."""
import time
from datetime import datetime, timedelta, timezone

import MetaTrader5 as mt5

SYM = "BTCUSDm"
TZ = timezone(timedelta(hours=5))
SL, BE, TP1, TP2 = 59238.0, 59335.0, 59480.0, 59605.0
SPREAD_MAX = 8.0
POLL = 10

hit = dict(sl=False, tp1=False, tp2=False, be=False)


def stamp():
    return datetime.now(TZ).strftime("%m-%d %H:%M:%S")


def main():
    if not mt5.initialize():
        print("WATCHER init failed: %s" % (mt5.last_error(),))
        return
    mt5.symbol_select(SYM, True)
    print("WATCHER (trade #1) %s | LONG entry 59335 sl %.0f tp1 %.0f tp2 %.0f"
          % (stamp(), SL, TP1, TP2))
    while True:
        t = mt5.symbol_info_tick(SYM)
        if not t:
            mt5.shutdown()
            time.sleep(5)
            if not mt5.initialize():
                time.sleep(10)
                continue
            mt5.symbol_select(SYM, True)
            continue
        bid, spread = t.bid, t.ask - t.bid
        out = []
        if bid <= SL and not hit["sl"]:
            hit["sl"] = True
            out.append("EXIT SL: bid %.2f <= %.0f (paper trade closed)" % (bid, SL))
        if bid >= TP2 and not hit["tp2"]:
            hit["tp2"] = True
            out.append("TP2 HIT: bid %.2f >= %.0f (runner closed)" % (bid, TP2))
        elif bid >= TP1 and not hit["tp1"]:
            hit["tp1"] = True
            out.append("TP1 HIT: bid %.2f >= %.0f (close 60%%, SL -> breakeven 59335, spread %.2f)"
                       % (bid, TP1, spread))
        if hit["tp1"] and bid <= BE and not hit["be"] and not hit["sl"]:
            hit["be"] = True
            out.append("BE HIT: bid %.2f <= 59335 after TP1 (runner flat)" % bid)
        if spread > SPREAD_MAX and not out:
            pass
        for m in out:
            print("%s | %s" % (stamp(), m), flush=True)
        time.sleep(POLL)


if __name__ == "__main__":
    main()