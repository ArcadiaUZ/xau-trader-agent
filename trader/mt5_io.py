# -*- coding: utf-8 -*-
"""MT5 IO: read-only data + DEMO-only execution, hard-guarded."""
import math
import MetaTrader5 as mt5
import pandas as pd
from . import config as C

TFS = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5, "M15": mt5.TIMEFRAME_M15,
       "M30": mt5.TIMEFRAME_M30, "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1}

class TradingBlocked(Exception):
    pass

def connect():
    if not mt5.initialize():
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    symbol = None
    for cand in C.SYMBOL_CANDIDATES:
        if mt5.symbol_info(cand):
            symbol = cand
            break
    if not symbol:
        raise SystemExit("gold symbol not found on this account")
    mt5.symbol_select(symbol, True)
    return symbol

def shutdown():
    try:
        mt5.shutdown()
    except Exception:
        pass

def account():
    ai = mt5.account_info()
    if ai is None:
        raise SystemExit("account_info failed")
    mode = {0: "DEMO", 1: "CONTEST", 2: "REAL"}.get(ai.trade_mode, str(ai.trade_mode))
    return dict(login=ai.login, server=ai.server, mode=mode, currency=ai.currency,
                balance=ai.balance, equity=ai.equity, margin_free=ai.margin_free,
                leverage=ai.leverage, trade_allowed=ai.trade_allowed)

def guard():
    """Har qanday execution oldidan: demo + ruxsat etilgan login."""
    a = account()
    if a["login"] in getattr(C, "BLOCKED_LOGINS", []):
        raise TradingBlocked(f"login {a['login']} qora ro'yxatda - hech qanday buyruq yuborilmaydi")
    if a["login"] not in C.ALLOWED_LOGINS:
        raise TradingBlocked(f"login {a['login']} ruxsat etilmagan (faqat {C.ALLOWED_LOGINS}); "
                             f"XAU_TRADER_LOGINS env ni o'rnating")
    if a["mode"] not in C.ALLOWED_TRADE_MODES:
        raise TradingBlocked(f"trade_mode={a['mode']} bloklangan (faqat DEMO)")
    if not a["trade_allowed"]:
        raise TradingBlocked("trade_allowed=False")
    return a

def symbol_spec(symbol):
    si = mt5.symbol_info(symbol)
    return dict(name=si.name, digits=si.digits, point=si.point, spread=si.spread,
                contract=si.trade_contract_size, tick_value=si.trade_tick_value,
                tick_size=si.trade_tick_size, min_lot=si.volume_min,
                lot_step=si.volume_step, max_lot=si.volume_max,
                stops_level=getattr(si, "trade_stops_level", 0))

def rates(symbol, tf, count):
    r = mt5.copy_rates_from_pos(symbol, TFS[tf], 0, count)
    if r is None or len(r) == 0:
        raise SystemExit(f"no rates {symbol} {tf}: {mt5.last_error()}")
    df = pd.DataFrame(r).reset_index(drop=True)
    df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(C.TZ)
    df["min"] = df["dt"].dt.hour * 60 + df["dt"].dt.minute
    df["date"] = df["dt"].dt.date
    return df

def symbol_info_tick_price(symbol):
    t = mt5.symbol_info_tick(symbol)
    if t is None:
        return dict(bid=None, ask=None, time=None)
    return dict(bid=t.bid, ask=t.ask, time=t.time)

def spread_usd(symbol):
    si = mt5.symbol_info(symbol)
    return round((si.ask - si.bid), 3) if si else None

def lot_for_risk(symbol, entry, sl, balance):
    """0.5% risk -> lot size (stepga yaxlitlab pastga)."""
    si = mt5.symbol_info(symbol)
    dist = abs(float(entry) - float(sl))
    if dist <= 0:
        return 0.0, 0.0
    per_unit = (si.trade_tick_value / si.trade_tick_size) if si.trade_tick_size else 1.0
    risk_per_lot = dist * per_unit
    target = balance * C.PER_TRADE_RISK_PCT / 100.0
    lot = target / risk_per_lot if risk_per_lot > 0 else 0.0
    step = si.volume_step or 0.01
    lot = math.floor(lot / step) * step
    lot = max(0.0, min(lot, si.volume_max))
    if lot < si.volume_min:
        return 0.0, 0.0
    lot = round(lot, 2)
    return lot, round(lot * risk_per_lot, 2)

