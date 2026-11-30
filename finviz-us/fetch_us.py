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
    "Communication": "커뮤니케이션",
    "Technology": "기술",
    "Telecommunications": "커뮤니케이션",
    "Consumer Discretionary ": "경기소비재",
    "Basic Materials": "소재",
}


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- universe
def _col(t, *names):
    for c in t.columns:
        if any(n.lower() == str(c).lower() for n in names):
            return c
    for c in t.columns:
        if any(n.lower() in str(c).lower() for n in names):
            return c
    raise KeyError(names)


def _wiki(url, min_rows):
    html = requests.get(url, headers=UA, timeout=30).text
    found = []
    for t in pd.read_html(io.StringIO(html), flavor="lxml"):
        cols = [str(c) for c in t.columns]
        found.append(cols)
        tick = [c for c in cols if c.lower() in ("symbol", "ticker")]
        if not tick or len(t) < min_rows:
            continue
        sec = [c for c in cols if ("sector" in c.lower() or "industry" in c.lower()) and "sub" not in c.lower()]
        sub = [c for c in cols if "sub" in c.lower()]
        name = [c for c in cols if c.lower() in ("security", "company", "name")]
        return pd.DataFrame({
            "symbol": t[tick[0]].astype(str).str.strip(),
            "name": t[name[0]].astype(str) if name else t[tick[0]].astype(str),
            "sector": t[sec[0]].astype(str) if sec else "",
            "industry": t[sub[0]].astype(str) if sub else "",
        })
    raise ValueError(f"constituents table not found; tables: {found[:6]}")


def _ishares_iwm():
    from curl_cffi import requests as creq
    sess = creq.Session(impersonate="chrome")
    page = "https://www.ishares.com/us/products/239710/ishares-russell-2000-etf"
    sess.get(page + "?switchLocale=y&siteEntryPassthrough=true", timeout=60)
    url = page + "/1467271812596.ajax?fileType=csv&fileName=IWM_holdings&dataType=fund"
    txt = sess.get(url, timeout=60, headers={"Referer": page}).text
    lines = [l.lstrip("\ufeff") for l in txt.splitlines()]
    hits = [i for i, l in enumerate(lines) if l.replace('"', "").startswith("Ticker,")]
    if not hits:
        raise ValueError("no header; response starts: " + txt[:120].replace("\n", " | "))
    t = pd.read_csv(io.StringIO("\n".join(lines[hits[0]:])), on_bad_lines="skip")
    t = t[t["Asset Class"].astype(str).str.strip() == "Equity"]
    t = t[t["Ticker"].astype(str).str.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}")]
    return pd.DataFrame({"symbol": t["Ticker"].astype(str).str.strip(),
                         "name": t["Name"].astype(str).str.title(),
                         "sector": t["Sector"].astype(str), "industry": ""})


def _vanguard_vtwo():
    """Vanguard Russell 2000 ETF (VTWO) holdings, paged JSON."""
    from curl_cffi import requests as creq
    sess = creq.Session(impersonate="chrome")
    rows, start = [], 1
    while start < 4000:
        r = sess.get("https://investor.vanguard.com/investment-products/etfs/profile/api/VTWO/portfolio-holding/stock",
                     params={"start": start, "count": 500}, timeout=60)
        j = r.json()
        items = j.get("fund", {}).get("entity") or j.get("entity") or []
        if not items:
            break
        for it in items:
            tk = (it.get("ticker") or "").strip()
            if tk:
                rows.append({"symbol": tk, "name": str(it.get("longName") or it.get("shortName") or tk).title(),
                             "sector": it.get("sectorName") or it.get("sector") or "", "industry": ""})
        start += len(items)
        if len(items) < 500:
            break
    return pd.DataFrame(rows)


SEC_UA = {"User-Agent": "USMapBot/1.0 admin@example.com", "Accept-Encoding": "gzip, deflate"}


def _norm(n):
    import re
    n = re.sub(r"[^A-Z0-9 ]", " ", str(n).upper())
    drop = {"INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "HOLDINGS", "HOLDING", "GROUP", "COMPANY",
            "CLASS", "CL", "A", "B", "C", "THE", "LP", "LLC", "SA", "NV", "COM", "SHS", "REIT", "TRUST", "INCORPORATED"}
    return " ".join(w for w in n.split() if w not in drop)


