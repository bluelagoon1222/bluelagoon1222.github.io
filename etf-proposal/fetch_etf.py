#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
연금 ETF 제안서 메이커 (etf-proposal/) - daily data collector
=============================================================
Sources (public, login-free; the same endpoints ActiveETF-Check has used since 2026-11):
  Naver Finance  finance.naver.com/api/sise/etfItemList.nhn       every listed ETF: price, volume, value, AUM, tab code
                 m.stock.naver.com/api/stock/{code}/etfAnalysis   manager, base index, fee, official summary, period
                                                                   returns, asset mix (EQUITY/BOND/DERIVATIVES...),
                                                                   top-10 holdings, dividend
  Yahoo Finance  search + spark                                    prices of overseas top holdings (Naver publishes no
                                                                   weights for most overseas ETFs -> order by est. value)
  Google Gemini  (optional, GEMINI_API_KEY)                        2-sentence feature comment per ETF, NO numbers

Pension eligibility (계좌 유형별 매수 가능 여부) is decided here, see classify():
  - leverage / inverse                         -> dropped from the output entirely (all account types)
  - derivatives > 40% of assets, '선물', '합성' -> not buyable in DC/IRP (근로자퇴직급여 보장법 시행령: 파생상품
                                                  위험평가액 40% 초과 상품 편입 금지); still buyable in 연금저축
  - bond / bond-mixed (equity <= 50%) / TDF    -> DC/IRP safe asset (100%)
  - everything else                            -> DC/IRP risky asset (70% cap)
  - anything we cannot decide                  -> DC/IRP 'unk' (the page hides it, conservative)
  overrides.json (repo) wins over the rules.

Writes into --out: etf.json (page data), comments.json + tickers.json (caches), status.json, log.txt
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time

import requests

KST = dt.timezone(dt.timedelta(hours=9))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
NV = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Accept-Language": "ko-KR,ko;q=0.9",
      "Referer": "https://m.stock.naver.com/"}
YH = {"User-Agent": UA, "Accept": "application/json"}
HERE = os.path.dirname(os.path.abspath(__file__))
STARTED = time.time()
DEADLINE = 38 * 60
LOG = []

LEV_INV_RE = re.compile(r"레버리지|인버스|곱버스|\b[23]X\b|\(2X\)|2X|울트라", re.I)
CASH_RE = re.compile(r"현금|예금|설정현금|원화|예치금|외화|^달러$|\bCASH\b|\bMMF\b|콜론|\bRP\b|레포", re.I)
DERIV_RE = re.compile(r"선물|옵션|스왑|선물환|FUTURE|OPTION|SWAP|\d{4}년\s?\d{1,2}월물|^F\s?\d{6}|^[CP]\s?\d{6}", re.I)
BAN_RE = re.compile(r"추천|유망|보장|확실|반드시|무조건|대박|강력|매수하|매수를")
TAB_NAME = {1: "국내주식", 2: "국내주식", 3: "국내파생", 4: "해외주식", 5: "원자재", 6: "채권", 7: "기타"}


def log(*a):
    s = " ".join(str(x) for x in a)
    LOG.append(dt.datetime.now(KST).strftime("%H:%M:%S ") + s)
    print(s, flush=True)


def left():
    return DEADLINE - (time.time() - STARTED)


def num(x, d=None):
    if x is None:
        return d
    s = str(x).replace(",", "").replace("%", "").strip()
    if s in ("", "-", "–", "null", "None"):
        return d
    try:
        return float(s)
    except ValueError:
        return d


def load(path, d):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa
        return d


