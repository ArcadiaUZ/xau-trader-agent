# -*- coding: utf-8 -*-
"""JOURNAL: har tsikl yozuvi + 21:00 kunlik hisobot."""
import datetime, json, os
from . import config as C

def _now():
    return datetime.datetime.now(C.TZ)

def _append(text):
    os.makedirs(os.path.dirname(C.JOURNAL_FILE), exist_ok=True)
    with open(C.JOURNAL_FILE, "a", encoding="utf-8") as f:
        f.write(text)

def log_cycle(cyc, dec=None, ex=None):
    win = cyc.get("window") or {}
    sw = cyc.get("latest_sweep") or {}
    idea = cyc.get("idea") or {}
    mtf = cyc.get("mtf") or {}
    checks = cyc.get("checks") or []
    failed = [c["name"] for c in checks if not c.get("ok")]
    L = ["", "### %s - TICK [%s%s]" % (_now().strftime("%Y-%m-%d %H:%M"),
                                      win.get("state", "?"),
                                      "" if win.get("market_open") else ", yopiq")]
    L.append("- Data: %s - spread $%s - bar_age %s daq" % (cyc.get("data_through"), cyc.get("spread_usd"), win.get("bar_age_min")))
    L.append("- MTF: " + " - ".join("%s %s" % (t, (mtf.get(t) or {}).get("bias", "?")) for t in ("H4", "M15", "M5", "M1")))
    if sw:
        L.append("- Sweep: %s %s %s - wick %.0f%% - %.1fp - Asia %s" % (
            sw.get("kind", "-"), sw.get("sweep_type", ""), str(sw.get("time"))[:16],
            (sw.get("wick") or 0) * 100, sw.get("sweep_pips") or 0, sw.get("box_status", "")))
    if idea:
        L.append("- Idea: %s %s - entry %.2f - SL %.2f - TP %.2f - lot %s - risk $%s" % (
            idea.get("side"), idea.get("mode"), idea.get("entry"), idea.get("sl"), idea.get("tp"),
            idea.get("lot"), idea.get("risk_usd")))
    else:
        L.append("- Idea: yoq (setup kutilmoqda)")
    if checks:
        L.append("- Checklar: %s" % ("hammasi OK" if not failed else "FAIL -> " + ", ".join(failed)))
    if dec:
        L.append("- **Qaror: %s** - %s" % (dec.get("action"), dec.get("reason")))
    if ex:
        L.append("- Ijro: %s" % json.dumps(ex, ensure_ascii=False, default=str)[:500])
    _append("\n".join(L) + "\n")
    return True

def log_block(title, lines):
    txt = ["", "### %s - %s" % (_now().strftime("%Y-%m-%d %H:%M"), title)]
    for ln in lines:
        txt.append("- " + ln)
    _append("\n".join(txt) + "\n")
    return True

def _md_report(rep):
    L = ["", "## KUNLIK HISOBOT - %s (21:00)" % rep["date"], ""]
    a = rep.get("account") or {}
    L.append("**Akkaunt:** %s %s - balans $%s - equity $%s - leverage 1:%s" % (
        a.get("login", "-"), a.get("mode", "-"), a.get("balance", "-"), a.get("equity", "-"), a.get("leverage", "-")))
    L.append("")
    L.append("**Kun PnL:** $%s - kunlik limit $%s - umumiy limit $%s" % (
        rep.get("day_pnl"), rep.get("daily_limit"), rep.get("max_limit")))
    L.append("**Savdolar:** %s ta (limit %s) - spread $%s - oxirgi bar: %s" % (
        rep.get("trades_count"), rep.get("max_trades"), rep.get("spread"), rep.get("last_bar")))
    L.append("")
    L.append("### Savdolar jadvali")
    rows = rep.get("deals") or []
    if not rows:
        L.append("_bugun yopilgan savdo yoq_")
    else:
        L.append("| vaqt | ticket | yo'nalish | lot | narx | pnl | izoh |")
        L.append("|---|---|---|---|---|---|---|")
        for d in rows:
            L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                d.get("time"), d.get("ticket"), d.get("side"), d.get("volume"),
                d.get("price"), d.get("profit"), d.get("comment")))
    L.append("")
    L.append("### Statistika")
    st = rep.get("stats") or {}
    L.append("- yopilgan: %s - foyda: %s - zarar: %s - winrate: %s%%" % (
        st.get("closed", 0), st.get("wins", 0), st.get("losses", 0), st.get("winrate", 0)))
    L.append("- eng katta foyda: $%s - eng katta zarar: $%s" % (st.get("best", 0), st.get("worst", 0)))
    L.append("")
    L.append("### Risk holati")
    rk = rep.get("risk") or {}
    L.append("- ishlatilgan savdo: %s/%s - ochiq pozitsiya: %s - pending: %s" % (
        rk.get("trades_used"), rk.get("max_trades"), rk.get("open"), rk.get("pending")))
    L.append("- kunlik pnl: $%s - qolgan kunlik limit: $%s" % (rk.get("daily_pnl"), rk.get("daily_left")))
    L.append("")
    L.append("### Oxirgi tsikl qarori")
    lc = rep.get("last_cycle") or {}
    if lc:
        L.append("- %s - %s - window %s" % (lc.get("tick", "-"), (lc.get("decision") or {}).get("action", "-"),
                                            (lc.get("window") or {}).get("state", "-")))
        L.append("- %s" % (lc.get("decision") or {}).get("reason", ""))
        nw = lc.get("next_wake") or {}
        L.append("- keyingi uyg'onish: %s (%s) - %s" % (nw.get("at"), nw.get("minutes"), nw.get("reason")))
    else:
        L.append("_tsikl yozuvi yoq_")
    L.append("")
    L.append("### Ertangi reja (H4/H1 aktiv zonalar)")
    zs = rep.get("zones") or []
    if not zs:
        L.append("_zona ma'lumoti yoq_")
    for z in zs[:8]:
        L.append("- %s %s: %.2f - %.2f" % (z.get("tf"), "bull/SFU" if (z.get("code") or 0) > 0 else "bear/SFU",
                                           z.get("bottom") or 0, z.get("top") or 0))
    L.append("")
    errs = rep.get("errors") or []
    if errs:
        L.append("### Xatolar / ogohlantirishlar")
        for e in errs:
            L.append("- " + str(e))
        L.append("")
    L.append("_hisobot avtomatik: trader.journal.daily_report_")
    return "\n".join(L) + "\n"

