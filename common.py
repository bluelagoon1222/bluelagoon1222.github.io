"""Shared helpers for the bluelagoon1222.github.io data pipelines.

Single home for logic that used to be copy-pasted across the five collector
scripts (finviz-us/fetch_us.py, meme-us/fetch_meme.py,
theme-thermometer-us/fetch_thermo.py, etf-proposal/fetch_etf.py,
dca-planner/build_dca.py):

  * KST / US-Eastern timezone handling
  * the browser User-Agent string and the SEC EDGAR User-Agent
  * ``log()`` (plain flushed print)
  * JSON load / dump helpers
  * company-name normalisation for SEC ticker matching
  * generic retry (``retry_call``) and the retrying ``Http`` client
    (moved verbatim from etf-proposal/fetch_etf.py)
  * curl_cffi Yahoo session + crumb handling (``YahooBase``)
  * SEC EDGAR lookups: company_tickers.json, company_tickers_mf.json,
    latest IWM N-PORT filing, 8-K Item 3.01 submissions

Import path
----------
The collectors are run as ``python <folder>/<script>.py`` from the repo
root, so ``sys.path[0]`` is the script's own folder, *not* the repo root.
Every collector therefore bootstraps the import with::

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import common

That works no matter which directory the script is launched from, and
needs no PYTHONPATH change in the workflows. ``common.py`` itself depends
only on the standard library at import time: both third-party packages are
imported lazily (``curl_cffi`` when a Yahoo session is created, ``requests``
on the first ``Http``/SEC call via ``_requests()``), so a pipeline that only
walks the curl_cffi Yahoo path (theme-thermometer-us) imports cleanly even
in an environment where ``requests`` is not installed.

Behaviour is intentionally preserved: function names, return shapes,
log lines and retry counts/sleeps match the originals. The one deliberate
semantic tweak is ``norm_company_name()``: it uses the union of the two
stop-word sets the old ``_norm()`` copies had (meme-us also dropped
LIMITED / ORD / NEW / DE, finviz-us did not). Both sides of every
comparison are normalised with the same function, so match outcomes only
change for names that differ solely by one of those four words.
"""
import datetime as dt
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

try:  # used only by Http / the SEC helpers below; imported on first use
    import requests
except ModuleNotFoundError:  # e.g. theme-thermometer-us installs curl_cffi only
    requests = None


def _requests():
    """Lazily import ``requests`` so pipelines that only touch the curl_cffi
    Yahoo path can run in an environment without it installed."""
    global requests
    if requests is None:
        import requests as _r
        requests = _r
    return requests

# ------------------------------------------------------------------ time
KST = dt.timezone(dt.timedelta(hours=9))
ET = ZoneInfo("America/New_York")
KST_TZ = KST  # alias; some call sites read better with this name


def now_kst():
    """Current time as an aware KST datetime."""
    return dt.datetime.now(KST)


def today_kst():
    """Current date in Korea (KST)."""
    return now_kst().date()


def kst_str(ts):
    """Epoch seconds -> "MM-DD HH:MM" in KST (finviz-us ``kst()`` format)."""
    if not ts:
        return None
    return dt.datetime.fromtimestamp(int(ts), KST).strftime("%m-%d %H:%M")


def last_us_close_date(now_et=None):
    """Most recent US trading day whose 16:00 ET close has passed.

    Same rule the meme-us / theme-thermometer workflows used in their
    skip-if-fresh checks: after 16:15 ET today counts, otherwise
    yesterday; weekends roll back to Friday.
    """
    now = now_et or dt.datetime.now(ET)
    d = now.date() if now.hour * 60 + now.minute >= 16 * 60 + 15 \
        else now.date() - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


# ------------------------------------------------------------------ http basics
UA_STR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
UA = {"User-Agent": UA_STR}


