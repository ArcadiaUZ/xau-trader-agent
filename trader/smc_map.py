# -*- coding: utf-8 -*-
"""Annotated campaign map: sell zones, BUY-ONLY line, M15 structure, M5 trigger.

    python -m trader.smc_map EURUSD --out shots/map-EURUSD.png
"""
from __future__ import annotations

import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from . import mt5_io as io

BG = "#131722"
GRID = "#2a2e39"
TXT = "#d1d4dc"
MUT = "#787b86"
GREEN = "#22c55e"
RED = "#ef5350"
CYAN = "#22d3ee"
AMBER = "#fbbf24"


def _candles(ax, d, w=0.62):
    for i, r in enumerate(d.itertuples()):
        c = "#26a69a" if r.close >= r.open else "#ef5350"
        ax.vlines(i, r.low, r.high, color=c, lw=0.9, zorder=3)
        lo_, hi_ = sorted((r.open, r.close))
        ax.add_patch(Rectangle((i - w / 2, lo_), w, max(hi_ - lo_, 1e-9),
                               facecolor=c, edgecolor=c, lw=0.4, zorder=4))


def _style(ax):
    ax.set_facecolor(BG)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.tick_params(colors="#b2b5be", labelsize=9)
    ax.grid(True, axis="y", color=GRID, lw=0.6, alpha=0.55)
    ax.grid(False, axis="x")
    ax.set_axisbelow(True)
    ax.yaxis.tick_left()
    ax.yaxis.set_label_position("left")


def _level(ax, n, y, color, ls="-", lw=1.4, label=None, fs=8, alpha=0.95,
           dy=0.0, side="right"):
    ax.axhline(y, color=color, ls=ls, lw=lw, zorder=5, alpha=alpha)
    if not label:
        return
    if side == "left":
        ax.text(1.0, y + dy, " " + label + " ", color="#0b1220", fontsize=fs,
                va="center", ha="left", zorder=10,
                bbox=dict(boxstyle="round,pad=0.18", fc=color, ec="none", alpha=0.95))
    else:
        ax.text(n - 0.4, y + dy, " " + label + " ", color="#0b1220", fontsize=fs,
                va="center", ha="left", zorder=10, clip_on=False,
                bbox=dict(boxstyle="round,pad=0.18", fc=color, ec="none", alpha=0.95))


