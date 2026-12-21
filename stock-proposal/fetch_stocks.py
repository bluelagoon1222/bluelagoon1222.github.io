"""주식 종목 제안서 메이커 (stock-proposal/) data collector.

Sources
  Naver worldstock  api.stock.naver.com/stock/exchange/{EX}/marketValue   US·JP·CN·HK lists by market cap, Korean names, sector
  Naver domestic    m.stock.naver.com/api/stocks/marketValue/{KOSPI|KOSDAQ} Korean lists by market cap
  Yahoo Finance     query1.finance.yahoo.com/v8/finance/chart/{sym}         5y daily closes (split-adjusted, no dividends)

Return definition (the page uses the same one for tickers looked up on demand, see index.html calcR()):
  T = last daily bar with a close.  1D = vs previous bar.
  1W = 7 calendar days, 1M/3M/6M/12M/2Y/3Y = calendar months (day clamped to month end).
  Base = last close on or before T - period. Not enough history -> null. Price return in local currency.

Output (--out): stocks.json (list + returns), spark.json (weekly closes for 3y charts), market.json (indices),
status.json, log.txt
"""
import argparse
import calendar
import datetime as dt
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import KST, UA_STR as UA, Http, curl_cffi_session  # noqa: E402

T0 = time.time()
LOG = []
NV = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Accept-Language": "ko-KR,ko;q=0.9",
      "Referer": "https://m.stock.naver.com/"}

# exchange key, market group, how many by market cap
WORLD = [("NASDAQ", "US", 350), ("NYSE", "US", 350), ("AMEX", "US", 20), ("TOKYO", "JP", 300),
         ("SHANGHAI", "CN", 150), ("SHENZHEN", "CN", 150), ("HONG_KONG", "HK", 200)]
DOMESTIC = [("KOSPI", 300), ("KOSDAQ", 150)]
INDICES = [("S&P 500", "^GSPC", "US"), ("나스닥 종합", "^IXIC", "US"), ("닛케이 225", "^N225", "JP"),
           ("상해종합", "000001.SS", "CN"), ("항셍", "^HSI", "HK"), ("코스피", "^KS11", "KR"), ("코스닥", "^KQ11", "KR")]
PERIODS = [("1W", 0, 7), ("1M", 1, 0), ("3M", 3, 0), ("6M", 6, 0), ("1Y", 12, 0), ("2Y", 24, 0), ("3Y", 36, 0)]


def log(*a):
    s = "[%5.0fs] " % (time.time() - T0) + " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


def num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = re.sub(r"[^0-9.\-]", "", str(x))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def minus_months(d, m):
    y, mo = d.year, d.month - m
    while mo <= 0:
        mo += 12
        y -= 1
    return dt.date(y, mo, min(d.day, calendar.monthrange(y, mo)[1]))


def calc_returns(bars):
    """bars: [(date, close)] ascending. Returns dict of % (4 decimals, the page rounds for display once) or None."""
    if len(bars) < 2:
        return {}
    T, pt = bars[-1]
    out = {"1D": round((pt / bars[-2][1] - 1) * 100, 4)}
    dates = [b[0] for b in bars]
    import bisect
    for k, months, days in PERIODS:
        tgt = minus_months(T, months) if months else T - dt.timedelta(days=days)
        if dates[0] > tgt:
            out[k] = None
            continue
        i = bisect.bisect_right(dates, tgt) - 1
        out[k] = round((pt / bars[i][1] - 1) * 100, 4)
    return out


def weekly(bars, T):
    """Close of the last bar in each 7-day bucket counted back from T, over 3 years (+ a little)."""
    start = minus_months(T, 36)
    pts, cur = [], None
    for d, c in bars:
        if d < start:
            continue
        b = (T - d).days // 7
        if cur is None or b != cur:
            pts.append([d, c])
            cur = b
        else:
            pts[-1] = [d, c]
    return pts


# ------------------------------------------------------------------ lists
def naver_close(r):
    """(date, close) of the last finished session per Naver, or None while the market is open."""
    if str(r.get("marketStatus") or "").upper() != "CLOSE":
        return None
    d, c, ch = str(r.get("localTradedAt") or "")[:10], num(r.get("closePrice")), num(r.get("compareToPreviousClosePrice"))
    if ch is not None and str((r.get("compareToPreviousPrice") or {}).get("name") or "").upper() in ("FALLING", "LOWER_LIMIT"):
        ch = -abs(ch)     # Naver sends the change unsigned in some lists; the direction is in compareToPreviousPrice
    elif ch is not None and str((r.get("compareToPreviousPrice") or {}).get("name") or "").upper() in ("RISING", "UPPER_LIMIT"):
        ch = abs(ch)
    try:
        return (dt.date.fromisoformat(d), c, ch) if c and c > 0 else None
    except ValueError:
        return None


def yahoo_symbol(mk, code, reuters):
    code = str(code or "").strip()
    if mk == "US":
        return code.replace(".", "-").upper()
    if mk == "JP":
        return code + ".T"
    if mk == "CN":
        return code + (".SS" if (reuters or "").upper().endswith(".SS") or code.startswith(("6", "9")) else ".SZ")
    if mk == "HK":
        return code.lstrip("0").zfill(4) + ".HK"
    return code


