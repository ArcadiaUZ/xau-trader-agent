# -*- coding: utf-8 -*-
"""BTCUSD paper scalper (no order sending): M5 structure break + retest into FVG/OB,
H1 bias filter, M1 simulation with real demo spread. Backtest or live paper modes."""
import argparse
import json
import os
import time
from datetime import datetime, timedelta

import MetaTrader5 as mt5

from . import config as C

TFS = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5, "H1": mt5.TIMEFRAME_H1}


def _close_time(rate, secs):
    return int(rate["time"]) + secs


class Structure:
    """Confirmed pivots (k=2) and trend = direction of the last break."""

    def __init__(self, k=2):
        self.k = k
        self.bars = []
        self.H = []
        self.L = []
        self.trend = None
        self.last_hi = None          # (idx, price)
        self.last_lo = None
        self.protected_low = None
        self.protected_high = None
        self.pending_break = None    # (dir, level, pivot_idx) from the latest close

    def add(self, rate):
        self.bars.append(rate)
        self.H.append(rate["high"])
        self.L.append(rate["low"])
        self.pending_break = None
        i = len(self.bars) - 1
        p = i - self.k
        if p < self.k:
            return
        H, L = self.H, self.L
        win_h = H[p - self.k:p + self.k + 1]
        win_l = L[p - self.k:p + self.k + 1]
        if H[p] == max(win_h) and H[p] > max(H[p - self.k:p]) and H[p] > max(H[p + 1:p + self.k + 1]):
            if self.last_hi is None or p > self.last_hi[0]:
                self.last_hi = (p, H[p])
        if L[p] == min(win_l) and L[p] < min(L[p - self.k:p]) and L[p] < min(L[p + 1:p + self.k + 1]):
            if self.last_lo is None or p > self.last_lo[0]:
                self.last_lo = (p, L[p])

        c = rate["close"]
        if self.trend == "bull":
            if self.last_lo and self.last_lo[0] > 0 and self.protected_low is not None:
                self.protected_low = max(self.protected_low, self.last_lo[1])
            if self.last_hi and self.last_hi[0] < i and c > self.last_hi[1]:
                self.pending_break = ("bull", self.last_hi[1], self.last_hi[0])
                self.last_hi = None
            if self.protected_low is not None and c < self.protected_low:
                self.trend = "bear"
                self.protected_low = None
                self.protected_high = self.last_hi[1] if self.last_hi else c
        elif self.trend == "bear":
            if self.last_hi and self.protected_high is not None:
                self.protected_high = min(self.protected_high, self.last_hi[1])
            if self.last_lo and self.last_lo[0] < i and c < self.last_lo[1]:
                self.pending_break = ("bear", self.last_lo[1], self.last_lo[0])
                self.last_lo = None
            if self.protected_high is not None and c > self.protected_high:
                self.trend = "bull"
                self.protected_high = None
                self.protected_low = self.last_lo[1] if self.last_lo else c
        else:
            if self.last_hi and self.last_hi[0] < i and c > self.last_hi[1]:
                self.trend = "bull"
                self.pending_break = ("bull", self.last_hi[1], self.last_hi[0])
                self.protected_low = self.last_lo[1] if self.last_lo else min(L[max(0, i - 20):i + 1])
                self.last_hi = None
            elif self.last_lo and self.last_lo[0] < i and c < self.last_lo[1]:
                self.trend = "bear"
                self.pending_break = ("bear", self.last_lo[1], self.last_lo[0])
                self.protected_high = self.last_hi[1] if self.last_hi else max(H[max(0, i - 20):i + 1])
                self.last_lo = None


def build_zone(bars, direction, pivot_idx, i):
    """FVG created in the break leg; fallback to the last opposite candle (OB)."""
    start = max(pivot_idx + 1, i - 14)
    H = [b["high"] for b in bars]
    L = [b["low"] for b in bars]
    if direction == "bull":
        for j in range(i, start, -1):
            if L[j] > H[j - 2]:
                return ("FVG", H[j - 2], L[j])
        for j in range(i, start, -1):
            if bars[j]["close"] < bars[j]["open"]:
                return ("OB", L[j], H[j])
    else:
        for j in range(i, start, -1):
            if H[j] < L[j - 2]:
                return ("FVG", H[j], L[j - 2])
        for j in range(i, start, -1):
            if bars[j]["close"] > bars[j]["open"]:
                return ("OB", L[j], H[j])
    return None


