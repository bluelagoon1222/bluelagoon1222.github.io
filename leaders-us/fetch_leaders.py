#!/usr/bin/env python3
"""US LEADERS CHECK (leaders-us/) data builder.

Top-down screen: rank the 11 S&P 500 GICS sectors first, then list the leading stocks inside each.

Sources
  * Prices: Alpaca Market Data API v2, daily bars, feed=sip (consolidated tape of all US exchanges),
    split-adjusted. Free Basic plan; repository secrets ALPACA_DATA_KEY / ALPACA_DATA_SECRET.
    (Separate names from finviz-us's ALPACA_KEY_ID / ALPACA_SECRET so that site is not affected.)
  * Constituents and GICS sector / sub-industry: Wikipedia "List of S&P 500 companies" (CC BY-SA).

Every figure on the page is computed here from those bars. Nothing is estimated except where the
page says so (scores are our own formula, not an official index).

Usage: python fetch_leaders.py --out out --prev cache/data.json  (first keyed run 2026-12-26)
"""
import argparse
import datetime as dt
import io
import json
import math
import os
import sys
import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

UA = {"User-Agent": "SJMarketDesk-leaders/1.0 (https://bluelagoon1222.github.io; static site builder)"}
ALPACA = "https://data.alpaca.markets/v2/stocks/bars"

SECTOR_ETF = {
    "Information Technology": "XLK", "Financials": "XLF", "Health Care": "XLV",
    "Consumer Discretionary": "XLY", "Communication Services": "XLC", "Industrials": "XLI",
    "Consumer Staples": "XLP", "Energy": "XLE", "Utilities": "XLU", "Real Estate": "XLRE",
    "Materials": "XLB",
}
SECTOR_KO = {
    "Information Technology": "정보기술", "Financials": "금융", "Health Care": "헬스케어",
    "Consumer Discretionary": "경기소비재", "Communication Services": "커뮤니케이션",
    "Industrials": "산업재", "Consumer Staples": "필수소비재", "Energy": "에너지",
    "Utilities": "유틸리티", "Real Estate": "부동산", "Materials": "소재",
}
BENCH = "SPY"

# windows in trading sessions
W1M, W3M, W6M, W9M, W12M = 21, 63, 126, 189, 252
NEAR_HIGH_SECTOR = -0.05     # within 5% of 52-week high (sector breadth)
NEAR_HIGH_LEADER = -0.15     # within 15% of 52-week high (leader filter)
TOP_SECTORS = 3
TOP_LEADERS = 10


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ universe
def load_universe():
    url = ("https://en.wikipedia.org/w/api.php?action=parse&page=List_of_S%26P_500_companies"
           "&prop=text&format=json&formatversion=2")
    r = requests.get(url, headers=UA, timeout=60)
    r.raise_for_status()
    html = r.json()["parse"]["text"]
    tables = pd.read_html(io.StringIO(html))
    for t in tables:
        cols = [str(c) for c in t.columns]
        if "Symbol" in cols and "GICS Sector" in cols:
            u = pd.DataFrame({
                "symbol": t["Symbol"].astype(str).str.strip(),
                "name": t["Security"].astype(str).str.strip(),
                "sector": t["GICS Sector"].astype(str).str.strip(),
                "sub": t["GICS Sub-Industry"].astype(str).str.strip(),
            })
            u = u[u["sector"].isin(SECTOR_ETF.keys())].drop_duplicates("symbol")
            if len(u) < 480:
                raise ValueError(f"only {len(u)} constituents parsed")
            return u.reset_index(drop=True)
    raise ValueError("constituents table not found")


# ------------------------------------------------------------------ prices
def fetch_bars(symbols, start, end, key, secret):
    """Daily split-adjusted SIP bars -> {symbol: DataFrame(date,o,h,l,c,v)}."""
    hdr = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret, **UA}
    out = {}
    for i in range(0, len(symbols), 100):
        chunk = symbols[i:i + 100]
        token = None
        while True:
            params = {"symbols": ",".join(chunk), "timeframe": "1Day", "start": start, "end": end,
                      "feed": "sip", "adjustment": "split", "limit": 10000}
            if token:
                params["page_token"] = token
            for attempt in range(5):
                r = requests.get(ALPACA, params=params, headers=hdr, timeout=60)
                if r.status_code == 429:
                    time.sleep(15 * (attempt + 1))
                    continue
                break
            if r.status_code != 200:
                raise RuntimeError(f"alpaca {r.status_code}: {r.text[:300]}")
            j = r.json()
            for sym, bars in (j.get("bars") or {}).items():
                out.setdefault(sym, []).extend(bars)
            token = j.get("next_page_token")
            time.sleep(0.4)  # well under the free plan's 200 calls/minute
            if not token:
                break
    frames = {}
    for sym, bars in out.items():
        df = pd.DataFrame(bars)
        df["date"] = df["t"].str[:10]
        df = df.drop_duplicates("date").sort_values("date").reset_index(drop=True)
        frames[sym] = df[["date", "o", "h", "l", "c", "v"]]
    return frames


