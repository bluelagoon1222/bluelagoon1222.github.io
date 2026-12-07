#!/usr/bin/env python3
"""
ETF/fund DCA planner (dca-planner/) data builder.

Sources (public pages, no API key):
  1. Naver Finance ETF list          - Korean listed ETF universe (code, name, category, market cap)
  2. Naver fchart (daily, ~11 years) - Korean ETF daily close
  3. SEIBro (Korea Securities Depository) - every Korean ETF distribution since 2015
     (record date, amount per share)  [official]
  4. Yahoo Finance chart API        - 10 US ETFs: daily close (split-adjusted) + dividends,
                                      and USD/KRW (KRW=X)

Prices and distributions are stored separately so the page can choose
reinvest pre-tax / reinvest after tax / keep as cash.

Output (directory given as argv[1]):
  universe.json        list of instruments + meta
  p/<id>.json          daily series per instrument
  dist_cache.json      SEIBro rows (cache for the next run)
  check.json           validation (KODEX 200 total return vs Yahoo adjusted close)
"""
import datetime as dt
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
CACHE = Path(sys.argv[2]) if len(sys.argv) > 2 else None
(OUT / "p").mkdir(parents=True, exist_ok=True)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
KST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime.now(KST)
TODAY = NOW.date()
DIST_FROM = "20150101"
NAVER_COUNT = 2900                     # ~11.5 years of trading days

US_ETFS = [
    ("SPY", "SPDR S&P 500 ETF", "미국 대표지수"),
    ("QQQ", "Invesco QQQ (나스닥100)", "미국 대표지수"),
    ("DIA", "SPDR 다우존스30", "미국 대표지수"),
    ("IWM", "iShares 러셀2000 (중소형주)", "미국 대표지수"),
    ("VTI", "Vanguard 미국 전체시장", "미국 대표지수"),
    ("SCHD", "Schwab 미국 배당성장", "미국 배당"),
    ("JEPI", "JPMorgan 커버드콜 인컴", "미국 배당"),
    ("SOXX", "iShares 반도체", "미국 섹터"),
    ("TLT", "iShares 미국 장기국채 20년+", "미국 채권"),
    ("GLD", "SPDR 금", "원자재"),
]
NAVER_TAB = {1: "국내 시장지수", 2: "국내 업종·테마", 3: "레버리지·인버스",
             4: "해외 주식", 5: "원자재", 6: "채권", 7: "기타"}


def log(*a):
    print(*a, flush=True)