class PaperScalper:
    def __init__(self, symbol, spread, tp_r=2.0, min_r_spread=1.2, min_tp_spread=2.5,
                 expiry=8, max_hold=90, strict_h1=False, min_body_atr=0.0):
        self.symbol = symbol
        self.spread = spread
        self.tp_r = tp_r
        self.min_r_spread = min_r_spread
        self.min_tp_spread = min_tp_spread
        self.expiry = expiry
        self.max_hold = max_hold
        self.strict_h1 = strict_h1
        self.min_body_atr = min_body_atr
        self.h1 = Structure()
        self.m5 = Structure()
        self.pending = None
        self.pos = None
        self.m1_count = 0
        self.trades = []
        self.events = []

    def _event(self, kind, **kw):
        kw["kind"] = kind
        kw["time"] = int(kw.get("time") or time.time())
        self.events.append(kw)
        stamp = datetime.fromtimestamp(kw["time"]).strftime("%m-%d %H:%M")
        if kind == "signal":
            print("[%s] SIGNAL %s %s %s entry=%.2f sl=%.2f tp=%.2f R=%.2f spread=%.2f"
                  % (stamp, kw["tf"], kw["side"], kw["zone_kind"], kw["entry"], kw["sl"], kw["tp"], kw["R"], self.spread))
        elif kind == "fill":
            print("[%s] FILL  %s @ %.2f (sl %.2f tp %.2f)" % (stamp, kw["side"], kw["price"], kw["sl"], kw["tp"]))
        elif kind == "exit":
            print("[%s] EXIT  %s @ %.2f reason=%s R=%.2f usd=%.2f"
                  % (stamp, kw["side"], kw["price"], kw["reason"], kw["R"], kw["pnl"]))
        elif kind == "cancel":
            print("[%s] CANCEL %s" % (stamp, kw["reason"]))

    def on_h1(self, rate, warmup=False):
        self.h1.add(rate)

    def on_m5(self, rate, warmup=False):
        self.m5.add(rate)
        if warmup:
            return
        brk = self.m5.pending_break
        if not brk or self.pending or self.pos:
            return
        side, level, pivot_idx = brk
        if self.h1.trend:
            if self.h1.trend != side:
                return
        elif self.strict_h1:
            return
        bars = self.m5.bars
        if self.min_body_atr > 0 and len(bars) >= 21:
            atr = sum(b["high"] - b["low"] for b in bars[-20:]) / 20.0
            if atr > 0 and abs(rate["close"] - rate["open"]) / atr < self.min_body_atr:
                return
        zone = build_zone(self.m5.bars, side, pivot_idx, len(self.m5.bars) - 1)
        if not zone:
            return
        kind, lo, hi = zone
        close = rate["close"]
        if side == "bull" and hi >= close:
            return
        if side == "bear" and lo <= close:
            return
        entry = (lo + hi) / 2.0
        buf = 0.5 * self.spread
        if side == "bull":
            sl = lo - buf
            R = entry - sl
            tp = entry + self.tp_r * R
        else:
            sl = hi + buf
            R = sl - entry
            tp = entry - self.tp_r * R
        if R < self.min_r_spread * self.spread or (tp - entry if side == "bull" else entry - tp) < self.min_tp_spread * self.spread:
            return
        self.pending = dict(side=side, entry=entry, sl=sl, tp=tp, R=R, kind=kind,
                            lo=lo, hi=hi, tick=0, created=rate["time"])
        self._event("signal", time=_close_time(rate, 300), tf="M5", side=side,
                    zone_kind=kind, entry=entry, sl=sl, tp=tp, R=R, zone=(lo, hi))

    def _fill(self, ts, price):
        p = self.pending
        self.pos = dict(side=p["side"], entry=price, sl=p["sl"], tp=p["tp"], R=p["R"],
                        zone_kind=p["kind"], opened=ts, m1=0)
        self.pending = None
        self._event("fill", time=ts, side=self.pos["side"], price=price, sl=self.pos["sl"], tp=self.pos["tp"])

    def _close(self, ts, price, reason):
        p = self.pos
        d = 1 if p["side"] == "bull" else -1
        R = (price - p["entry"]) * d / p["R"]
        pnl = (price - p["entry"]) * d * 0.1  # 0.1 lot, contract = 1 BTC
        self.trades.append(dict(side=p["side"], entry=p["entry"], exit=price, sl=p["sl"], tp=p["tp"],
                                R=round(R, 2), pnl_usd=round(pnl, 2), reason=reason,
                                opened=int(p["opened"]), closed=ts, zone=p["zone_kind"],
                                spread=self.spread))
        self._event("exit", time=ts, side=p["side"], price=price, reason=reason, R=R, pnl=pnl)
        self.pos = None

    def on_m1(self, rate):
        self.m1_count += 1
        ts = _close_time(rate, 60)
        if self.pending:
            p = self.pending
            p["tick"] += 1
            if p["tick"] > self.expiry * 5:
                self._event("cancel", time=ts, reason="expired")
                self.pending = None
            else:
                if p["side"] == "bull" and rate["low"] <= p["entry"] <= rate["high"]:
                    self._fill(ts, p["entry"] + self.spread)
                elif p["side"] == "bear" and rate["low"] <= p["entry"] <= rate["high"]:
                    self._fill(ts, p["entry"])
            if self.pending:
                invalid = (p["side"] == "bull" and rate["close"] < p["lo"]) or \
                          (p["side"] == "bear" and rate["close"] > p["hi"])
                if invalid:
                    self._event("cancel", time=ts, reason="invalidated")
                    self.pending = None
        if self.pos:
            p = self.pos
            p["m1"] += 1
            if p["side"] == "bull":
                if rate["low"] <= p["sl"]:
                    self._close(ts, p["sl"], "sl")
                elif rate["high"] >= p["tp"]:
                    self._close(ts, p["tp"], "tp")
                elif p["m1"] >= self.max_hold:
                    self._close(ts, rate["close"], "time")
            else:
                if rate["high"] + self.spread >= p["sl"]:
                    self._close(ts, p["sl"], "sl")
                elif rate["low"] + self.spread <= p["tp"]:
                    self._close(ts, p["tp"], "tp")
                elif p["m1"] >= self.max_hold:
                    self._close(ts, rate["close"], "time")

    def on_tick(self, bid, ask):
        ts = int(time.time())
        if self.pending:
            p = self.pending
            if p["side"] == "bull" and bid <= p["entry"]:
                self._fill(ts, ask)
            elif p["side"] == "bear" and ask >= p["entry"]:
                self._fill(ts, bid)
        if self.pos:
            p = self.pos
            if p["side"] == "bull":
                if bid <= p["sl"]:
                    self._close(ts, bid, "sl")
                elif bid >= p["tp"]:
                    self._close(ts, bid, "tp")
            else:
                if ask >= p["sl"]:
                    self._close(ts, ask, "sl")
                elif ask <= p["tp"]:
                    self._close(ts, ask, "tp")

    def summary(self):
        tr = self.trades
        if not tr:
            return dict(trades=0)
        Rs = [t["R"] for t in tr]
        wins = [r for r in Rs if r > 0]
        losses = [r for r in Rs if r <= 0]
        gross_w = sum(wins)
        gross_l = abs(sum(losses))
        eq = peak = dd = 0.0
        for r in Rs:
            eq += r
            peak = max(peak, eq)
            dd = min(dd, eq - peak)
        return dict(trades=len(tr), wins=len(wins), losses=len(losses),
                    winrate=round(100.0 * len(wins) / len(tr), 1),
                    total_R=round(sum(Rs), 2), avg_R=round(sum(Rs) / len(tr), 2),
                    profit_factor=round(gross_w / gross_l, 2) if gross_l else None,
                    max_dd_R=round(dd, 2), pnl_usd=round(sum(t["pnl_usd"] for t in tr), 2),
                    avg_spread=round(sum(t["spread"] for t in tr) / len(tr), 2))