def save(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


class Http:
    def __init__(self):
        self.calls = 0
        self.fails = {}
        self.s = requests.Session()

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
            except Exception as e:  # noqa
                last = e
                time.sleep(1.5 * (i + 1))
        self.fails[host] = self.fails.get(host, 0) + 1
        raise RuntimeError("GET %s %s: %s" % (url, params, last))


# ------------------------------------------------------------------ classification

def asset_mix(nv):
    m = {}
    for x in (nv or {}).get("assetPortfolioList") or []:
        m[x.get("detailTypeCode")] = num(x.get("weight"), 0.0)
    return m


RATE_RE = re.compile(r"CD금리|CD1년|KOFR|SOFR|머니마켓|단기자금|전단채")
BOND_RE = re.compile(r"채권|국채|국고채|회사채|금융채|특수채|은행채|통안|물가채|국공채|단기채")
EQ_IN_BOND_TAB = re.compile(r"S&P|나스닥|주식|배당|200|리츠")


def classify(name, tab, nv, mix):
    """-> (asset class label, dc, dc_reason, ps). dc: safe | risk | no | unk ; ps: ok | no
    퇴직연금 규정: 레버리지·인버스만 투자 불가(수집 단계에서 이미 전부 제외). 지수추종 선물·합성 ETF는 위험자산으로 편입 가능.
    안전자산 = 채권형(투자적격) · 채권혼합형 · 적격 TDF · CD금리/KOFR/SOFR/머니마켓 등 금리형(합성 포함) · 국채선물.
    애매하면 위험자산(70% 한도)으로 보수적으로 둔다. 예외는 overrides.json 으로 보정."""
    up = name.upper()
    if "TDF" in up or "TRF" in up:
        cls = "TDF"
    elif "혼합" in name and BOND_RE.search(name):
        cls = "채권혼합"
    elif RATE_RE.search(up):
        cls = "금리형"
    elif "리츠" in name or "부동산" in name:
        cls = "리츠"
    elif BOND_RE.search(name) or (tab == 6 and not EQ_IN_BOND_TAB.search(up)):
        cls = "채권"
    elif "커버드콜" in name or "프리미엄" in name or "타겟위클리" in name:
        cls = "커버드콜"
    elif tab == 5 or "금현물" in name or "골드" in name:
        cls = "원자재"
    else:
        cls = TAB_NAME.get(tab, "기타")
        if cls == "국내파생":
            cls = "커버드콜" if "커버드콜" in name else "국내주식"
        elif cls == "채권":  # 채권 탭이지만 이름상 주식형(예: S&P500 엔화노출)
            cls = "해외주식" if re.search(r"미국|글로벌|S&P|나스닥", up) else "기타"

    ps = "ok"
    if cls == "TDF":
        if "적격" in name:
            return cls, "safe", "적격 TDF(안전자산)", ps
        return cls, "risk", "'적격' 표시 없는 TDF/TRF(보수적으로 위험자산)", ps
    if cls == "채권혼합":
        return cls, "safe", "채권혼합형(안전자산)", ps
    if cls == "금리형":
        return cls, "safe", "CD금리·KOFR·SOFR·머니마켓 등 금리형(안전자산)", ps
    if cls == "채권":
        if "하이일드" in name:
            return cls, "risk", "하이일드(투기등급) 채권(위험자산)", ps
        if "커버드콜" in name or "프리미엄" in name or "타겟" in name:
            return cls, "risk", "채권형이나 옵션 전략 포함(보수적으로 위험자산)", ps
        return cls, "safe", "채권형(안전자산)", ps
    return cls, "risk", "위험자산(70% 한도)", ps


# ------------------------------------------------------------------ holdings

def norm_key(name):
    n = (name or "").upper().strip()
    if re.search(r"[가-힣]", n) and not re.search(r"[A-Z]{3,}", n):
        return "N:" + re.sub(r"\s+", "", n)
    n = re.sub(r"\(.*?\)", " ", n)
    n = n.replace("&", " AND ").replace("-", " ").replace(".", " ").replace(",", " ").replace("'", "")
    n = re.sub(r"\bCLASS\s+([A-C])\b|\bCL\s+([A-C])\b", lambda m: " " + (m.group(1) or m.group(2)), n)
    n = re.sub(r"\b(INC|INCORPORATED|CORP|CORPORATION|LTD|LIMITED|PLC|CO|COMPANY|HOLDINGS?|HLDGS?|SA|NV|AG|SE|ADR|ADS|"
               r"SHS|ORD|NPV|THE|REG|REGISTERED|SPONSORED|NEW|A)\b", " ", n)
    return "N:" + re.sub(r"\s+", "", n)


def top_rows(nv):
    """Naver top-10 -> [{n, w, sh, code}] securities only (cash / derivatives dropped)."""
    out = []
    for x in (nv or {}).get("etfTop10MajorConstituentAssets") or []:
        n = (x.get("itemName") or "").strip()
        if not n or CASH_RE.search(n) or DERIV_RE.search(n):
            continue
        out.append({"n": n, "w": num(x.get("etfWeight")), "sh": num(x.get("stockCount")), "code": x.get("itemCode") or ""})
    return out


def yahoo_search(h, name):
    q = re.sub(r"\s*-\s*(CL|CLASS)\s*([A-C])\b", " CLASS \\2", name, flags=re.I)
    q = re.sub(r"\b(ADR|ADS|SPONSORED|REG|SHS|NPV|ORD|LTD|PLC|SA|NV|AG|SE)\b", " ", q, flags=re.I)
    q = re.sub(r"\s+", " ", q).strip()
    js = h.get("https://query2.finance.yahoo.com/v1/finance/search", YH,
               params={"q": q, "quotesCount": 6, "newsCount": 0, "listsCount": 0}, tries=2, sleep=0.25)
    quotes = [x for x in js.get("quotes", []) if x.get("quoteType") in ("EQUITY", "ETF")]
    if not quotes:
        return None
    quotes.sort(key=lambda x: 0 if x.get("exchange") in ("NMS", "NYQ", "NGM", "NCM", "ASE", "PCX") else 1)
    return quotes[0].get("symbol")


def yahoo_spark(h, symbols):
    out = {}
    for i in range(0, len(symbols), 40):
        part = symbols[i:i + 40]
        try:
            js = h.get("https://query1.finance.yahoo.com/v8/finance/spark", YH,
                       params={"symbols": ",".join(part), "range": "5d", "interval": "1d"}, tries=2, sleep=0.3)
        except Exception as e:  # noqa
            log("spark failed", str(e)[:120])
            continue
        items = []
        if isinstance(js.get("spark"), dict):
            items = [(r.get("symbol"), (r.get("response") or [{}])[0]) for r in js["spark"].get("result") or []]
        else:
            items = [(k, v) for k, v in js.items() if isinstance(v, dict)]
        for sym, resp in items:
            try:
                meta = resp.get("meta", {})
                px = meta.get("regularMarketPrice") or meta.get("previousClose")
                if not px:
                    closes = [c for c in ((resp.get("indicators", {}).get("quote") or [{}])[0].get("close") or []) if c]
                    px = closes[-1] if closes else None
                cur = meta.get("currency") or "USD"
                if cur in ("GBp", "GBX"):
                    px, cur = px / 100.0, "GBP"
                if sym and px:
                    out[sym] = (float(px), cur.upper())
            except Exception:  # noqa
                pass
    return out


def yahoo_chart(h, symbols, budget=1500):
    """Per-symbol fallback when spark is refused."""
    out = {}
    for sym in symbols[:budget]:
        if left() < 360:
            break
        try:
            js = h.get("https://query1.finance.yahoo.com/v8/finance/chart/%s" % sym, YH,
                       params={"range": "5d", "interval": "1d"}, tries=1, sleep=0.15)
            meta = ((js.get("chart") or {}).get("result") or [{}])[0].get("meta") or {}
            px, cur = meta.get("regularMarketPrice") or meta.get("previousClose"), (meta.get("currency") or "USD")
            if cur in ("GBp", "GBX") and px:
                px, cur = px / 100.0, "GBP"
            if px:
                out[sym] = (float(px), cur.upper())
        except Exception:  # noqa
            pass
    log("yahoo chart fallback:", len(out), "/", min(len(symbols), budget))
    return out


def order_overseas(h, etfs, tickers, budget):
    """For ETFs whose top holdings carry no weight, order them by estimated value = shares x price (KRW)."""
    need = [e for e in etfs.values() if e.get("_top") and not any(r["w"] for r in e["_top"])]
    log("ETFs without holding weights:", len(need))
    names = {}
    for e in sorted(need, key=lambda e: -(e.get("aum") or 0)):
        for r in e["_top"]:
            k = norm_key(r["n"])
            if r["code"] and re.fullmatch(r"\d{6}", r["code"]):
                names.setdefault(k, r["code"] + ".KS")
            elif k not in tickers and k not in names:
                names[k] = None
    searched = 0
    for k in list(names):
        if names[k] is not None or k in tickers:
            continue
        if searched >= budget or left() < 420:
            break
        src = next(r["n"] for e in need for r in e["_top"] if norm_key(r["n"]) == k)
        try:
            tickers[k] = {"symbol": yahoo_search(h, src), "d": dt.date.today().isoformat()}
        except Exception:  # noqa
            pass
        searched += 1
    log("yahoo ticker searches:", searched, "| cache size:", len(tickers))
    syms = set()
    for k, s in names.items():
        sym = s or (tickers.get(k) or {}).get("symbol")
        if sym:
            names[k] = sym
            syms.add(sym)
    px = yahoo_spark(h, sorted(syms))
    if len(px) < len(syms) * 0.5:
        px.update(yahoo_chart(h, sorted(syms - set(px))))
    curs = sorted({c for _, c in px.values() if c != "KRW"})
    fx = yahoo_spark(h, ["%sKRW=X" % c for c in curs]) if curs else {}
    if curs and len(fx) < len(curs):
        fx.update(yahoo_chart(h, ["%sKRW=X" % c for c in curs if "%sKRW=X" % c not in fx]))
    rate = {"KRW": 1.0}
    for c in curs:
        v = fx.get("%sKRW=X" % c)
        if v:
            rate[c] = v[0]
    done = 0
    for e in need:
        vals = []
        for r in e["_top"]:
            sym = names.get(norm_key(r["n"]))
            p = px.get(sym) if sym else None
            if p and r["sh"] and rate.get(p[1]):
                vals.append(r["sh"] * p[0] * rate[p[1]])
            else:
                vals.append(None)
        if sum(1 for v in vals if v) >= max(3, len(vals) * 0.6):
            order = sorted(range(len(vals)), key=lambda i: -(vals[i] or -1))
            e["_top"] = [e["_top"][i] for i in order]
            e["top_est"] = True
            done += 1
        else:
            e["top_est"] = None  # order as published (by share count) - page says so
    log("overseas holdings re-ordered by est. value:", done, "/", len(need))


# ------------------------------------------------------------------ AI comments

PROMPT = """너는 한국 증권사 PB다. 아래 ETF 각각에 대해 퇴직연금·연금저축 고객 제안서에 넣을 특징 코멘트를 정확히 2문장으로 써라.
1문장: 무엇에 투자하는 ETF인지와 핵심 투자포인트. 2문장: 고객이 알아둘 유의점(변동성, 업종·종목 집중, 환율, 금리 등 해당되는 것).
규칙: '~합니다'체 존댓말. 숫자·비율·수익률·금액·날짜·순위는 절대 쓰지 말 것(ETF 이름이나 지수 이름에 들어간 숫자만 그대로 허용).
주어진 정보에 없는 사실은 쓰지 말 것. '추천', '유망', '보장', '확실', '반드시' 같은 단정·권유 표현 금지. 이모지·머리표·따옴표 금지.
출력: JSON 객체 하나만. 키는 종목코드, 값은 코멘트 문자열."""


def gemini(prompt):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None, "nokey"
    models = [os.environ.get("GEMINI_MODEL")] if os.environ.get("GEMINI_MODEL") else \
        ["gemini-flash-lite-latest", "gemini-2.5-flash-lite", "gemini-flash-latest"]
    last = "nomodel"
    for m in models:
        for attempt in range(3):
            try:
                r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (m, key),
                                  json={"contents": [{"parts": [{"text": prompt}]}],
                                        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3}},
                                  timeout=90)
                j = r.json()
                if "candidates" in j:
                    return j["candidates"][0]["content"]["parts"][0]["text"], m
                log("gemini", m, r.status_code, str(j)[:160])
                last = "err%s" % r.status_code
                if r.status_code in (400, 401, 403):
                    return None, last          # key problem: no point trying other models
                if r.status_code in (429, 500, 503) and attempt < 2:
                    time.sleep(8 * (attempt + 1))
                    continue
                break                          # 404 / repeated 5xx -> next model
            except Exception as e:  # noqa
                log("gemini fail", m, str(e)[:120])
                last = "exc"
                break
    return None, last


