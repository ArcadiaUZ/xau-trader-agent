# -*- coding: utf-8 -*-
"""Overnight paper scalper supervisor for BTCUSDm.

Demo feed only - no orders are ever sent. Manages:
  * PAPER TRADE #1 (already open in the journal)
  * pre-defined two-limit zones (entry policy v2), armed after #1 closes
  * caps: 3 new trades, -$100 session stop, entry cutoff 23:30 server, hard flat 00:30 server
Every fill/exit/cancel/error is printed -> becomes a Monitor notification.
"""
import argparse, datetime as dt, json, os, sys
import MetaTrader5 as mt5

SYM = "BTCUSDm"
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(REPO, "reports", "paper-overnight-20261128.jsonl")
STATE = os.path.join(REPO, "reports", "paper-overnight-state.json")

POLL = 10
SPREAD_MAX_ENTRY = 10.0
ENTRY_UNTIL_MIN = 23 * 60 + 30      # server time (UTC)
FLAT_AT_MIN = 30                    # 00:30 server, wraps past midnight
MAX_NEW_TRADES = 3
DAILY_STOP_USD = -100.0
EXPIRY_BARS = 8
BREAKOUT_TRIGGER = 59665.0
BREAKOUT_EXPIRY = 6
BREAKDOWN_TRIGGER = 59119.50

TRADE1 = {"id": "trade1", "side": "LONG", "entry": 59335.0, "lots": 0.25,
          "sl": 59238.0, "tp1": 59480.0, "tp2": 59605.0,
          "tp1_done": False, "tp2_done": False, "be": 59335.0}


def ts():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def log(kind, **kw):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts(), "type": kind, **kw}) + "\n")


def emit(kind, **kw):
    log(kind, **kw)
    print(" ".join([kind] + [f"{k}={v}" for k, v in kw.items()]), flush=True)


class Setup:
    def __init__(self, sid, side, limits, sl, tp1, tp2, expiry,
                 inval_below=None, inval_above=None):
        self.id = sid
        self.side = side
        self.limits = [{"price": float(p), "lots": float(l), "filled": False} for p, l in limits]
        self.sl = float(sl)
        self.tp1 = float(tp1)
        self.tp2 = float(tp2)
        self.expiry = expiry
        self.bars = 0
        self.done = False
        self.inval_below = inval_below
        self.inval_above = inval_above

    def to_dict(self):
        return self.__dict__

    @staticmethod
    def from_dict(d):
        s = Setup(d["id"], d["side"], [], d["sl"], d["tp1"], d["tp2"], d["expiry"],
                  d.get("inval_below"), d.get("inval_above"))
        s.limits = d["limits"]
        s.bars = d.get("bars", 0)
        s.done = d.get("done", False)
        return s

    def size_left(self):
        return sum(l["lots"] for l in self.limits if not l["filled"])


def build_zones():
    return [
        Setup("S1-short-retest", "SHORT",
              limits=[(59240.0, 0.125), (59289.0, 0.125)],
              sl=59320.0, tp1=59125.0, tp2=58990.0, expiry=EXPIRY_BARS,
              inval_above=59300.0),
        Setup("Z2-short", "SHORT",
              limits=[(59481.0, 0.125), (59535.0, 0.125)],
              sl=59555.0, tp1=59400.0, tp2=59330.0, expiry=EXPIRY_BARS,
              inval_above=59545.0),
    ]


def build_breakout():
    return Setup("Z3-break", "LONG",
                 limits=[(59640.0, 0.125), (59624.0, 0.125)],
                 sl=59555.0, tp1=59790.0, tp2=59855.0, expiry=BREAKOUT_EXPIRY,
                 inval_below=59600.0,
                 inval_above=None)


def build_breakdown():
    return Setup("S4-break-short", "SHORT",
                 limits=[(59135.0, 0.125), (59165.0, 0.125)],
                 sl=59210.0, tp1=58987.0, tp2=58880.0, expiry=BREAKOUT_EXPIRY,
                 inval_above=59200.0,
                 inval_below=None)