def _load(symbol, tf, n):
    r = mt5.copy_rates_from_pos(symbol, TFS[tf], 0, n)
    if r is None or len(r) == 0:
        raise SystemExit("no rates %s %s: %s" % (symbol, tf, mt5.last_error()))
    return list(r)


def _spread(symbol):
    si = mt5.symbol_info(symbol)
    return round(si.ask - si.bid, 2)


def backtest(symbol, days, tp_r, min_r_spread=1.2, strict_h1=False, min_body_atr=0.0):
    m1 = _load(symbol, "M1", days * 24 * 60 + 300)
    m5 = _load(symbol, "M5", days * 24 * 12 + 100)
    h1 = _load(symbol, "H1", days * 24 + 100)
    sp = _spread(symbol)
    print("backtest %s last %d days, spread used %.2f USD (constant), %d M1 bars" % (symbol, days, sp, len(m1)))
    eng = PaperScalper(symbol, sp, tp_r=tp_r, min_r_spread=min_r_spread,
                       strict_h1=strict_h1, min_body_atr=min_body_atr)
    q5, qh = 0, 0
    for bar in m1:
        t = _close_time(bar, 60)
        while qh < len(h1) and _close_time(h1[qh], 3600) <= t:
            eng.on_h1(h1[qh])
            qh += 1
        while q5 < len(m5) and _close_time(m5[q5], 300) <= t:
            eng.on_m5(m5[q5])
            q5 += 1
        eng.on_m1(bar)
    summ = eng.summary()
    print("\nSUMMARY", json.dumps(summ, ensure_ascii=False))
    return eng, summ


