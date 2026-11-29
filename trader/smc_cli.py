# -*- coding: utf-8 -*-
"""CLI: SMC analysis for any MT5 symbol.

    python -m trader.smc_cli EURUSD --render H4,H1,M15 --bars 240
    python -m trader.smc_cli EURUSD --json out.json --report reports/eurusd.md
"""
from __future__ import annotations

import argparse
import json
import os

from . import config as C
from . import mt5_io as io
from . import smc
from . import smc_render


def _fmt_zone(z: dict) -> str:
    return "%.5f-%.5f %s %s" % (z["bottom"], z["top"], "+".join(z["kinds"]), z["status"])


def markdown(a: dict) -> str:
    liq = a["liquidity"]
    plan = a["plan"]
    lines = [
        "# %s — SMC tahlil" % a["symbol"],
        "",
        "Generated: %s · price %.5f (spread %.1f pips) · market %s" % (
            a["generated"], a["price"]["bid"], a["price"]["spread_pips"],
            "closed" if a["market_closed"] else "open"),
        "",
        "## Bias",
        "",
        "| TF | bias | close | ATR (pips) | range | zone |",
        "|---|---|---|---|---|---|",
    ]
    for tf in ("D1", "H4", "H1", "M15", "M5"):
        t = a["timeframes"][tf]
        r = t["range"]
        lines.append("| %s | %s | %.5f | %.1f | %.5f–%.5f | %s (%.0f%%) |" % (
            tf, t["bias"].upper(), t["close"], t["atr_pips"],
            r.get("low", 0), r.get("high", 0), r.get("zone", "-"), r.get("position", 0) * 100))
    lines += [
        "",
        "HTF: **%s** · intraday: **%s**" % (plan["htf_bias"], plan["intraday_bias"]),
        "",
        "## Liquidity",
        "",
        "| level | value |",
        "|---|---|",
        "| PDH | %.5f |" % liq["pdh"],
        "| PDL | %.5f |" % liq["pdl"],
        "| PWH | %.5f |" % liq["pwh"],
        "| PWL | %.5f |" % liq["pwl"],
    ]
    if liq.get("asia"):
        lines.append("| Asia H/L | %.5f / %.5f |" % (liq["asia"]["high"], liq["asia"]["low"]))
    lines += ["", "## Supply above", "", "| band | kind | TF | status |", "|---|---|---|---|"]
    for z in a["key_levels"]["above"]:
        lines.append("| %.5f–%.5f | %s | %s | %s |" % (
            z["bottom"], z["top"], "+".join(z["kinds"]), "+".join(z["tfs"]), z["status"]))
    lines += ["", "## Demand below", "", "| band | kind | TF | status |", "|---|---|---|---|"]
    for z in a["key_levels"]["below"]:
        lines.append("| %.5f–%.5f | %s | %s | %s |" % (
            z["bottom"], z["top"], "+".join(z["kinds"]), "+".join(z["tfs"]), z["status"]))
    lines += ["", "## Entry scenarios", ""]
    for i, s in enumerate(plan["scenarios"], 1):
        lines += [
            "### %d. %s" % (i, s["name"]),
            "",
            "- side: **%s** (%s) · score %s/6" % (s["side"], s["mode"], s["score"]),
            "- zone: %s · %s · %s" % (_fmt_zone(dict(
                bottom=s["zone"]["bottom"], top=s["zone"]["top"],
                kinds=[s["zone"]["kind"]], status=s["zone"]["status"])), s["zone"]["tf"], s["zone"]["status"]),
            "- entry: `%.5f` · SL: `%.5f` (%s pips) · TP1: `%.5f` (RR %s) · TP2: `%s` (RR %s)" % (
                s["entry"], s["sl"], s["risk_pips"], s["tp1"], s["rr_tp1"],
                "%.5f" % s["tp2"] if s["tp2"] else "-", s["rr_tp2"] if s["rr_tp2"] else "-"),
            "- lot (0.5%% risk): %.2f · risk $%.2f" % (s["lot"], s["risk_usd"]),
            "- trigger: %s" % s["trigger"],
            "- invalidation: %s" % s["invalid"],
            "",
        ]
    lines += ["## Notes", ""] + ["- " + n for n in plan["notes"]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="SMC analysis for an MT5 symbol")
    ap.add_argument("symbol", nargs="?", default="EURUSD")
    ap.add_argument("--render", default="", help="comma list of TFs, e.g. H4,H1,M15")
    ap.add_argument("--bars", type=int, default=240)
    ap.add_argument("--json", default="")
    ap.add_argument("--report", default="")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    a = smc.analyze(args.symbol)
    frames = {tf: io.rates(args.symbol, tf, 1200) for tf in ("D1", "H4", "H1", "M15", "M5")}

    os.makedirs(C.SHOTS_DIR, exist_ok=True)
    charts = []
    for tf in [x.strip().upper() for x in args.render.split(",") if x.strip()]:
        p = os.path.join(C.SHOTS_DIR, "smc-%s-%s.png" % (args.symbol, tf))
        smc_render.render(frames[tf], a, tf, p, bars=args.bars)
        charts.append(p)
    a["charts"] = charts

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(a, f, indent=1, ensure_ascii=False, default=str)
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(markdown(a))
    if not args.quiet:
        print(json.dumps(dict(symbol=a["symbol"], price=a["price"], mtf=a["mtf"],
                              htf=a["plan"]["htf_bias"], intraday=a["plan"]["intraday_bias"],
                              scenarios=[{k: s[k] for k in ("name", "side", "entry", "sl", "tp1", "tp2",
                                                            "rr_tp1", "risk_pips", "lot", "score")}
                                         for s in a["plan"]["scenarios"]],
                              charts=charts), indent=1, ensure_ascii=False, default=str))
    return a


if __name__ == "__main__":
    main()
