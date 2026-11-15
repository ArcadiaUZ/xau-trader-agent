# -*- coding: utf-8 -*-
"""Decision / execution path test - runs with the market closed, sends no orders."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
from trader import auto as A, loop as L, mt5_io as io

IDEA = dict(side="BUY", mode="LIMIT", entry=3883.06, sl=3872.38, tp=3936.50, lot=0.02,
            risk_usd=21.38, sweep_time="2026-11-13 18:50:00+05:00", rr_planned=5.0)

def cyc(state="ENTRY_ALLOWED", pos=None, pend=None, idea=IDEA, checks=None, pnl=0.0):
    return dict(symbol="XAUUSDm",
                window=dict(state=state, market_open=state != "MARKET_CLOSED"),
                risk=dict(guards=dict(daily_pnl=pnl, daily_limit_usd=100.0, max_limit_usd=200.0,
                                       broken_daily=pnl <= -100.0),
                          trades_left=5, trades_used=0),
                open_positions=pos or [], pending=pend or [], idea=idea,
                checks=checks if checks is not None else [dict(name="all", ok=True, detail="ok")],
                mtf=dict(M15=dict(close=3880.0, atr=8.0)), asia_boxes_last=[], zone_edges=[])

def main():
    ok = True
    d = A.decide(cyc(), {"loop": {}})
    print("1) trade:", d["action"]); ok = ok and d["action"] == "TRADE"
    sym = io.connect()
    from trader import config as C
    C.ALLOWED_LOGINS = [io.account()["login"]]   # dry-run only: allow this demo account
    try:
        ex = A.execute(d, cyc(), live=False)
        print("2) dry-run exec:", ex.get("ok"), ex.get("note")); ok = ok and ex.get("ok")
        d2 = A.decide(cyc(pos=[dict(ticket=1)]), {"loop": {}})
        print("3) position open:", d2["action"]); ok = ok and d2["action"] == "MANAGE"
        d3 = A.decide(cyc(pnl=-120.0, pos=[dict(ticket=1)]), {"loop": {}})
        print("4) daily loss:", d3["action"]); ok = ok and d3["action"] == "CLOSE_ALL"
        d4 = A.decide(cyc(checks=[dict(name="spread_ok", ok=False, detail="spread $2")]), {"loop": {}})
        print("5) failed check:", d4["action"]); ok = ok and d4["action"] == "BLOCK"
        d5 = A.decide(cyc(), {"loop": dict(traded_sweeps=[IDEA["sweep_time"]])})
        print("6) duplicate sweep:", d5["action"]); ok = ok and d5["action"] == "NONE"
        d6 = A.decide(cyc(state="FLAT_ONLY", pos=[dict(ticket=1)]), {"loop": {}})
        print("7) hard flat:", d6["action"]); ok = ok and d6["action"] == "CLOSE_ALL"
        nw = L.next_wake(cyc(), {"action": "TRADE"})
        print("8) next wake:", nw); ok = ok and 5 <= nw["minutes"] <= 1440
    finally:
        io.shutdown()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())