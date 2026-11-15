# -*- coding: utf-8 -*-
"""Qaror + ijro: tsikl natijasidan amal tanlaydi, DEMO guard bilan bajaradi."""
import datetime, json, os
from . import config as C
from . import mt5_io as io

def _now():
    return datetime.datetime.now(C.TZ)

def load_state(path=None):
    p = path or C.STATE_FILE
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_state(st, path=None):
    p = path or C.STATE_FILE
    st["updated"] = _now().strftime("%Y-%m-%dT%H:%M:%S%z")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)

def decide(cyc, st=None):
    st = st if st is not None else load_state()
    loop = st.get("loop") or {}
    win = cyc.get("window") or {}
    risk = cyc.get("risk") or {}
    guards = risk.get("guards") or {}
    pos = cyc.get("open_positions") or []
    pend = cyc.get("pending") or []
    checks = cyc.get("checks") or []
    idea = cyc.get("idea")
    state = win.get("state")
    dec = dict(action="NONE", reason="", idea=None, ts=_now().strftime("%Y-%m-%d %H:%M:%S"))

    if state in ("FLAT_ONLY", "MARKET_CLOSED"):
        if pos or pend:
            dec.update(action="CLOSE_ALL", reason="%s - barcha pozitsiya va pending yopiladi" % state)
        else:
            dec.update(reason="%s - pozitsiya yoq, kutamiz" % state)
        return dec

    dl = guards.get("daily_pnl") or 0.0
    if guards.get("broken_daily") or dl <= -float(guards.get("max_limit_usd") or 1e9):
        dec.update(action="CLOSE_ALL" if (pos or pend) else "BLOCK",
                   reason="loss limit: kun pnl $%s (kunlik $%s, umumiy $%s)" % (dl, guards.get("daily_limit_usd"), guards.get("max_limit_usd")))
        return dec

    if state == "MANAGE_ONLY":
        dec.update(action="MANAGE", reason="entry oynasi yopildi (20:30) - faqat boshqarish")
        return dec

    if state != "ENTRY_ALLOWED":
        dec.update(reason="holat %s - entry yoq" % state)
        return dec

    if pos:
        dec.update(action="MANAGE", reason="pozitsiya allaqachon ochiq - yangisi ochilmaydi")
        return dec
    if pend:
        dec.update(action="MANAGE", reason="pending order bor - yangisi qoyilmaydi")
        return dec
    if not idea:
        dec.update(reason="setup yoq (sweep+FVG topilmadi)")
        return dec

    failed = [c for c in checks if not c.get("ok")]
    if failed:
        dec.update(action="BLOCK", reason="checklar otmadi: " + ", ".join("%s(%s)" % (c["name"], c.get("detail")) for c in failed))
        return dec
    if (risk.get("trades_left") or 0) <= 0:
        dec.update(action="BLOCK", reason="kunlik savdo limiti tugadi (%s)" % C.MAX_TRADES_PER_DAY)
        return dec

    traded = loop.get("traded_sweeps") or []
    key = idea.get("sweep_time")
    if key and key in traded:
        dec.update(reason="bu sweep allaqachon savdo qilingan: %s" % key)
        return dec

    dec.update(action="TRADE", idea=idea,
               reason="setup OK: %s %s entry %.2f SL %.2f TP %.2f lot %s risk $%s (RR %.1f)" % (
                   idea.get("side"), idea.get("mode"), idea.get("entry") or 0, idea.get("sl") or 0,
                   idea.get("tp") or 0, idea.get("lot"), idea.get("risk_usd"), idea.get("rr_planned") or 0))
    return dec

def execute(dec, cyc, live=False):
    sym = cyc.get("symbol") or C.SYMBOL_CANDIDATES[0]
    out = dict(action=dec["action"], live=bool(live), ok=False)
    try:
        if dec["action"] == "CLOSE_ALL":
            out["close"] = io.close_all(sym, dry_run=not live)
            out["cancel"] = io.cancel_all(sym, dry_run=not live)
            out["ok"] = True
        elif dec["action"] == "TRADE" and dec.get("idea"):
            if not live:
                out["request"] = io.send_idea(sym, dec["idea"], dry_run=True)
                out["ok"] = True
                out["note"] = "dry_run (live=False) - order yuborilmadi"
            else:
                r = io.send_idea(sym, dec["idea"], dry_run=False)
                out["result"] = r
                out["ok"] = bool(r.get("ok"))
        else:
            out["ok"] = True
            out["note"] = "amal yoq"
    except io.TradingBlocked as e:
        out["ok"] = False
        out["blocked"] = str(e)
    except SystemExit as e:
        out["ok"] = False
        out["error"] = str(e)
    return out

def update_state(st, cyc, dec, ex):
    loop = st.setdefault("loop", {})
    win = cyc.get("window") or {}
    risk = cyc.get("risk") or {}
    loop["phase"] = win.get("state")
    loop["last_cycle"] = _now().strftime("%Y-%m-%dT%H:%M")
    loop["trades_today"] = risk.get("trades_used")
    loop["open_positions"] = len(cyc.get("open_positions") or [])
    loop["pending"] = len(cyc.get("pending") or [])
    loop["daily_pnl"] = (risk.get("guards") or {}).get("daily_pnl")
    if ex and ex.get("action") == "TRADE" and ex.get("ok") and ex.get("live"):
        idea = dec.get("idea") or {}
        loop["open_idea"] = dict(side=idea.get("side"), entry=idea.get("entry"), sl=idea.get("sl"),
                                 tp=idea.get("tp"), lot=idea.get("lot"), sweep_time=idea.get("sweep_time"),
                                 ticket=(ex.get("result") or {}).get("ticket"))
        ts = idea.get("sweep_time")
        if ts:
            loop.setdefault("traded_sweeps", [])
            if ts not in loop["traded_sweeps"]:
                loop["traded_sweeps"].append(ts)
            loop["traded_sweeps"] = loop["traded_sweeps"][-40:]
    if not (cyc.get("open_positions") or cyc.get("pending")):
        loop["open_idea"] = None
    return st