def armable(s, bid, ask):
    """Drop limits that are already at/through the market, so nothing fills on a stale price."""
    if s.side == "LONG":
        s.limits = [l for l in s.limits if l["price"] < ask]
    else:
        s.limits = [l for l in s.limits if l["price"] > bid]
    return bool(s.limits)


def close_pos(pos, price, lots, kind, why=""):
    lots = min(lots, pos["lots"])
    if lots <= 0:
        return 0.0
    pnl = (price - pos["entry"]) * lots if pos["side"] == "LONG" else (pos["entry"] - price) * lots
    pnl = round(pnl, 2)
    pos["lots"] = round(pos["lots"] - lots, 3)
    emit(kind, trade=pos["id"], side=pos["side"], lots=lots,
         price=round(price, 2), pnl_usd=pnl, why=why,
         left=pos["lots"], session_pnl=round(SESSION["pnl"] + pnl, 2))
    SESSION["pnl"] = round(SESSION["pnl"] + pnl, 2)
    return pnl


SESSION = {"pnl": 0.0, "new_trades": 0, "stopped": False, "armed_once": False,
           "breakout_armed": False, "trade1_closed": False, "started": ts()}


def save_state(pend, pos):
    try:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump({"session": SESSION, "pos": pos,
                       "pending": [p.to_dict() for p in pend]}, f, indent=1)
    except Exception as e:
        emit("ERR", msg=f"save_state {e}")


def load_state():
    if not os.path.exists(STATE):
        return None
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return d
    except Exception:
        return None


def manage(price_bid, price_ask, pos):
    """Returns True if position fully closed."""
    if pos is None or pos["lots"] <= 0:
        return True
    if pos["side"] == "LONG":
        if not pos["tp1_done"] and price_bid >= pos["tp1"]:
            close_pos(pos, pos["tp1"], pos["lots"] * 0.6, "TP1")
            pos["tp1_done"] = True
            pos["sl"] = pos["be"]
            emit("SL->BE", trade=pos["id"], sl=pos["sl"])
        if pos["lots"] <= 0:
            return True
        if price_bid <= pos["sl"]:
            kind = "BE" if pos["tp1_done"] else "SL"
            close_pos(pos, price_bid if price_bid < pos["sl"] else pos["sl"], pos["lots"], kind)
            return True
        if pos["tp1_done"] and not pos["tp2_done"] and price_bid >= pos["tp2"]:
            close_pos(pos, pos["tp2"], pos["lots"], "TP2")
            pos["tp2_done"] = True
            return True
    else:
        if not pos["tp1_done"] and price_ask <= pos["tp1"]:
            close_pos(pos, pos["tp1"], pos["lots"] * 0.6, "TP1")
            pos["tp1_done"] = True
            pos["sl"] = pos["be"]
            emit("SL->BE", trade=pos["id"], sl=pos["sl"])
        if pos["lots"] <= 0:
            return True
        if price_ask >= pos["sl"]:
            kind = "BE" if pos["tp1_done"] else "SL"
            close_pos(pos, price_ask if price_ask > pos["sl"] else pos["sl"], pos["lots"], kind)
            return True
        if pos["tp1_done"] and not pos["tp2_done"] and price_ask <= pos["tp2"]:
            close_pos(pos, pos["tp2"], pos["lots"], "TP2")
            pos["tp2_done"] = True
            return True
    return pos["lots"] <= 0