def _sec_iwm():
    """IWM holdings from its latest SEC N-PORT filing (quarterly, published with a lag)."""
    import re
    import xml.etree.ElementTree as ET
    mf = requests.get("https://www.sec.gov/files/company_tickers_mf.json", headers=SEC_UA, timeout=60).json()
    f = mf["fields"]
    row = next(r for r in mf["data"] if r[f.index("symbol")] == "IWM")
    cik, series = row[f.index("cik")], row[f.index("seriesId")]
    log(f"sec: IWM cik={cik} series={series}")
    atom = requests.get("https://www.sec.gov/cgi-bin/browse-edgar",
                        params={"action": "getcompany", "CIK": series, "type": "NPORT-P",
                                "dateb": "", "owner": "include", "count": "10", "output": "atom"},
                        headers=SEC_UA, timeout=60).text
    accs = re.findall(r"accession-n(?:o|umber)>([0-9-]+)<", atom)
    if not accs:
        raise ValueError("no NPORT-P filings: " + atom[:200])
    acc = accs[0]
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/primary_doc.xml"
    xml = requests.get(url, headers=SEC_UA, timeout=120).content
    root = ET.fromstring(xml)
    ns = {"n": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    q = (lambda p: "n:" + p) if ns else (lambda p: p)
    period = root.find(".//" + q("repPdDate"), ns)
    log(f"sec: IWM N-PORT {acc} period {period.text if period is not None else '?'}")
    tick = requests.get("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA, timeout=60).json()
    by_name = {}
    for v in tick.values():
        by_name.setdefault(_norm(v["title"]), v["ticker"])
    rows, miss = [], 0
    for h in root.iter(("{%s}" % ns["n"] if ns else "") + "invstOrSec"):
        g = lambda tag: (h.find(q(tag), ns).text if h.find(q(tag), ns) is not None else "")
        if g("assetCat") not in ("EC", ""):
            continue
        tk = ""
        for idn in h.iter():
            if idn.tag.endswith("ticker") and idn.get("value"):
                tk = idn.get("value")
        name = g("name") or g("title")
        if not tk:
            tk = by_name.get(_norm(name), "")
        if not tk:
            miss += 1
            continue
        rows.append({"symbol": tk.upper(), "name": str(name).title(), "sector": "", "industry": ""})
    log(f"sec: {len(rows)} mapped, {miss} without ticker")
    return pd.DataFrame(rows).drop_duplicates("symbol")


def _russell2000():
    errs = []
    for f in (_ishares_iwm, _sec_iwm):
        try:
            out = f()
            if len(out) >= 1500:
                log(f"russell 2000 from {f.__name__}: {len(out)}")
                return out
            errs.append(f"{f.__name__}: only {len(out)} rows")
        except Exception as e:
            errs.append(f"{f.__name__}: {e!r}"[:300])
    raise ValueError(" / ".join(errs))


def _ndx():
    errs = []
    try:
        return _wiki("https://en.wikipedia.org/wiki/List_of_Nasdaq-100_companies", 95)
    except Exception as e:
        errs.append(repr(e)[:200])
    try:
        r = requests.get("https://api.nasdaq.com/api/quote/list-type/nasdaq100",
                         headers={**UA, "Accept": "application/json"}, timeout=30)
        rows = r.json()["data"]["data"]["rows"]
        out = pd.DataFrame({"symbol": [x["symbol"] for x in rows], "name": [x["companyName"] for x in rows],
                            "sector": "", "industry": ""})
        if len(out) >= 95:
            return out
        errs.append(f"nasdaq api only {len(out)}")
    except Exception as e:
        errs.append(repr(e)[:200])
    raise ValueError(" / ".join(errs))


INDEXES = {
    # key, cache file, loader, label
    "S": ("sp500.csv", lambda: _wiki("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", 490), "S&P 500"),
    "N": ("ndx.csv", _ndx, "NASDAQ 100"),
    # "R": ("r2k.csv", _russell2000, "Russell 2000"),   # removed at user's request 2026-11-30
}


def load_universe(force=False):
    """Index members, each cached in its own csv (refreshed once a day or when missing).
    Returns one frame with a membership column idx such as 'SN'."""
    frames = {}
    for key, (fname, loader, label) in INDEXES.items():
        path = os.path.join(HERE, fname)
        if force or not os.path.exists(path):
            try:
                loader().to_csv(path, index=False)
                log(f"universe {label}: refreshed")
            except Exception as e:
                log(f"universe {label}: refresh failed: {e!r}")
        if os.path.exists(path):
            frames[key] = pd.read_csv(path, keep_default_na=False)
            log(f"universe {label}: {len(frames[key])} symbols")
        else:
            log(f"universe {label}: UNAVAILABLE")
    merged = {}
    for key in ("S", "N", "R"):        # S&P / NDX metadata (GICS sub-industry) wins over iShares
        for _, r in frames.get(key, pd.DataFrame()).iterrows():
            ys = str(r["symbol"]).replace(".", "-")
            if ys not in merged:
                merged[ys] = {"symbol": ys, "name": r["name"], "sector": r["sector"],
                              "industry": r["industry"], "idx": ""}
            merged[ys]["idx"] += key
    return pd.DataFrame(list(merged.values())), {k: len(v) for k, v in frames.items()}


# ---------------------------------------------------------------- yahoo
# Yahoo returns the overnight (Blue Ocean / BOATS) fields only when they are asked for explicitly.
QUOTE_FIELDS = ",".join([
    "longName", "shortName", "marketCap", "marketState",
    "regularMarketPrice", "regularMarketChangePercent", "regularMarketPreviousClose", "regularMarketTime",
    "postMarketPrice", "postMarketChangePercent", "postMarketTime",
    "overnightMarketPrice", "overnightMarketChangePercent", "overnightMarketTime",
])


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
                                   params={"symbols": ",".join(chunk), "crumb": self._crumb(), "fields": QUOTE_FIELDS, "overnightPrice": "true",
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

    def profile(self, symbol):
        r = self.s.get(f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{symbol}",
                       params={"modules": "assetProfile", "crumb": self._crumb()}, timeout=20)
        ap = r.json()["quoteSummary"]["result"][0]["assetProfile"]
        return ap.get("sector") or "", ap.get("industry") or ""

    def probe_fields(self, symbol):
        f = ("overnightMarketPrice,overnightMarketTime,overnightMarketChange,overnightMarketChangePercent,"
             "regularMarketPrice,postMarketPrice,preMarketPrice,fulldayPrice,marketState")
        try:
            r = self.s.get("https://query1.finance.yahoo.com/v7/finance/quote",
                           params={"symbols": symbol, "fields": f, "crumb": self._crumb(), "formatted": "false",
                                   "overnightPrice": "true"}, timeout=20)
            return r.json()["quoteResponse"]["result"][0]
        except Exception as e:
            return {"error": repr(e)}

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


YAHOO_SECTOR = {"Technology": "Information Technology", "Healthcare": "Health Care",
                "Financial Services": "Financials", "Consumer Cyclical": "Consumer Discretionary",
                "Consumer Defensive": "Consumer Staples", "Basic Materials": "Materials"}


def fill_sectors(u, y):
    """Symbols without a sector (NDX names outside the S&P 500, some Russell names):
    look up Yahoo's profile once and keep it in sector_cache.csv."""
    path = os.path.join(HERE, "sector_cache.csv")
    cache = {}
    if os.path.exists(path):
        c = pd.read_csv(path, keep_default_na=False)
        cache = {r["symbol"]: (r["sector"], r["industry"]) for _, r in c.iterrows()}
    need = [i for i, r in u.iterrows() if not str(r["sector"]).strip()]
    looked = 0
    for i in need:
        sym = u.at[i, "symbol"]
        if sym not in cache and looked < 1200:
            try:
                sec, ind = y.profile(sym)
                cache[sym] = (YAHOO_SECTOR.get(sec, sec), ind)
            except Exception:
                cache[sym] = ("", "")
            looked += 1
        sec, ind = cache.get(sym, ("", ""))
        u.at[i, "sector"] = sec or "기타"
        if not str(u.at[i, "industry"]).strip():
            u.at[i, "industry"] = ind
    pd.DataFrame([{"symbol": k, "sector": v[0], "industry": v[1]} for k, v in cache.items()]).to_csv(path, index=False)
    log(f"sectors: {len(need)} missing, {looked} looked up")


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

    u, idx_counts = load_universe(a.refresh_universe)
    ysyms = list(u["symbol"])
    y = Yahoo()
    quotes = y.quote(ysyms)
    fill_sectors(u, y)

    debug = {"NVDA_probe": y.probe_fields("NVDA"), "AAPL_probe": y.probe_fields("AAPL"), "NVDA_quote": quotes.get("NVDA"), "NVDA_chart": y.chart_meta("NVDA"),
             "overnight_keys": sorted({k for q in quotes.values() for k in q if "overnight" in k.lower()})}
    log("debug: overnight-like keys in Yahoo quote:", debug["overnight_keys"])

    alp = alpaca_overnight(ysyms)

    rows, n_day_y, n_day_a, n_mismatch = [], 0, 0, 0
    for (_, r), ys in zip(u.iterrows(), ysyms):
        q = quotes.get(ys)
        if not q or q.get("regularMarketPrice") is None:
            continue
        if r["idx"] == "R":   # Russell names were matched to tickers by company name: double-check with Yahoo
            import difflib
            yn = _norm(q.get("longName") or q.get("shortName") or "")
            if difflib.SequenceMatcher(None, yn, _norm(r["name"])).ratio() < 0.6 and not (yn and (yn in _norm(r["name"]) or _norm(r["name"]) in yn)):
                n_mismatch += 1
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
            "x": r["idx"],
            "n": str(r["name"]),
            "s": SECTOR_KO.get(r["sector"], r["sector"]),
            "i": str(r["industry"] or ""),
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
            "indexCounts": {k: sum(1 for x in rows if k in x["x"]) for k in INDEXES},
            "indexLabels": {k: v[2] for k, v in INDEXES.items()},
            "marketState": (quotes.get("SPY") or quotes.get("AAPL") or {}).get("marketState"),
            "dayCoverage": {"yahoo": n_day_y, "alpaca": n_day_a},
            "postCoverage": sum(1 for x in rows if x["post"]),
            "russellNameMismatchDropped": n_mismatch,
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
