#!/usr/bin/env python3
"""LEADERS CHECK - Korea (leaders-us/ page, country = KR) data builder.

Same top-down screen as fetch_leaders.py (US), applied to the Korean market:
rank the sectors first, then list the leading stocks inside each sector.
The stock-level maths (returns, moving averages, 52-week high, RS percentile, leader rule) are
imported from fetch_leaders.py unchanged, so both countries use one formula.

Sources
  * Universe + sector: the Korea heat map site (repo Finviz-Korea, data.json on main), i.e.
    KOSPI 200 + KOSDAQ 150 members with that site's Korean sector labels (ETFs excluded).
  * Prices: Yahoo Finance v8 chart, daily bars (split-adjusted, dividends not added back).
  * Shares outstanding (market cap): Yahoo Finance v7 quote sharesOutstanding; if missing, the share
    count implied by the heat map's market cap / price. Market cap = shares x as-of close (estimate).

Differences from the US version (explained on the page)
  * Korea has no sector ETF for each of these sectors, so each sector's "index" is computed here:
    a market-cap weighted, chain-linked index of its members (constant share counts).
    The benchmark is the same index over the whole universe (KOSPI 200 + KOSDAQ 150).
  * No sub-industry table (the heat map list has one sector label per stock); the market
    (KOSPI / KOSDAQ) is shown instead.
  * Sectors with fewer than MIN_SECTOR priced members are shown but not ranked.

Usage: python fetch_leaders_kr.py --out out --prev cache/data-kr.json
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import common  # noqa: E402
import fetch_leaders as US  # noqa: E402  (shared stock maths)

UNIVERSE_URL = "https://raw.githubusercontent.com/bluelagoon1222/Finviz-Korea/main/data.json"
SUFFIX = {"KOSPI": ".KS", "KOSDAQ": ".KQ"}
INDEXES = {"KOSPI": "^KS11", "KOSDAQ": "^KQ11"}
MIN_SECTOR = 5               # sectors with fewer priced members are listed but not ranked
CAL_SHARE = 0.6              # a date is a trading session when at least this share of stocks has a bar
MCAP_MIN, MCAP_MAX = 5e10, 3e15     # sanity range (KRW): 500억 ~ 3,000조
SHARES_GAP = 0.30            # Yahoo vs heat-map implied share count gap that gets logged
KST = ZoneInfo("Asia/Seoul")

log = US.log
r4 = US.r4


# ------------------------------------------------------------------ universe
def load_universe():
    r = requests.get(UNIVERSE_URL, headers=US.UA, timeout=60)
    r.raise_for_status()
    j = r.json()
    rows = []
    for mkt in ("KOSPI", "KOSDAQ"):
        for x in j["markets"].get(mkt, []):
            code = str(x.get("c", "")).strip()
            if len(code) != 6:
                continue
            implied = None
            if x.get("m") and x.get("p"):
                implied = float(x["m"]) * 1e12 / float(x["p"])    # heat map stores market cap in 조원
            rows.append({"symbol": code, "name": str(x.get("n", "")).strip(), "sector": str(x.get("s", "")).strip() or "기타",
                         "market": mkt, "implied": implied})
    u = pd.DataFrame(rows).drop_duplicates("symbol")
    if len(u) < 300:
        raise ValueError(f"only {len(u)} Korean stocks parsed")
    return u.reset_index(drop=True), j.get("meta", {}).get("asOf", "")


# ------------------------------------------------------------------ Yahoo
class Yahoo(common.YahooBase):
    def chart(self, ysym, rng="2y"):
        """Daily bars -> DataFrame(date, c, h, v). close/high are split-adjusted by Yahoo."""
        for attempt in range(4):
            try:
                r = self.s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ysym}",
                               params={"range": rng, "interval": "1d"}, timeout=40)
                res = r.json()["chart"]["result"][0]
                ts = res.get("timestamp") or []
                q = res["indicators"]["quote"][0]
                off = res["meta"].get("gmtoffset") or 32400
                rows = []
                for i, t in enumerate(ts):
                    c, h = q["close"][i], q["high"][i]
                    if c is None or c <= 0:
                        continue
                    d = dt.datetime.fromtimestamp(t + off, dt.timezone.utc).strftime("%Y-%m-%d")
                    rows.append((d, float(c), float(h if h else c), float(q["volume"][i] or 0)))
                time.sleep(0.25)
                if not rows:
                    return None
                df = pd.DataFrame(rows, columns=["date", "c", "h", "v"])
                return df.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
            except Exception as e:
                log(f"yahoo chart {ysym} attempt {attempt + 1}: {e!r}")
                time.sleep(2 * (attempt + 1))
        return None

    def shares(self, ysyms):
        out = {}
        for i in range(0, len(ysyms), 100):
            chunk = ysyms[i:i + 100]
            for attempt in range(3):
                try:
                    r = self.s.get("https://query1.finance.yahoo.com/v7/finance/quote",
                                   params={"symbols": ",".join(chunk), "crumb": self._crumb(),
                                           "fields": "sharesOutstanding,marketCap,regularMarketPrice",
                                           "formatted": "false", "lang": "en-US", "region": "US"}, timeout=30)
                    for q in r.json()["quoteResponse"]["result"]:
                        out[q["symbol"]] = {"sh": q.get("sharesOutstanding"), "mc": q.get("marketCap"),
                                            "px": q.get("regularMarketPrice")}
                    break
                except Exception as e:
                    log(f"yahoo quote chunk {i} attempt {attempt + 1}: {e!r}")
                    self.crumb = None
                    time.sleep(3)
        log(f"yahoo quotes: {len(out)} / {len(ysyms)}")
        return out


# ------------------------------------------------------------------ calendar + composite index
def align(frames):
    """Keep only trading sessions (dates most stocks share); forward-fill a stock's missing session."""
    cnt = {}
    for df in frames.values():
        for d in df["date"]:
            cnt[d] = cnt.get(d, 0) + 1
    need = CAL_SHARE * len(frames)
    cal = sorted(d for d, n in cnt.items() if n >= need)
    out, last_real = {}, {}
    for s, df in frames.items():
        last_real[s] = (df["date"].iloc[-1], df["v"].iloc[-1])
        x = df.set_index("date").reindex(cal)
        first = x["c"].first_valid_index()
        if first is None:
            continue
        x = x.loc[first:]
        x["c"] = x["c"].ffill()
        x["h"] = x["h"].fillna(x["c"])
        out[s] = x.reset_index().rename(columns={"index": "date"})[["date", "c", "h"]]
    return cal, out, last_real


