# -*- coding: utf-8 -*-
"""Qo'lda chizmalar (trendline / rectangle / hline / vline / text / arrow) - JSON store."""
import json, os, uuid, datetime
from . import config as C

FILE = os.path.join(C.BASE_DIR, "trader", "drawings.json")
TFS = ("H4", "M15", "M5", "M1", "ALL")
KINDS = ("rect", "trendline", "hline", "vline", "text", "arrow")
DEF_COLOR = {"rect": "#4c6ef5", "trendline": "#e2e8f0", "hline": "#facc15", "vline": "#94a3b8",
             "text": "#ffffff", "arrow": "#fa5252"}

def _load():
    if not os.path.exists(FILE):
        return []
    try:
        with open(FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def _save(items):
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)

def _num(v, name):
    try:
        return float(v)
    except Exception:
        raise ValueError("%s raqam bo'lishi kerak: %r" % (name, v))

def add(kind, tf="ALL", label="", color=None, width=1.5, style="solid", **kw):
    if kind not in KINDS:
        raise ValueError("kind %s emas; mumkin: %s" % (kind, KINDS))
    if tf not in TFS:
        raise ValueError("tf %s emas; mumkin: %s" % (tf, TFS))
    item = dict(id="d" + uuid.uuid4().hex[:8], kind=kind, tf=tf, label=label,
                color=color or DEF_COLOR[kind], width=float(width), style=style,
                created=datetime.datetime.now(C.TZ).isoformat(timespec="seconds"))
    if kind in ("rect", "trendline", "arrow"):
        item.update(t1=str(kw["t1"]), p1=_num(kw["p1"], "p1"), t2=str(kw["t2"]), p2=_num(kw["p2"], "p2"))
        if kind == "trendline":
            item["extend"] = bool(kw.get("extend", False))
    elif kind == "hline":
        item.update(p=_num(kw["p"], "p"))
    elif kind == "vline":
        item.update(t=str(kw["t"]))
    elif kind == "text":
        item.update(t=str(kw["t"]), p=_num(kw["p"], "p"), text=str(kw.get("text", label)))
    items = _load(); items.append(item); _save(items)
    return item

def list_all(tf=None):
    items = _load()
    if tf:
        items = [d for d in items if d["tf"] in (tf, "ALL")]
    return items

def delete(did):
    items = _load(); n = len(items)
    items = [d for d in items if d["id"] != did]
    _save(items)
    return dict(deleted=(n - len(items)), remaining=len(items))

def clear(tf=None):
    if tf:
        items = [d for d in _load() if d["tf"] not in (tf, "ALL")]
    else:
        items = []
    _save(items)
    return dict(remaining=len(items))

def seed_h4_example():
    """H4 'muhim zonalar' namunasi (AI qo'lda chizadi)."""
    clear("H4")
    add("rect", "H4", label="H4 Supply 3990-4005", color="#fa5252",
        t1="2026-11-05 05:00", p1=4005.0, t2="2026-11-14 05:00", p2=3990.0)
    add("rect", "H4", label="H4 Demand 3850-3870", color="#4c6ef5",
        t1="2026-11-10 05:00", p1=3870.0, t2="2026-11-20 05:00", p2=3850.0)
    add("trendline", "H4", label="H4 down trend", color="#facc15", extend=True,
        t1="2026-10-28 05:00", p1=4200.0, t2="2026-11-13 05:00", p2=3990.0)
    return list_all("H4")