def world_list(h, ex, mk, n):
    out, page = [], 1
    while len(out) < n and page <= 10:
        js = h.get("https://api.stock.naver.com/stock/exchange/%s/marketValue" % ex, NV,
                   params={"page": page, "pageSize": 100})
        rows = js.get("stocks") or []
        if page == 1 and rows:
            log(ex, "sample keys:", sorted(rows[0].keys()))
            log(ex, "sample:", json.dumps({k: rows[0].get(k) for k in list(rows[0].keys())[:40]}, ensure_ascii=False)[:1500])
        if not rows:
            break
        for r in rows:
            if str(r.get("stockEndType") or "stock").lower() not in ("stock", ""):
                continue
            if mk == "HK" and num(r.get("accumulatedTradingVolume")) is None:
                continue     # HK-listed copies of US stocks (e.g. 4338.HK Microsoft) that do not trade
            code = r.get("symbolCode") or (r.get("reutersCode") or "").split(".")[0]
            ind = r.get("industryCodeType") or {}
            exn = r.get("stockExchangeType") or {}
            out.append({"s": yahoo_symbol(mk, code, r.get("reutersCode")), "c": code, "rc": r.get("reutersCode"),
                        "n": r.get("stockName") or r.get("stockNameEng"), "e": r.get("stockNameEng") or "",
                        "mk": mk, "ex": exn.get("nameKor") or exn.get("name") or ex,
                        "sec": ind.get("industryGroupKor") or ind.get("name") or "",
                        "mc": num(r.get("marketValue")), "mch": r.get("marketValueHangeul") or r.get("marketValueKrwHangeul") or "",
                        "nv": naver_close(r)})
        page += 1
    return out[:n]


def domestic_list(h, mkt, n):
    out, page = [], 1
    while len(out) < n and page <= 10:
        js = h.get("https://m.stock.naver.com/api/stocks/marketValue/%s" % mkt, NV,
                   params={"page": page, "pageSize": 100})
        rows = js.get("stocks") or []
        if page == 1 and rows:
            log(mkt, "sample:", json.dumps(rows[0], ensure_ascii=False)[:1200])
        if not rows:
            break
        for r in rows:
            if str(r.get("stockEndType") or "stock").lower() not in ("stock", ""):
                continue
            code = r.get("itemCode") or r.get("reutersCode")
            ind = r.get("industryCodeType") or {}
            out.append({"s": code + (".KS" if mkt == "KOSPI" else ".KQ"), "c": code, "n": r.get("stockName"),
                        "e": r.get("stockNameEng") or "", "mk": "KR", "ex": "코스피" if mkt == "KOSPI" else "코스닥",
                        "sec": ind.get("industryGroupKor") or "", "mc": num(r.get("marketValue")),
                        "mch": r.get("marketValueHangeul") or "", "nv": naver_close(r)})
        page += 1
    return out[:n]


# ------------------------------------------------------------------ yahoo
class Yahoo:
    def __init__(self):
        self.s = curl_cffi_session()
        self.fail = 0

    def chart(self, sym):
        for attempt in range(3):
            try:
                r = self.s.get("https://query1.finance.yahoo.com/v8/finance/chart/%s" % sym,
                               params={"range": "5y", "interval": "1d", "includePrePost": "false"}, timeout=25)
                if r.status_code == 404:
                    return None
                if r.status_code != 200:
                    raise RuntimeError("HTTP %s" % r.status_code)
                res = ((r.json().get("chart") or {}).get("result") or [None])[0]
                if not res:
                    return None
                meta = res.get("meta") or {}
                off = meta.get("gmtoffset") or 0
                ts = res.get("timestamp") or []
                cl = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
                bars, seen = [], {}
                for t, c in zip(ts, cl):
                    if c is None or c <= 0:
                        continue
                    d = dt.datetime.utcfromtimestamp(t + off).date()
                    if d in seen:
                        bars[seen[d]] = (d, float(c))
                    else:
                        seen[d] = len(bars)
                        bars.append((d, float(c)))
                # drop a bar from a session that is still trading (e.g. a backup run after the Asian open)
                reg = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
                if bars and reg.get("start") and reg.get("end") and time.time() < reg["end"] and ts and ts[-1] >= reg["start"]:
                    bars.pop()
                cur = meta.get("currency") or ""
                return {"bars": bars, "cur": cur, "name": meta.get("longName") or meta.get("shortName") or ""}
            except Exception as e:  # noqa
                if attempt == 2:
                    self.fail += 1
                    if self.fail <= 10:
                        log("yahoo fail", sym, str(e)[:100])
                    return None
                time.sleep(2 * (attempt + 1))


FIX = {"append": 0, "replace": 0}