def composite(members, frames, shares, cal):
    """Market-cap weighted, chain-linked index (start 100) over members, constant share counts."""
    cols = {s: frames[s].set_index("date")["c"] for s in members if s in frames and shares.get(s)}
    if not cols:
        return None
    px = pd.DataFrame(cols).reindex(cal)
    w = pd.Series({s: shares[s] for s in cols})
    lvl, out = 100.0, []
    prev = None
    for d in cal:
        row = px.loc[d]
        if prev is not None:
            both = row.notna() & prev.notna()
            if both.any():
                a = (prev[both] * w[both]).sum()
                b = (row[both] * w[both]).sum()
                if a > 0:
                    lvl *= b / a
        if row.notna().any():
            out.append((d, lvl, lvl))
        prev = row
    return pd.DataFrame(out, columns=["date", "c", "h"])


def sector_table(univ, frames, idx, bench_df, live, k=0):
    """Sector scores as of k sessions ago (mirrors fetch_leaders.sector_table)."""
    bm = US.stock_metrics(bench_df, k)
    rows = []
    for sec in sorted(univ["sector"].unique()):
        em = US.stock_metrics(idx[sec], k) if idx.get(sec) is not None and len(idx[sec]) > k + 1 else None
        mem = univ[univ["sector"] == sec]["symbol"].tolist()
        ms = [US.stock_metrics(frames[s], k) for s in mem if s in frames and s in live]
        ms = [m for m in ms if m and m["date"] == bm["date"]]
        n = len(ms)
        above50 = [m for m in ms if m["ma50"] is not None]
        full = [m for m in ms if m["hi52_full"]]
        row = {"sector": sec, "ko": sec, "etf": None, "n": n,
               "etf_close": em["close"] if em else None, "etf_date": em["date"] if em else None}
        for p in ("r1d", "r1m", "r3m", "r6m", "r12m"):
            row[p] = em[p] if em else None
            row["ex_" + p] = (em[p] - bm[p]) if em and em[p] is not None and bm[p] is not None else None
        ex = [row["ex_r1m"], row["ex_r3m"], row["ex_r6m"]]
        row["rs_comp"] = (0.2 * ex[0] + 0.4 * ex[1] + 0.4 * ex[2]) if None not in ex else None
        row["pct_above50"] = (sum(1 for m in above50 if m["close"] > m["ma50"]) / len(above50)) if above50 else None
        row["pct_near_high"] = (sum(1 for m in full if m["from_hi"] >= US.NEAR_HIGH_SECTOR) / len(full)) if full else None
        row["new_highs"] = sum(1 for m in full if m["new_high"])
        eq = sorted(m["r3m"] for m in ms if m["r3m"] is not None)
        row["median_r3m"] = eq[len(eq) // 2] if eq else None
        if em:
            row["etf_above50"] = em["ma50"] is not None and em["close"] > em["ma50"]
            row["etf_50over200"] = em["ma50"] is not None and em["ma200"] is not None and em["ma50"] > em["ma200"]
        row["ranked"] = n >= MIN_SECTOR
        rows.append(row)

    ranked = [r for r in rows if r["ranked"]]

    def rank(key):
        vals = sorted([r[key] for r in ranked if r[key] is not None], reverse=True)
        for r in rows:
            r["rk_" + key] = (vals.index(r[key]) + 1) if r["ranked"] and r[key] is not None else None
    for key in ("rs_comp", "pct_above50", "pct_near_high"):
        rank(key)
    nsec = len(ranked)
    for r in rows:
        rks = [r["rk_rs_comp"], r["rk_pct_above50"], r["rk_pct_near_high"]]
        r["score"] = None if (None in rks or nsec < 2) else round(sum((nsec - x) / (nsec - 1) for x in rks) / 3 * 100, 1)
    rows.sort(key=lambda r: (not r["ranked"], r["score"] is None, -(r["score"] or 0), -(r["rs_comp"] or -9), -r["n"]))
    i = 0
    for r in rows:
        if r["ranked"] and r["score"] is not None:
            i += 1
            r["rank"] = i
        else:
            r["rank"] = None
    return rows, bm


# ------------------------------------------------------------------ main
def build(args):
    prev = None
    if args.prev and os.path.exists(args.prev):
        try:
            prev = json.load(open(args.prev, encoding="utf-8"))
        except Exception:
            prev = None
    os.makedirs(args.out, exist_ok=True)

    def write(obj):
        with open(os.path.join(args.out, "data-kr.json"), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

    now_kst = dt.datetime.now(KST)
    try:
        univ, univ_asof = load_universe()
        univ_src = "heatmap"
    except Exception as e:
        log("universe failed:", repr(e))
        if prev and prev.get("universe"):
            univ = pd.DataFrame(prev["universe"], columns=["symbol", "name", "sector", "market", "implied"])
            univ_asof, univ_src = prev.get("universe_asof", ""), "previous"
        else:
            raise
    log(f"universe: {len(univ)} ({univ_src}, heat map as of {univ_asof})")

    y = Yahoo()
    frames_raw = {}
    for _, u in univ.iterrows():
        df = y.chart(u["symbol"] + SUFFIX[u["market"]])
        if df is not None and len(df) >= 2:
            frames_raw[u["symbol"]] = df
    log(f"bars for {len(frames_raw)} / {len(univ)} stocks")
    if len(frames_raw) < 0.8 * len(univ):
        if prev and prev.get("status") == "ok":
            prev["warning"] = "시세를 충분히 받지 못해 직전 데이터를 유지했어요."
            write(prev)
            log("too few price series; kept previous data")
            return 0
        raise RuntimeError("too few price series")

    # drop today's bar while the Korean session is still open (before 15:40 KST)
    today = now_kst.strftime("%Y-%m-%d")
    if now_kst.weekday() < 5 and (now_kst.hour, now_kst.minute) < (15, 40):
        for s in list(frames_raw):
            if frames_raw[s]["date"].iloc[-1] == today:
                frames_raw[s] = frames_raw[s].iloc[:-1].reset_index(drop=True)

    cal, frames, last_real = align(frames_raw)
    as_of = cal[-1]
    log(f"calendar: {len(cal)} sessions, {cal[0]} .. {as_of}")
    if len(cal) < US.W12M + 25:
        raise RuntimeError("history too short")

    # stale = no real bar on the as-of session, or zero volume (trading halt)
    stale = sorted(s for s, (d, v) in last_real.items() if d != as_of or v <= 0)
    live = [s for s in frames if s not in stale]

    # shares outstanding: Yahoo first, heat-map implied count second
    q = y.shares([s + SUFFIX[m] for s, m in zip(univ["symbol"], univ["market"])])
    shares, sh_src, gaps = {}, {}, []
    for _, u in univ.iterrows():
        s = u["symbol"]
        yq = q.get(s + SUFFIX[u["market"]]) or {}
        ys, imp = yq.get("sh"), u["implied"] if pd.notna(u["implied"]) else None
        if ys and ys > 0:
            shares[s], sh_src[s] = float(ys), "yahoo"
            if imp and abs(ys / imp - 1) > SHARES_GAP:
                gaps.append([s, u["name"], round(ys / 1e6, 2), round(imp / 1e6, 2)])
        elif imp:
            shares[s], sh_src[s] = float(imp), "heatmap"
    log(f"shares: yahoo {sum(1 for v in sh_src.values() if v == 'yahoo')}, heatmap {sum(1 for v in sh_src.values() if v == 'heatmap')}, gaps {len(gaps)}")

    # composite indexes (sector + whole-universe benchmark), built once and sliced for 1w / 1m ago
    idx = {sec: composite(univ[univ["sector"] == sec]["symbol"].tolist(), frames, shares, cal)
           for sec in univ["sector"].unique()}
    bench_df = composite(univ["symbol"].tolist(), frames, shares, cal)

    live_set = set(live)
    sectors, bm = sector_table(univ, frames, idx, bench_df, live_set, 0)
    wk, _ = sector_table(univ, frames, idx, bench_df, live_set, 5)
    mo, _ = sector_table(univ, frames, idx, bench_df, live_set, 21)
    wk_rank = {r["sector"]: r["rank"] for r in wk}
    mo_rank = {r["sector"]: r["rank"] for r in mo}

    stocks = {}
    for _, u in univ.iterrows():
        s = u["symbol"]
        if s not in live:
            continue
        m = US.stock_metrics(frames[s])
        if not m or m["date"] != as_of:
            continue
        m.update({"name": u["name"], "sector": u["sector"], "market": u["market"]})
        stocks[s] = m
    rs = US.pct_rank_1_99({s: US.rs_raw(m) for s, m in stocks.items()})
    for s, m in stocks.items():
        m["rs"] = rs.get(s)
        m["trend"] = (m["ma50"] is not None and m["ma200"] is not None and m["close"] > m["ma50"] > m["ma200"])
        m["leader"] = (m["rs"] is not None and m["from_hi"] >= US.NEAR_HIGH_LEADER and m["trend"])
        cap = shares[s] * m["close"] if s in shares else None
        m["mcap"] = cap if cap and MCAP_MIN <= cap <= MCAP_MAX else None
        m["mcap_src"] = sh_src.get(s) if m["mcap"] else None

    out_sectors = []
    for r in sectors:
        sec = r["sector"]
        mem = [dict(sym=s, **m) for s, m in stocks.items() if m["sector"] == sec]
        leaders = sorted([m for m in mem if m["leader"]], key=lambda m: (-m["rs"], m["sym"]))

        def srow(m):
            return {"s": m["sym"], "n": m["name"], "sub": m["market"], "c": r4(m["close"], 2),
                    "rs": m["rs"], "r1m": r4(m["r1m"]), "r3m": r4(m["r3m"]), "r6m": r4(m["r6m"]),
                    "fh": r4(m["from_hi"]), "hi": r4(m["hi52"], 2), "ma50": r4(m["ma50"], 2),
                    "ma200": r4(m["ma200"], 2), "nh": m["new_high"], "tr": m["trend"],
                    "mc": None if m["mcap"] is None else round(m["mcap"] / 1e8),    # 억원
                    "mcs": m["mcap_src"]}
        out_sectors.append({
            "sector": sec, "ko": sec, "etf": None, "rank": r["rank"], "score": r["score"], "ranked": r["ranked"],
            "rank_1w": wk_rank.get(sec), "rank_1m": mo_rank.get(sec), "n": r["n"],
            "etf_close": r4(r["etf_close"], 2),
            "r1d": r4(r["r1d"]), "r1m": r4(r["r1m"]), "r3m": r4(r["r3m"]), "r6m": r4(r["r6m"]), "r12m": r4(r["r12m"]),
            "ex1m": r4(r["ex_r1m"]), "ex3m": r4(r["ex_r3m"]), "ex6m": r4(r["ex_r6m"]),
            "rs_comp": r4(r["rs_comp"]), "above50": r4(r["pct_above50"]), "near": r4(r["pct_near_high"]),
            "new_highs": r["new_highs"], "med_r3m": r4(r["median_r3m"]),
            "rk": [r["rk_rs_comp"], r["rk_pct_above50"], r["rk_pct_near_high"]],
            "etf_above50": r.get("etf_above50"), "etf_50over200": r.get("etf_50over200"),
            "leaders": [srow(m) for m in leaders[:US.TOP_LEADERS]],
            "n_leaders": len(leaders),
            "subs": [],
        })

    # official market indexes (shown for reference only, not used in the scores)
    indexes = {}
    for nm, ys in INDEXES.items():
        df = y.chart(ys)
        if df is not None and len(df) > US.W6M + 2:
            if now_kst.weekday() < 5 and (now_kst.hour, now_kst.minute) < (15, 40) and df["date"].iloc[-1] == today:
                df = df.iloc[:-1]
            m = US.stock_metrics(df[["date", "c", "h"]].reset_index(drop=True))
            indexes[nm] = {"date": m["date"], "close": r4(m["close"], 2), "r1m": r4(m["r1m"]),
                           "r3m": r4(m["r3m"]), "r6m": r4(m["r6m"])}

    check = {}
    for s in ["005930", "000660", "005380", "105560", "068270"]:
        if s in frames_raw:
            check[s] = frames_raw[s][["date", "c", "h"]].tail(3).values.tolist()
    mcap_check = {s: [stocks[s]["name"], round(stocks[s]["mcap"] / 1e12, 2), stocks[s]["mcap_src"]]
                  for s in ["005930", "000660", "373220", "207940", "005380", "196170", "105560"]
                  if s in stocks and stocks[s]["mcap"]}
    top = [s["sector"] for s in out_sectors if s["rank"]][:US.TOP_SECTORS]
    data = {
        "status": "ok", "country": "kr", "currency": "KRW",
        "as_of": as_of,
        "generated_kst": now_kst.strftime("%Y-%m-%d %H:%M"),
        "source": {"prices": "Yahoo Finance v8 chart, daily bars, split-adjusted",
                   "shares": "Yahoo Finance v7 quote sharesOutstanding (fallback: heat-map market cap / price)",
                   "universe": "Korea heat map (Finviz-Korea) KOSPI 200 + KOSDAQ 150 list and sectors",
                   "universe_src": univ_src},
        "universe_asof": univ_asof,
        "spy": {"close": r4(bm["close"], 2), "r1d": r4(bm["r1d"]), "r1m": r4(bm["r1m"]),
                "r3m": r4(bm["r3m"]), "r6m": r4(bm["r6m"]), "r12m": r4(bm["r12m"])},
        "indexes": indexes,
        "counts": {"universe": int(len(univ)), "priced": len(stocks), "stale": len(stale),
                   "mcap": sum(1 for m in stocks.values() if m["mcap"]),
                   "leaders": sum(1 for m in stocks.values() if m["leader"]),
                   "new_highs": sum(1 for m in stocks.values() if m["new_high"]),
                   "sectors": len(out_sectors), "ranked": sum(1 for s in out_sectors if s["rank"])},
        "min_sector": MIN_SECTOR,
        "stale": stale[:40],
        "top": top,
        "sectors": out_sectors,
        "check": check,
        "mcap_check": mcap_check,
        "share_gaps": gaps[:40],
        "universe": [[a, b, c, d, None if pd.isna(e) else round(float(e))]
                     for a, b, c, d, e in univ[["symbol", "name", "sector", "market", "implied"]].values.tolist()],
    }
    write(data)
    log(f"as_of {as_of}; priced {len(stocks)}, stale {len(stale)}; top {top}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--prev", default="")
    sys.exit(build(ap.parse_args()))
