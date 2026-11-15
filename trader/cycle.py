# -*- coding: utf-8 -*-
"""Bitta uyg'onish tsikli: data -> MTF tahlil -> render -> JSON/state. Default: hech qanday order yuborilmaydi."""
import argparse, json, os, datetime
import pandas as pd
from . import config as C
from . import mt5_io as io
from . import engine as E
from . import render as R

def now_local():
    return datetime.datetime.now(C.TZ)

def window_state(symbol):
    now = now_local()
    m = now.hour * 60 + now.minute
    ts = C.TRADE_START[0] * 60 + C.TRADE_START[1]
    le = C.LAST_ENTRY[0] * 60 + C.LAST_ENTRY[1]
    hf = C.HARD_FLAT[0] * 60 + C.HARD_FLAT[1]
    try:
        m5 = io.rates(symbol, "M5", 3)
        last_dt = m5["dt"].iloc[-1]
        age_min = (now - last_dt.to_pydatetime()).total_seconds() / 60.0
    except SystemExit:
        m5 = None; age_min = 9999
    market_open = age_min < 20
    if not market_open:
        st = "MARKET_CLOSED"
    elif m < ts:
        st = "PRE_ASIA"
    elif m < le:
        st = "ENTRY_ALLOWED"
    elif m < hf:
        st = "MANAGE_ONLY"
    else:
        st = "FLAT_ONLY"
    return dict(state=st, now=now.strftime("%Y-%m-%d %H:%M"), weekday=now.strftime("%A"),
                market_open=market_open,
                last_bar=str(m5["dt"].iloc[-1]) if market_open and m5 is not None else None,
                bar_age_min=round(age_min, 1) if market_open else None,
                minutes_to_asia_close=(max(0, ts - m) if market_open and m < ts else 0),
                entry_window="%02d:%02d-%02d:%02d" % (C.TRADE_START[0], C.TRADE_START[1], C.LAST_ENTRY[0], C.LAST_ENTRY[1]),
                hard_flat="%02d:%02d" % (C.HARD_FLAT[0], C.HARD_FLAT[1]))

def trades_today_count():
    return io.trades_today_count()

def asia_ctx_for(df, asia):
    """Asia box'ni shu chart slice'ga moslash (datetime bo'yicha)."""
    if not asia:
        return None
    d = df.reset_index(drop=True)
    start = pd.Timestamp(asia["date"] + " 05:00").tz_localize(C.TZ)
    end = pd.Timestamp(asia["date"] + " 11:00").tz_localize(C.TZ)
    sub = d[(d["dt"] >= start) & (d["dt"] < end)]
    if len(sub) == 0:
        return None
    return dict(hi=asia["hi"], lo=asia["lo"], i0=int(sub.index[0]), i1=int(sub.index[-1]))

def build_args(**kw):
    ns = dict(execute=False, no_render=False, bars_h4=250, bars_m15=250, bars_m5=220, bars_m1=140,
              width=1600, height=900, json=os.path.join(C.SHOTS_DIR, "cycle-last.json"))
    ns.update(kw)
    return argparse.Namespace(**ns)