def enrich(y, it):
    js = y.chart(it["s"])
    if not js or len(js["bars"]) < 2:
        return it, None
    bars = js["bars"]
    nv = it.pop("nv", None)
    if nv:   # Naver = exchange close of the last finished session; Yahoo sometimes lags a day (KRX) or differs
        nd, nc, nch = nv
        if nd > bars[-1][0]:
            bars.append((nd, nc))
            FIX["append"] += 1
        elif nd == bars[-1][0] and abs(nc / bars[-1][1] - 1) > 0.15:
            log("close mismatch >15%, dropped", it["s"], nd, "yahoo", bars[-1][1], "naver", nc)
            FIX["drop"] = FIX.get("drop", 0) + 1
            return it, None    # likely a split/corporate action not yet in one source: do not mix
        elif nd == bars[-1][0] and abs(nc / bars[-1][1] - 1) > 0.003:
            if FIX["replace"] < 15:
                log("close differs", it["s"], nd, "yahoo", bars[-1][1], "naver", nc)
            bars[-1] = (nd, nc)
            FIX["replace"] += 1
    T = bars[-1][0]
    it.update({"cur": js["cur"], "p": round(bars[-1][1], 4), "d": T.isoformat(), "r": calc_returns(bars),
               "since": bars[0][0].isoformat()})
    if nv and nv[0] == T and nv[2] is not None and nv[1] - nv[2] > 0:
        # Diagnostics only: Naver's change uses the exchange reference price (ex-dividend adjusted), so on
        # ex-dividend days it differs from the raw price return used here (e.g. 600519.SS, PCAR 2026-12-18).
        # A large gap on a non-dividend day would point to a session missing in Yahoo.
        r1 = round((nv[2] / (nv[1] - nv[2])) * 100, 4)
        if abs(r1 - it["r"]["1D"]) > 0.05:
            FIX["1d"] = FIX.get("1d", 0) + 1
            if FIX["1d"] <= 15:
                log("1D differs (kept yahoo)", it["s"], "yahoo", it["r"]["1D"], "naver", r1)
    sp = weekly(bars, T)
    return it, {"d0": sp[0][0].isoformat() if sp else None, "c": [float("%.4g" % c) for _, c in sp]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--limit", type=int, default=0, help="debug: cap symbols per list")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    h = Http(log)
    now = dt.datetime.now(KST)
    try:
        lst = []
        for ex, mk, n in WORLD:
            try:
                part = world_list(h, ex, mk, a.limit or n)
                log("list", ex, len(part))
                lst += part
            except Exception as e:  # noqa
                log("list FAIL", ex, str(e)[:200])
        for mkt, n in DOMESTIC:
            try:
                part = domestic_list(h, mkt, a.limit or n)
                log("list", mkt, len(part))
                lst += part
            except Exception as e:  # noqa
                log("list FAIL", mkt, str(e)[:200])
        seen, uniq = set(), []
        for it in lst:
            if it["s"] and it["s"] not in seen:
                seen.add(it["s"])
                uniq.append(it)
        log("universe", len(uniq))

        y = Yahoo()
        stocks, spark = [], {}
        with ThreadPoolExecutor(6) as pool:
            for it, sp in pool.map(lambda x: enrich(y, x), uniq):
                if sp is None:
                    continue
                stocks.append(it)
                spark[it["s"]] = sp
        log("with prices", len(stocks), "/", len(uniq), "| yahoo fails", y.fail, "| naver fixes", FIX)

        idx = []
        NVI = {"^KS11": "KOSPI", "^KQ11": "KOSDAQ"}
        for name, sym, mk in INDICES:
            nv = None
            if sym in NVI:
                try:
                    nv = naver_close(h.get("https://m.stock.naver.com/api/index/%s/basic" % NVI[sym], NV))
                except Exception as e:  # noqa
                    log("naver index fail", sym, str(e)[:100])
            it, sp = enrich(y, {"n": name, "s": sym, "mk": mk, "nv": nv})
            if sp:
                it["sp"] = sp
                idx.append(it)
        log("indices", len(idx), [(i["n"], i["d"], i["r"].get("1M")) for i in idx])

        if len(stocks) < 500:
            raise RuntimeError("too few stocks: %d" % len(stocks))
        for it in stocks:
            it.pop("rc", None)
        meta = {"updated": now.strftime("%Y-%m-%d %H:%M"), "n": len(stocks),
                "sources": "네이버 증권(종목 목록·한글명·업종), Yahoo Finance(일별 종가)",
                "byMk": {mk: max((s["d"] for s in stocks if s["mk"] == mk), default=None) for mk in ("US", "JP", "CN", "HK", "KR")}}
        with open(os.path.join(a.out, "stocks.json"), "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "stocks": stocks}, f, ensure_ascii=False, separators=(",", ":"))
        with open(os.path.join(a.out, "spark.json"), "w", encoding="utf-8") as f:
            json.dump(spark, f, ensure_ascii=False, separators=(",", ":"))
        with open(os.path.join(a.out, "market.json"), "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "indices": idx}, f, ensure_ascii=False, separators=(",", ":"))
        with open(os.path.join(a.out, "status.json"), "w", encoding="utf-8") as f:
            json.dump({"updated": meta["updated"], "date": now.date().isoformat(), "n": len(stocks)}, f)
        log("done")
    finally:
        with open(os.path.join(a.out, "log.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(LOG))


if __name__ == "__main__":
    main()
