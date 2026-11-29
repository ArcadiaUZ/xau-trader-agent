# -*- coding: utf-8 -*-
"""Dark TradingView-style renderer for the SMC engine (OB / FVG / BOS / liquidity)."""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D

BG = "#131722"
GRID = "#2a2e39"
TXT = "#d1d4dc"


def render(df: pd.DataFrame, analysis: dict, tf: str, path: str,
           title: str | None = None, bars: int | None = None,
           width: int = 1700, height: int = 950, dpi: int = 100) -> str:
    d = df.reset_index(drop=True)
    off = 0
    if bars and len(d) > bars:
        off = len(d) - bars
        d = d.iloc[-bars:].reset_index(drop=True)
    t = analysis["timeframes"][tf]
    n = len(d)
    x = np.arange(n)

    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor=BG)
    ax = fig.add_axes([0.035, 0.07, 0.80, 0.85])
    ax.set_facecolor(BG)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.tick_params(colors="#b2b5be", labelsize=9)
    ax.grid(True, axis="y", color=GRID, lw=0.6, alpha=0.7)
    ax.grid(False, axis="x")
    ax.set_axisbelow(True)

    hi_all, lo_all = float(d["high"].max()), float(d["low"].min())
    span = (hi_all - lo_all) or 1e-6
    last_close = float(d["close"].iloc[-1])

    def near(z: dict) -> bool:
        return abs((z["top"] + z["bottom"]) / 2 - last_close) <= span * 0.40

    # ---- zones ----
    for z in t["order_blocks"]:
        zi = z["i"] - off
        if zi >= n or z["status"] == "invalidated" or not near(z):
            continue
        x0 = max(0, zi)
        col = "#26a69a" if z["side"] == "bull" else "#ef5350"
        ax.add_patch(Rectangle((x0 - 0.5, z["bottom"]), n - x0,
                               z["top"] - z["bottom"], facecolor=col, alpha=0.14,
                               edgecolor=col, lw=0.9, zorder=1.4))
        ax.text(x0, z["bottom"], " OB %s " % z["side"].upper(), color="#fff",
                fontsize=6, va="bottom", bbox=dict(boxstyle="round,pad=0.12", fc=col, ec="none", alpha=0.85),
                zorder=6)
    for z in t["fvgs"]:
        zi = z["i"] - off
        if zi >= n or not near(z):
            continue
        x0 = max(0, zi)
        col = "#4c6ef5" if z["side"] == "bull" else "#f1c415"
        ax.add_patch(Rectangle((x0 - 0.5, z["bottom"]), n - x0,
                               z["top"] - z["bottom"], facecolor=col, alpha=0.13,
                               edgecolor=col, lw=0.8, ls="--", zorder=1.3))
        ax.text(min(n - 1, x0 + 3), (z["top"] + z["bottom"]) / 2,
                " FVG %s %d%% " % (z["side"], int(z["fill_pct"])), color=col, fontsize=6, va="center", zorder=6)

    # ---- structure labels ----
    for ev in t["events"]:
        i = ev["i"] - off
        if not (0 <= i < n):
            continue
        col = "#26a69a" if ev["dir"] == "bull" else "#ef5350"
        ax.hlines(ev["level"], max(0, i - 12), n - 0.5, colors=col, lw=0.9, ls=":", alpha=0.8, zorder=2)
        y = ev["level"] + (span * 0.012 if ev["dir"] == "bull" else -span * 0.012)
        ax.text(i, y, " %s " % ev["kind"], color="#fff", fontsize=6.5, ha="center",
                va="bottom" if ev["dir"] == "bull" else "top",
                bbox=dict(boxstyle="round,pad=0.15", fc=col, ec="none", alpha=0.9), zorder=7)

    # ---- liquidity ----
    liq = analysis["liquidity"]
    for key, col, lbl in (("pdh", "#ff2e63", "PDH"), ("pdl", "#08d9d6", "PDL"),
                          ("pwh", "#f97316", "PWH"), ("pwl", "#a3e635", "PWL")):
        v = liq.get(key)
        if v is None:
            continue
        ax.axhline(v, color=col, lw=1.1, ls="--", alpha=0.85, zorder=2.2)
        ax.text(n - 0.5, v, " %s %.5f " % (lbl, v), color="#0f172a", fontsize=7, va="center",
                bbox=dict(boxstyle="round,pad=0.18", fc=col, ec="none"), zorder=8)
    if liq.get("asia"):
        for v, lbl in ((liq["asia"]["high"], "ASIA H"), (liq["asia"]["low"], "ASIA L")):
            ax.axhline(v, color="#818cf8", lw=0.9, ls=":", alpha=0.8, zorder=2.1)
            ax.text(0.5, v, " " + lbl + " ", color="#c7d2fe", fontsize=6.5, va="center", zorder=8)

    # ---- candles ----
    w = 0.62
    for i, r in zip(x, d.itertuples()):
        c = "#26a69a" if r.close >= r.open else "#ef5350"
        ax.vlines(i, r.low, r.high, color=c, lw=0.9, zorder=3)
        lo_, hi_ = sorted((r.open, r.close))
        ax.add_patch(Rectangle((i - w / 2, lo_), w, max(hi_ - lo_, 1e-9),
                               facecolor=c, edgecolor=c, lw=0.4, zorder=4))

    # ---- entry plan (nearest actionable scenario to price) ----
    plan = analysis["plan"]
    cands = [s for s in plan["scenarios"] if s["side"] in ("BUY", "SELL")]
    top = min(cands, key=lambda s: abs(s["entry"] - last_close)) if cands else None
    if top:
        zb = top["zone"]
        if zb.get("top") and zb.get("bottom"):
            ax.axhspan(zb["bottom"], zb["top"], color="#c9ccd6", alpha=0.08, zorder=1.2)
        for lvl, col, lbl in ((top["entry"], "#c9ccd6", "ENTRY"),
                              (top["sl"], "#ff2e63", "SL"),
                              (top["tp1"], "#26a69a", "TP1"),
                              (top["tp2"], "#22c55e", "TP2")):
            if lvl is None:
                continue
            ax.hlines(lvl, max(0, n - 70), n - 0.3, colors=col, lw=1.3, ls="-.", zorder=6)
            ax.text(n - 0.3, lvl, " %s %.5f " % (lbl, lvl), color="#0f172a", fontsize=7.5,
                    va="center", bbox=dict(boxstyle="round,pad=0.18", fc=col, ec="none"), zorder=9)

    last = d.iloc[-1]
    ax.text(n - 0.3, last.close, " %.5f " % last.close, color="#fff", fontsize=9, va="center",
            bbox=dict(boxstyle="round,pad=0.22", fc="#2962ff", ec="none"), zorder=9)

    step = max(1, n // 9)
    ticks = list(range(0, n, step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([d["dt"].iloc[i].strftime("%d %b\n%H:%M") for i in ticks], fontsize=8, color="#b2b5be")
    ax.set_xlim(-1, n + 10)
    pad = span * 0.06
    ax.set_ylim(lo_all - pad, hi_all + pad)
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position("right")

    h = [Line2D([0], [0], color="#26a69a", lw=6, label="Bull OB"),
         Line2D([0], [0], color="#ef5350", lw=6, label="Bear OB"),
         Line2D([0], [0], color="#4c6ef5", lw=6, alpha=0.5, label="Bull FVG"),
         Line2D([0], [0], color="#f1c415", lw=6, alpha=0.5, label="Bear FVG"),
         Line2D([0], [0], color="#ff2e63", lw=1.2, ls="--", label="PDH"),
         Line2D([0], [0], color="#08d9d6", lw=1.2, ls="--", label="PDL")]
    fig.legend(handles=h, loc="lower left", bbox_to_anchor=(0.035, 0.005), ncol=6, fontsize=8,
               facecolor="#1e222d", edgecolor=GRID, labelcolor=TXT, framealpha=0.9)

    mtf = analysis["mtf"]
    dash = [
        "%s  %s" % (analysis["symbol"], tf),
        "HTF: %s   intraday: %s" % (plan["htf_bias"], plan["intraday_bias"]),
        "D1 %s · H4 %s · H1 %s · M15 %s" % (mtf["D1"].upper(), mtf["H4"].upper(),
                                            mtf["H1"].upper(), mtf["M15"].upper()),
        "close %.5f   ATR %.1f pips   spread %.1f" % (t["close"], t["atr_pips"],
                                                      analysis["price"]["spread_pips"]),
        "PDH %.5f  PDL %.5f  PWH %.5f  PWL %.5f" % (liq["pdh"], liq["pdl"], liq["pwh"], liq["pwl"]),
    ]
    ax.text(0.012, 0.985, "\n".join(dash), transform=ax.transAxes, va="top", ha="left", fontsize=7.6,
            family="monospace", color=TXT, zorder=11,
            bbox=dict(boxstyle="round,pad=0.45", fc="#0d1117", ec=GRID, alpha=0.9))

    t0 = d["dt"].iloc[0].strftime("%d %b %H:%M")
    t1 = d["dt"].iloc[-1].strftime("%d %b %H:%M")
    fig.text(0.035, 0.955, (title or analysis["symbol"]) + "  ·  " + tf + "  ·  " + t0 + " → " + t1 +
             "  ·  " + str(n) + " bars  ·  SMC", color=TXT, fontsize=13, weight="bold")
    fig.text(0.035, 0.925, "BOS/CHoCH · order blocks · FVG · PDH/PDL · PWH/PWL · data: MT5 (read-only)",
             color="#787b86", fontsize=8)
    fig.savefig(path, dpi=dpi)
    plt.close(fig)
    return path