def sec_headers(bot="SJMarketDeskBot/1.0"):
    """SEC EDGAR requires a descriptive User-Agent; keep one per caller.

    finviz-us used ``USMapBot/1.0`` and meme-us ``SJMarketDeskBot/1.0``
    (both with the same admin@example.com contact); pass the caller's
    name through so the header on the wire is unchanged.
    """
    return {"User-Agent": f"{bot} admin@example.com",
            "Accept-Encoding": "gzip, deflate"}


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ json helpers
def load_json(path, default):
    """Return parsed JSON, or ``default`` when the file is missing/broken."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def dump_json(path, obj, pretty=False):
    """Write JSON (creating parent dirs); compact by default, like before."""
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if pretty:
            json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
        else:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), default=str)


# ``save()`` in etf-proposal/fetch_etf.py had the same contract (no
# pretty mode, caller-created dirs); alias it so that script reads cleanly.
save_json = dump_json


# ------------------------------------------------------------------ retry
def retry_call(fn, attempts=3, sleep=2.0, sleep_step=0.0):
    """Call ``fn(attempt)``; on exception, sleep and retry.

    Sleep before retry ``attempt`` is ``sleep + attempt * sleep_step``,
    which reproduces each caller's old inline loop exactly, e.g.
    dca-planner ``time.sleep(1 + attempt * 2)`` is
    ``retry_call(fn, attempts=4, sleep=1, sleep_step=2)``.
    The last exception is re-raised.
    """
    last = None
    for attempt in range(attempts):
        try:
            return fn(attempt)
        except Exception as e:  # noqa: BLE001 - retry on any transient failure
            last = e
            if attempt < attempts - 1:
                time.sleep(sleep + attempt * sleep_step)
    raise last


class Http:
    """Retrying ``requests`` client (moved verbatim from fetch_etf.py).

    Per-host failure counting: once a host has failed 8 times, later
    calls to it are single-attempt with a 10 s timeout. ``logger`` must
    accept ``*args`` like ``log()``; etf-proposal passes its own
    timestamping logger so its log.txt keeps the same lines.
    """

    def __init__(self, logger=None):
        self.calls = 0
        self.fails = {}
        self.s = _requests().Session()
        self._log = logger or log

    def get(self, url, headers, params=None, tries=3, as_json=True, timeout=20, sleep=0.35):
        host = url.split("/")[2]
        if self.fails.get(host, 0) >= 8:
            tries, timeout = 1, 10
        last = None
        for i in range(tries):
            try:
                self.calls += 1
                r = self.s.get(url, headers=headers, params=params, timeout=timeout)
                if r.status_code != 200:
                    raise RuntimeError("HTTP %s" % r.status_code)
                out = r.json() if as_json else r.text
                self.fails[host] = 0
                time.sleep(sleep)
                return out
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(1.5 * (i + 1))
        self.fails[host] = self.fails.get(host, 0) + 1
        raise RuntimeError("GET %s %s: %s" % (url, params, last))


# ------------------------------------------------------------------ curl_cffi / Yahoo
def curl_cffi_session(impersonate="chrome"):
    """A ``curl_cffi`` session impersonating Chrome (Yahoo blocks plain requests)."""
    from curl_cffi import requests as creq  # installed with yfinance / curl_cffi
    return creq.Session(impersonate=impersonate)


class YahooBase:
    """Shared Yahoo Finance session + crumb handling.

    finviz-us and meme-us had byte-identical ``__init__`` / ``_crumb()``
    methods; theme-thermometer-us had the same session creation without
    a crumb. Subclasses keep their own quote/chart/news methods (their
    fields, chunk sizes and retry counts differ) and just inherit the
    session and crumb logic from here.
    """

    def __init__(self):
        self.s = curl_cffi_session()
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


# ------------------------------------------------------------------ SEC EDGAR
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_TICKERS_MF_URL = "https://www.sec.gov/files/company_tickers_mf.json"
SEC_EDGAR_BROWSE = "https://www.sec.gov/cgi-bin/browse-edgar"
SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"

_NORM_DROP = {"INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "HOLDINGS", "HOLDING",
              "GROUP", "COMPANY", "CLASS", "CL", "A", "B", "C", "THE", "LP", "LLC", "SA",
              "NV", "COM", "SHS", "REIT", "TRUST", "INCORPORATED", "LIMITED", "ORD",
              "NEW", "DE"}


def norm_company_name(n):
    """Normalise a company name for ticker matching (old ``_norm()``).

    Upper-case, strip punctuation, drop legal-form / share-class words.
    Union of the finviz-us and meme-us stop-word sets (see module docstring).
    """
    n = re.sub(r"[^A-Z0-9 ]", " ", str(n).upper())
    return " ".join(w for w in n.split() if w not in _NORM_DROP)


def sec_company_tickers(bot="SJMarketDeskBot/1.0"):
    """Raw ``company_tickers.json``: ``{idx: {cik_str, ticker, title}}``."""
    return _requests().get(SEC_TICKERS_URL, headers=sec_headers(bot), timeout=60).json()


def sec_tickers_by_ticker(bot="SJMarketDeskBot/1.0"):
    """``{TICKER: (cik, title)}`` — the old meme-us ``sec_tickers()``."""
    try:
        j = sec_company_tickers(bot)
        return {v["ticker"].upper(): (int(v["cik_str"]), v["title"]) for v in j.values()}
    except Exception as e:  # noqa: BLE001
        log(f"sec tickers: {e!r}")
        return {}


def sec_tickers_by_name(bot="USMapBot/1.0"):
    """``{normalised title: ticker}`` — the lookup finviz-us built inline."""
    tick = sec_company_tickers(bot)
    by_name = {}
    for v in tick.values():
        by_name.setdefault(norm_company_name(v["title"]), v["ticker"])
    return by_name


def sec_mf_iwm_row(bot="SJMarketDeskBot/1.0"):
    """``(cik, series_id)`` for IWM from ``company_tickers_mf.json``."""
    mf = _requests().get(SEC_TICKERS_MF_URL, headers=sec_headers(bot), timeout=60).json()
    f = mf["fields"]
    row = next(r for r in mf["data"] if r[f.index("symbol")] == "IWM")
    return row[f.index("cik")], row[f.index("seriesId")]


def sec_latest_nport(cik, series, bot="SJMarketDeskBot/1.0"):
    """Latest IWM N-PORT filing: fetch the EDGAR atom feed, then its XML.

    Returns ``{"accession": ..., "url": ..., "root": Element, "period": str|None,
    "ns": str, "prefix": str}`` where ``prefix`` is ``"{ns}"`` for use in
    ``Element.iter(prefix + "invstOrSec")`` (``""`` when the document has
    no namespace). Raises ``ValueError`` when no NPORT-P filing is found,
    exactly like the two old copies.
    """
    atom = _requests().get(
        SEC_EDGAR_BROWSE,
        params={"action": "getcompany", "CIK": series, "type": "NPORT-P",
                "dateb": "", "owner": "include", "count": "10", "output": "atom"},
        headers=sec_headers(bot), timeout=60).text
    accs = re.findall(r"accession-n(?:o|umber)>([0-9-]+)<", atom)
    if not accs:
        raise ValueError("no NPORT-P filings: " + atom[:200])
    acc = accs[0]
    url = f"{SEC_ARCHIVES}/{cik}/{acc.replace('-', '')}/primary_doc.xml"
    root = ET.fromstring(_requests().get(url, headers=sec_headers(bot), timeout=120).content)
    ns = root.tag.split("}")[0].strip("{") if root.tag.startswith("{") else ""
    period_el = root.find(f".//{{{ns}}}repPdDate") if ns else root.find(".//repPdDate")
    return {"accession": acc, "url": url, "root": root,
            "period": period_el.text if period_el is not None else None,
            "ns": ns, "prefix": "{%s}" % ns if ns else ""}


def sec_iwm_holdings(bot="SJMarketDeskBot/1.0"):
    """IWM holdings from its latest SEC N-PORT filing (meme-us shape).

    Returns ``{"period", "accession", "url", "tickers", "names", "fetched"}``
    where ``tickers`` / ``names`` are sorted lists (names normalised with
    :func:`norm_company_name`). ``fetched`` is today's KST date.
    """
    cik, series = sec_mf_iwm_row(bot)
    nport = sec_latest_nport(cik, series, bot)
    root, pre = nport["root"], nport["prefix"]
    tickers, names = set(), set()
    for h in root.iter(pre + "invstOrSec"):
        for el in h.iter():
            if el.tag.endswith("ticker") and el.get("value"):
                tickers.add(el.get("value").upper())
        nm = h.find(pre + "name")
        if nm is not None and nm.text:
            names.add(norm_company_name(nm.text))
    log(f"sec: IWM N-PORT {nport['accession']} period {nport['period'] or '?'}: "
        f"{len(tickers)} tickers, {len(names)} names")
    return {"period": nport["period"], "accession": nport["accession"], "url": nport["url"],
            "tickers": sorted(tickers), "names": sorted(names),
            "fetched": today_kst().isoformat()}


def sec_submissions_301(cik, cutoff, bot="SJMarketDeskBot/1.0"):
    """Latest 8-K with Item 3.01 (listing-deficiency notice) since ``cutoff``.

    ``cutoff`` is an ISO date string; filings are in reverse-chronological
    order, so scanning stops at the first filing older than the cutoff
    (old meme-us ``sec_301()`` behaviour). Returns ``{"date", "url"}`` or
    ``None``. ``cik`` is an int.
    """
    try:
        j = _requests().get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json",
                            headers=sec_headers(bot), timeout=30).json()
        r = j["filings"]["recent"]
        for form, date, items, acc, doc in zip(
                r["form"], r["filingDate"], r.get("items", [""] * len(r["form"])),
                r["accessionNumber"], r["primaryDocument"]):
            if date < cutoff:
                break
            if form.startswith("8-K") and "3.01" in (items or ""):
                return {"date": date,
                        "url": f"{SEC_ARCHIVES}/{cik}/{acc.replace('-', '')}/{doc}"}
    except Exception as e:  # noqa: BLE001
        log(f"sec submissions {cik}: {e!r}")
    return None
