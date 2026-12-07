#!/usr/bin/env python3
"""DCA planner data-source probe. Writes probe_out/result.json + raw snippets."""
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import requests

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "probe_out")
OUT.mkdir(parents=True, exist_ok=True)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
R = {}


def save(name, text):
    (OUT / name).write_text(text[:200000], encoding="utf-8")


def t(name, fn):
    t0 = time.time()
    try:
        R[name] = {"ok": True, **fn()}
    except Exception as e:  # noqa
        R[name] = {"ok": False, "err": repr(e)[:400]}
    R[name]["sec"] = round(time.time() - t0, 1)
    print(name, R[name], flush=True)


def naver_daily(code):
    def f():
        u = ("https://fchart.stock.naver.com/sise.nhn?symbol=%s&timeframe=day"
             "&count=2700&requestType=0" % code)
        r = requests.get(u, headers={"User-Agent": UA}, timeout=30)
        rows = re.findall(r'<item data="([^"]+)"', r.text)
        return {"status": r.status_code, "rows": len(rows), "first": rows[:2], "last": rows[-2:]}
    return f


def naver_list():
    r = requests.get("https://finance.naver.com/api/sise/etfItemList.nhn",
                     headers={"User-Agent": UA}, timeout=30)
    items = r.json()["result"]["etfItemList"]
    return {"n": len(items), "sample": items[:2]}


def yahoo(sym, impersonate=False):
    def f():
        u = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=1262304000"
             "&period2=%d&interval=1d&events=div%%2Csplit&includeAdjustedClose=true"
             % (sym, int(time.time())))
        if impersonate:
            from curl_cffi import requests as cr
            r = cr.get(u, impersonate="chrome", timeout=30)
        else:
            r = requests.get(u, headers={"User-Agent": UA}, timeout=30)
        j = r.json()
        res = j["chart"]["result"][0]
        ts = res["timestamp"]
        adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose")
        divs = (res.get("events") or {}).get("dividends") or {}
        return {"status": r.status_code, "n": len(ts),
                "first": dt.datetime.utcfromtimestamp(ts[0]).date().isoformat(),
                "has_adj": adj is not None, "ndiv": len(divs),
                "last_close": res["indicators"]["quote"][0]["close"][-1],
                "last_adj": adj[-1] if adj else None}
    return f


def fred():
    u = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXKOUS"
    r = requests.get(u, headers={"User-Agent": UA}, timeout=60)
    lines = r.text.strip().splitlines()
    return {"status": r.status_code, "n": len(lines), "head": lines[:2], "tail": lines[-2:]}


def seibro_count():
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    page = ("https://seibro.or.kr/websquare/control.jsp?"
            "w2xPath=/IPORTAL/user/etf/BIP_CNTS06030V.xml&menuNo=179")
    s.get(page, timeout=30)
    api = "https://seibro.or.kr/websquare/engine/proworks/callServletService.jsp"
    hdr = {"Content-Type": "application/xml; charset=UTF-8", "Referer": page,
           "Origin": "https://seibro.or.kr"}
    body = ('<reqParam action="exerInfoDtramtPayStatPlistCnt" task="ksd.safe.bip.cnts.etf.process.EtfExerInfoPTask">'
            '<MENU_NO value="179"/><CMM_BTN_ABBR_NM value=""/>'
            '<W2XPATH value="/IPORTAL/user/etf/BIP_CNTS06030V.xml"/>'
            '<etf_sort_level_cd value="0"/><etf_big_sort_cd value=""/>'
            '<START_PAGE value="1"/><END_PAGE value="30"/>'
            '<etf_sort_cd value=""/><isin value=""/><mngco_custno value=""/>'
            '<RGT_RSN_DTAIL_SORT_CD value=""/>'
            '<fromRGT_STD_DT value="20150101"/><toRGT_STD_DT value="20261231"/></reqParam>').encode()
    r = s.post(api, data=body, headers=hdr, timeout=60)
    m = re.search(r'LIST_CNT value="(\d+)"', r.text)
    # same query restricted to one ISIN (KODEX 200) to see if the isin filter works
    body2 = body.replace(b'<isin value=""/>', b'<isin value="KR7069500007"/>')
    r2 = s.post(api, data=body2, headers=hdr, timeout=60)
    m2 = re.search(r'LIST_CNT value="(\d+)"', r2.text)
    return {"status": r.status_code, "total_since_2015": m and int(m.group(1)),
            "kodex200_rows": m2 and int(m2.group(1))}