def try_fills(pend, pos, price_bid, price_ask, spread):
    """Attempt limit fills. Returns (pos, filled_any)."""
    if spread > SPREAD_MAX_ENTRY or SESSION["stopped"]:
        return pos, False
    for s in pend:
        if s.done:
            continue
        if pos is not None and pos.get("setup") != s.id:
            continue  # one setup at a time unless scaling into the same one
        for lim in s.limits:
            if lim["filled"]:
                continue
            hit = (s.side == "LONG" and price_ask <= lim["price"]) or \
                  (s.side == "SHORT" and price_bid >= lim["price"])
            if not hit:
                continue
            lim["filled"] = True
            fill_price = price_ask if s.side == "LONG" else price_bid
            if pos is None:
                SESSION["new_trades"] += 1
                pos = {"id": s.id, "setup": s.id, "side": s.side,
                       "entry": fill_price, "lots": lim["lots"], "sl": s.sl,
                       "tp1": s.tp1, "tp2": s.tp2, "tp1_done": False,
                       "tp2_done": False, "be": fill_price}
            else:
                tot = pos["lots"] + lim["lots"]
                pos["entry"] = round((pos["entry"] * pos["lots"] + fill_price * lim["lots"]) / tot, 2)
                pos["lots"] = tot
                if pos["tp1_done"]:
                    pos["be"] = pos["entry"]
                    pos["sl"] = pos["be"]
            emit("FILL", trade=s.id, side=s.side, lots=lim["lots"], price=round(fill_price, 2),
                 limit=lim["price"], sl=pos["sl"], tp1=pos["tp1"], tp2=pos["tp2"], spread=spread,
                 new_trades=SESSION["new_trades"])
            return pos, True
    return pos, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    if not mt5.initialize():
        emit("ERR", msg=f"mt5 init failed {mt5.last_error()}")
        return
    mt5.symbol_select(SYM, True)

    st = load_state()
    if st:
        pos = st.get("pos")
        pend = [Setup.from_dict(d) for d in st.get("pending", [])]
        SESSION.update(st.get("session", {}))
        emit("RESUME", session_pnl=SESSION["pnl"], new_trades=SESSION["new_trades"])
    else:
        pos = dict(TRADE1)
        pend = []
        emit("READY", trade1="LONG 0.25 @59335 SL59238 TP1_59480 TP2_59605",
             note="zones armed after trade1 closes")

    last_m5 = None
    last_err = 0.0
    filtered = False
    while True:
        tick = mt5.symbol_info_tick(SYM)
        si = mt5.symbol_info(SYM)
        if tick is None or si is None:
            import time as _t
            if _t.time() - last_err > 600:
                emit("ERR", msg="no tick/symbol info")
                last_err = _t.time()
            _t.sleep(POLL)
            continue
        bid, ask = tick.bid, tick.ask
        spread = round(si.spread * si.point, 2)
        now = dt.datetime.fromtimestamp(tick.time, dt.timezone.utc)
        now_min = now.hour * 60 + now.minute

        if args.once:
            print(f"once bid={bid} ask={ask} spread={spread} pos={pos and pos['id']} "
                  f"lots={pos and pos['lots']} session_pnl={SESSION['pnl']} "
                  f"pending={[p.id for p in pend if not p.done]}")
            break

        # hard flat
        if now_min >= FLAT_AT_MIN and now_min < 10 * 60:
            if pos is not None and pos["lots"] > 0:
                px = bid if pos["side"] == "LONG" else ask
                close_pos(pos, px, pos["lots"], "FLAT-END", why="hard flat")
            for s in pend:
                s.done = True
            emit("SESSION-END", pnl=SESSION["pnl"], trades=SESSION["new_trades"],
                 balance_note="paper")
            save_state(pend, pos if pos and pos["lots"] > 0 else None)
            break

        entry_ok = now_min < ENTRY_UNTIL_MIN and not SESSION["stopped"] \
            and SESSION["new_trades"] < MAX_NEW_TRADES
        just_armed = False

        if not filtered:
            for p in pend:
                if not p.done and not armable(p, bid, ask):
                    p.done = True
                    emit("CANCEL", setup=p.id, why="already_through_market_on_resume",
                         bid=bid, ask=ask)
            filtered = True

        # manage open position
        if pos is not None and pos["lots"] > 0:
            closed = manage(bid, ask, pos)
            if closed:
                if pos["id"] == "trade1":
                    SESSION["trade1_closed"] = True
                    emit("TRADE1-CLOSED", session_pnl=SESSION["pnl"])
                emit("FLAT", trade=pos["id"], session_pnl=SESSION["pnl"])
                pos = None
                save_state(pend, pos)

        # arm zones after trade1 closes (or right away if resumed without it)
        trade1_active = pos is not None and pos.get("id") == "trade1"
        if (not trade1_active) and not SESSION["armed_once"] and entry_ok:
            SESSION["armed_once"] = True
            for s in build_zones():
                if not armable(s, bid, ask):
                    s.done = True
                    emit("CANCEL", setup=s.id, why="already_through_market", bid=bid, ask=ask)
                    continue
                pend.append(s)
                just_armed = True
                emit("ARMED", setup=s.id, side=s.side, sl=s.sl, tp1=s.tp1, tp2=s.tp2,
                     limits=[(l["price"], l["lots"]) for l in s.limits], expiry_bars=s.expiry)

        # new M5 bar bookkeeping
        m5 = mt5.copy_rates_from_pos(SYM, mt5.TIMEFRAME_M5, 0, 3)
        if m5 is not None and len(m5) >= 2:
            bar = m5[-2]
            if last_m5 != bar["time"]:
                last_m5 = bar["time"]
                log("bar", time=int(bar["time"]), close=float(bar["close"]),
                    bid=bid, spread=spread, session_pnl=SESSION["pnl"])
                for s in pend:
                    if s.done:
                        continue
                    if entry_ok:
                        s.bars += 1
                    if s.bars > s.expiry:
                        s.done = True
                        emit("CANCEL", setup=s.id, why="expiry", bars=s.bars)
                        continue
                    if s.inval_below is not None and bar["close"] < s.inval_below:
                        s.done = True
                        emit("CANCEL", setup=s.id, why="invalidation",
                             close=float(bar["close"]), inval_below=s.inval_below)
                    elif s.inval_above is not None and bar["close"] > s.inval_above:
                        s.done = True
                        emit("CANCEL", setup=s.id, why="invalidation",
                             close=float(bar["close"]), inval_above=s.inval_above)
                if entry_ok and not SESSION["breakout_armed"] and bar["close"] > BREAKOUT_TRIGGER:
                    SESSION["breakout_armed"] = True
                    s = build_breakout()
                    if armable(s, bid, ask):
                        pend.append(s)
                        just_armed = True
                        emit("ARMED", setup=s.id, side=s.side, trigger=float(bar["close"]),
                             limits=[(l["price"], l["lots"]) for l in s.limits],
                             sl=s.sl, tp1=s.tp1, tp2=s.tp2, expiry_bars=s.expiry)
                    else:
                        emit("CANCEL", setup=s.id, why="already_through_market")
                if entry_ok and not SESSION.get("breakdown_armed") and bar["close"] < BREAKDOWN_TRIGGER:
                    SESSION["breakdown_armed"] = True
                    s = build_breakdown()
                    if armable(s, bid, ask):
                        pend.append(s)
                        just_armed = True
                        emit("ARMED", setup=s.id, side=s.side, trigger=float(bar["close"]),
                             limits=[(l["price"], l["lots"]) for l in s.limits],
                             sl=s.sl, tp1=s.tp1, tp2=s.tp2, expiry_bars=s.expiry)
                    else:
                        emit("CANCEL", setup=s.id, why="already_through_market")

        # fills
        if entry_ok and not just_armed:
            pos, filled = try_fills(pend, pos, bid, ask, spread)
            if filled:
                save_state(pend, pos)

        # session stop
        if not SESSION["stopped"] and SESSION["pnl"] <= DAILY_STOP_USD:
            SESSION["stopped"] = True
            for s in pend:
                s.done = True
            emit("DAILY-STOP", pnl=SESSION["pnl"], note="no new fills")

        save_state(pend, pos)
        import time as _t
        _t.sleep(POLL)

    mt5.shutdown()


if __name__ == "__main__":
    import time as _t
    fails = 0
    while True:
        try:
            main()
            break
        except Exception as e:
            fails += 1
            emit("ERR", msg=f"crash#{fails} {type(e).__name__}: {e}")
            if fails >= 3:
                break
            _t.sleep(30)