def daily_report(date_str=None, write_md=True):
    from . import mt5_io as io
    day = date_str or _now().strftime("%Y-%m-%d")
    rep = dict(date=day, generated=_now().strftime("%Y-%m-%d %H:%M:%S"), errors=[], deals=[], stats={},
               risk={}, zones=[], ok=False)
    sym = None
    try:
        sym = io.connect()
        rep["account"] = io.account()
        rs = io.risk_state(sym)
        rep["spread"] = io.spread_usd(sym)
        rep["last_bar"] = str(io.rates(sym, "M5", 1)["dt"].iloc[-1])
        rep["daily_limit"] = rs["guards"].get("daily_limit_usd")
        rep["max_limit"] = rs["guards"].get("max_limit_usd")
        rep["day_pnl"] = rs["guards"].get("daily_pnl")
        rep["max_trades"] = C.MAX_TRADES_PER_DAY
        rep["trades_count"] = rs["trades_today_used"]
        rep["risk"] = dict(trades_used=rs["trades_today_used"], max_trades=C.MAX_TRADES_PER_DAY,
                           open=len(rs["open_positions"]), pending=len(rs["pending"]),
                           daily_pnl=rs["guards"].get("daily_pnl"), daily_left=rs["guards"].get("daily_left"))
        deals = io.today_deals() if hasattr(io, "today_deals") else []
        rows = []
        for d in deals:
            if d.get("entry") != 1:
                continue
            rows.append(dict(time=str(d.get("time"))[11:16], ticket=d.get("ticket"),
                             side="BUY" if d.get("type") == 0 else "SELL", volume=d.get("volume"),
                             price=d.get("price"), profit=round(d.get("profit", 0.0), 2),
                             comment=(d.get("comment") or "")[:24]))
        rep["deals"] = rows
        closed = [r["profit"] for r in rows]
        wins = [p for p in closed if p > 0]
        rep["stats"] = dict(closed=len(closed), wins=len(wins), losses=len([p for p in closed if p < 0]),
                            winrate=(round(100.0 * len(wins) / len(closed), 1) if closed else 0),
                            best=(max(closed) if closed else 0), worst=(min(closed) if closed else 0))
        try:
            from . import zones as Z
            stz = Z.stack(sym, keep=2)
            zs = []
            for tf in ("H4", "H1", "M30"):
                act = (stz.get(tf) or {}).get("active") or {}
                for side in ("bull", "bear"):
                    z = act.get(side)
                    if z:
                        zs.append(dict(tf=tf, code=z["code"], top=z["top"], bottom=z["bottom"]))
            rep["zones"] = zs
        except Exception as e:
            rep["errors"].append("zones: %s" % e)
    except SystemExit as e:
        rep["errors"].append("mt5: %s" % e)
    except Exception as e:
        rep["errors"].append("report: %s" % e)
    finally:
        io.shutdown()
    try:
        p = os.path.join(C.SHOTS_DIR, "loop-last.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                rep["last_cycle"] = json.load(f)
    except Exception as e:
        rep["errors"].append("loop-last: %s" % e)
    md = _md_report(rep)
    if write_md:
        _append(md)
        rd = C.REPORTS_DIR
        os.makedirs(rd, exist_ok=True)
        with open(os.path.join(rd, day + ".md"), "w", encoding="utf-8") as f:
            f.write(md)
    rep["ok"] = True
    rep["markdown"] = md
    return rep