def live(symbol, minutes, tp_r, min_r_spread=1.2, strict_h1=False, min_body_atr=0.0):
    until = time.time() + minutes * 60
    sp = _spread(symbol)
    print("live paper %s for %d min, spread now %.2f USD (no orders are sent)" % (symbol, minutes, sp))
    eng = PaperScalper(symbol, sp, tp_r=tp_r, min_r_spread=min_r_spread,
                       strict_h1=strict_h1, min_body_atr=min_body_atr)
    m1 = _load(symbol, "M1", 500)
    m5 = _load(symbol, "M5", 500)
    h1 = _load(symbol, "H1", 300)
    seen1 = {b["time"] for b in m1[:-1]}
    seen5 = {b["time"] for b in m5}
    seenh = {b["time"] for b in h1}
    last1 = m1[-2]["time"] if len(m1) > 1 else 0
    for b in m5[-80:-1]:
        eng.on_m5(b, warmup=True)
    for b in h1[-40:-1]:
        eng.on_h1(b, warmup=True)
    while time.time() < until:
        m1 = _load(symbol, "M1", 50)
        m5 = _load(symbol, "M5", 50)
        h1 = _load(symbol, "H1", 50)
        for b in m5:
            if b["time"] not in seen5 and b["time"] != m5[-1]["time"]:
                seen5.add(b["time"])
                eng.on_m5(b)
        for b in h1:
            if b["time"] not in seenh and b["time"] != h1[-1]["time"]:
                seenh.add(b["time"])
                eng.on_h1(b)
        for b in m1:
            if b["time"] > last1 and b["time"] != m1[-1]["time"]:
                last1 = b["time"]
                eng.on_m1(b)
        tick = mt5.symbol_info_tick(symbol)
        if tick:
            eng.on_tick(tick.bid, tick.ask)
        time.sleep(3)
    summ = eng.summary()
    print("\nSUMMARY", json.dumps(summ, ensure_ascii=False))
    return eng, summ


def _write(eng, summ, tag):
    os.makedirs(C.REPORTS_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = os.path.join(C.REPORTS_DIR, "paper-btc-%s-%s" % (tag, stamp))
    with open(base + ".jsonl", "w", encoding="utf-8") as f:
        for t in eng.trades:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write("# BTCUSD paper scalp - %s\n\n" % tag)
        f.write("spread: %.2f USD | tp_r: %s\n\n" % (eng.spread, eng.tp_r))
        f.write("```json\n%s\n```\n" % json.dumps(summ, ensure_ascii=False, indent=1))
        f.write("\n| time | side | entry | exit | R | usd | reason |\n|---|---|---|---|---|---|---|\n")
        for t in eng.trades:
            f.write("| %s | %s | %.2f | %.2f | %.2f | %.2f | %s |\n" % (
                datetime.fromtimestamp(t["closed"]).strftime("%m-%d %H:%M"), t["side"],
                t["entry"], t["exit"], t["R"], t["pnl_usd"], t["reason"]))
    print("written:", base + ".md")
    return base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["backtest", "live"])
    ap.add_argument("--symbol", default="BTCUSDm")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--minutes", type=int, default=30)
    ap.add_argument("--tp-r", type=float, default=2.0)
    ap.add_argument("--min-r-spread", type=float, default=1.2)
    ap.add_argument("--strict-h1", action="store_true")
    ap.add_argument("--min-body-atr", type=float, default=0.0)
    args = ap.parse_args()
    if not mt5.initialize():
        raise SystemExit("MT5 init failed: %s" % (mt5.last_error(),))
    try:
        mt5.symbol_select(args.symbol, True)
        kwargs = dict(min_r_spread=args.min_r_spread, strict_h1=args.strict_h1,
                      min_body_atr=args.min_body_atr)
        if args.mode == "backtest":
            eng, summ = backtest(args.symbol, args.days, args.tp_r, **kwargs)
        else:
            eng, summ = live(args.symbol, args.minutes, args.tp_r, **kwargs)
        _write(eng, summ, args.mode)
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()