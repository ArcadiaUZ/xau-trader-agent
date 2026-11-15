# -*- coding: utf-8 -*-
"""TradingView-uslubidagi PNG renderer: sessions, Asia box, sweeps, FVG, idea levels."""
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.lines import Line2D
from . import config as C
from .engine import session_mask

SESS = [("asia", "#6366f1", 0.11), ("london", "#3b82f6", 0.10), ("ny", "#f97316", 0.10)]

def render(df, path, title, ctx=None, width=1600, height=900, dpi=100):
    ctx = ctx or {}
    df = df.reset_index(drop=True)
    n = len(df); x = np.arange(n)
    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor="#131722")
    ax = fig.add_axes([0.045, 0.075, 0.845, 0.855]); ax.set_facecolor("#131722")
    for s in ax.spines.values():
        s.set_color("#2a2e39")
    ax.tick_params(colors="#b2b5be", labelsize=9)
    ax.grid(True, axis="y", color="#2a2e39", lw=0.6, alpha=0.7); ax.set_axisbelow(True); ax.grid(False, axis="x")

    for name, col, al in (SESS if ctx.get("sessions", True) else []):
        st, en = C.SESSIONS[name]
        m = session_mask(df, st, en)
        idx = np.where(m)[0]
        if len(idx) > 3:
            ax.axvspan(idx[0] - 0.5, idx[-1] + 0.5, color=col, alpha=al, lw=0, zorder=0)
            ax.text(idx[0] + 0.5, df["high"].max(), name.upper(), color=col, fontsize=8, va="top", alpha=0.95)

    # ---- FU / SFU / AFU zonalar (modul 2) ----
    zcolors = {1: "#4c6ef5", 2: "#fa5252", 3: "#f1c415", -1: "#4c6ef5", -2: "#fa5252", -3: "#f1c415"}
    ztxt = {1: "FU", 2: "SFU", 3: "AFU", -1: "FU", -2: "SFU", -3: "AFU"}
    for z in ctx.get("zones") or []:
        try:
            ts = pd.Timestamp(z["time"])
        except Exception:
            continue
        pos = int(df["dt"].searchsorted(ts))
        if pos >= n:
            continue
        x0 = pos if pos >= 0 else 0
        if pos < 0 and not z.get("active"):
            continue
        if z.get("right_time"):
            try:
                x1 = int(df["dt"].searchsorted(pd.Timestamp(z["right_time"])))
            except Exception:
                x1 = x0 + 20
        else:
            x1 = x0 + 20
        x1 = max(x0 + 2, min(n - 1, x1))
        col = zcolors.get(z["code"], "#888888")
        ax.add_patch(Rectangle((x0 - 0.5, z["bottom"]), x1 - x0 + 1, max(z["top"] - z["bottom"], 1e-6),
                     facecolor=col, alpha=0.16, edgecolor=col, lw=1.0,
                     ls="-" if z.get("active") else "-", zorder=1.5))
        lbl = z.get("tf", "") + " " + ztxt.get(z["code"], "")
        y = z["bottom"] if z["code"] > 0 else z["top"]
        ax.text(x0, y, " " + lbl + " ", color="#fff", fontsize=6.5, va="bottom" if z["code"] > 0 else "top",
                bbox=dict(boxstyle="round,pad=0.15", fc=col, ec="none", alpha=0.9), zorder=6)

    asia = ctx.get("asia")
    if asia and asia.get("i1", 0) > asia.get("i0", 0):
        i0, i1 = max(0, asia["i0"]), min(n - 1, asia["i1"])
        ax.add_patch(Rectangle((i0 - 0.5, asia["lo"]), i1 - i0 + 1, asia["hi"] - asia["lo"],
                     facecolor="#6366f1", alpha=0.13, edgecolor="#818cf8", lw=1, zorder=1))
        ax.hlines(asia["hi"], i0 - 0.5, n - 0.5, colors="#ff2e63", lw=1.0, ls="--", zorder=2)
        ax.hlines(asia["lo"], i0 - 0.5, n - 0.5, colors="#08d9d6", lw=1.0, ls="--", zorder=2)
        ax.text(n - 0.5, asia["hi"], " BSL %.2f " % asia["hi"], color="#fff", fontsize=8, va="center",
                bbox=dict(boxstyle="round,pad=0.2", fc="#ff2e63", ec="none"), zorder=7)
        ax.text(n - 0.5, asia["lo"], " SSL %.2f " % asia["lo"], color="#0f172a", fontsize=8, va="center",
                bbox=dict(boxstyle="round,pad=0.2", fc="#08d9d6", ec="none"), zorder=7)

    fvg = ctx.get("fvg")
    if fvg:
        i = min(max(0, fvg["i"]), n - 1); i2 = min(n - 1, i + C.FVG_EXTEND_BARS)
        col = "#facc15"
        ax.add_patch(Rectangle((i - 0.5, fvg["bottom"]), i2 - i + 1, fvg["top"] - fvg["bottom"],
                     facecolor=col, alpha=0.16, edgecolor=col, lw=1, zorder=2))
        ax.text(i2 + 0.5, (fvg["top"] + fvg["bottom"]) / 2, " " + fvg["cls"] + " ", color="#0f172a", fontsize=8,
                va="center", bbox=dict(boxstyle="round,pad=0.2", fc=col, ec="none"), zorder=7)

    rng_all = float(df["high"].max() - df["low"].min()) or 1.0
    for sw in ctx.get("sweeps", []):
        i = sw.get("i", -1)
        if not (0 <= i < n):
            continue
        if sw["kind"] == "BSL":
            ax.annotate("", xy=(i, sw["extreme"]), xytext=(i, sw["extreme"] + rng_all * 0.04),
                        arrowprops=dict(arrowstyle="->", color="#ff2e63", lw=1.6))
            ax.text(i, sw["extreme"] + rng_all * 0.045, "BSL SWEEP %d%%" % int(sw["wick"] * 100),
                    color="#ff2e63", fontsize=7, ha="center", va="bottom")
        else:
            ax.annotate("", xy=(i, sw["extreme"]), xytext=(i, sw["extreme"] - rng_all * 0.04),
                        arrowprops=dict(arrowstyle="->", color="#08d9d6", lw=1.6))
            ax.text(i, sw["extreme"] - rng_all * 0.045, "SSL SWEEP %d%%" % int(sw["wick"] * 100),
                    color="#08d9d6", fontsize=7, ha="center", va="top")

    w = 0.62
    for i, r in zip(x, df.itertuples()):
        c = "#26a69a" if r.close >= r.open else "#ef5350"
        ax.vlines(i, r.low, r.high, color=c, lw=1.0, zorder=3)
        lo_, hi_ = sorted((r.open, r.close))
        ax.add_patch(Rectangle((i - w / 2, lo_), w, max(hi_ - lo_, 1e-9), facecolor=c, edgecolor=c, lw=0.5, zorder=4))

    idea = ctx.get("idea")
    if idea:
        from_i = max(0, idea.get("from_i", n - 60))
        for lvl, col, lbl in ((idea["entry"], "#c9ccd6", "ENTRY %.2f" % idea["entry"]),
                              (idea["sl"], "#ff2e63", "SL %.2f" % idea["sl"]),
                              (idea["tp"], "#26a69a", "TP %.2f 1:5" % idea["tp"])):
            ax.hlines(lvl, from_i, n - 0.3, colors=col, lw=1.3, ls="-.", zorder=6)
            ax.text(n - 0.3, lvl, " " + lbl + " ", color="#0f172a", fontsize=8, va="center",
                    bbox=dict(boxstyle="round,pad=0.2", fc=col, ec="none"), zorder=8)

    # ---- qo'lda chizmalar: trendline / rect / hline / vline / text ----
    def _ts(s):
        t = pd.Timestamp(s)
        return t.tz_localize(C.TZ) if t.tzinfo is None else t
    for d in ctx.get("drawings") or []:
        col = d.get("color", "#e2e8f0"); lw = float(d.get("width", 1.5))
        kind = d.get("kind")
        try:
            if kind in ("rect", "trendline", "arrow"):
                x0 = int(df["dt"].searchsorted(_ts(d["t1"])))
                x1 = int(df["dt"].searchsorted(_ts(d["t2"])))
                if kind == "rect":
                    if x1 < 0 or x0 > n: continue
                    a0 = max(-1, x0); a1 = min(n - 1, x1)
                    ax.add_patch(Rectangle((a0 - 0.5, min(d["p1"], d["p2"])), a1 - a0 + 1,
                                 abs(d["p1"] - d["p2"]), facecolor=col, alpha=0.10,
                                 edgecolor=col, lw=lw, zorder=2.5))
                    if d.get("label"):
                        ax.text(a0, max(d["p1"], d["p2"]), " " + d["label"] + " ", color="#fff", fontsize=7.5,
                                va="bottom", bbox=dict(boxstyle="round,pad=0.2", fc=col, ec="none"), zorder=8)
                else:
                    xs = [x0, x1]
                    if d.get("extend") and x1 < n - 1:
                        xs = [x0, n - 1]
                    ax.plot(xs, [d["p1"], d["p2"]], color=col, lw=lw + 0.4,
                            ls="-" if d.get("style", "solid") == "solid" else "--", zorder=2.6)
                    if d.get("label"):
                        ax.text(xs[-1], d["p2"], " " + d["label"] + " ", color=col, fontsize=7.5,
                                va="bottom", ha="right", zorder=8)
            elif kind == "hline":
                ax.axhline(d["p"], color=col, lw=lw, ls="--", zorder=2.4)
                ax.text(n - 0.3, d["p"], " " + (d.get("label") or "%.2f" % d["p"]) + " ",
                        color="#0f172a", fontsize=7.5, va="center",
                        bbox=dict(boxstyle="round,pad=0.2", fc=col, ec="none"), zorder=8)
            elif kind == "vline":
                x = int(df["dt"].searchsorted(_ts(d["t"])))
                if 0 <= x < n:
                    ax.axvline(x, color=col, lw=lw, ls="--", zorder=2.4)
            elif kind == "text":
                x = int(df["dt"].searchsorted(_ts(d["t"])))
                if 0 <= x < n:
                    ax.text(x, d["p"], " " + str(d.get("text") or d.get("label")) + " ", color="#fff",
                            fontsize=7.5, bbox=dict(boxstyle="round,pad=0.25", fc=col, ec="none"), zorder=8)
        except Exception:
            continue

    last = df.iloc[-1]
    ax.text(n - 0.3, last.close, " %.2f " % last.close, color="#fff", fontsize=9, va="center", ha="left",
            bbox=dict(boxstyle="round,pad=0.25", fc="#2962ff", ec="none"), zorder=9)

    step = max(1, n // 9); ticks = list(range(0, n, step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([df["dt"].iloc[i].strftime("%d %b\n%H:%M") for i in ticks], fontsize=8, color="#b2b5be")
    ax.set_xlim(-1, n + 8)
    pad = (df["high"].max() - df["low"].min()) * 0.07 or 1
    ax.set_ylim(df["low"].min() - pad, df["high"].max() + pad)
    ax.yaxis.tick_right(); ax.yaxis.set_label_position("right")

    h = [Line2D([0], [0], color="#26a69a", lw=6, label="Bull"), Line2D([0], [0], color="#ef5350", lw=6, label="Bear"),
         Line2D([0], [0], color="#ff2e63", lw=1.2, ls="--", label="Asia High / BSL"),
         Line2D([0], [0], color="#08d9d6", lw=1.2, ls="--", label="Asia Low / SSL"),
         Line2D([0], [0], color="#facc15", lw=6, alpha=0.5, label="FVG / FU zone")]
    ax.legend(handles=h, loc="upper left", fontsize=8, facecolor="#1e222d", edgecolor="#2a2e39",
              labelcolor="#d1d4dc", framealpha=0.9)

    dash = ctx.get("dashboard") or []
    if dash:
        txt = chr(10).join(dash)
        ax.text(0.012, 0.985, txt, transform=ax.transAxes, va="top", ha="left", fontsize=7.2,
                family="monospace", color="#d1d4dc", zorder=11,
                bbox=dict(boxstyle="round,pad=0.45", fc="#0d1117", ec="#2a2e39", alpha=0.88))

    t0 = df["dt"].iloc[0].strftime("%d %b %H:%M"); t1 = df["dt"].iloc[-1].strftime("%d %b %H:%M")
    fig.text(0.045, 0.955, title + "  ·  " + t0 + " → " + t1 + " (UTC+5)  ·  " + str(n) + " bars",
             color="#d1d4dc", fontsize=13, weight="bold")
    fig.text(0.045, 0.925, "Asia 05:00-11:00 · London KZ 11:30-14:00 · NY KZ 16:30-19:00 · data: Exness MT5 demo (read-only)",
             color="#787b86", fontsize=8)
    fig.savefig(path, dpi=dpi); plt.close(fig)
    return path