# ------------------------------------------------------------------ metrics
def ret(c, n, k=0):
    """Return over n sessions ending k sessions ago."""
    end = len(c) - 1 - k
    if end - n < 0:
        return None
    a, b = c[end - n], c[end]
    return b / a - 1 if a else None


def stock_metrics(df, k=0):
    """Metrics as of k sessions ago."""
    if k:
        df = df.iloc[:len(df) - k]
    c = df["c"].tolist()
    h = df["h"].tolist()
    n = len(c)
    if n < 2:
        return None
    m = {"date": df["date"].iloc[-1], "close": c[-1], "bars": n,
         "r1d": ret(c, 1), "r1m": ret(c, W1M), "r3m": ret(c, W3M), "r6m": ret(c, W6M),
         "r9m": ret(c, W9M), "r12m": ret(c, W12M)}
    m["ma50"] = sum(c[-50:]) / 50 if n >= 50 else None
    m["ma200"] = sum(c[-200:]) / 200 if n >= 200 else None
    win = h[-W12M:]
    m["hi52"] = max(win)
    m["hi52_full"] = n >= W12M
    m["from_hi"] = c[-1] / m["hi52"] - 1
    prev = h[-W12M:-1]
    m["new_high"] = bool(prev) and h[-1] >= max(prev) and n >= W12M
    return m


def rs_raw(m):
    if m is None or any(m.get(x) is None for x in ("r3m", "r6m", "r9m", "r12m")):
        return None
    return 0.4 * m["r3m"] + 0.2 * m["r6m"] + 0.2 * m["r9m"] + 0.2 * m["r12m"]


def pct_rank_1_99(values):
    """{key: raw} -> {key: 1..99} percentile rank (ties share the lower rank)."""
    items = [(k, v) for k, v in values.items() if v is not None]
    if not items:
        return {}
    srt = sorted(v for _, v in items)
    n = len(srt)
    out = {}
    import bisect
    for k, v in items:
        below = bisect.bisect_left(srt, v)
        out[k] = max(1, min(99, int(math.floor(below / max(n - 1, 1) * 98)) + 1))
    return out


def sector_table(univ, frames, k=0):
    """Sector scores as of k sessions ago."""
    spy = stock_metrics(frames[BENCH], k)
    rows = []
    for sec, etf in SECTOR_ETF.items():
        em = stock_metrics(frames[etf], k) if etf in frames else None
        mem = univ[univ["sector"] == sec]["symbol"].tolist()
        ms = [stock_metrics(frames[s], k) for s in mem if s in frames]
        ms = [m for m in ms if m and m["date"] == spy["date"]]
        n = len(ms)
        above50 = [m for m in ms if m["ma50"] is not None]
        full = [m for m in ms if m["hi52_full"]]
        row = {"sector": sec, "ko": SECTOR_KO[sec], "etf": etf, "n": n,
               "etf_close": em["close"] if em else None,
               "etf_date": em["date"] if em else None}
        for p in ("r1d", "r1m", "r3m", "r6m", "r12m"):
            row[p] = em[p] if em else None
            row["ex_" + p] = (em[p] - spy[p]) if em and em[p] is not None and spy[p] is not None else None
        ex = [row["ex_r1m"], row["ex_r3m"], row["ex_r6m"]]
        row["rs_comp"] = (0.2 * ex[0] + 0.4 * ex[1] + 0.4 * ex[2]) if None not in ex else None
        row["pct_above50"] = (sum(1 for m in above50 if m["close"] > m["ma50"]) / len(above50)) if above50 else None
        row["pct_near_high"] = (sum(1 for m in full if m["from_hi"] >= NEAR_HIGH_SECTOR) / len(full)) if full else None
        row["new_highs"] = sum(1 for m in full if m["new_high"])
        eq = sorted(m["r3m"] for m in ms if m["r3m"] is not None)
        row["median_r3m"] = eq[len(eq) // 2] if eq else None
        if em:
            row["etf_above50"] = em["ma50"] is not None and em["close"] > em["ma50"]
            row["etf_50over200"] = em["ma50"] is not None and em["ma200"] is not None and em["ma50"] > em["ma200"]
        rows.append(row)

    # rank each factor (1 = strongest) and average
    def rank(key):
        vals = sorted([r[key] for r in rows if r[key] is not None], reverse=True)
        for r in rows:
            r["rk_" + key] = (vals.index(r[key]) + 1) if r[key] is not None else None
    for key in ("rs_comp", "pct_above50", "pct_near_high"):
        rank(key)
    nsec = len(rows)
    for r in rows:
        rks = [r["rk_rs_comp"], r["rk_pct_above50"], r["rk_pct_near_high"]]
        if None in rks:
            r["score"] = None
            continue
        # 0-100: average of (nsec - rank) / (nsec - 1)
        r["score"] = round(sum((nsec - x) / (nsec - 1) for x in rks) / 3 * 100, 1)
    rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0), -(r["rs_comp"] or -9)))
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    return rows, spy


