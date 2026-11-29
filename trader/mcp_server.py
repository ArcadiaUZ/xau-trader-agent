# -*- coding: utf-8 -*-
"""xau-trader MCP server (stdio). Tools: data, MTF tahlil, render, chizmalar, risk."""
import json, os
import pandas as pd
from mcp.server.fastmcp import FastMCP
from . import config as C
from . import mt5_io as io
from . import engine as E
from . import render as R
from . import drawings as DW
from . import zones as Z

mcp = FastMCP("xau-trader")

def _j(o):
    return json.dumps(o, ensure_ascii=False, default=str)

def _open():
    sym = io.connect()
    mt5.initialize()
    return sym

import MetaTrader5 as mt5

@mcp.tool()
def xau_status() -> str:
    """MT5 demo holati: akkaunt, symbol, spread, oxirgi bar, risk limitlari."""
    sym = io.connect()
    try:
        a = io.account()
        return _j(dict(symbol=sym, account=a, spec=io.symbol_spec(sym), spread_usd=io.spread_usd(sym),
                       risk=io.risk_state(sym), last_bar=str(io.rates(sym, "M5", 1)["dt"].iloc[-1])))
    finally:
        io.shutdown()

@mcp.tool()
def xau_candles(tf: str = "M5", count: int = 300) -> str:
    """Raw OHLCV (JSON). tf: M1/M5/M15/M30/H1/H4/D1."""
    sym = io.connect()
    try:
        df = io.rates(sym, tf.upper(), int(count)).tail(int(count))
        return _j(dict(symbol=sym, tf=tf.upper(), bars=len(df),
                       rows=[dict(t=str(r.dt), o=float(r.open), h=float(r.high), l=float(r.low),
                                  c=float(r.close), v=float(r.tick_volume)) for r in df.itertuples()]))
    finally:
        io.shutdown()

@mcp.tool()
def xau_analyze() -> str:
    """To'liq tahlil: Asia box, sweep, FU/SFU/AFU zonalar, MTF bias, idea (entry/SL/TP/lot)."""
    sym = io.connect()
    try:
        return _j(E.analysis(sym))
    finally:
        io.shutdown()

@mcp.tool()
def xau_mtf() -> str:
    """Ko'p timeframe xulosa: H4/M15/M5/M1 bias, ATR, CVD divergensiya, aktiv zonalar."""
    sym = io.connect()
    try:
        st = Z.stack(sym, keep=3)
        act = {tf: {s: (st[tf]["active"][s] or None) for s in ("bull", "bear")} for tf in st}
        return _j(dict(mtf=E.mtf_summary(sym), zones_active=act))
    finally:
        io.shutdown()

def _ctx(tf, bars):
    sym = io.connect()
    df = io.rates(sym, tf, bars)
    ctx = dict(drawings=DW.list_all(tf))
    dates = set(df["dt"].dt.date.astype(str))
    boxes = E.asia_boxes(io.rates(sym, "M5", 3500))
    cand = [b for b in boxes if b["date"] in dates]
    box = cand[-1] if cand else None
    if tf in ("M5", "M15") and box:
        start = pd.Timestamp(box["date"] + " 05:00").tz_localize(C.TZ)
        end = pd.Timestamp(box["date"] + " 11:00").tz_localize(C.TZ)
        sub = df[(df["dt"] >= start) & (df["dt"] < end)]
        if len(sub):
            ctx["asia"] = dict(hi=box["hi"], lo=box["lo"], i0=int(sub.index[0]), i1=int(sub.index[-1]))
    st = Z.stack(sym, keep=3)
    pol = {"H4": (["H4", "H3", "H2", "H1"], 2), "M15": (["H4", "H3", "H2", "H1", "M30", "M15"], 3),
           "M5": (["H4", "H3", "H2", "H1", "M30", "M15", "M5"], 4), "M1": (["M15", "M5", "M1"], 4)}
    tfs, lim = pol.get(tf, (["M15", "M5"], 3))
    zz = []
    for t in tfs:
        zz.extend((st.get(t) or {}).get("zones", [])[-lim:])
    ctx["zones"] = zz
    if tf == "H4":
        ctx["sessions"] = False
    return sym, df, ctx

