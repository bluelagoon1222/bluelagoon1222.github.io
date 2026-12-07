"""미국 meme 주식정보 CHECK - data collector (runs in GitHub Actions).

Universe : meme-us/universe.json (hand-curated) + Reddit top mentions (ApeWisdom, auto)
Filter   : US exchange (Nasdaq / NYSE / NYSE American), equity, last close <= $5,
           20-day average dollar volume >= $0.3M, at most 100 names
Sources  : Yahoo Finance (quote, 5y daily chart, splits, news search)   - free, no key, unofficial
           SEC EDGAR (8-K Item 3.01 listing-deficiency notices, IWM N-PORT holdings for Russell 2000)
           ApeWisdom (Reddit mention rank)
           Google Gemini (optional, GEMINI_API_KEY) - Korean translation of news titles
Output   : <out>/data.json, <out>/hist/<TICKER>.json, caches (r2k.json, trans_cache.json, news_log.json), debug.json
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
KST = ZoneInfo("Asia/Seoul")
ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
SEC_UA = {"User-Agent": "SJMarketDeskBot/1.0 admin@example.com", "Accept-Encoding": "gzip, deflate"}

PRICE_CAP = 5.0
MIN_DOLLAR_VOL = 300_000
MAX_NAMES = 100
MAX_AUTO = 20
EXCH = {  # Yahoo exchange code -> (short label, full label)
    "NMS": ("Nasdaq", "Nasdaq Global Select"), "NGM": ("Nasdaq", "Nasdaq Global Market"),
    "NCM": ("Nasdaq", "Nasdaq Capital Market"), "NAS": ("Nasdaq", "Nasdaq"),
    "NYQ": ("NYSE", "NYSE"), "NYS": ("NYSE", "NYSE"),
    "ASE": ("NYSE American", "NYSE American"), "AMX": ("NYSE American", "NYSE American"),
}
PERIODS = [("1D", None), ("1W", (0, 7)), ("1M", (1, 0)), ("3M", (3, 0)), ("6M", (6, 0)),
           ("1Y", (12, 0)), ("2Y", (24, 0)), ("3Y", (36, 0)), ("5Y", (60, 0))]


def log(*a):
    print(*a, flush=True)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def dump(path, obj, pretty=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if pretty:
            json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
        else:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), default=str)


# ------------------------------------------------------------------ yahoo
class Yahoo:
    def __init__(self):
        from curl_cffi import requests as creq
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
        fields = ("longName,shortName,marketCap,regularMarketPrice,regularMarketTime,regularMarketVolume,regularMarketPreviousClose,regularMarketChangePercent,"
                  "exchange,fullExchangeName,quoteType,averageDailyVolume10Day,sharesOutstanding,currency")
        out = {}
        for i in range(0, len(symbols), 100):
            chunk = symbols[i:i + 100]
            for attempt in range(3):
                try:
                    r = self.s.get("https://query1.finance.yahoo.com/v7/finance/quote",
                                   params={"symbols": ",".join(chunk), "crumb": self._crumb(), "fields": fields,
                                           "formatted": "false", "lang": "en-US", "region": "US"}, timeout=30)
                    j = r.json()
                    if "quoteResponse" not in j:
                        log(f"yahoo quote http {r.status_code}: {r.text[:300]}")
                    for q in j["quoteResponse"]["result"]:
                        out[q["symbol"]] = q
                    break
                except Exception as e:
                    log(f"yahoo quote chunk {i} attempt {attempt + 1}: {e!r}")
                    self.crumb = None
                    time.sleep(3)
        log(f"yahoo: {len(out)} quotes for {len(symbols)} symbols")
        return out

    def chart(self, sym, years=5):
        p2 = int(time.time()) + 86400
        p1 = p2 - int((years * 365.25 + 25) * 86400)
        for attempt in range(3):
            try:
                r = self.s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
                               params={"period1": p1, "period2": p2, "interval": "1d", "events": "split",
                                       "includeAdjustedClose": "true"}, timeout=30)
                res = r.json()["chart"]["result"][0]
                ts = res.get("timestamp") or []
                q = res["indicators"]["quote"][0]
                adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
                rows = []
                for i, t in enumerate(ts):
                    c, a, v = q["close"][i], adj[i], q["volume"][i]
                    if c is None or a is None:
                        continue
                    d = dt.datetime.fromtimestamp(t, ET).date()
                    if rows and rows[-1][0] == d:
                        rows[-1] = (d, c, a, v or 0)
                    else:
                        rows.append((d, c, a, v or 0))
                splits = list(((res.get("events") or {}).get("splits") or {}).values())
                return rows, splits
            except Exception as e:
                log(f"yahoo chart {sym} attempt {attempt + 1}: {e!r}")
                time.sleep(2)
        return [], []

    def news(self, sym, n=8):
        try:
            r = self.s.get("https://query2.finance.yahoo.com/v1/finance/search",
                           params={"q": sym, "newsCount": n, "quotesCount": 0, "enableFuzzyQuery": "false"},
                           timeout=20)
            return r.json().get("news") or []
        except Exception as e:
            log(f"yahoo news {sym}: {e!r}")
            return []

    def industry(self, sym):
        try:
            r = self.s.get(f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{sym}",
                           params={"modules": "assetProfile", "crumb": self._crumb()}, timeout=20)
            ap = r.json()["quoteSummary"]["result"][0]["assetProfile"]
            return ap.get("industry") or ""
        except Exception:
            return ""


# ------------------------------------------------------------------ reddit (ApeWisdom)
def apewisdom():
    out = {}
    for page in (1, 2):
        try:
            r = requests.get(f"https://apewisdom.io/api/v1.0/filter/all-stocks/page/{page}", headers=UA, timeout=30)
            for x in r.json().get("results", []):
                t = str(x.get("ticker", "")).upper().strip()
                if t and t not in out:
                    out[t] = {"rank": int(x.get("rank") or 0), "m": int(x.get("mentions") or 0),
                              "m24": int(x.get("mentions_24h_ago") or 0)}
        except Exception as e:
            log(f"apewisdom page {page}: {e!r}")
    log(f"apewisdom: {len(out)} tickers")
    return out


# ------------------------------------------------------------------ SEC
def _norm(n):
    n = re.sub(r"[^A-Z0-9 ]", " ", str(n).upper())
    drop = {"INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "HOLDINGS", "HOLDING", "GROUP", "COMPANY",
            "CLASS", "CL", "A", "B", "C", "THE", "LP", "LLC", "SA", "NV", "COM", "SHS", "REIT", "TRUST",
            "INCORPORATED", "LIMITED", "ORD", "NEW", "DE"}
    return " ".join(w for w in n.split() if w not in drop)


def sec_tickers():
    try:
        j = requests.get("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA, timeout=60).json()
        return {v["ticker"].upper(): (int(v["cik_str"]), v["title"]) for v in j.values()}
    except Exception as e:
        log(f"sec tickers: {e!r}")
        return {}


def iwm_holdings():
    """Russell 2000 proxy: IWM holdings from its latest SEC N-PORT filing."""
    import xml.etree.ElementTree as ET_
    mf = requests.get("https://www.sec.gov/files/company_tickers_mf.json", headers=SEC_UA, timeout=60).json()
    f = mf["fields"]
    row = next(r for r in mf["data"] if r[f.index("symbol")] == "IWM")
    cik, series = row[f.index("cik")], row[f.index("seriesId")]
    atom = requests.get("https://www.sec.gov/cgi-bin/browse-edgar",
                        params={"action": "getcompany", "CIK": series, "type": "NPORT-P", "dateb": "",
                                "owner": "include", "count": "10", "output": "atom"},
                        headers=SEC_UA, timeout=60).text
    accs = re.findall(r"accession-n(?:o|umber)>([0-9-]+)<", atom)
    if not accs:
        raise ValueError("no NPORT-P filings")
    acc = accs[0]
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/primary_doc.xml"
    root = ET_.fromstring(requests.get(url, headers=SEC_UA, timeout=120).content)
    ns = root.tag.split("}")[0].strip("{") if root.tag.startswith("{") else ""
    pre = "{%s}" % ns if ns else ""
    period = root.find(f".//{pre}repPdDate")
    tickers, names = set(), set()
    for h in root.iter(pre + "invstOrSec"):
        for el in h.iter():
            if el.tag.endswith("ticker") and el.get("value"):
                tickers.add(el.get("value").upper())
        nm = h.find(pre + "name")
        if nm is not None and nm.text:
            names.add(_norm(nm.text))
    log(f"sec: IWM N-PORT {acc} period {period.text if period is not None else '?'}: "
        f"{len(tickers)} tickers, {len(names)} names")
    return {"period": period.text if period is not None else None, "accession": acc, "url": url,
            "tickers": sorted(tickers), "names": sorted(names),
            "fetched": dt.datetime.now(KST).strftime("%Y-%m-%d")}


def load_r2k(cache_path):
    c = load_json(cache_path, None)
    fresh = c and c.get("fetched") and \
        (dt.date.today() - dt.date.fromisoformat(c["fetched"])).days < 7 and len(c.get("names", [])) > 1500
    if fresh:
        log(f"r2k: cache {c['period']} ({len(c['names'])} names)")
        return c
    try:
        n = iwm_holdings()
        if len(n["names"]) > 1500:
            return n
        log("r2k: too few holdings, keeping cache")
    except Exception as e:
        log(f"r2k: refresh failed {e!r}")
    return c


def sec_301(cik):
    """Latest 8-K with Item 3.01 (notice of delisting / failure to satisfy a listing rule) in 365 days."""
    try:
        j = requests.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers=SEC_UA, timeout=30).json()
        r = j["filings"]["recent"]
        cutoff = (dt.date.today() - dt.timedelta(days=365)).isoformat()
        for form, date, items, acc, doc in zip(r["form"], r["filingDate"], r.get("items", [""] * len(r["form"])),
                                              r["accessionNumber"], r["primaryDocument"]):
            if date < cutoff:
                break
            if form.startswith("8-K") and "3.01" in (items or ""):
                return {"date": date,
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"}
    except Exception as e:
        log(f"sec submissions {cik}: {e!r}")
    return None


# ------------------------------------------------------------------ translation (optional)
def translate(titles, cache):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    todo = [t for t in dict.fromkeys(titles) if t and t not in cache]
    if not key or not todo:
        log(f"translate: {'no key' if not key else 'nothing new'}, {len(todo)} pending")
        return
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        prompt = ("다음 영어 증시 뉴스 제목들을 자연스러운 한국어 기사 제목으로 번역하세요. 티커·회사명·숫자는 그대로 두세요. "
                  "입력과 같은 순서·같은 개수의 JSON 문자열 배열만 출력하세요.\n" + json.dumps(chunk, ensure_ascii=False))
        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": key}, timeout=90,
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}})
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                arr = json.loads(txt)
                if isinstance(arr, list) and len(arr) == len(chunk):
                    for en, ko in zip(chunk, arr):
                        cache[en] = str(ko)
                    break
                log(f"translate {model}: length mismatch")
            except Exception as e:
                log(f"translate {model}: {e!r}"[:300])
        time.sleep(4)
    log(f"translate: cache {len(cache)}")


# ------------------------------------------------------------------ calc
def sub_months(d, months, days):
    if days:
        return d - dt.timedelta(days=days)
    y, m = d.year, d.month - months
    while m <= 0:
        m += 12
        y -= 1
    import calendar
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def returns(rows):
    if len(rows) < 2:
        return {}
    dates = [r[0] for r in rows]
    adj = [r[2] for r in rows]
    last_d, last = dates[-1], adj[-1]
    out = {"1D": round((last / adj[-2] - 1) * 100, 2) if adj[-2] else None}
    for key, spec in PERIODS[1:]:
        target = sub_months(last_d, *spec)
        if dates[0] > target + dt.timedelta(days=6):      # listed too recently
            out[key] = None
            continue
        base = None
        for d, a in zip(reversed(dates), reversed(adj)):
            if d <= target:
                base = a
                break
        if base is None:
            base = adj[0]
        out[key] = round((last / base - 1) * 100, 2) if base else None
    return out


def streak(rows, level):
    n = 0
    for r in reversed(rows):
        if r[1] < level:
            n += 1
        else:
            break
    return n


def reverse_split(splits):
    cutoff = time.time() - 365 * 86400
    best = None
    for s in splits:
        num, den = s.get("numerator") or 0, s.get("denominator") or 0
        if s.get("date", 0) >= cutoff and num and den and num < den:
            if not best or s["date"] > best["ts"]:
                best = {"ts": s["date"], "date": dt.datetime.fromtimestamp(s["date"], ET).strftime("%Y-%m-%d"),
                        "ratio": f"{den / num:.3g}:1"}
    if best:
        best.pop("ts")
    return best


def nasdaq_hist(sess, t):
    """Nasdaq.com daily closes for ~1 year (split-adjusted, no dividend adjustment)."""
    try:
        r = sess.get(f"https://api.nasdaq.com/api/quote/{t}/historical",
                     params={"assetclass": "stocks", "fromdate": (dt.date.today() - dt.timedelta(days=400)).isoformat(),
                             "todate": dt.date.today().isoformat(), "limit": 400}, timeout=15)
        rows = ((r.json().get("data") or {}).get("tradesTable") or {}).get("rows") or []
        out = {}
        for x in rows:
            try:
                out[dt.datetime.strptime(x["date"], "%m/%d/%Y").date()] = float(x["close"].replace("$", "").replace(",", ""))
            except Exception:
                pass
        return out
    except Exception as e:
        log(f"nasdaq {t}: {e!r}"[:160])
        return None


def align_to_nasdaq(t, rows, nq):
    """Yahoo's chart sometimes misses a split/consolidation (2026-12 CAN 1:25, GNS 1:10 showed
    +1839% / +392%). Compare Yahoo adjclose with Nasdaq.com closes day by day; wherever their ratio
    steps by more than 25% between consecutive common days, rescale all earlier Yahoo rows so the
    series is continuous with Nasdaq. Dividend gaps (small) are ignored. Returns list of fixes."""
    if not nq:
        return []
    idx = [i for i, r in enumerate(rows) if r[0] in nq and nq[r[0]] > 0 and r[2] > 0]
    fixes = []
    for j in range(len(idx) - 1, 0, -1):
        i1, i0 = idx[j], idx[j - 1]
        r1 = rows[i1][2] / nq[rows[i1][0]]
        r0 = rows[i0][2] / nq[rows[i0][0]]
        k = r1 / r0
        if k > 1.08 or k < 0.926:
            rows[:i0 + 1] = [(d0, c0 * k, a0 * k, v0 / k) for d0, c0, a0, v0 in rows[:i0 + 1]]
            fixes.append({"date": rows[i1][0].isoformat(), "factor": round(k, 4)})
            log(f"{t}: Yahoo vs Nasdaq step on {rows[i1][0]} (factor {k:.4f}) - earlier history rescaled")
    # Fill sessions missing from Yahoo's chart (CAN lacked 2026-12-02/03) with Nasdaq closes.
    have = {r[0] for r in rows}
    miss = sorted(d for d in nq if d > rows[0][0] and d not in have and d <= rows[-1][0])
    if miss:
        for d in miss:
            prev = max((r for r in rows if r[0] < d), key=lambda r: r[0])
            f = prev[2] / prev[1] if prev[1] else 1.0
            rows.append((d, nq[d], nq[d] * f, 0))
        rows.sort(key=lambda r: r[0])
        fixes.append({"filled_days": [d.isoformat() for d in miss]})
        log(f"{t}: {len(miss)} sessions missing in Yahoo filled from Nasdaq ({miss[0]}..{miss[-1]})")
    # Latest close: Yahoo's quote price can differ from the official closing print (2026-12-04 SLNH
    # 0.350 vs 0.353). Use Nasdaq's official close for the same day.
    d, c, a, v = rows[-1]
    nc = nq.get(d)
    if nc and c and abs(nc / c - 1) > 0.002:
        rows[-1] = (d, nc, a * nc / c, v)
        fixes.append({"date": d.isoformat(), "last_close": [c, nc]})
    return fixes


def reaction_day(ts, dates):
    """News published at epoch ts -> first trading day whose close reflects it."""
    t = dt.datetime.fromtimestamp(ts, ET)
    d = t.date()
    after_close = t.hour >= 16
    for i, x in enumerate(dates):
        if x > d or (x == d and not after_close):
            return i
    return None


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--cache", default=HERE, help="folder with r2k.json / trans_cache.json / news_log.json")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    uni = load_json(os.path.join(HERE, "universe.json"), {})
    curated = {x["t"].upper(): x for x in uni["stocks"]}
    sectors = {s["id"]: s["name"] for s in uni["sectors"]}
    reddit = apewisdom()
    auto_cands = [t for t, v in sorted(reddit.items(), key=lambda kv: kv[1]["rank"])
                  if t not in curated and re.fullmatch(r"[A-Z]{1,5}", t)][:150]

    y = Yahoo()
    quotes = y.quote(list(curated) + auto_cands)

    excluded = []
    cands = []
    for t in list(curated) + auto_cands:
        q = quotes.get(t)
        is_auto = t not in curated
        if not q:
            if not is_auto:
                excluded.append({"t": t, "why": "Yahoo 시세 없음(상장폐지·티커변경 가능)"})
            continue
        px, exch = q.get("regularMarketPrice"), q.get("exchange")
        why = None
        if q.get("quoteType") != "EQUITY":
            why = f"주식 아님({q.get('quoteType')})"
        elif exch not in EXCH:
            why = f"정규 거래소 아님({q.get('fullExchangeName') or exch})"
        elif px is not None and px > PRICE_CAP:
            why = f"가격 ${px} > ${PRICE_CAP:g}"
        if why:
            if not is_auto:
                excluded.append({"t": t, "why": why})
            continue
        cands.append(t)
    auto_ok = [t for t in cands if t not in curated][:MAX_AUTO * 2]
    cands = [t for t in cands if t in curated] + auto_ok
    log(f"price/exchange filter: {len(cands)} candidates ({len(auto_ok)} auto)")

    hist, rows_by = {}, {}
    n_fill = n_split = nq_fail = 0
    audit_fix = {}
    for t in cands:
        rows, splits = y.chart(t)
        # Yahoo's daily chart often lacks the latest session for hours after the close (bar missing
        # or close/adjclose null). Fill it from the quote's regularMarketPrice/Time when newer.
        qq = quotes.get(t) or {}
        qp, qt = qq.get("regularMarketPrice"), qq.get("regularMarketTime")
        qd = dt.datetime.fromtimestamp(qt, ET).date() if qt else None
        if rows and qp and qd and qd > rows[-1][0] and qd.weekday() < 5:
            ld, lc, la, _ = rows[-1]
            rows.append((qd, qp, qp * (la / lc if lc else 1.0), qq.get("regularMarketVolume") or 0))
            n_fill += 1
        # Split / ADS-ratio change that Yahoo's daily chart has not applied yet (2026-12-04 CAN
        # 1-for-25 showed +1839% 1D): the quote's previousClose is already split-adjusted, so a
        # big gap between it and the chart's prior close means history must be rescaled.
        nq = nasdaq_hist(y.s, t) if rows else None
        pc = qq.get("regularMarketPreviousClose")
        if not nq and len(rows) >= 2 and pc and qd == rows[-1][0] and rows[-2][1] and rows[-2][2]:
            kc, ka = pc / rows[-2][1], pc / rows[-2][2]
            if not (0.67 < kc < 1.5) or not (0.67 < ka < 1.5):
                # close and adjclose can be in different states (CAN 2026-12-04: close raw, adjclose
                # already /25), so scale each column by its own factor.
                rows[:-1] = [(d0, c0 * kc, a0 * ka, v0 / kc) for d0, c0, a0, v0 in rows[:-1]]
                if ka > 1 and not any(abs(x.get("date", 0) - qt) < 5 * 86400 for x in splits):
                    splits.append({"date": qt, "numerator": 1, "denominator": round(ka, 2)})
                log(f"{t}: unapplied split on {qd} (close x{kc:.3f}, adj x{ka:.3f}) - history rescaled")
                n_split += 1
        fx = align_to_nasdaq(t, rows, nq)
        if fx:
            audit_fix[t] = fx
            for f in fx:
                if "factor" not in f:
                    continue
                fts = dt.datetime.fromisoformat(f["date"]).timestamp()
                near = [x for x in splits if abs(x.get("date", 0) - fts) < 5 * 86400 and x.get("numerator")]
                if near:   # refine a split already recorded on that date (e.g. quote-based estimate)
                    x = near[0]
                    x["denominator"] = round(x["denominator"] / x["numerator"] * f["factor"], 2)
                    x["numerator"] = 1
                elif f["factor"] > 1.5:
                    splits.append({"date": int(fts) + 43200, "numerator": 1, "denominator": round(f["factor"], 2)})
        if nq is None:
            nq_fail += 1
        # Drop one-day bad prints that revert the next day (BTOG 2026-11-12: 4.29 -> 0.40 -> 2.90).
        i = 1
        while i < len(rows) - 1:
            p0, p1, p2 = rows[i - 1][2], rows[i][2], rows[i + 1][2]
            if p0 and p1 and (p1 / p0 > 3 or p1 / p0 < 0.33) and 0.67 < p2 / p0 < 1.5:
                log(f"{t}: bad print dropped {rows[i][0]} ({p1:.4g} between {p0:.4g} and {p2:.4g})")
                rows.pop(i)
                continue
            i += 1
        if len(rows) < 2:
            excluded.append({"t": t, "why": "시세·일봉 없음(상장폐지·티커변경 가능)"})
            continue
        if rows[-1][1] > PRICE_CAP:
            if t in curated:
                excluded.append({"t": t, "why": f"가격 ${rows[-1][1]:.2f} > ${PRICE_CAP:g}"})
            continue
        last20 = rows[-20:]
        dv = sum(r[1] * r[3] for r in last20) / len(last20)
        if dv < MIN_DOLLAR_VOL:
            if t in curated:
                excluded.append({"t": t, "why": f"20일 평균 거래대금 ${dv / 1e6:.2f}M < ${MIN_DOLLAR_VOL / 1e6:g}M"})
            continue
        hist[t] = rows
        rows_by[t] = {"splits": splits, "dv": dv}
        time.sleep(0.25)

    # Names with no trade for 5+ calendar days behind the market (halted / delisted) are dropped.
    last_mkt = max((r[-1][0] for r in hist.values()), default=None)
    for t in list(hist):
        if last_mkt and (last_mkt - hist[t][-1][0]).days > 5:
            excluded.append({"t": t, "why": f"최근 거래 없음(마지막 {hist[t][-1][0]}, 거래정지·상장폐지 가능)"})
            hist.pop(t)
    keep = [t for t in hist if t in curated]
    auto_keep = [t for t in hist if t not in curated]
    auto_keep.sort(key=lambda t: reddit.get(t, {}).get("rank", 999))
    keep += auto_keep[:MAX_AUTO]
    if len(keep) > MAX_NAMES:
        keep.sort(key=lambda t: rows_by[t]["dv"], reverse=True)
        for t in keep[MAX_NAMES:]:
            excluded.append({"t": t, "why": "100개 초과(거래대금 하위)"})
        keep = keep[:MAX_NAMES]
    log(f"latest session filled from quote for {n_fill} symbols, unapplied splits fixed {n_split}, Nasdaq-aligned {len(audit_fix)}, Nasdaq fetch failed {nq_fail}")
    log(f"final universe: {len(keep)}")

    sec = sec_tickers()
    r2k = load_r2k(os.path.join(a.cache, "r2k.json")) or {}
    r2k_t, r2k_n = set(r2k.get("tickers", [])), set(r2k.get("names", []))

    trans = load_json(os.path.join(a.cache, "trans_cache.json"), {})
    nlog = load_json(os.path.join(a.cache, "news_log.json"), {})

    out_rows, all_titles = [], []
    for t in keep:
        q, rows = quotes[t], hist[t]
        info = curated.get(t)
        name = q.get("longName") or q.get("shortName") or t
        product = info["p"] if info else ""
        if not info:
            ind = y.industry(t)
            if ind in ("Asset Management", "Closed-End Fund - Equity", "Closed-End Fund - Debt", "Shell Companies"):
                excluded.append({"t": t, "why": f"자동 후보 제외({ind})"})
                continue
            product = (ind + " · " if ind else "") + f"Reddit 언급 {reddit.get(t, {}).get('rank', '?')}위"
        cik, sec_title = sec.get(t, (None, None))
        in_r2k = t in r2k_t or bool(sec_title and _norm(sec_title) in r2k_n) or _norm(name) in r2k_n
        d301 = sec_301(cik) if cik else None
        time.sleep(0.12)

        dates = [r[0] for r in rows]
        news = []
        raw = y.news(t, 15)
        raw.sort(key=lambda n: (t not in [x.upper() for x in (n.get("relatedTickers") or [])],
                                -(n.get("providerPublishTime") or 0)))
        for n in raw:
            if len(news) == 3:
                break
            ts = n.get("providerPublishTime")
            if not ts or not n.get("title"):
                continue
            # Yahoo sometimes tags unrelated stories with a ticker, so the title must name the company or ticker
            words = re.sub(r"[^A-Za-z0-9 ]", " ", name).split()
            key = (words[0] if words and len(words[0]) >= 5 else " ".join(words[:2])) if words else t
            if not re.search(r"\b" + re.escape(t) + r"\b", n["title"]) and \
                    not re.search(r"\b" + re.escape(key) + r"\b", n["title"], re.I):
                continue
            i = reaction_day(ts, dates)
            rr = round((rows[i][2] / rows[i - 1][2] - 1) * 100, 2) if i and i > 0 and rows[i - 1][2] else None
            item = {"ti": n["title"], "pub": n.get("publisher") or "", "ts": ts, "url": n.get("link") or "",
                    "rd": dates[i].isoformat() if i is not None else None, "rr": rr,
                    "rel": [x.upper() for x in (n.get("relatedTickers") or [])][:6]}
            news.append(item)
            all_titles.append(item["ti"])
            key = item["url"] or item["ti"]
            e = nlog.setdefault(key, {"ti": item["ti"], "pub": item["pub"], "ts": ts, "url": item["url"], "r": {}})
            e["r"][t] = {"rd": item["rd"], "rr": rr}
        time.sleep(0.2)

        u1 = streak(rows, 1.0)
        out_rows.append({
            "t": t, "n": name, "s": info["s"] if info else "auto", "p": product, "auto": not info,
            "px": round(rows[-1][1], 4), "pd": dates[-1].isoformat(),
            "mc": q.get("marketCap"), "ex": EXCH[q["exchange"]][0], "exf": EXCH[q["exchange"]][1],
            "r2k": in_r2k, "r": returns(rows), "dv": round(rows_by[t]["dv"]),
            "b": {"u1": u1, "u010": streak(rows, 0.1000001), "rs": reverse_split(rows_by[t]["splits"]), "d301": d301},
            "rd": reddit.get(t), "news": news,
        })
        h = {"d0": dates[0].isoformat(), "d": [(d - dates[0]).days for d in dates],
             "c": [round(r[2], 5) for r in rows], "v": [int(r[3]) for r in rows]}
        dump(os.path.join(a.out, "hist", f"{t}.json"), h)

    translate(all_titles, trans)
    for r in out_rows:
        for n in r["news"]:
            n["ko"] = trans.get(n["ti"])
    cutoff = time.time() - 180 * 86400
    nlog = {k: v for k, v in nlog.items() if (v.get("ts") or 0) >= cutoff}
    for v in nlog.values():
        v["ko"] = trans.get(v["ti"])

    used = {r["s"] for r in out_rows}
    now = dt.datetime.now(KST)
    data = {
        "meta": {
            "updatedAt": now.strftime("%Y-%m-%d %H:%M KST"), "updatedTs": int(now.timestamp()),
            "priceDate": max((r["pd"] for r in out_rows), default=None),
            "count": len(out_rows), "priceCap": PRICE_CAP, "minDollarVol": MIN_DOLLAR_VOL,
            "r2k": {"period": r2k.get("period"), "url": r2k.get("url"), "accession": r2k.get("accession")},
            "translated": bool(os.environ.get("GEMINI_API_KEY")),
            "excluded": excluded,
            "sources": "Yahoo Finance(시세·일봉·뉴스), SEC EDGAR(8-K·IWM N-PORT), ApeWisdom(Reddit 언급)",
        },
        "sectors": [{"id": k, "name": v} for k, v in sectors.items() if k in used],
        "rows": out_rows,
    }
    dump(os.path.join(a.out, "data.json"), data)
    dump(os.path.join(a.out, "r2k.json"), r2k)
    dump(os.path.join(a.out, "trans_cache.json"), trans)
    dump(os.path.join(a.out, "news_log.json"), nlog)
    dump(os.path.join(a.out, "debug.json"), {"split_fixes": audit_fix, "excluded": excluded, "reddit_top": auto_cands[:30],
                                             "sample_quote": quotes.get(keep[0]) if keep else None}, pretty=True)
    log("meta:", json.dumps({k: v for k, v in data["meta"].items() if k != "excluded"}, ensure_ascii=False))
    log(f"excluded {len(excluded)}:", json.dumps(excluded, ensure_ascii=False))
    if len(out_rows) < 30:
        log("ERROR: fewer than 30 rows, refusing to publish")
        sys.exit(1)


if __name__ == "__main__":
    main()