def positions(symbol=None):
    ps = mt5.positions_get(symbol=symbol) if symbol else mt5.positions_get()
    return [dict(ticket=p.ticket, symbol=p.symbol, type="BUY" if p.type == 0 else "SELL",
                 volume=p.volume, price_open=p.price_open, sl=p.sl, tp=p.tp,
                 profit=p.profit, comment=p.comment, time=p.time) for p in (ps or [])]

def orders(symbol=None):
    os_ = mt5.orders_get(symbol=symbol) if symbol else mt5.orders_get()
    return [dict(ticket=o.ticket, symbol=o.symbol, type=o.type, volume=o.volume_current,
                 price=o.price_open, sl=o.sl, tp=o.tp, comment=o.comment) for o in (os_ or [])]

def today_realized_pnl():
    import datetime
    now = datetime.datetime.now(C.TZ)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    frm = int(start.astimezone(datetime.timezone.utc).timestamp())
    to = int(now.astimezone(datetime.timezone.utc).timestamp()) + 3600
    deals = mt5.history_deals_get(frm, to) or []
    pnl = sum(d.profit + d.swap + d.commission for d in deals if d.entry == 1)  # DEAL_ENTRY_OUT
    return round(pnl, 2)

def _check_limits(balance_equity):
    a = account()   # read-only: no whitelist needed, execution paths call guard() themselves
    guards = {}
    guards["daily_pnl"] = today_realized_pnl()
    guards["daily_limit_usd"] = round(a["balance"] * C.DAILY_LOSS_PCT / 100.0, 2)
    guards["max_limit_usd"] = round(a["balance"] * C.MAX_LOSS_PCT / 100.0, 2)
    guards["daily_left"] = guards["daily_limit_usd"] + min(0.0, guards["daily_pnl"])
    guards["broken_daily"] = guards["daily_pnl"] <= -guards["daily_limit_usd"]
    return guards

def place_pending(symbol, side, entry, sl, tp, lot, comment="ai-trader", dry_run=True):
    guard()
    si = mt5.symbol_info(symbol)
    price = si.ask if side == "BUY" else si.bid
    otype = mt5.ORDER_TYPE_BUY_LIMIT if side == "BUY" else mt5.ORDER_TYPE_SELL_LIMIT
    req = dict(action=mt5.TRADE_ACTION_PENDING, symbol=symbol, volume=lot, type=otype,
               price=round(entry, si.digits), sl=round(sl, si.digits), tp=round(tp, si.digits),
               deviation=20, magic=20261116, comment=comment, type_time=mt5.ORDER_TIME_GTC,
               type_filling=mt5.ORDER_FILLING_RETURN)
    if dry_run:
        return dict(ok=True, dry_run=True, request=req, current_bid=si.bid, current_ask=si.ask)
    r = mt5.order_send(req)
    return dict(ok=(r.retcode == mt5.TRADE_RETCODE_DONE), retcode=r.retcode,
                comment=r.comment, ticket=getattr(r, "order", None), request=req)

def place_market(symbol, side, lot, sl, tp, comment="ai-trader", dry_run=True):
    guard()
    si = mt5.symbol_info(symbol)
    req = dict(action=mt5.TRADE_ACTION_DEAL, symbol=symbol, volume=lot,
               type=mt5.ORDER_TYPE_BUY if side == "BUY" else mt5.ORDER_TYPE_SELL,
               price=si.ask if side == "BUY" else si.bid,
               sl=round(sl, si.digits), tp=round(tp, si.digits), deviation=20,
               magic=20261116, comment=comment, type_filling=mt5.ORDER_FILLING_IOC)
    if dry_run:
        return dict(ok=True, dry_run=True, request=req)
    r = mt5.order_send(req)
    return dict(ok=(r.retcode == mt5.TRADE_RETCODE_DONE), retcode=r.retcode,
                comment=r.comment, ticket=getattr(r, "order", None), request=req)