def r4(x, d=4):
    return None if x is None else round(float(x), d)


# ------------------------------------------------------------------ main
def build(args):
    key, secret = os.environ.get("ALPACA_DATA_KEY"), os.environ.get("ALPACA_DATA_SECRET")
    prev = None
    if args.prev and os.path.exists(args.prev):
        try:
            prev = json.load(open(args.prev, encoding="utf-8"))
        except Exception:
            prev = None
    os.makedirs(args.out, exist_ok=True)

    def write(obj):
        with open(os.path.join(args.out, "data.json"), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

    now_kst = dt.datetime.now(ZoneInfo("Asia/Seoul"))
    if not key or not secret:
        log("no Alpaca key registered (ALPACA_DATA_KEY / ALPACA_DATA_SECRET)")
        if prev and prev.get("status") == "ok":
            prev["warning"] = "데이터 키를 읽지 못해 직전 데이터를 유지했어요."
            write(prev)
        else:
            write({"status": "no_key", "generated_kst": now_kst.strftime("%Y-%m-%d %H:%M")})
        return 0

    try:
        univ = load_universe()
        univ_src = "wikipedia"
    except Exception as e:
        log("universe failed:", repr(e))
        if prev and prev.get("universe"):
            univ = pd.DataFrame(prev["universe"], columns=["symbol", "name", "sector", "sub"])
            univ_src = "previous"
        else:
            raise
    log(f"universe: {len(univ)} ({univ_src})")

    now_utc = dt.datetime.now(dt.timezone.utc)
    end = (now_utc - dt.timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    start = (now_utc - dt.timedelta(days=420)).strftime("%Y-%m-%d")
    # Alpaca writes share classes with a dot (BRK.B); Wikipedia does too.
    syms = sorted(set(univ["symbol"].tolist()) | set(SECTOR_ETF.values()) | {BENCH})
    frames = fetch_bars(syms, start, end, key, secret)
    log(f"bars for {len(frames)} / {len(syms)} symbols")

    # Drop today's bar if it is an unfinished session (run during US hours).
    ny = now_utc.astimezone(ZoneInfo("America/New_York"))
    today_ny = ny.strftime("%Y-%m-%d")
    session_open = ny.weekday() < 5 and (ny.hour, ny.minute) < (16, 20)
    if session_open:
        for s in list(frames):
            if frames[s]["date"].iloc[-1] == today_ny:
                frames[s] = frames[s].iloc[:-1].reset_index(drop=True)

    if BENCH not in frames or len(frames[BENCH]) < W12M + 25:
        raise RuntimeError("benchmark history too short")

    sectors, spy = sector_table(univ, frames, 0)
    as_of = spy["date"]
    wk, _ = sector_table(univ, frames, 5)
    mo, _ = sector_table(univ, frames, 21)
    wk_rank = {r["sector"]: r["rank"] for r in wk}
    mo_rank = {r["sector"]: r["rank"] for r in mo}

    # stock metrics + RS rating across the whole universe
    stocks = {}
    stale = []
    for _, u in univ.iterrows():
        s = u["symbol"]
        if s not in frames:
            stale.append(s)
            continue
        m = stock_metrics(frames[s])
        if m["date"] != as_of:
            stale.append(s)
            continue
        m.update({"name": u["name"], "sector": u["sector"], "sub": u["sub"]})
        stocks[s] = m
    rs = pct_rank_1_99({s: rs_raw(m) for s, m in stocks.items()})
    for s, m in stocks.items():
        m["rs"] = rs.get(s)
        m["trend"] = (m["ma50"] is not None and m["ma200"] is not None
                      and m["close"] > m["ma50"] > m["ma200"])
        m["leader"] = (m["rs"] is not None and m["from_hi"] >= NEAR_HIGH_LEADER and m["trend"])

    out_sectors = []
    for r in sectors:
        sec = r["sector"]
        mem = [dict(sym=s, **m) for s, m in stocks.items() if m["sector"] == sec]
        leaders = sorted([m for m in mem if m["leader"]], key=lambda m: (-m["rs"], m["sym"]))
        def srow(m):
            return {"s": m["sym"], "n": m["name"], "sub": m["sub"], "c": r4(m["close"], 2),
                    "rs": m["rs"], "r1m": r4(m["r1m"]), "r3m": r4(m["r3m"]), "r6m": r4(m["r6m"]),
                    "fh": r4(m["from_hi"]), "hi": r4(m["hi52"], 2), "ma50": r4(m["ma50"], 2),
                    "ma200": r4(m["ma200"], 2), "nh": m["new_high"], "tr": m["trend"]}
        # sub-industries with 3+ members
        subs = {}
        for m in mem:
            subs.setdefault(m["sub"], []).append(m)
        sub_rows = []
        for name, ms in subs.items():
            if len(ms) < 3:
                continue
            r3 = sorted(x["r3m"] for x in ms if x["r3m"] is not None)
            full = [x for x in ms if x["hi52_full"]]
            sub_rows.append({"sub": name, "n": len(ms),
                             "med_r3m": r4(r3[len(r3) // 2]) if r3 else None,
                             "near": r4(sum(1 for x in full if x["from_hi"] >= NEAR_HIGH_SECTOR) / len(full)) if full else None,
                             "lead": sum(1 for x in ms if x["leader"])})
        sub_rows.sort(key=lambda x: -(x["med_r3m"] if x["med_r3m"] is not None else -9))
        out_sectors.append({
            "sector": sec, "ko": r["ko"], "etf": r["etf"], "rank": r["rank"], "score": r["score"],
            "rank_1w": wk_rank.get(sec), "rank_1m": mo_rank.get(sec), "n": r["n"],
            "etf_close": r4(r["etf_close"], 2),
            "r1d": r4(r["r1d"]), "r1m": r4(r["r1m"]), "r3m": r4(r["r3m"]), "r6m": r4(r["r6m"]), "r12m": r4(r["r12m"]),
            "ex1m": r4(r["ex_r1m"]), "ex3m": r4(r["ex_r3m"]), "ex6m": r4(r["ex_r6m"]),
            "rs_comp": r4(r["rs_comp"]), "above50": r4(r["pct_above50"]), "near": r4(r["pct_near_high"]),
            "new_highs": r["new_highs"], "med_r3m": r4(r["median_r3m"]),
            "rk": [r["rk_rs_comp"], r["rk_pct_above50"], r["rk_pct_near_high"]],
            "etf_above50": r.get("etf_above50"), "etf_50over200": r.get("etf_50over200"),
            "leaders": [srow(m) for m in leaders[:TOP_LEADERS]],
            "n_leaders": len(leaders),
            "subs": sub_rows,
        })

    # raw closes kept for number checks (last 3 sessions)
    check = {}
    for s in [BENCH, "XLK", "XLE", "AAPL", "MSFT", "NVDA", "JPM", "XOM"]:
        if s in frames:
            check[s] = frames[s][["date", "c", "h"]].tail(3).values.tolist()

    data = {
        "status": "ok",
        "as_of": as_of,
        "generated_kst": now_kst.strftime("%Y-%m-%d %H:%M"),
        "source": {"prices": "Alpaca Market Data v2, SIP daily bars, split-adjusted",
                   "universe": "Wikipedia List of S&P 500 companies (CC BY-SA)", "universe_src": univ_src},
        "spy": {"close": r4(spy["close"], 2), "r1d": r4(spy["r1d"]), "r1m": r4(spy["r1m"]),
                "r3m": r4(spy["r3m"]), "r6m": r4(spy["r6m"]), "r12m": r4(spy["r12m"])},
        "counts": {"universe": int(len(univ)), "priced": len(stocks), "stale": len(stale),
                   "leaders": sum(1 for m in stocks.values() if m["leader"]),
                   "new_highs": sum(1 for m in stocks.values() if m["new_high"])},
        "stale": stale[:40],
        "top": [s["sector"] for s in out_sectors[:TOP_SECTORS]],
        "sectors": out_sectors,
        "check": check,
        "universe": univ[["symbol", "name", "sector", "sub"]].values.tolist(),
    }
    write(data)
    log(f"as_of {as_of}; priced {len(stocks)}, stale {len(stale)}; top {data['top']}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--prev", default="")
    sys.exit(build(ap.parse_args()))