def valid_comment(text, e):
    t = re.sub(r"\s+", " ", (text or "")).strip().strip('"')
    if not (30 <= len(t) <= 300):
        return None
    if BAN_RE.search(t):
        return None
    allowed = e["n"] + " " + (e.get("idx") or "")
    rest = t
    for tok in sorted(set(re.findall(r"[A-Za-z&]*\d+[A-Za-z0-9&]*", allowed)), key=len, reverse=True):
        rest = rest.replace(tok, "")
    if re.search(r"\d", rest):
        return None
    return t


def make_comments(etfs, cache, today, max_calls):
    todo = []
    for c, e in sorted(etfs.items(), key=lambda kv: -(kv[1].get("aum") or 0)):
        old = cache.get(c)
        fresh = old and old.get("n") == e["n"] and (today - dt.date.fromisoformat(old["d"])).days < 30
        if not fresh:
            todo.append(c)
    log("AI comments to (re)write:", len(todo))
    calls = 0
    for i in range(0, len(todo), 20):
        if calls >= max_calls or left() < 240:
            break
        batch = todo[i:i + 20]
        lines = []
        for c in batch:
            e = etfs[c]
            summ = re.sub(r"<[^>]+>", " ", e.get("_sum") or "")[:320]
            tops = ", ".join(r["n"] for r in (e.get("_top") or [])[:5])
            lines.append("- %s | %s | 기초지수: %s | 운용사 설명: %s | 주요 보유: %s" % (c, e["n"], e.get("idx") or "-", summ, tops or "-"))
        txt, how = gemini(PROMPT + "\n\n" + "\n".join(lines))
        calls += 1
        if txt is None:
            log("AI stopped:", how)
            break
        try:
            obj = json.loads(txt)
        except Exception:  # noqa
            m = re.search(r"\{.*\}", txt, flags=re.S)
            obj = json.loads(m.group(0)) if m else {}
        ok = 0
        for c in batch:
            v = valid_comment(obj.get(c), etfs[c])
            if v:
                cache[c] = {"t": v, "d": today.isoformat(), "n": etfs[c]["n"], "m": how}
                ok += 1
        log("AI batch", calls, "model", how, "accepted", ok, "/", len(batch))
    return calls