def send_idea(symbol, idea, dry_run=True):
    """Idea dict -> demo order (mode: MARKET / LIMIT). Guard har chaqiriqda ishlaydi."""
    guard()
    side = idea["side"]; lot = idea["lot"]
    if lot <= 0:
        return dict(ok=False, reason="lot=0 (risk limiti yoki minimal lotdan kichik)")
    if idea.get("mode") == "MARKET":
        return place_market(symbol, side, lot, idea["sl"], idea["tp"], dry_run=dry_run)
    return place_pending(symbol, side, idea["entry"], idea["sl"], idea["tp"], lot, dry_run=dry_run)

def close_all(symbol=None, dry_run=True):
    guard()
    out = []
    for p in (mt5.positions_get(symbol=symbol) if symbol else mt5.positions_get()) or []:
        si = mt5.symbol_info(p.symbol)
        req = dict(action=mt5.TRADE_ACTION_DEAL, symbol=p.symbol, volume=p.volume,
                   type=mt5.ORDER_TYPE_SELL if p.type == 0 else mt5.ORDER_TYPE_BUY,
                   position=p.ticket, price=si.bid if p.type == 0 else si.ask,
                   deviation=20, magic=20261116, comment="flat:swap-guard",
                   type_filling=mt5.ORDER_FILLING_IOC)
        if dry_run:
            out.append(dict(dry_run=True, ticket=p.ticket, request=req))
            continue
        r = mt5.order_send(req)
        out.append(dict(ticket=p.ticket, ok=(r.retcode == mt5.TRADE_RETCODE_DONE), retcode=r.retcode))
    return out

def cancel_all(symbol=None, dry_run=True):
    guard()
    out = []
    for o in (mt5.orders_get(symbol=symbol) if symbol else mt5.orders_get()) or []:
        req = dict(action=mt5.TRADE_ACTION_REMOVE, order=o.ticket)
        if dry_run:
            out.append(dict(dry_run=True, ticket=o.ticket))
            continue
        r = mt5.order_send(req)
        out.append(dict(ticket=o.ticket, ok=(r.retcode == mt5.TRADE_RETCODE_DONE), retcode=r.retcode))
    return out

def trades_today_count():
    import datetime
    now = datetime.datetime.now(C.TZ)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    frm = int(start.astimezone(datetime.timezone.utc).timestamp())
    to = int(now.astimezone(datetime.timezone.utc).timestamp()) + 3600
    deals = mt5.history_deals_get(frm, to) or []
    return sum(1 for d in deals if d.entry == 0)

def today_deals():
    """Bugungi barcha deal'lar (kirish/chiqish) - journal hisoboti uchun."""
    import datetime
    now = datetime.datetime.now(C.TZ)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    frm = int(start.astimezone(datetime.timezone.utc).timestamp())
    to = int((now + datetime.timedelta(hours=1)).astimezone(datetime.timezone.utc).timestamp())
    deals = mt5.history_deals_get(frm, to) or []
    out = []
    for d in deals:
        out.append(dict(ticket=d.ticket, order=d.order,
                        time=datetime.datetime.fromtimestamp(d.time, C.TZ).strftime("%Y-%m-%d %H:%M"),
                        type=d.type, entry=d.entry, symbol=d.symbol, volume=d.volume,
                        price=d.price, profit=d.profit, swap=d.swap,
                        commission=d.commission, comment=d.comment))
    return out

def risk_state(symbol):
    a = account()
    g = _check_limits(None)
    pos = positions(symbol)
    used = trades_today_count()
    return dict(account=a, guards=g, open_positions=pos, pending=orders(symbol),
                trades_today_used=used, trades_left=C.MAX_TRADES_PER_DAY - used,
                risk_per_trade_usd=round(a["balance"] * C.PER_TRADE_RISK_PCT / 100.0, 2))