def run(a, quiet=False):
    symbol = io.connect()
    account = io.account()
    spec = io.symbol_spec(symbol)
    win = window_state(symbol)
    analysis = E.analysis(symbol)
    zst_all = analysis.get("zones") or {}
    zone_edges = []
    for ztf, zst_tf in zst_all.items():
        act = (zst_tf or {}).get("active") or {}
        for zside in ("bull", "bear"):
            z = act.get(zside)
            if z:
                zone_edges.append(dict(tf=ztf, side=zside, code=z["code"], top=z["top"],
                                       bottom=z["bottom"], time=z.get("time")))
    spread = io.spread_usd(symbol)
    risk = io.risk_state(symbol)
    trades_used = trades_today_count()

    idea = analysis.get("idea")
    checks = []
    warnings = []
    sw0 = analysis.get("latest_sweep") or {}
    if sw0.get("stale"):
        warnings.append("Oxirgi sweep eski (%s) - savdo signali emas" % (str(sw0.get("time"))[:16]))
    if idea:
        sw = analysis["latest_sweep"]
        warnings.append("Asia range %sp [%s] (Pine'da bu faqat label: PRIME/TOO WIDE)" % (sw["box_range_pips"], sw["box_status"]))
        checks.append(("sweep_ok", sw["sweep_pips"] >= C.MIN_SWEEP_PIPS, "sweep %sp (min %s)" % (sw["sweep_pips"], C.MIN_SWEEP_PIPS)))
        checks.append(("wick_ok", sw["wick"] >= C.MIN_WICK_RATIO, "wick %.0f%% (min %.0f%%)" % (sw["wick"] * 100, C.MIN_WICK_RATIO * 100)))
        checks.append(("spread_ok", spread is not None and spread <= C.MAX_SPREAD_USD, "spread $%s" % spread))
        checks.append(("lot_ok", idea["lot"] > 0, "lot %s risk $%s" % (idea["lot"], idea["risk_usd"])))
        checks.append(("window_ok", win["state"] == "ENTRY_ALLOWED", "window %s" % win["state"]))
        checks.append(("trades_left", trades_used < C.MAX_TRADES_PER_DAY, "%s/%s bugun" % (trades_used, C.MAX_TRADES_PER_DAY)))
        checks.append(("daily_ok", not risk["guards"]["broken_daily"], "daily pnl $%s" % risk["guards"]["daily_pnl"]))
    else:
        checks = [("idea", False, "sweep yo'q - setup kutilmoqda")]

    shots = {}
    if not a.no_render:
        os.makedirs(C.SHOTS_DIR, exist_ok=True)
        stamp = now_local().strftime("%Y%m%d-%H%M")
        for tf, bars in (("H4", a.bars_h4), ("M15", a.bars_m15), ("M5", a.bars_m5), ("M1", a.bars_m1)):
            df = io.rates(symbol, tf, bars)
            ctx = {}
            try:
                from . import drawings as DW
                ctx["drawings"] = DW.list_all(tf)
            except Exception:
                ctx["drawings"] = []
            dates = set(df["dt"].dt.date.astype(str))
            cand = [b for b in analysis["asia_boxes_last"] if b["date"] in dates]
            box = cand[-1] if cand else None
            if tf in ("M5", "M15") and box:
                ctx["asia"] = asia_ctx_for(df, box)
                if tf == "M5" and ctx.get("asia"):
                    dts = df["dt"].astype(str).values
                    mapped = []
                    for s in [x for x in analysis["sweeps_tail"] if x["box_date"] == box["date"]]:
                        hit = [k for k in range(len(dts)) if dts[k] == s["time"]]
                        if hit:
                            mapped.append(dict(s, i=int(hit[0])))
                    ctx["sweeps"] = mapped
            if tf == "M5" and idea:
                ctx["idea"] = dict(idea)
                n = len(df)
                ctx["idea"]["from_i"] = max(0, n - 60)
                if idea.get("fvg"):
                    fvg = dict(idea["fvg"])
                    dts = df["dt"].astype(str).values
                    hit = [k for k in range(len(dts)) if dts[k] == fvg.get("time")] if fvg.get("time") else []
                    if hit:
                        fvg["i"] = int(hit[0])
                        ctx["fvg"] = fvg
            # --- zona siyosati: H4 faqat muhim (HTF) zonalar, M15/M5/M1 to'liq stack ---
            zst = analysis.get("zones") or {}
            def pick(tfs, limit, active_only=False):
                out = []
                for t in tfs:
                    st = zst.get(t) or {}
                    zz = st.get("zones") or []
                    sel = [z for z in zz if z.get("active")] if active_only else zz[-limit:]
                    out.extend(sel)
                return out
            if tf == "H4":
                ctx["zones"] = pick(["H4", "H3", "H2", "H1"], 2)
                ctx["sessions"] = False
                for z in ctx["zones"]:
                    z["extend"] = bool(z.get("active"))
            elif tf == "M15":
                ctx["zones"] = pick(["H4", "H3", "H2", "H1", "M30", "M15"], 3)
            elif tf == "M5":
                ctx["zones"] = pick(["H4", "H3", "H2", "H1", "M30", "M15", "M5"], 4)
            else:
                ctx["zones"] = pick(["M15", "M5", "M1"], 4)
            sw = analysis.get("latest_sweep") or {}
            act = []
            for t in ("H4", "H1", "M15", "M5"):
                st = (zst.get(t) or {}).get("active") or {}
                for side in ("bull", "bear"):
                    z = st.get(side)
                    if z:
                        act.append("%s %s" % (t, "SFU" if abs(z["code"]) == 2 else ("AFU" if abs(z["code"]) == 3 else "FU")))
            if tf == "H4":
                m4 = analysis["mtf"]["H4"]
                ctx["dashboard"] = [
                    "%s  H4 (faqat muhim zonalar)" % symbol,
                    "Bias H4: %s" % m4["bias"],
                    "Swing hi %.2f / lo %.2f" % (m4["last_high"] or 0, m4["last_low"] or 0),
                    "ATR14: %.2f" % (m4["atr"] or 0),
                    "Active: " + (", ".join(act[:5]) if act else "-"),
                ]
            else:
                ctx["dashboard"] = [
                    "%s  %s" % (symbol, tf),
                    "Asia: hi %.2f lo %.2f (%s)" % (box["hi"], box["lo"], box["status"]) if box else "Asia: -",
                    "Sweep: %s %s %s wick %.0f%%" % (sw.get("kind", "-"), sw.get("sweep_type", ""), sw.get("time", "")[-14:] if sw.get("time") else "", (sw.get("wick") or 0) * 100),
                    "Bias: " + " ".join("%s %s" % (t, (analysis["mtf"].get(t) or {}).get("bias", "?")[:4]) for t in ("H4", "M15", "M5", "M1")),
                    "Active: " + (", ".join(act[:5]) if act else "-"),
                ]
            p = os.path.join(C.SHOTS_DIR, "cycle-%s-%s.png" % (stamp, tf))
            R.render(df, p, symbol + " · " + tf, ctx, a.width, a.height)
            shots[tf] = p

    result = dict(generated=now_local().strftime("%Y-%m-%d %H:%M:%S"),
                  symbol=symbol, execute_mode=bool(a.execute),
                  window=win, account=account, symbol_spec=spec, spread_usd=spread,
                  risk=dict(guards=risk["guards"], trades_used=trades_used,
                            trades_left=C.MAX_TRADES_PER_DAY - trades_used,
                            risk_per_trade_usd=risk["risk_per_trade_usd"]),
                  open_positions=risk["open_positions"], pending=risk["pending"],
                  mtf=analysis["mtf"], asia_boxes_last=analysis["asia_boxes_last"],
                  latest_sweep=analysis["latest_sweep"], idea=idea,
                  checks=[dict(name=n, ok=bool(ok), detail=d) for n, ok, d in checks],
                  warnings=warnings,
                  all_checks_ok=(all(ok for _, ok, _ in checks) if checks else False),
                  cvd=analysis["cvd"], zone_edges=zone_edges, shots=shots,
                  data_through=analysis["data_through"])
    os.makedirs(os.path.dirname(a.json), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1, default=str)
    if not quiet:
        print(json.dumps(result, ensure_ascii=False, default=str))
    io.shutdown()
    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="order yuborish (hozircha ishlatilmaydi)")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--bars-h4", type=int, default=250)
    ap.add_argument("--bars-m15", type=int, default=250)
    ap.add_argument("--bars-m5", type=int, default=220)
    ap.add_argument("--bars-m1", type=int, default=140)
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--json", default=os.path.join(C.SHOTS_DIR, "cycle-last.json"))
    run(ap.parse_args())

if __name__ == "__main__":
    main()