def basic_comment(e):
    s = re.sub(r"<[^>]+>", " ", e.get("_sum") or "")
    s = re.sub(r"\s+", " ", s).strip().lstrip("- ")
    m = re.search(r"(.+?(?:입니다|합니다)\.)", s)
    return (m.group(1) if m else s[:160]).strip()


# ------------------------------------------------------------------ monthly market draft

BENCH = [("국내 주식", "069500"), ("코스닥", "229200"), ("미국 주식(S&P500)", "360750"), ("미국 기술주(나스닥100)", "133690"),
         ("국내 채권(국고채10년)", "148070"), ("미국 채권(10년 국채)", "305080"), ("금", "411060"), ("달러(원/달러)", "261240")]
BRIEF_URL = "https://raw.githubusercontent.com/bluelagoon1222/Market-Brief-Korea/main/data/posts.json"
MKT_PROMPT = """당신은 증권사 PB의 연금 고객 제안서에 들어갈 '월간 시장 점검'을 쓰는 애널리스트입니다.
아래 [최근 1개월 자산별 수익률]과 [최근 한 달 사내 시황 메모]만 근거로, 한국어 존댓말로 두 단락을 쓰세요.
- review: 지난 한 달 시장 흐름 리뷰 3~4문장. 무엇이 오르고 내렸는지와 그 이유.
- outlook: 다음 달 시장 전망과 연금 포트폴리오 대응 방향 3~4문장. 단정하지 말고 '~할 수 있습니다' 같은 표현.
규칙: 숫자는 표에 있는 수익률만 표에 적힌 그대로(예: +5.4%) 쓸 수 있습니다. 지수 레벨·금리 수준·목표치·날짜 등 다른 숫자는 절대 쓰지 마세요.
특정 종목 매수 권유, 수익 보장 표현 금지. JSON {"review": "...", "outlook": "..."} 만 출력."""


