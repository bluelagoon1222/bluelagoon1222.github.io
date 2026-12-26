"""주식/ETF 제안서 메이커 (stock-proposal/) data collector.

Sources
  Naver worldstock  api.stock.naver.com/stock/exchange/{EX}/marketValue   US·JP·CN·HK lists by market cap, Korean names, sector
  Naver domestic    m.stock.naver.com/api/stocks/marketValue/{KOSPI|KOSDAQ} Korean lists by market cap
  Naver ETF list    finance.naver.com/api/sise/etfItemList.nhn            every Korea-listed ETF with its type tab
  Yahoo Finance     query1.finance.yahoo.com/v8/finance/chart/{sym}         5y daily closes (split-adjusted, no dividends)

Return definition (the page uses the same one for tickers looked up on demand, see index.html calcR()):
  T = last daily bar with a close.  1D = vs previous bar.
  1W = 7 calendar days, 1M/3M/6M/12M/2Y/3Y = calendar months (day clamped to month end).
  Base = last close on or before T - period. Not enough history -> null. Price return in local currency.

Universe: every listed stock in the US, China (Shanghai/Shenzhen), Japan and Korea, every Korea-listed ETF and
every US-listed ETF (Nasdaq Trader symbol directory, English names), plus the top Hong Kong stocks. Naver's world
lists carry no ETFs; Japanese/Chinese ETFs are reached through the page's ticker search.
Yahoo allows only a few thousand chart calls per run before HTTP 429, so returns/charts are computed here for a
"core" set (top of each list by market cap / AUM + CORE_US_ETF); every other item has q=1 and the page fetches its
5y closes through the Apps Script quote action when the item is added, using the same return rules. Tax type per item ("tx", shown on the proposal):
  o = 해외주식 양도소득세 (any foreign-currency listing)
  k = 국내 비과세 (Korean stocks; Korea-listed ETFs of the domestic-equity type: tab 1·2, no futures/leverage/inverse,
      covered call, bond, mixed or rate products in the name)
  f = 금융소득세(배당소득세 15.4%) (every other Korea-listed ETF, incl. leverage/inverse, which also get lv=1)
Covered-call and other borderline domestic ETFs are put in "f" on purpose (the conservative side).

Output (--out): stocks.json (list + returns), spark/NN.json (weekly closes for 3y charts, 64 shards by
bucket(symbol) = sum of UTF-16 code units % 64, same function in index.html), market.json (indices), status.json, log.txt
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
# n = 0 -> the whole list. Hong Kong stays a top-200 list (stocks only): the brief is US / CN / JP / KR.
WORLD = [("NASDAQ", "US", 0), ("NYSE", "US", 0), ("AMEX", "US", 0), ("TOKYO", "JP", 0),
         ("SHANGHAI", "CN", 0), ("SHENZHEN", "CN", 0), ("HONG_KONG", "HK", 200)]
DOMESTIC = [("KOSPI", 0), ("KOSDAQ", 0)]
NSHARD = 64
# how many from the top of each list get returns/charts here (the rest: q=1, fetched by the page on demand)
CORE = {"NASDAQ": 550, "NYSE": 500, "AMEX": 30, "TOKYO": 450, "SHANGHAI": 250, "SHENZHEN": 250, "HONG_KONG": 200,
        "KOSPI": 450, "KOSDAQ": 250, "KRETF": 5000}   # every Korea-listed ETF is priced here
CORE_US_ETF = ("SPY IVV VOO VTI QQQ QQQM SPLG RSP DIA IWM IJH IJR VB VO VBR MGK IWB IWD IWF ITOT SCHB SCHX SCHG SCHD "
               "SCHA VUG VTV VIG VYM DGRO DGRW NOBL COWZ MTUM QUAL USMV SPYG SPYV XLK XLF XLE XLV XLY XLP XLI XLU XLB "
               "XLRE XLC SMH SOXX VGT IGV CIBR BOTZ AIQ ARKK XBI IBB KRE KBE ITA URA LIT TAN ICLN VNQ GLD IAU SLV GDX "
               "USO TLT IEF SHY BIL SGOV SHV USFR GOVT AGG BND BNDX LQD VCIT VCSH HYG JNK EMB TIP MUB JEPI JEPQ QYLD "
               "VEA VWO IEFA IEMG EFA EEM VXUS IXUS FXI KWEB MCHI EWJ EWY INDA EWT IBIT FBTC ETHA TQQQ SQQQ SOXL SOXS "
               "UPRO SPXL TMF TSLL NVDL").split()
LEV_INV_RE = re.compile(r"레버리지|인버스|곱버스|\b[23]X\b|\(2X\)|2X|울트라(?!선물)", re.I)   # 국채울트라선물 = 기초자산 이름, 레버리지 아님
# Korea-listed ETFs that are not plain domestic-equity funds even when Naver files them under tab 1/2
KR_TAXED_RE = re.compile(r"선물|채권|국채|국고채|회사채|커버드콜|프리미엄|타겟위클리|혼합|TDF|TRF|금리|KOFR|CD|머니마켓|단기|원유|골드|금현물|달러|엔화|미국|글로벌|중국|일본|인도|베트남|S&P|나스닥|합성", re.I)
TAB_NAME = {1: "국내주식형", 2: "국내 업종·테마", 3: "국내 파생", 4: "해외주식형", 5: "원자재", 6: "채권형", 7: "기타"}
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
    kinds = {}
    while (not n or len(out) < n) and page <= 120:
        js = h.get("https://api.stock.naver.com/stock/exchange/%s/marketValue" % ex, NV,
                   params={"page": page, "pageSize": 100})
        rows = js.get("stocks") or []
        if page == 1:
            log(ex, "totalCount", js.get("totalCount"))
        if not rows:
            break
        for r in rows:
            kind = str(r.get("stockEndType") or "stock").lower()
            kinds[kind] = kinds.get(kind, 0) + 1
            if kind not in ("stock", "etf", ""):
                continue
            if kind == "etf" and mk == "HK":
                continue
            if mk == "HK" and num(r.get("accumulatedTradingVolume")) is None:
                continue     # HK-listed copies of US stocks (e.g. 4338.HK Microsoft) that do not trade
            code = r.get("symbolCode") or (r.get("reutersCode") or "").split(".")[0]
            ind = r.get("industryCodeType") or {}
            exn = r.get("stockExchangeType") or {}
            out.append({"core": len(out) < CORE.get(ex, 0),
                        "s": yahoo_symbol(mk, code, r.get("reutersCode")), "c": code, "rc": r.get("reutersCode"),
                        "n": r.get("stockName") or r.get("stockNameEng"), "e": r.get("stockNameEng") or "",
                        "mk": mk, "ex": exn.get("nameKor") or exn.get("name") or ex,
                        "sec": ind.get("industryGroupKor") or ind.get("name") or "",
                        "mc": num(r.get("marketValue")), "mch": r.get("marketValueHangeul") or r.get("marketValueKrwHangeul") or "",
                        "nv": naver_close(r), "tx": "o", **({"et": 1} if kind == "etf" else {})})
        page += 1
    log(ex, "kinds", kinds)
    return out[:n] if n else out


def domestic_list(h, mkt, n):
    out, page = [], 1
    while (not n or len(out) < n) and page <= 60:
        js = h.get("https://m.stock.naver.com/api/stocks/marketValue/%s" % mkt, NV,
                   params={"page": page, "pageSize": 100})
        rows = js.get("stocks") or []
        if page == 1:
            log(mkt, "totalCount", js.get("totalCount"))
        if not rows:
            break
        for r in rows:
            if str(r.get("stockEndType") or "stock").lower() not in ("stock", ""):
                continue
            code = r.get("itemCode") or r.get("reutersCode")
            ind = r.get("industryCodeType") or {}
            out.append({"core": len(out) < CORE.get(mkt, 0),
                        "s": code + (".KS" if mkt == "KOSPI" else ".KQ"), "c": code, "n": r.get("stockName"),
                        "e": r.get("stockNameEng") or "", "mk": "KR", "ex": "코스피" if mkt == "KOSPI" else "코스닥",
                        "sec": ind.get("industryGroupKor") or "", "mc": num(r.get("marketValue")),
                        "mch": r.get("marketValueHangeul") or "", "nv": naver_close(r), "tx": "k"})
        page += 1
    return out[:n] if n else out


def kr_etf_tax(name, tab):
    """-> (tx, lv). 국내주식형(비과세) only for tab 1/2 without futures, leverage/inverse, covered call, bond, mixed,
    rate or foreign words in the name; everything else is taxed as dividend income (conservative on borderline)."""
    if LEV_INV_RE.search(name):
        return "f", 1
    if tab in (1, 2) and not KR_TAXED_RE.search(name):
        return "k", 0
    return "f", 0


def hangeul_won(eok):
    """marketSum (억원) -> '1조 2,345억원' (the same style as Naver's marketValueHangeul for stocks)"""
    if not eok:
        return ""
    jo, rest = divmod(int(round(eok)), 10000)
    if jo and rest:
        return "%d조 %s억원" % (jo, "{:,}".format(rest))
    return "%d조원" % jo if jo else "{:,}억원".format(rest)


def etf_profiles(h):
    """Profiles from the 연금 ETF 제안서 collector (etf-proposal-data/etf.json, refreshed weekdays 16:40 KST):
    운용사·기초지수·총보수·순자산(억원)·분배수익률·상장일·보유 상위 5·설명(AI 코멘트 or 운용사 설명)·퇴직연금 판정(dc).
    That collector drops leverage/inverse ETFs, so those get no profile."""
    try:
        js = h.get("https://raw.githubusercontent.com/%s/etf-proposal-data/etf.json"
                   % os.environ.get("GITHUB_REPOSITORY", "bluelagoon1222/bluelagoon1222.github.io"), {"User-Agent": UA}, timeout=40)
    except Exception as e:  # noqa
        log("ETF profiles FAIL", str(e)[:200])
        return {}
    asof = (js.get("meta") or {}).get("asof") or ""
    has_dc = bool((js.get("meta") or {}).get("dcRule"))   # data written before 2026-12-26 marks futures ETFs as buyable in IRP
    out = {}
    for e in js.get("etfs") or []:
        pt, ptk = (e.get("ai") or "").strip(), "ai"
        if not pt:
            pt, ptk = (e.get("sum") or "").strip(), "sum"
        top = [[t[0], t[1]] for t in (e.get("top") or [])[:5] if t and t[0]]
        out[e["c"]] = {k: v for k, v in {"m": e.get("mf") or e.get("m"), "idx": e.get("idx"), "fee": e.get("fee"),
                                         "aum": e.get("aum"), "dy": e.get("dy"), "lst": e.get("lst"), "top": top,
                                         "te": 1 if e.get("top_est") else None, "pt": pt, "ptk": ptk if pt else None,
                                         "dc": e.get("dc") if has_dc else None,
                                         "rd": e.get("rd") or asof}.items() if v not in (None, "", [])}
    log("ETF profiles", len(out), "asof", asof)
    return out


def kr_etf_list(h, session):
    js = h.get("https://finance.naver.com/api/sise/etfItemList.nhn", NV)
    items = (js.get("result") or {}).get("etfItemList") or []
    out, cnt = [], {}
    for i in items:
        code, name = i.get("itemcode"), (i.get("itemname") or "").strip()
        if not code or not name:
            continue
        tab = i.get("etfTabCode")
        tx, lv = kr_etf_tax(name, tab)
        cnt[tx] = cnt.get(tx, 0) + 1
        aum = num(i.get("marketSum"))
        nv = None
        if session and num(i.get("nowVal")):
            nv = (session, num(i.get("nowVal")), None)   # Naver ETF list price = close of the finished KRX session
        out.append({"s": code + ".KS", "c": code, "n": name, "e": "", "mk": "KR", "ex": "코스피", "et": 1,
                    "sec": TAB_NAME.get(tab, "기타"), "mc": aum, "mch": hangeul_won(aum),
                    "nv": nv, "tx": tx, **({"lv": 1} if lv else {})})
    prof = etf_profiles(h)
    for x in out:
        if x["c"] in prof:
            x["ei"] = prof[x["c"]]
    log("KR ETF with profile", sum(1 for x in out if "ei" in x), "/", len(out))
    out.sort(key=lambda x: -(x["mc"] or 0))
    for k, x in enumerate(out):
        x["core"] = k < CORE["KRETF"]
    log("KR ETF", len(out), "by tax", cnt)
    for tx in ("k", "f"):
        log("  e.g.", tx, " / ".join(x["n"] for x in out if x["tx"] == tx)[:400])
    return out


# ------------------------------------------------------------------ yahoo
class Yahoo:
    def __init__(self):
        self.s = curl_cffi_session()
        self.fail = 0
        self.pause_until = 0.0
        self.n429 = 0

    def chart(self, sym):
        for attempt in range(6):
            while time.time() < self.pause_until:
                time.sleep(1)
            try:
                r = self.s.get("https://query1.finance.yahoo.com/v8/finance/chart/%s" % sym,
                               params={"range": "5y", "interval": "1d", "includePrePost": "false"}, timeout=25)
                if r.status_code == 404:
                    return None
                if r.status_code == 429:   # rate limited: every worker waits, then this symbol is retried
                    self.n429 += 1
                    self.pause_until = max(self.pause_until, time.time() + 45)
                    if self.n429 <= 5 or self.n429 % 20 == 0:
                        log("yahoo 429 (#%d), pausing" % self.n429)
                    continue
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
                if attempt == 5:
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


def us_etf_list(h):
    """Every US-listed ETF from the Nasdaq Trader symbol directory (pipe-delimited, all US exchanges)."""
    out, seen = [], set()
    try:
        txt = h.get("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt", {"User-Agent": UA}, as_json=False, timeout=40)
        rows = [ln.split("|") for ln in txt.splitlines()]
        hd = rows[0]
        ix = {k: hd.index(k) for k in ("Symbol", "Security Name", "Listing Exchange", "ETF", "Test Issue")}
        exn = {"P": "NYSE Arca", "Q": "나스닥", "N": "뉴욕", "Z": "Cboe BZX", "A": "NYSE American", "V": "IEX"}
        for r in rows[1:]:
            if len(r) < len(hd) or r[ix["ETF"]] != "Y" or r[ix["Test Issue"]] != "N":
                continue
            sym = r[ix["Symbol"]].strip().replace(".", "-").replace("$", "-P")
            if not sym or sym in seen:
                continue
            seen.add(sym)
            out.append({"s": sym, "c": sym, "n": r[ix["Security Name"]].strip(), "e": "", "mk": "US",
                        "ex": exn.get(r[ix["Listing Exchange"]], "미국"), "sec": "ETF", "mc": None, "mch": "",
                        "tx": "o", "et": 1, "core": sym in CORE_US_ETF})
    except Exception as e:  # noqa
        log("US ETF list FAIL", str(e)[:200])
    for sym in CORE_US_ETF:      # the core list must exist even if the directory failed
        if sym not in seen:
            out.append({"s": sym, "c": sym, "n": sym, "e": "", "mk": "US", "ex": "미국", "sec": "ETF", "mc": None,
                        "mch": "", "tx": "o", "et": 1, "core": True})
    order = {s: i for i, s in enumerate(CORE_US_ETF)}
    out.sort(key=lambda x: (order.get(x["s"], 10 ** 6), x["s"]))
    log("US ETF", len(out), "core", sum(1 for x in out if x["core"]))
    return out


def bucket(sym):
    return sum(ord(ch) for ch in sym) % NSHARD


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
        try:   # KRX session date for the ETF list price (the list itself has no timestamp)
            ks = naver_close(h.get("https://m.stock.naver.com/api/index/KOSPI/basic", NV))
            part = kr_etf_list(h, ks[0] if ks else None)
            lst += part[:a.limit] if a.limit else part
        except Exception as e:  # noqa
            log("list FAIL KR ETF", str(e)[:200])
        part = us_etf_list(h)
        lst += [x for x in part if x["core"]][:a.limit] if a.limit else part
        seen, uniq = set(), []
        for it in lst:
            if it["s"] and it["s"] not in seen:
                seen.add(it["s"])
                uniq.append(it)
        log("universe", len(uniq))

        y = Yahoo()
        core = [x for x in uniq if x.get("core")]
        log("core (returns computed here)", len(core), "| on demand", len(uniq) - len(core))
        got, spark = {}, {}
        with ThreadPoolExecutor(5) as pool:
            for it, sp in pool.map(lambda x: enrich(y, x), core):
                if sp is None:
                    continue
                got[it["s"]] = it
                spark[it["s"]] = sp
        log("with prices", len(got), "/", len(core), "| yahoo fails", y.fail, "| 429s", y.n429, "| naver fixes", FIX)
        # A run during a session (e.g. a push at 09:00 KST) can only see older closes: Yahoo lags KRX by a day and
        # Naver gives no close while the market is open. Keep the previous run's numbers where they are newer.
        kept = 0
        try:
            raw = "https://raw.githubusercontent.com/%s/stock-proposal-data/" % os.environ.get("GITHUB_REPOSITORY", "bluelagoon1222/bluelagoon1222.github.io")
            prev = {x["s"]: x for x in h.get(raw + "stocks.json", {"User-Agent": UA}, timeout=60).get("stocks", []) if x.get("d")}
            need = {s_: p_ for s_, p_ in prev.items() if s_ in got and p_["d"] > got[s_]["d"]}
            shards = {}
            for b in sorted({bucket(s_) for s_ in need}):
                shards[b] = h.get(raw + "spark/%02d.json" % b, {"User-Agent": UA}, timeout=60)
            for s_, p_ in need.items():
                sp = shards.get(bucket(s_), {}).get(s_)
                if not sp:
                    continue
                for k in ("cur", "p", "d", "r", "since"):
                    got[s_][k] = p_.get(k)
                spark[s_] = sp
                kept += 1
        except Exception as e:  # noqa
            log("previous data not used:", str(e)[:150])
        log("kept newer previous closes", kept)
        stocks = []
        for it in uniq:
            if it["s"] in got:
                stocks.append(got[it["s"]])
            else:   # listed but not priced here: the page fetches it when the item is added
                it.pop("nv", None)
                it["q"] = 1
                stocks.append(it)
        for it in stocks:
            it.pop("core", None)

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

        if len(got) < (300 if a.limit else 2500):
            raise RuntimeError("too few priced items: %d" % len(got))
        for it in stocks:
            it.pop("rc", None)
            if it.get("e") == it.get("n"):
                it["e"] = ""
        meta = {"updated": now.strftime("%Y-%m-%d %H:%M"), "n": len(stocks), "priced": len(got),
                "sources": "네이버 증권(종목 목록·한글명·업종), Yahoo Finance(일별 종가)",
                "byMk": {mk: max((s["d"] for s in stocks if s["mk"] == mk and s.get("d")), default=None) for mk in ("US", "JP", "CN", "HK", "KR")}}
        with open(os.path.join(a.out, "stocks.json"), "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "stocks": stocks}, f, ensure_ascii=False, separators=(",", ":"))
        os.makedirs(os.path.join(a.out, "spark"), exist_ok=True)
        shards = [{} for _ in range(NSHARD)]
        for sym, sp in spark.items():
            shards[bucket(sym)][sym] = sp
        for i, sh in enumerate(shards):
            with open(os.path.join(a.out, "spark", "%02d.json" % i), "w", encoding="utf-8") as f:
                json.dump(sh, f, ensure_ascii=False, separators=(",", ":"))
        log("by market", {mk: sum(1 for x in stocks if x["mk"] == mk) for mk in ("US", "JP", "CN", "HK", "KR")},
            "| ETF", sum(1 for x in stocks if x.get("et")), "| tax", {t: sum(1 for x in stocks if x.get("tx") == t) for t in "okf"})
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