def kofia():
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    found = {}
    base = "https://dis.kofia.or.kr"
    s.get(base + "/websquare/index.jsp?w2xPath=/wq/main/main.xml", timeout=30)
    cands = ["/wq/main/main.xml", "/wq/fundann/DISFundSaleStdPrcRate.xml",
             "/wq/fundann/DISFundStdPrcChgTrnd.xml", "/wq/fundann/DISFundStdPrcStut.xml",
             "/wq/fundann/DISFundStdPrc.xml", "/wq/fundann/DISFundStdPrcFlctTrnd.xml",
             "/wq/fundann/DISFundStdPrcRate.xml", "/wq/fundann/DISFundAnnSrch.xml",
             "/wq/fundann/DISFundSetlRepay.xml", "/wq/fundann/DISFundROPCmpAnn.xml"]
    seen = set()
    i = 0
    while i < len(cands) and i < 40:
        p = cands[i]; i += 1
        if p in seen:
            continue
        seen.add(p)
        try:
            r = s.get(base + p, timeout=30)
        except Exception as e:  # noqa
            found[p] = "ERR " + repr(e)[:100]
            continue
        found[p] = r.status_code
        if r.status_code == 200:
            name = p.strip("/").replace("/", "_")
            save("kofia_" + name, r.text)
            for m in re.findall(r"/wq/[A-Za-z0-9_/]+\.xml", r.text):
                if re.search(r"StdPrc|Prc|Setl|Repay|Fund", m) and m not in seen:
                    cands.append(m)
    svc = {}
    for f in OUT.glob("kofia_*"):
        txt = f.read_text(encoding="utf-8")
        svc[f.name] = sorted(set(re.findall(r"DIS[A-Za-z0-9]+SO|pfm\w+|DIS\w+DTO", txt)))[:60]
    return {"pages": found, "svc": svc}


def funetf():
    r = requests.get("https://www.funetf.co.kr/api/public/product/view/divBasic?itemId=KR7069500007",
                     headers={"User-Agent": UA, "Referer": "https://www.funetf.co.kr/"}, timeout=30)
    return {"status": r.status_code, "keys": list((r.json() or {}).keys())[:20]}



def fd():
    s = requests.Session(); s.headers.update({"User-Agent": UA})
    out = {}
    for u in ["https://www.funddoctor.co.kr/afn/fund/fprofile.jsp?fund_cd=KR5209950314",
              "https://www.funddoctor.co.kr/afn/fund/fprofile2.jsp?fund_cd=KR5209950314",
              "https://www.fundguide.net/Fund/SnapShot?fundCd=KR5209950314"]:
        try:
            r = s.get(u, timeout=30)
            name = re.sub(r"\W+", "_", u.split("//")[1])[:80]
            save("fd_" + name + ".html", r.content.decode(r.apparent_encoding or "utf-8", "replace"))
            txt = r.content.decode(r.apparent_encoding or "utf-8", "replace")
            urls = sorted(set(re.findall(r"""["'(]([^"'()\s]*?(?:\.jsp|\.do|\.json|ajax|Ajax|Api|api)[^"'()\s]*)""", txt)))
            scripts = sorted(set(re.findall(r'<script[^>]+src="([^"]+)"', txt)))
            out[u] = {"st": r.status_code, "len": len(txt), "urls": urls[:120], "scripts": scripts[:40]}
            for sc in scripts:
                if any(k in sc for k in ("fprofile", "fund", "chart", "common")) and not sc.startswith("http"):
                    base = u.split("/afn")[0] if "/afn" in u else "https://www.fundguide.net"
                    try:
                        rs = s.get(base + (sc if sc.startswith("/") else "/afn/fund/" + sc), timeout=20)
                        save("fdjs_" + re.sub(r"\W+", "_", sc)[:80] + ".js", rs.text)
                    except Exception:
                        pass
        except Exception as e:  # noqa
            out[u] = repr(e)[:200]
    return {"r": out}


t("fd", fd)
(OUT / "result.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