def make_market(etfs, today):
    rows = []
    for label, code in BENCH:
        e = etfs.get(code)
        if e and (e.get("r") or {}).get("1M") is not None:
            rows.append({"label": label, "c": code, "n": e["n"], "r1m": e["r"]["1M"]})
    res = {"rows": rows, "d": today.isoformat(), "review": None, "outlook": None}
    if not rows:
        return res
    memo = []
    try:
        js = requests.get(BRIEF_URL, timeout=30).json()
        cut = (dt.datetime.now(KST) - dt.timedelta(days=35)).strftime("%Y-%m-%d")
        posts = [x for x in js.get("posts", []) if x.get("ch") in ("globalmktinsight", "miraebond", "eqmirae") and (x.get("time") or "") >= cut]
        posts.sort(key=lambda x: x.get("time") or "", reverse=True)  # 최신 메모 우선(글자 수 제한)
        step = max(1, len(posts) // 60)
        for x in posts[::step]:
            t = re.sub(r"\s+", " ", (x.get("draft") if x.get("draft") not in (None, "None") else None) or x.get("text") or "")[:220]
            memo.append("- %s %s: %s" % ((x.get("time") or "")[:10], x.get("title") or "", t))
        res["memo_n"] = len(posts)
    except Exception as ex:  # noqa
        log("brief fetch failed", str(ex)[:120])
    table = "\n".join("- %s (%s): %+.1f%%" % (r["label"], r["n"], r["r1m"]) for r in rows)
    allowed = set()
    for r in rows:
        v = "%.1f" % abs(r["r1m"])
        allowed |= {v, v.rstrip("0").rstrip(".")}
        allowed |= set(re.findall(r"\d+(?:\.\d+)?", r["label"] + " " + r["n"]))  # S&P500, 나스닥100, 국고채10년 등 이름 속 숫자
    allowed |= {"1"}  # '1개월' 
    prompt = MKT_PROMPT + "\n\n[최근 1개월 자산별 수익률]\n" + table + "\n\n[최근 한 달 사내 시황 메모]\n" + ("\n".join(memo)[:12000] or "(없음)")
    for attempt in range(3):
        txt, how = gemini(prompt)
        if txt is None:
            log("market AI stopped:", how)
            break
        try:
            obj = json.loads(txt)
        except Exception:  # noqa
            m = re.search(r"\{.*\}", txt, flags=re.S)
            obj = json.loads(m.group(0)) if m else {}
        ok = True
        for k in ("review", "outlook"):
            t = re.sub(r"\s+", " ", str(obj.get(k) or "")).strip()
            nums = re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<![\d.])(1[0-2]|[1-9])월", "", t))  # 'N월' 표현은 허용
            bad = [n for n in nums if n not in allowed]
            if len(t) < 60 or bad or BAN_RE.search(t):
                log("market draft rejected", k, bad[:5], len(t))
                ok = False
            res[k] = t
        if ok:
            res["model"] = how
            log("market draft ok", how)
            return res
        res["review"] = res["outlook"] = None
    return res


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--max-etfs", type=int, default=0)
    ap.add_argument("--ai-calls", type=int, default=int(os.environ.get("AI_CALLS", "22")))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    h = Http()
    today = dt.datetime.now(KST).date()
    prev = load(os.path.join(a.cache, "etf.json"), {})
    prev_etfs = {e["c"]: e for e in prev.get("etfs", [])} if isinstance(prev, dict) else {}
    tickers = load(os.path.join(a.cache, "tickers.json"), {})
    comments = load(os.path.join(a.cache, "comments.json"), {})
    overrides = load(os.path.join(HERE, "overrides.json"), {}).get("etfs", {})
    if not tickers:
        try:
            tickers = requests.get("https://raw.githubusercontent.com/bluelagoon1222/ActiveETF-Check/main/data/cache/tickers.json",
                                   timeout=30).json()
            log("seeded ticker cache from ActiveETF-Check:", len(tickers))
        except Exception as e:  # noqa
            log("ticker seed failed", e)

    js = h.get("https://finance.naver.com/api/sise/etfItemList.nhn", NV)
    items = js.get("result", {}).get("etfItemList", [])
    log("Naver ETF list:", len(items))
    if len(items) < 300:
        raise SystemExit("ETF list too short - aborting so the previous data stays")

    etfs, dropped = {}, 0
    for i in items:
        name = (i.get("itemname") or "").strip()
        if LEV_INV_RE.search(name):
            dropped += 1
            continue
        aum = num(i.get("marketSum"))
        etfs[i["itemcode"]] = {"c": i["itemcode"], "n": name, "tab": i.get("etfTabCode"), "px": num(i.get("nowVal")),
                               "chg": num(i.get("changeRate")), "nav": num(i.get("nav")), "aum": aum,
                               "vol": num(i.get("quant")), "amt": num(i.get("amonut")), "r3": num(i.get("threeMonthEarnRate"))}
    log("leverage/inverse dropped:", dropped, "| kept:", len(etfs))
    for t in sorted({e["tab"] for e in etfs.values()}, key=str):
        ns = [e["n"] for e in etfs.values() if e["tab"] == t]
        log("tab", t, len(ns), "e.g.", " / ".join(ns[:8]))
    order = sorted(etfs, key=lambda c: -(etfs[c]["aum"] or 0))
    if a.max_etfs:
        order = order[:a.max_etfs]
        etfs = {c: etfs[c] for c in order}

    n_ok = n_stale = 0
    perf_date = None
    for k, c in enumerate(order):
        e = etfs[c]
        nv = None
        if left() > 600:
            try:
                nv = h.get("https://m.stock.naver.com/api/stock/%s/etfAnalysis" % c, NV)
                n_ok += 1
            except Exception as ex:  # noqa
                log("analysis failed", c, str(ex)[:100])
        if k % 200 == 0:
            log("analysis progress", k, "/", len(order), "| %.0fs left" % left())
        if nv:
            mix = asset_mix(nv)
            rp = {x.get("periodTypeCode"): num(x.get("value")) for x in nv.get("returnPerformanceList") or []}
            perf_date = perf_date or (nv.get("returnPerformanceReferenceDate") or "").replace(".", "-")
            e.update({"m": re.sub(r"\(ETF\)|자산운용|투자신탁운용|투신운용|운용$", "", nv.get("issuerName") or "").strip(),
                      "mf": nv.get("issuerName") or "",
                      "idx": re.sub(r"\((?:PR|TR|NTR|Price Return|Total Return)[^)]*\)", "", nv.get("etfBaseIndex") or "").strip(),
                      "fee": num(nv.get("totalFee")), "lst": nv.get("listedDate") or "",
                      "r": {"1M": rp.get("M1"), "3M": rp.get("M3"), "6M": rp.get("M6"), "1Y": rp.get("Y1"), "YTD": rp.get("YTD")},
                      "rd": (nv.get("returnPerformanceReferenceDate") or "").replace(".", "-"),
                      "mix": {k2: round(v, 1) for k2, v in mix.items() if v},
                      "dy": num((nv.get("dividend") or {}).get("dividendYieldTtm")),
                      "_top": top_rows(nv), "_sum": nv.get("etfSummary") or ""})
            e["cls"], e["dc"], e["why"], e["ps"] = classify(e["n"], e["tab"], nv, mix)
        elif c in prev_etfs:
            p = prev_etfs[c]
            for key in ("m", "mf", "idx", "fee", "lst", "r", "rd", "mix", "dy", "cls", "dc", "why", "ps", "top", "top_est", "sum"):
                if key in p:
                    e[key] = p[key]
            e["_top"] = [{"n": t[0], "w": t[1], "sh": None, "code": ""} for t in p.get("top", [])]
            e["_sum"] = p.get("sum", "")
            e["stale"] = p.get("rd") or True
            n_stale += 1
        else:
            e["cls"], e["dc"], e["why"], e["ps"] = classify(e["n"], e["tab"], None, {})
    log("analysis ok:", n_ok, "| carried forward:", n_stale, "| calls:", h.calls)

    try:
        order_overseas(h, etfs, tickers, budget=int(os.environ.get("SEARCH_BUDGET", "250")))
    except Exception as ex:  # noqa
        log("overseas ordering failed", ex)

    n_ai = make_comments(etfs, comments, today, a.ai_calls)

    out = []
    for c in sorted(etfs, key=lambda c: -(etfs[c]["aum"] or 0)):
        e = etfs[c]
        ov = overrides.get(c) or {}
        for k2 in ("dc", "ps", "cls"):
            if ov.get(k2):
                e[k2] = ov[k2]
                e["why"] = ov.get("why") or "수동 보정"
        e["top"] = [[r["n"], r["w"]] for r in (e.get("_top") or [])[:5]]
        e["sum"] = basic_comment(e)
        cm = comments.get(c)
        e["ai"] = cm["t"] if cm and cm.get("n") == e["n"] else None
        for k2 in [k for k in e if k.startswith("_")]:
            del e[k2]
        out.append(e)

    stats = {"n": len(out), "dropped_levinv": dropped, "analysis_ok": n_ok, "stale": n_stale,
             "ai_calls": n_ai, "ai_have": sum(1 for e in out if e.get("ai")),
             "dc": {k: sum(1 for e in out if e.get("dc") == k) for k in ("safe", "risk", "no", "unk")},
             "seconds": round(time.time() - STARTED), "http_calls": h.calls}
    meta = {"asof": perf_date or today.isoformat(), "priceDate": today.isoformat(),
            "generated": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"), "stats": stats,
            "sources": "네이버 금융(ETF 시세·분석·구성종목), Yahoo Finance(해외 보유종목 가격), Google Gemini(특징 문장)",
            "units": {"aum": "억원", "amt": "백만원", "vol": "주", "r": "%", "fee": "%/년"}}
    save(os.path.join(a.out, "etf.json"), {"meta": meta, "etfs": out})
    save(os.path.join(a.out, "comments.json"), comments)
    try:
        save(os.path.join(a.out, "market.json"), make_market({e["c"]: e for e in out}, today))
    except Exception as ex:  # noqa
        log("market draft failed", ex)
    save(os.path.join(a.out, "tickers.json"), tickers)
    save(os.path.join(a.out, "status.json"), meta)
    with open(os.path.join(a.out, "log.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    log("done", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    finally:
        if LOG and len(sys.argv) > 1:
            try:
                i = sys.argv.index("--out") + 1
                os.makedirs(sys.argv[i], exist_ok=True)
                with open(os.path.join(sys.argv[i], "log.txt"), "w", encoding="utf-8") as f:
                    f.write("\n".join(LOG) + "\n")
            except Exception:  # noqa
                pass
