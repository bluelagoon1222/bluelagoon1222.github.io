"""US MAP data collector.

Collects, for every S&P 500 member, three price views:
  close : latest US regular-session price (after 16:00 ET this is the close)
  post  : after-hours (post-market) price, 16:00-20:00 ET
  day   : overnight / Korean "day market" price (Blue Ocean ATS, 20:00-04:00 ET)

Sources
  Yahoo Finance quote API (free, no key)      -> close, post, and overnight if Yahoo exposes it
  Alpaca market data, feed=overnight (free key) -> day market fallback, used only when
                                                   ALPACA_KEY_ID / ALPACA_SECRET are set

Writes <out>/data.json and <out>/debug.json (raw field discovery for one symbol).
"""
import argparse
import datetime as dt
import io
import json
import os
import sys
import time

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSE_CSV = os.path.join(HERE, "sp500.csv")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
KST = dt.timezone(dt.timedelta(hours=9))

SECTOR_KO = {
    "Information Technology": "기술",
    "Communication Services": "커뮤니케이션",
    "Consumer Discretionary": "경기소비재",
    "Consumer Staples": "필수소비재",
    "Health Care": "헬스케어",
    "Financials": "금융",
    "Industrials": "산업재",
    "Energy": "에너지",
    "Materials": "소재",
    "Utilities": "유틸리티",
    "Real Estate": "부동산",
}


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- universe
def load_universe(force=False):
    """S&P 500 members from Wikipedia, cached in sp500.csv (refreshed once a day or when missing)."""
    fresh = os.path.exists(UNIVERSE_CSV) and not force
    if not fresh:
        try:
            html = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
                                headers=UA, timeout=30).text
            t = pd.read_html(io.StringIO(html), attrs={"id": "constituents"})[0]
            t = t.rename(columns={"Symbol": "symbol", "Security": "name",
                                  "GICS Sector": "sector", "GICS Sub-Industry": "industry"})
            t = t[["symbol", "name", "sector", "industry"]]
            if len(t) >= 490:
                t.to_csv(UNIVERSE_CSV, index=False)
                log(f"universe: refreshed from Wikipedia, {len(t)} rows")
        except Exception as e:  # keep the cached file
            log("universe: Wikipedia refresh failed:", repr(e))
    u = pd.read_csv(UNIVERSE_CSV)
    log(f"universe: {len(u)} symbols")
    return u


# ---------------------------------------------------------------- yahoo
class Yahoo:
    def __init__(self):
        from curl_cffi import requests as creq  # installed with yfinance
        self.s = creq.Session(impersonate="chrome")
        self.crumb = None

    def _crumb(self):
        if self.crumb:
            return self.crumb
        try:
            self.s.get("https://fc.yahoo.com", timeout=20)
        except Exception:
            pass
        r = self.s.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=20)
        self.crumb = r.text.strip()
        log("yahoo: crumb ok" if self.crumb and "<" not in self.crumb else "yahoo: crumb FAILED")
        return self.crumb

    def quote(self, symbols):
        out = {}
        for i in range(0, len(symbols), 150):
            chunk = symbols[i:i + 150]
            for attempt in range(3):
                try:
                    r = self.s.get("https://query1.finance.yahoo.com/v7/finance/quote",
                                   params={"symbols": ",".join(chunk), "crumb": self._crumb(),
                                           "formatted": "false", "lang": "en-US", "region": "US"},
                                   timeout=30)
                    res = r.json()["quoteResponse"]["result"]
                    for q in res:
                        out[q["symbol"]] = q
                    break
                except Exception as e:
                    log(f"yahoo: chunk {i} attempt {attempt + 1} failed: {e!r}")
                    self.crumb = None
                    time.sleep(3)
        log(f"yahoo: {len(out)} quotes")
        return out

    def chart_meta(self, symbol):
        try:
            r = self.s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
                           params={"interval": "5m", "range": "1d", "includePrePost": "true"}, timeout=20)
            j = r.json()["chart"]["result"][0]
            return {"meta": j.get("meta"), "lastTimestamps": (j.get("timestamp") or [])[-5:]}
        except Exception as e:
            return {"error": repr(e)}


def overnight_from_yahoo(q):
    """Yahoo shows 'BOATS Real Time Price' on its web pages. Field names are not documented,
    so look for any overnight* price field in the quote record."""
    price = q.get("overnightMarketPrice")
    if price is None:
        for k, v in q.items():
            if "overnight" in k.lower() and k.lower().endswith("price") and isinstance(v, (int, float)):
                price = v
                break
    if price is None:
        return None
    return {"p": price, "t": q.get("overnightMarketTime"), "src": "Yahoo BOATS"}