def ymd(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def pack(dates, px, dv, digits):
    """dates: list[date] ascending; px: list[float]; dv: list[(index, amount)]"""
    d0 = dates[0]
    dd = [(dates[i] - dates[i - 1]).days for i in range(1, len(dates))]
    if digits == 0:
        pv = [int(round(x)) for x in px]
    else:
        pv = [round(x, digits) for x in px]
    return {"d0": d0.isoformat(), "dd": dd, "px": pv,
            "dv": [[i, round(a, 6)] for i, a in dv]}


# ------------------------------------------------------------------ Naver
def naver_list():
    r = requests.get("https://finance.naver.com/api/sise/etfItemList.nhn",
                     headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    items = r.json()["result"]["etfItemList"]
    log(f"Naver ETF list: {len(items)}")
    return items


def naver_daily(code):
    u = ("https://fchart.stock.naver.com/sise.nhn?symbol=%s&timeframe=day"
         "&count=%d&requestType=0" % (code, NAVER_COUNT))
    for attempt in range(4):
        try:
            r = requests.get(u, headers={"User-Agent": UA}, timeout=30)
            if r.status_code == 200:
                rows = re.findall(r'<item data="([^"]+)"', r.text)
                out = []
                for row in rows:
                    f = row.split("|")
                    try:
                        c = float(f[4])
                    except (ValueError, IndexError):
                        continue
                    if c > 0:
                        out.append((ymd(f[0]), c))
                return out
        except requests.RequestException:
            pass
        time.sleep(1 + attempt * 2)
    return None


# ------------------------------------------------------------------ SEIBro
def seibro_rows(fr, to):
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    page = ("https://seibro.or.kr/websquare/control.jsp?"
            "w2xPath=/IPORTAL/user/etf/BIP_CNTS06030V.xml&menuNo=179")
    s.get(page, timeout=30)
    api = "https://seibro.or.kr/websquare/engine/proworks/callServletService.jsp"
    hdr = {"Content-Type": "application/xml; charset=UTF-8", "Referer": page,
           "Origin": "https://seibro.or.kr"}

    def body(action, start, end):
        return ('<reqParam action="%s" task="ksd.safe.bip.cnts.etf.process.EtfExerInfoPTask">'
                '<MENU_NO value="179"/><CMM_BTN_ABBR_NM value=""/>'
                '<W2XPATH value="/IPORTAL/user/etf/BIP_CNTS06030V.xml"/>'
                '<etf_sort_level_cd value="0"/><etf_big_sort_cd value=""/>'
                '<START_PAGE value="%d"/><END_PAGE value="%d"/>'
                '<etf_sort_cd value=""/><isin value=""/><mngco_custno value=""/>'
                '<RGT_RSN_DTAIL_SORT_CD value=""/>'
                '<fromRGT_STD_DT value="%s"/><toRGT_STD_DT value="%s"/></reqParam>'
                % (action, start, end, fr, to)).encode("utf-8")

    def post(action, start, end):
        for attempt in range(5):
            try:
                r = s.post(api, data=body(action, start, end), headers=hdr, timeout=60)
                if r.status_code == 200:
                    return r.content.decode("utf-8", "replace")
            except requests.RequestException:
                pass
            time.sleep(2 + attempt * 3)
        raise RuntimeError(f"SEIBro request failed ({action} {start})")

    m = re.search(r'LIST_CNT value="(\d+)"', post("exerInfoDtramtPayStatPlistCnt", 1, 30))
    total = int(m.group(1)) if m else 0
    log(f"SEIBro {fr}-{to} total rows: {total}")
    rows, seen, start = [], set(), 1
    while start <= total + 30:
        txt = post("exerInfoDtramtPayStatPlist", start, start + 29)
        batch = []
        for blk in re.findall(r"<result>(.*?)</result>", txt, re.S):
            batch.append({k: v for k, v in re.findall(r'<(\w+) value="([^"]*)"\s*/>', blk)})
        if not batch:
            break
        sig = tuple((b.get("ISIN"), b.get("RGT_STD_DT")) for b in batch[:3])
        if sig in seen:
            break
        seen.add(sig)
        rows.extend(batch)
        start += 30
        time.sleep(0.3)
    if total and len(rows) < total * 0.9:
        raise RuntimeError(f"SEIBro incomplete: {len(rows)} of {total}")
    out = []
    for b in rows:
        isin = b.get("ISIN", "")
        try:
            amt = float(b.get("ESTM_STDPRC") or 0)
        except ValueError:
            amt = 0
        if amt <= 0 or len(isin) != 12 or not b.get("RGT_STD_DT"):
            continue
        if "청산" in b.get("RGT_RSN_DTAIL_NM", ""):      # liquidation payout at delisting, not a distribution
            continue
        out.append({"code": isin[3:9], "rec": b["RGT_STD_DT"], "amt": amt,
                    "kind": b.get("RGT_RSN_DTAIL_NM", "")})
    return out


def distributions():
    """Full history since 2015, refreshed incrementally from a cache."""
    to = (TODAY + dt.timedelta(days=40)).strftime("%Y%m%d")
    cached = None
    if CACHE and (CACHE / "dist_cache.json").exists():
        try:
            cached = json.loads((CACHE / "dist_cache.json").read_text(encoding="utf-8"))
        except Exception:
            cached = None
    full_refresh = cached is None or TODAY.weekday() == 6     # Sunday: full rebuild
    if full_refresh:
        rows = seibro_rows(DIST_FROM, to)
    else:
        fr = (TODAY - dt.timedelta(days=400)).strftime("%Y%m%d")
        recent = seibro_rows(fr, to)
        keep = [r for r in cached["rows"] if r["rec"] < fr]
        rows = keep + recent
    dedup, out = set(), []
    for r in sorted(rows, key=lambda x: (x["code"], x["rec"])):
        if "청산" in r.get("kind", ""):
            continue
        k = (r["code"], r["rec"], r["kind"])
        if k in dedup:
            continue
        dedup.add(k)
        out.append(r)
    (OUT / "dist_cache.json").write_text(json.dumps({"built": NOW.isoformat(), "rows": out},
                                                   ensure_ascii=False), encoding="utf-8")
    log(f"distributions: {len(out)} rows (full={full_refresh})")
    by = {}
    for r in out:
        by.setdefault(r["code"], []).append(r)
    return by


# ------------------------------------------------------------------ Yahoo
def yahoo(sym):
    u = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=1262304000"
         "&period2=%d&interval=1d&events=div%%2Csplit&includeAdjustedClose=true"
         % (sym, int(time.time()) + 86400))
    for attempt in range(4):
        try:
            r = requests.get(u, headers={"User-Agent": UA}, timeout=40)
            if r.status_code == 200:
                res = r.json()["chart"]["result"][0]
                ts = res["timestamp"]
                q = res["indicators"]["quote"][0]["close"]
                adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
                off = (res.get("meta") or {}).get("gmtoffset", 0)
                rows = {}
                for i, t in enumerate(ts):
                    if q[i] is None or q[i] <= 0:
                        continue
                    d = dt.datetime.utcfromtimestamp(t + off).date()
                    rows[d] = (q[i], adj[i] if adj else None)
                divs = []
                for v in ((res.get("events") or {}).get("dividends") or {}).values():
                    d = dt.datetime.utcfromtimestamp(v["date"] + off).date()
                    divs.append((d, float(v["amount"])))
                dates = sorted(rows)
                return dates, [rows[d][0] for d in dates], [rows[d][1] for d in dates], sorted(divs)
        except (requests.RequestException, KeyError, TypeError, ValueError):
            pass
        time.sleep(2 + attempt * 3)
    return None


# ------------------------------------------------------------------ helpers
def ex_index(dates, rec):
    """Korean ETF: ex-distribution day = last trading day before the record date."""
    rd = ymd(rec)
    lo, hi = 0, len(dates)
    while lo < hi:
        mid = (lo + hi) // 2
        if dates[mid] < rd:
            lo = mid + 1
        else:
            hi = mid
    i = lo - 1          # last index with date < record date
    return i if i >= 1 else None


def on_or_after(dates, d):
    lo, hi = 0, len(dates)
    while lo < hi:
        mid = (lo + hi) // 2
        if dates[mid] < d:
            lo = mid + 1
        else:
            hi = mid
    return lo if lo < len(dates) else None


def tr_series(px, dv):
    tr = [1.0]
    dmap = {}
    for i, a in dv:
        dmap[i] = dmap.get(i, 0) + a
    for i in range(1, len(px)):
        tr.append(tr[-1] * (px[i] + dmap.get(i, 0)) / px[i - 1])
    return tr


def main():
    universe, issues = [], []

    # ---- US ETFs + FX
    fx = yahoo("KRW=X")
    if not fx:
        raise SystemExit("USD/KRW download failed")
    fd, fp, _, _ = fx
    # drop obviously broken FX prints (Yahoo occasionally has spikes)
    clean_d, clean_p = [], []
    for d, p in zip(fd, fp):
        if clean_p and abs(p / clean_p[-1] - 1) > 0.08:
            issues.append(f"FX spike skipped {d} {p}")
            continue
        clean_d.append(d)
        clean_p.append(p)
    (OUT / "p" / "USDKRW.json").write_text(json.dumps(
        {"id": "USDKRW", **pack(clean_d, clean_p, [], 2)}), encoding="utf-8")
    log(f"USD/KRW: {len(clean_d)} days, last {clean_d[-1]} {clean_p[-1]:.2f}")

    for sym, nm, cat in US_ETFS:
        y = yahoo(sym)
        if not y:
            issues.append(f"Yahoo failed: {sym}")
            continue
        dates, px, adj, divs = y
        dv = []
        for d, a in divs:
            i = on_or_after(dates, d)
            if i is not None and i >= 1:
                dv.append((i, a))
        obj = {"id": sym, "n": nm, "cur": "USD", **pack(dates, px, dv, 4)}
        (OUT / "p" / f"{sym}.json").write_text(json.dumps(obj), encoding="utf-8")
        # self-check: our total return vs Yahoo adjusted close over the last 5 years
        tr = tr_series(px, dv)
        k = on_or_after(dates, TODAY - dt.timedelta(days=365 * 5))
        chk = None
        if adj and k is not None and adj[k]:
            ours = tr[-1] / tr[k] - 1
            yah = adj[-1] / adj[k] - 1
            chk = round((ours - yah) * 100, 3)
        universe.append({"id": sym, "n": nm, "k": "US", "cat": cat, "cur": "USD",
                         "first": dates[0].isoformat(), "last": dates[-1].isoformat(),
                         "px": round(px[-1], 2), "chk5y": chk})
        log(f"{sym}: {len(dates)} days from {dates[0]}, divs {len(dv)}, TR-vs-Yahoo 5y diff {chk}%p")
        time.sleep(0.3)

    # ---- Korean ETFs
    items = naver_list()
    dists = distributions()

    def one(it):
        return it, naver_daily(it["itemcode"])

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(one, items))

    ok = 0
    for it, rows in results:
        code = it["itemcode"]
        if not rows or len(rows) < 20:
            issues.append(f"no price: {code} {it['itemname']}")
            continue
        dates = [r[0] for r in rows]
        px = [r[1] for r in rows]
        dv = []
        for r in dists.get(code, []):
            i = ex_index(dates, r["rec"])
            if i is None:
                continue
            dv.append((i, r["amt"]))
        # suspicious one-day moves (possible unadjusted split / data error)
        lev = any(k in it["itemname"] for k in ("레버리지", "인버스", "2X"))
        jumps = [] if lev else [dates[i].isoformat() for i in range(1, len(px))
                                if abs(px[i] / px[i - 1] - 1) > 0.40]
        obj = {"id": code, "n": it["itemname"], "cur": "KRW", **pack(dates, px, dv, 0)}
        if jumps:
            obj["warn"] = jumps[:5]
        (OUT / "p" / f"{code}.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        universe.append({"id": code, "n": it["itemname"], "k": "KR",
                         "cat": NAVER_TAB.get(it.get("etfTabCode"), "기타"), "cur": "KRW",
                         "aum": it.get("marketSum"), "first": dates[0].isoformat(),
                         "last": dates[-1].isoformat(), "px": px[-1], "ndv": len(dv),
                         **({"warn": 1} if jumps else {})})
        ok += 1
    log(f"Korean ETFs written: {ok} of {len(items)}")
    if ok < len(items) * 0.8:
        raise SystemExit("too many Korean ETF price failures")

    # ---- validation: KODEX 200 total return vs Yahoo adjusted close (069500.KS)
    check = {}
    try:
        k = json.loads((OUT / "p" / "069500.json").read_text(encoding="utf-8"))
        dates = [dt.date.fromisoformat(k["d0"])]
        for d in k["dd"]:
            dates.append(dates[-1] + dt.timedelta(days=d))
        tr = tr_series(k["px"], k["dv"])
        y = yahoo("069500.KS")
        if y:
            ydates, _, yadj, _ = y
            ymap = dict(zip(ydates, yadj))
            for yrs in (3, 5, 10):
                i0 = on_or_after(dates, TODAY - dt.timedelta(days=int(365.25 * yrs)))
                d0, d1 = dates[i0], dates[-1]
                if d0 in ymap and d1 in ymap and ymap[d0]:
                    ours = tr[-1] / tr[i0] - 1
                    yah = ymap[d1] / ymap[d0] - 1
                    check[f"KODEX200_{yrs}y"] = {"from": d0.isoformat(), "to": d1.isoformat(),
                                                 "ours_pct": round(ours * 100, 2),
                                                 "yahoo_pct": round(yah * 100, 2),
                                                 "price_only_pct": round((k["px"][-1] / k["px"][i0] - 1) * 100, 2)}
    except Exception as e:  # noqa
        check["error"] = repr(e)
    log("check:", json.dumps(check, ensure_ascii=False))

    kr_last = max((u["last"] for u in universe if u["k"] == "KR"), default=None)
    us_last = max((u["last"] for u in universe if u["k"] == "US"), default=None)
    meta = {"built": NOW.strftime("%Y-%m-%d %H:%M KST"), "kr_asof": kr_last, "us_asof": us_last,
            "fx_asof": clean_d[-1].isoformat(), "fx_last": round(clean_p[-1], 2),
            "n_kr": sum(1 for u in universe if u["k"] == "KR"),
            "n_us": sum(1 for u in universe if u["k"] == "US"),
            "issues": issues[:60], "check": check}
    (OUT / "universe.json").write_text(json.dumps({"meta": meta, "list": universe},
                                                  ensure_ascii=False), encoding="utf-8")
    (OUT / "check.json").write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
    log("done", meta["built"], meta["n_kr"], meta["n_us"], len(issues), "issues")


if __name__ == "__main__":
    main()
