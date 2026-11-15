# -*- coding: utf-8 -*-
"""Build an idea from history and print the dry-run order request (no orders sent)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
from trader import mt5_io as io, engine as E

symbol = io.connect()
a = io.account()
from trader import config as C
C.ALLOWED_LOGINS = [a["login"]]   # dry-run only
m5 = io.rates(symbol, "M5", 3500)
boxes = E.asia_boxes(m5)
sweeps = E.detect_sweeps(m5, boxes[-10:] if boxes else [])
sw = sweeps[-1]
tick = io.symbol_info_tick_price(symbol)
price = tick["bid"] or float(m5["close"].iloc[-1])
idea = E.build_idea(m5, sw, a["balance"], symbol, price, tick["ask"] or price)
print(json.dumps({"idea": idea, "bid": tick["bid"], "ask": tick["ask"]}, default=str))
if idea:
    if idea["mode"] == "MARKET":
        res = io.place_market(symbol, idea["side"], idea["lot"], idea["sl"], idea["tp"], dry_run=True)
    else:
        res = io.place_pending(symbol, idea["side"], idea["entry"], idea["sl"], idea["tp"], idea["lot"], dry_run=True)
    print(json.dumps({"dry_run_order": res}, default=str, indent=1))
io.shutdown()