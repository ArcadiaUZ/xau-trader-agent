# -*- coding: utf-8 -*-
"""XAU Trader config - every rule in one place, overridable with environment variables.

Safety defaults:
  * Only DEMO accounts are allowed (ALLOWED_TRADE_MODES).
  * The login whitelist is EMPTY by default: set XAU_TRADER_LOGINS="<your demo login>"
    to enable order sending. Dry-run works for any account.
  * BLOCKED_LOGINS always raises TradingBlocked before any order - keep prop / real
    account numbers here so they can never be traded by this code.
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("XAU_TRADER_DATA") or BASE_DIR

try:  # optional: .env in the repo root / data dir
    from dotenv import load_dotenv
    load_dotenv(os.path.join(DATA_DIR, ".env"))
except Exception:
    pass

from datetime import timedelta, timezone

TZ = timezone(timedelta(hours=int(os.environ.get("XAU_TRADER_TZ_OFFSET", "5"))))

def _ints(name, default=""):
    raw = os.environ.get(name, default).replace(" ", "")
    out = []
    for x in raw.split(","):
        if x:
            try:
                out.append(int(x))
            except ValueError:
                pass
    return out

# ---- Account safety -------------------------------------------------------
ALLOWED_LOGINS = _ints("XAU_TRADER_LOGINS", "")            # e.g. "474932446"
BLOCKED_LOGINS = _ints("XAU_TRADER_BLOCKED", "12140048")   # prop / real accounts: never
ALLOWED_TRADE_MODES = ["DEMO"]                             # REAL / CONTEST -> blocked
SYMBOL_CANDIDATES = [s.strip() for s in os.environ.get(
    "XAU_TRADER_SYMBOLS", "XAUUSDm,XAUUSD,XAUUSD247m").split(",") if s.strip()]

# ---- Sessions (Tashkent UTC+5) -------------------------------------------
SESSIONS = {
    "asia":    ((5, 0),  (11, 0)),
    "london":  ((11, 30),(14, 0)),
    "ny":      ((16, 30),(19, 0)),
    "ext":     ((11, 0), (21, 0)),
}

# ---- Trading window -------------------------------------------------------
TRADE_START      = (11, 0)      # after Asia close
LAST_ENTRY       = (20, 30)     # new entries forbidden
HARD_FLAT        = (20, 45)     # close everything before swap/rollover
MAX_HOLD_MINUTES = 540

# ---- Risk (hard limits) ---------------------------------------------------
PER_TRADE_RISK_PCT   = float(os.environ.get("XAU_TRADER_RISK_PCT", "0.5"))   # 5k -> $25
DAILY_LOSS_PCT       = float(os.environ.get("XAU_TRADER_DAILY_LOSS_PCT", "2.0"))
MAX_LOSS_PCT         = float(os.environ.get("XAU_TRADER_MAX_LOSS_PCT", "4.0"))
MAX_TRADES_PER_DAY   = int(os.environ.get("XAU_TRADER_MAX_TRADES", "5"))

# ---- Setup rules ----------------------------------------------------------
RR                = float(os.environ.get("XAU_TRADER_RR", "5.0"))
MIN_SWEEP_PIPS    = 0.5
MAX_ASIA_PIPS     = 40.0
MIN_WICK_RATIO    = 0.30
FVG_LOOKBACK      = 3
FVG_EXTEND_BARS   = 12
MAX_SPREAD_USD    = float(os.environ.get("XAU_TRADER_MAX_SPREAD", "1.20"))
PIP               = 0.1         # gold pip = $0.1

# ---- Timers (the agent picks, within bounds) ------------------------------
TIMER_MIN_MINUTES = 5
TIMER_MAX_MINUTES = 120
TIMER_DEFAULT_MINUTES = 15

# ---- Paths ---------------------------------------------------------------
STATE_FILE   = os.path.join(DATA_DIR, "trader", "state.json")
JOURNAL_FILE = os.path.join(DATA_DIR, "trader", "JOURNAL.md")
SHOTS_DIR    = os.path.join(DATA_DIR, "shots")
REPORTS_DIR  = os.path.join(DATA_DIR, "reports")