# ---------------------------------------------------------------- alpaca
def alpaca_overnight(symbols):
    kid, sec = os.environ.get("ALPACA_KEY_ID"), os.environ.get("ALPACA_SECRET")
    if not kid or not sec:
        log("alpaca: no key, skipped")
        return {}
    out = {}
    hdr = {"APCA-API-KEY-ID": kid, "APCA-API-SECRET-KEY": sec, **UA}
    al = [s.replace("-", ".") for s in symbols]
    for i in range(0, len(al), 200):
        chunk = al[i:i + 200]
        try:
            r = requests.get("https://data.alpaca.markets/v2/stocks/snapshots",
                             params={"symbols": ",".join(chunk), "feed": "overnight"}, headers=hdr, timeout=30)
            if r.status_code != 200:
                log("alpaca:", r.status_code, r.text[:200])
                continue
            for sym, snap in r.json().items():
                if not snap:
                    continue
                tr, qt = snap.get("latestTrade") or {}, snap.get("latestQuote") or {}
                bid, ask = qt.get("bp") or 0, qt.get("ap") or 0
                if tr.get("p"):
                    p, t, how = tr["p"], tr.get("t"), "체결"
                elif bid and ask:
                    p, t, how = (bid + ask) / 2, qt.get("t"), "호가중간"
                else:
                    continue
                ts = None
                if t:
                    try:
                        ts = int(dt.datetime.fromisoformat(t[:19] + "+00:00").timestamp())
                    except Exception:
                        ts = None
                out[sym.replace(".", "-")] = {"p": p, "t": ts, "src": f"Alpaca overnight({how})"}
        except Exception as e:
            log("alpaca: chunk failed", repr(e))
    log(f"alpaca: {len(out)} overnight prices")
    return out


# ---------------------------------------------------------------- build
def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return round((a / b - 1) * 100, 3)


def kst(ts):
    if not ts:
        return None
    return dt.datetime.fromtimestamp(int(ts), KST).strftime("%m-%d %H:%M")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=HERE)
    ap.add_argument("--refresh-universe", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    u = load_universe(a.refresh_universe)
    ysyms = [s.replace(".", "-") for s in u["symbol"]]
    y = Yahoo()
    quotes = y.quote(ysyms)

    debug = {"NVDA_quote": quotes.get("NVDA"), "NVDA_chart": y.chart_meta("NVDA"),
             "overnight_keys": sorted({k for q in quotes.values() for k in q if "overnight" in k.lower()})}
    log("debug: overnight-like keys in Yahoo quote:", debug["overnight_keys"])

    alp = alpaca_overnight(ysyms)

    rows, n_day_y, n_day_a = [], 0, 0
    for (_, r), ys in zip(u.iterrows(), ysyms):
        q = quotes.get(ys)
        if not q or q.get("regularMarketPrice") is None:
            continue
        close = q.get("regularMarketPrice")
        prev = q.get("regularMarketPreviousClose")
        post = q.get("postMarketPrice")
        on = overnight_from_yahoo(q)
        if on:
            n_day_y += 1
        elif ys in alp:
            on = alp[ys]
            n_day_a += 1
        rows.append({
            "c": ys,
            "n": str(r["name"]),
            "s": SECTOR_KO.get(r["sector"], r["sector"]),
            "i": str(r["industry"]),
            "m": round((q.get("marketCap") or 0) / 1e9, 2),      # USD bn
            "prev": prev,
            "close": {"p": close, "r": round(q.get("regularMarketChangePercent") or pct(close, prev) or 0, 3),
                      "t": kst(q.get("regularMarketTime"))},
            "post": ({"p": post, "r": round(q["postMarketChangePercent"], 3) if q.get("postMarketChangePercent") is not None else pct(post, close),
                      "rp": pct(post, prev), "t": kst(q.get("postMarketTime"))} if post else None),
            "day": ({"p": on["p"], "r": pct(on["p"], close), "rp": pct(on["p"], prev),
                     "t": kst(on.get("t")), "src": on["src"]} if on else None),
        })

    now = dt.datetime.now(KST)
    data = {
        "meta": {
            "updatedAt": now.strftime("%Y-%m-%d %H:%M KST"),
            "updatedTs": int(now.timestamp()),
            "count": len(rows),
            "marketState": (quotes.get("SPY") or quotes.get("AAPL") or {}).get("marketState"),
            "dayCoverage": {"yahoo": n_day_y, "alpaca": n_day_a},
            "postCoverage": sum(1 for x in rows if x["post"]),
            "source": "Yahoo Finance" + (" + Alpaca(overnight)" if n_day_a else ""),
        },
        "rows": rows,
    }
    with open(os.path.join(a.out, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(a.out, "debug.json"), "w", encoding="utf-8") as f:
        json.dump(debug, f, ensure_ascii=False, indent=1, default=str)
    log("meta:", json.dumps(data["meta"], ensure_ascii=False))
    if len(rows) < 450:
        log("ERROR: fewer than 450 rows, refusing to publish")
        sys.exit(1)


if __name__ == "__main__":
    main()