def render_map(symbol="EURUSD", path="shots/map-EURUSD.png",
               bars15=170, bars5=70, width=1800, height=1150, dpi=100):
    io.connect()
    import MetaTrader5 as mt5
    for cand in (symbol, symbol + "m", symbol + ".", symbol + "_"):
        if mt5.symbol_info(cand):
            symbol = cand
            break
    mt5.symbol_select(symbol, True)

    d15 = io.rates(symbol, "M15", 800).iloc[-bars15:].reset_index(drop=True)
    d5 = io.rates(symbol, "M5", 800).iloc[-bars5:].reset_index(drop=True)
    n15, n5 = len(d15), len(d5)
    last15 = float(d15["close"].iloc[-1])

    # campaign levels (2026-11-28 EURUSD analysis)
    sell = [
        ("A", 1.09375, 1.09451, "A   H4+H1 FVG   RR 2-12", "#ef5350", 0.10),
        ("B", 1.09484, 1.09549, "B   M15 OB   RR 4-14   \u2605", "#ff1744", 0.22),
        ("C", 1.09593, 1.09678, "C   H1 OB   RR 3.8-10", "#b71c1c", 0.13),
    ]
    buy_only = 1.09864
    h4_choch_bull = 1.09803
    h4_high = 1.09927
    m15_choch = 1.09364
    h4_choch = 1.09313
    pdl = 1.09310
    tps = [(1.09310, "TP1 1.09310"), (1.09220, "TP2 1.09220"), (1.08810, "TP3 1.08810")]

    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor=BG)
    gs = fig.add_gridspec(2, 1, height_ratios=[3.15, 1.0], hspace=0.20,
                          left=0.055, right=0.855, top=0.925, bottom=0.075)
    ax = fig.add_subplot(gs[0])
    ax5 = fig.add_subplot(gs[1])
    _style(ax)
    _style(ax5)

    # ---------------- panel 1: M15 campaign ----------------
    ax.set_xlim(-1, n15 + 2)

    ax.axhspan(buy_only, 1.1006, color=GREEN, alpha=0.06, zorder=0.5)
    ax.text(1.0, buy_only + 0.00018,
            "BUY-ONLY ABOVE 1.09864   \u00b7   H1 bullish CHoCH",
            color=GREEN, fontsize=10.5, weight="bold", va="bottom", zorder=11)

    for tag, bot, top, label, col, alpha in sell:
        ax.add_patch(Rectangle((-1, bot), n15 + 3, top - bot, facecolor=col,
                               alpha=alpha, edgecolor=col, lw=1.1, zorder=1.2))
        ax.text(1.0, (bot + top) / 2, " " + label + "  ",
                color="#fff", fontsize=9, weight="bold", va="center", ha="left", zorder=11,
                bbox=dict(boxstyle="round,pad=0.22", fc=col, ec="none", alpha=0.92))

    _level(ax, n15, buy_only, GREEN, "-", 2.8, "BUY-ONLY 1.09864", fs=8.5)
    _level(ax, n15, h4_choch_bull, "#f97316", "--", 1.2, "H4 CHoCH 1.09803 (warning)",
           fs=7.5, dy=+0.00008, side="left")
    _level(ax, n15, h4_high, GREEN, "--", 1.0, "H4 high 1.09927", fs=7.5, alpha=0.8)
    _level(ax, n15, m15_choch, "#9ca3af", "--", 1.2, "M15 CHoCH 1.09364",
           fs=7.5, dy=-0.00008, side="left")
    _level(ax, n15, h4_choch, RED, "--", 1.9, "H4 CHoCH 1.09313 = PDL 1.09310",
           fs=7.5, dy=-0.00012, side="left")
    _level(ax, n15, pdl, CYAN, ":", 1.4)
    for y, lab in tps:
        _level(ax, n15, y, GREEN, ":", 1.2, lab, fs=7.5, alpha=0.9)

    _candles(ax, d15)

    ax.text(n15 - 0.4, last15 + 0.00014, " %.5f " % last15, color="#fff", fontsize=9,
            va="center", clip_on=False,
            bbox=dict(boxstyle="round,pad=0.22", fc="#2962ff", ec="none"), zorder=12)

    info = (
        "CAMPAIGN  0.5% risk each\n"
        "A  1.09415  SL 1.09465  lot 0.47   RR 2.1-12\n"
        "B  1.09510  SL 1.09560  lot 0.47   RR 4.0-14  *\n"
        "C  1.09610  SL 1.09690  lot 0.29   RR 3.8-10\n"
        "TRIGGER   M5 body close < last HL + displacement\n"
        "INVALID   M15 close > 1.09560 (B) / > 1.09690 (all)\n"
        "BUY-ONLY  close > 1.09864 (H1 CHoCH)"
    )
    ax.text(0.010, 0.20, info, transform=ax.transAxes, va="bottom", ha="left",
            fontsize=7.8, family="monospace", color=TXT, zorder=14,
            bbox=dict(boxstyle="round,pad=0.45", fc="#0d1117", ec=GRID, alpha=0.93))

    step = max(1, n15 // 9)
    ticks = list(range(0, n15, step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([d15["dt"].iloc[i].strftime("%d %b\n%H:%M") for i in ticks],
                       fontsize=8, color="#b2b5be")
    ax.set_ylim(1.0872, 1.1002)

    # ---------------- panel 2: M5 trigger ----------------
    ax5.set_xlim(-1, n5 + 2)
    lo5, hi5 = float(d5["low"].min()), float(d5["high"].max())
    pad5 = (hi5 - lo5) * 0.20 or 0.0004
    ax5.set_ylim(lo5 - pad5, hi5 + pad5)
    ax5.set_title("M5  \u00b7  TRIGGER PANEL  \u2014  body close below the last HL (not a wick) + displacement",
                  loc="left", color=TXT, fontsize=9.5, weight="bold", pad=6)

    _candles(ax5, d5)
    _level(ax5, n5, m15_choch, "#9ca3af", "--", 1.0, "M15 CHoCH 1.09364", fs=7.5,
           alpha=0.8, dy=+pad5 * 0.16)
    _level(ax5, n5, 1.09339, "#26a69a", "--", 1.6, "M5 CHoCH bull 1.09339", fs=8,
           dy=+pad5 * 0.16)
    _level(ax5, n5, pdl, CYAN, ":", 1.4, "M5 swing low / PDL 1.09310", fs=7.5,
           dy=-pad5 * 0.16)

    step5 = max(1, n5 // 8)
    t5 = list(range(0, n5, step5))
    ax5.set_xticks(t5)
    ax5.set_xticklabels([d5["dt"].iloc[i].strftime("%d %b\n%H:%M") for i in t5],
                        fontsize=8, color="#b2b5be")

    # ---------------- titles / footer ----------------
    t0 = d15["dt"].iloc[0].strftime("%d %b %H:%M")
    t1 = d15["dt"].iloc[-1].strftime("%d %b %H:%M")
    fig.text(0.03, 0.962, "%s  \u00b7  CAMPAIGN MAP  \u00b7  %s \u2192 %s" % (symbol, t0, t1),
             color=TXT, fontsize=15, weight="bold")
    fig.text(0.03, 0.936,
             "Sell zones A/B/C \u00b7 BUY-ONLY line \u00b7 M15 structure \u00b7 M5 trigger   |   data: MT5 (read-only)",
             color=MUT, fontsize=8.5)
    fig.text(0.03, 0.016,
             "Sell trigger: M5 body close below the last HL + displacement/FVG \u2192 enter on the retest, SL above the swing high."
             "   |   Above 1.09864 \u2192 buys only (H1 CHoCH); D1 change only above 1.11045.",
             color=AMBER, fontsize=8)

    fig.savefig(path, dpi=dpi, facecolor=BG)
    plt.close(fig)
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol_pos", nargs="?", default=None)
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--out", default="shots/map-EURUSD.png")
    ap.add_argument("--bars15", type=int, default=170)
    ap.add_argument("--bars5", type=int, default=70)
    a = ap.parse_args()
    sym = a.symbol_pos or a.symbol
    print(render_map(sym, a.out, a.bars15, a.bars5))