@mcp.tool()
def xau_render(tf: str = "M5", bars: int = 220, width: int = 1600, height: int = 900) -> str:
    """TradingView-uslubidagi PNG render. Qaytaradi: fayl yo'li."""
    import pandas as pd
    sym, df, ctx = _ctx(tf.upper(), int(bars))
    try:
        p = os.path.join(C.SHOTS_DIR, "mcp-%s-%s.png" % (tf.upper(), __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M%S")))
        R.render(df, p, sym + " · " + tf.upper(), ctx, int(width), int(height))
        return _j(dict(path=p, tf=tf.upper(), bars=len(df), zones=len(ctx.get("zones", [])),
                       drawings=len(ctx.get("drawings", []))))
    finally:
        io.shutdown()

@mcp.tool()
def draw_rect(tf: str, t1: str, p1: float, t2: str, p2: float, label: str = "", color: str = "#fa5252") -> str:
    """To'rtburchak zona (masalan H4 'muhim zona'). t1/t2: 'YYYY-MM-DD HH:MM'."""
    return _j(DW.add("rect", tf, label=label, color=color, t1=t1, p1=p1, t2=t2, p2=p2))

@mcp.tool()
def draw_trendline(tf: str, t1: str, p1: float, t2: str, p2: float, label: str = "",
                   color: str = "#facc15", extend: bool = False) -> str:
    """Trendline (extend=True -> o'ngga davom etadi)."""
    return _j(DW.add("trendline", tf, label=label, color=color, t1=t1, p1=p1, t2=t2, p2=p2, extend=extend))

@mcp.tool()
def draw_hline(tf: str, price: float, label: str = "", color: str = "#facc15") -> str:
    """Gorizontal daraja."""
    return _j(DW.add("hline", tf, label=label, color=color, p=price))

@mcp.tool()
def draw_vline(tf: str, t: str, label: str = "", color: str = "#94a3b8") -> str:
    """Vertikal chiziq (vaqt)."""
    return _j(DW.add("vline", tf, label=label, color=color, t=t))

@mcp.tool()
def draw_text(tf: str, t: str, price: float, text: str, color: str = "#ffffff") -> str:
    """Chart ustiga izoh yozish."""
    return _j(DW.add("text", tf, label=text, color=color, t=t, p=price, text=text))

@mcp.tool()
def drawings_list(tf: str = "") -> str:
    """Barcha chizmalar (tf bo'yicha filtr)."""
    return _j(DW.list_all(tf or None))

@mcp.tool()
def drawings_delete(drawing_id: str) -> str:
    """Bitta chizmани o'chirish."""
    return _j(DW.delete(drawing_id))

@mcp.tool()
def drawings_clear(tf: str = "") -> str:
    """Chizmalarni tozalash (tf berilsa faqat o'sha TF)."""
    return _j(DW.clear(tf or None))

@mcp.tool()
def smc_analyze(symbol: str = "EURUSD", render: bool = True, bars: int = 240) -> str:
    """SMC tahlil (istalgan MT5 symbol): BOS/CHoCH, OB, FVG, likvidlik, premium/discount, kirish rejasi.

    symbol: EURUSD / GBPUSD / XAUUSD ...  render=True -> H4/H1/M15 PNG chartlar.
    """
    from . import smc as S
    from . import smc_render as SR
    a = S.analyze(symbol)
    charts = []
    if render:
        for tf in ("H4", "H1", "M15"):
            df = io.rates(symbol, tf, 1200)
            p = os.path.join(C.SHOTS_DIR, "smc-%s-%s.png" % (symbol, tf))
            SR.render(df, a, tf, p, bars=int(bars))
            charts.append(p)
    a["charts"] = charts
    return _j(a)


@mcp.tool()
def smc_scan(symbols: str = "EURUSD,XAUUSD,GBPUSD", render: bool = False) -> str:
    """Bir nechta symbol uchun qisqa SMC xulosa: bias, PDH/PDL, eng yaxshi scenario."""
    from . import smc as S
    out = []
    for sym in [s.strip() for s in symbols.split(",") if s.strip()]:
        try:
            a = S.analyze(sym)
            plan = a["plan"]
            best = plan["scenarios"][0] if plan["scenarios"] else None
            out.append(dict(symbol=sym, price=a["price"]["bid"], mtf=a["mtf"],
                            htf=plan["htf_bias"], intraday=plan["intraday_bias"],
                            pdh=a["liquidity"]["pdh"], pdl=a["liquidity"]["pdl"],
                            best=({k: best[k] for k in ("name", "side", "entry", "sl", "tp1",
                                                        "rr_tp1", "score")} if best else None)))
        except Exception as e:  # noqa: BLE001
            out.append(dict(symbol=sym, error=str(e)))
    return _j(out)


@mcp.tool()
def xau_risk_state() -> str:
    """Risk holati: kunlik PnL, limitlar, ochiq pozitsiyalar, qolgan savdo soni."""
    sym = io.connect()
    try:
        return _j(io.risk_state(sym))
    finally:
        io.shutdown()

@mcp.tool()
def xau_tick(live: bool = False, render: bool = False) -> str:
    """Agentic tick: tahlil -> qaror -> ijro (live=False -> dry-run) -> journal -> keyingi wake vaqti."""
    from . import loop as L
    r = L.tick(live=bool(live), render=bool(render))
    return _j(r)

@mcp.tool()
def xau_daily_report(date: str = "") -> str:
    """21:00 kunlik hisobot: savdolar, statistika, risk, ertangi reja. JOURNAL.md + reports/ ga yozadi."""
    from . import journal as J
    return _j(J.daily_report(date or None))

@mcp.tool()
def journal_append(text: str, title: str = "IZOH") -> str:
    """Journal'ga qo'lda yozuv qo'shish (sabab, kuzatuv, xulosa)."""
    from . import journal as J
    return _j(J.log_block(title, [text]))

@mcp.tool()
def xau_flat(live: bool = False) -> str:
    """Barcha pozitsiya + pending orderlarni yopish (20:45 hard-flat). live=False -> dry-run."""
    sym = io.connect()
    try:
        return _j(dict(close=io.close_all(sym, dry_run=not live), cancel=io.cancel_all(sym, dry_run=not live)))
    finally:
        io.shutdown()

@mcp.tool()
def xau_loop_state() -> str:
    """Loop holati: state.json + oxirgi tick natijasi (qaror, next_wake)."""
    import json as _json
    st = {}
    try:
        with open(C.STATE_FILE, encoding="utf-8") as f:
            st = _json.load(f)
    except Exception:
        pass
    last = None
    p = os.path.join(C.SHOTS_DIR, "loop-last.json")
    try:
        with open(p, encoding="utf-8") as f:
            last = _json.load(f)
    except Exception:
        pass
    return _j(dict(state=st, last_tick=last))

def main():
    mcp.run()


if __name__ == "__main__":
    main()
