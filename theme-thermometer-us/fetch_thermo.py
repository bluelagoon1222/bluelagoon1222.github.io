"""US Theme Thermometer (미국 테마 온도계) — daily data builder.

Sources : Yahoo Finance daily chart (unofficial, free, no key) + FRED fredgraph.csv (free, no key)
Output  : <out>/data.json  (read by index.html from the orphan branch theme-thermo-data)

Score (0-100, low = buy, high = sell), validated in the 2026-12-02 plan backtest:
  8 market components, each turned into a trailing-3y percentile (756 trading days, min 252),
  averaged, then re-percentiled over 3y (= overall score).  Basket score (since 2026-12-05) = 3y percentile of a
  per-theme weighted mean of the same 8 percentiles, weights learned walk-forward (see theme_score).  Every component is lagged 2 trading days (publication delay of FRED, identical to the backtest),
  so the published score's statistics match the validated ones exactly.
"""
import argparse, csv, io, json, math, os, sys, time, datetime as dt

# Shared helpers live at the repo root; the script's own folder is on
# sys.path, the repo root is not, so add it (see common.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import KST, YahooBase, log, retry_call  # noqa: E402

import numpy as np, pandas as pd

BASKETS = [
  {"id": "BIG",  "name": "빅테크", "en": "Big Tech",
   "members": "AAPL MSFT GOOGL AMZN META NVDA TSLA".split()},
  {"id": "DC",   "name": "데이터센터 하드웨어", "en": "Data Center HW",
   "members": "AVGO AMD MU SMCI ANET VRT DELL HPE CIEN COHR MRVL TSM LITE".split()},
  {"id": "MEME", "name": "밈주식", "en": "Meme",
   "members": "GME AMC BB KOSS CLOV OPEN TLRY SNDL BYND NOK SPCE WKHS PLTR SOFI HOOD".split()},
  {"id": "SPEC", "name": "금리민감 적자기업", "en": "Rate-sensitive Unprofitable",
   "members": "XBI ARKK ARKG IONQ RGTI QBTS QUBT RKLB SOUN BBAI ACHR JOBY ASTS OKLO SMR PLUG FCEL CRSP BEAM NTLA EDIT RIVN LCID UPST AFRM".split()},
  # added 2026-12-03 (user-approved after backtest t6.py)
  {"id": "CRYPTO", "name": "코인 레버리지", "en": "Crypto Leverage",
   "members": "MSTR COIN MARA RIOT CLSK HUT".split()},
  {"id": "NUKE", "name": "원전·우라늄", "en": "Nuclear & Uranium",
   "members": "CCJ URA LEU UEC BWXT OKLO SMR NNE".split()},
  {"id": "BATT", "name": "차세대 배터리·ESS", "en": "Next-gen Battery & ESS",
   "members": "QS SLDP ENVX MVST AMPX FLNC EOSE STEM ENPH".split(),
   "badge": "검증 2021년~ (대부분 2020~22년 상장)"},
  {"id": "CHINA", "name": "중국 ADR", "en": "China ADR",
   "members": "BABA PDD JD BIDU NTES TCOM BILI YUMC NIO LI XPEV".split(),
   "badge": "신뢰도 보통: 매도 신호만 2021년 이후 유효"},
]
NAMES = {
 "AAPL":"Apple","MSFT":"Microsoft","GOOGL":"Alphabet","AMZN":"Amazon","META":"Meta","NVDA":"NVIDIA","TSLA":"Tesla",
 "AVGO":"Broadcom","AMD":"AMD","MU":"Micron","SMCI":"Super Micro","ANET":"Arista Networks","VRT":"Vertiv","DELL":"Dell",
 "HPE":"HP Enterprise","CIEN":"Ciena","COHR":"Coherent","MRVL":"Marvell","TSM":"TSMC (ADR)","LITE":"Lumentum",
 "GME":"GameStop","AMC":"AMC Entertainment","BB":"BlackBerry","KOSS":"Koss","CLOV":"Clover Health","OPEN":"Opendoor",
 "TLRY":"Tilray","SNDL":"SNDL","BYND":"Beyond Meat","NOK":"Nokia (ADR)","SPCE":"Virgin Galactic","WKHS":"Workhorse",
 "PLTR":"Palantir","SOFI":"SoFi","HOOD":"Robinhood","MARA":"MARA Holdings","RIOT":"Riot Platforms",
 "XBI":"SPDR 바이오텍 ETF","ARKK":"ARK 혁신 ETF","ARKG":"ARK 유전체 ETF","IONQ":"IonQ","RGTI":"Rigetti","QBTS":"D-Wave",
 "QUBT":"Quantum Computing","RKLB":"Rocket Lab","SOUN":"SoundHound AI","BBAI":"BigBear.ai","ACHR":"Archer Aviation",
 "JOBY":"Joby Aviation","ASTS":"AST SpaceMobile","OKLO":"Oklo","SMR":"NuScale","PLUG":"Plug Power","FCEL":"FuelCell",
 "CRSP":"CRISPR Tx","BEAM":"Beam Tx","NTLA":"Intellia","EDIT":"Editas","RIVN":"Rivian","LCID":"Lucid","UPST":"Upstart","AFRM":"Affirm",
 "MSTR":"Strategy (MicroStrategy)","COIN":"Coinbase","CLSK":"CleanSpark","HUT":"Hut 8",
 "CCJ":"Cameco","URA":"Global X 우라늄 ETF","LEU":"Centrus Energy","UEC":"Uranium Energy","BWXT":"BWX Technologies","NNE":"Nano Nuclear",
 "QS":"QuantumScape","SLDP":"Solid Power","ENVX":"Enovix","MVST":"Microvast","AMPX":"Amprius","FLNC":"Fluence Energy","EOSE":"Eos Energy",
 "STEM":"Stem","ENPH":"Enphase","BABA":"Alibaba","PDD":"PDD (Temu)","JD":"JD.com","BIDU":"Baidu","NTES":"NetEase","TCOM":"Trip.com",
 "BILI":"Bilibili","YUMC":"Yum China","NIO":"NIO","LI":"Li Auto","XPEV":"XPeng",
}
MARKET = ["SPY", "^VIX", "^VIX3M", "DX-Y.NYB", "HYG", "IEF", "TLT"]  # HYG/IEF/TLT: CNN-style fear & greed
FRED = ["DGS2", "DFF", "DFII10", "WALCL", "RRPONTSYD", "WTREGEN", "DGS10"]  # DGS10: shadow model only
COMPONENTS = [  # id, Korean name, note, greed-direction text
 ("vix",     "VIX (변동성지수)",            "S&P500 옵션의 30일 변동성. 낮을수록 시장이 안심", "낮을수록 점수↑"),
 ("vixterm", "VIX ÷ VIX3M",                 "1 이상이면 단기 공포가 장기보다 큼(공포 극대)", "낮을수록 점수↑"),
 ("spyhigh", "S&P500 52주 고점 대비",        "고점에 가까울수록 시장 심리 과열", "고점 근접일수록 점수↑"),
 ("ffr2y",   "2년물 − 기준금리",             "양수 = 시장이 인하보다 동결·인상을 반영(긴축)", "클수록 점수↑"),
 ("y2chg",   "2년물 금리 60일 변화",          "금리가 오를수록 위험자산에 부담", "오를수록 점수↑"),
 ("realchg", "10년 실질금리 60일 변화",       "실질금리 상승 = 성장주 할인율 상승", "오를수록 점수↑"),
 ("dxychg",  "달러인덱스 60일 변화",          "달러 강세 = 유동성 위축", "오를수록 점수↑"),
 ("liqchg",  "순유동성 60일 변화",            "연준 자산 − 역레포(RRP) − 재무부 계좌(TGA)", "줄어들수록 점수↑"),
]
# Thresholds on the calibrated score = 100 - past 60d hit rate: >=75% / 60-75 / 45-60 / 35-45 / <35%
STAGES = [(25, "매수 적기", "저가매수"), (40, "매수 우위", "분할매수·보유"), (55, "중립", "보유, 추격매수 자제"),
          (65, "경계", "신규매수 중단, 일부 차익"), (101, "매도 신호", "매도")]


class Yahoo(YahooBase):
    """Yahoo chart history via the shared curl_cffi session (common.YahooBase)."""

    def chart(self, sym, start=dt.datetime(2009, 1, 1)):
        p1 = int(start.replace(tzinfo=dt.timezone.utc).timestamp()); p2 = int(time.time()) + 86400

        def fetch(attempt):
            try:
                r = self.s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
                               params={"period1": p1, "period2": p2, "interval": "1d", "includeAdjustedClose": "true"}, timeout=40)
                res = r.json()["chart"]["result"][0]
                ts = res.get("timestamp") or []
                q = res["indicators"]["quote"][0]
                adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
                off = res["meta"].get("gmtoffset") or 0
                d = {}
                for i, x in enumerate(ts):
                    if q["close"][i] is None or adj[i] is None:
                        continue
                    d[dt.datetime.utcfromtimestamp(x + off).date()] = float(adj[i])
                # Yahoo's daily bars sometimes lag the latest session for hours after the close: fill from meta.
                m = res["meta"]; px = m.get("regularMarketPrice"); t = m.get("regularMarketTime")
                if px and t:
                    day = dt.datetime.utcfromtimestamp(t + off).date()
                    if day not in d and (not d or day > max(d)):
                        d[day] = float(px)
                s = pd.Series(d, dtype=float); s.index = pd.to_datetime(s.index)
                return s.sort_index()
            except Exception as e:
                log(f"yahoo {sym} attempt {attempt + 1}: {e!r}")
                raise

        try:
            return retry_call(fetch, attempts=4, sleep=3)
        except Exception:
            return pd.Series(dtype=float)


def fred(sess, sid):
    def fetch(attempt):
        try:
            r = sess.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": sid}, timeout=60)
            if r.status_code == 200 and "," in r.text[:200]:
                f = pd.read_csv(io.StringIO(r.text)); f.columns = ["date", sid]
                f["date"] = pd.to_datetime(f["date"]); f[sid] = pd.to_numeric(f[sid], errors="coerce")
                return f.set_index("date")[sid].dropna()
            log(f"fred {sid} http {r.status_code}")
        except Exception as e:
            log(f"fred {sid} attempt {attempt + 1}: {e!r}")
        raise RuntimeError(f"fred {sid} fetch failed")

    try:
        return retry_call(fetch, attempts=4, sleep=4)
    except Exception:
        return pd.Series(dtype=float)


def pr(x):
    return x.rolling(756, min_periods=252).rank(pct=True) * 100


def rv(p, n=20):
    return np.log(p).diff().rolling(n).std() * math.sqrt(252)


def theme_score(G, I):
    """Per-theme walk-forward weights. At each month-end t, take the 5 years ending 62 trading days before t
    (so every 60-day forward return used is already known at t), measure each component's rank correlation
    with the basket's forward 60-day return, and weight components by max(0, -IC) (only those where a high
    reading was followed by weak returns). Weights apply from the next trading day. No look-ahead."""
    f = I.shift(-60) / I - 1
    W = {}
    for t in G.resample("ME").last().index:
        if t < pd.Timestamp("2013-01-01"):
            continue
        end = t - pd.tseries.offsets.BDay(62); st = end - pd.DateOffset(years=5)
        X = G.loc[st:end]; y = f.loc[st:end].rank()
        w = pd.Series({c: max(0.0, -(X[c].rank().corr(y))) for c in G.columns}).fillna(0)
        W[t] = w / w.sum() if w.sum() > 0 else pd.Series(1 / len(G.columns), index=G.columns)
    W = pd.DataFrame(W).T.reindex(G.index, method="ffill").shift(1)
    return pr((G * W).sum(axis=1).where(W.notna().all(axis=1))), W


FG_STAGES = [(25, "극단적 공포"), (45, "공포"), (55, "중립"), (75, "탐욕"), (101, "극단적 탐욕")]  # CNN's bands


def stage_from_history(stats, v):
    """Stage name from what actually followed this score band for this theme (60d hit rate), not from the raw rank."""
    i = 0 if v < 25 else 1 if v < 50 else 2 if v < 75 else 3 if v < 90 else 4
    h = stats[i]["hit"]
    if h is None:
        return stage(v)
    for lo, nm, act in [(75, "매수 적기", "저가매수"), (60, "매수 우위", "분할매수·보유"), (45, "중립", "보유, 추격매수 자제"),
                        (35, "경계", "신규매수 중단, 일부 차익"), (-1, "매도 신호", "매도")]:
        if h >= lo:
            return nm, act


def calibrate(rank, level, band=7.5, minn=60, since="2015-01-01"):
    """Timing score shown on the gauge (since 2026-12-05) = 100 - share of past days (from 2015, with a known
    60-trading-day outcome, i.e. at least 62 days old) whose rank score was within +-7.5 of today's and after which
    the basket was higher 60 days later. 50 = coin flip, 20 = rose 4 times in 5, 80 = rose 1 time in 5.
    Band widens by 5 until 60 observations. Walk-forward: each day only uses outcomes known that day."""
    f = (level.shift(-60) / level - 1).reindex(rank.index)
    r = rank.values; fv = f.values; ok = np.asarray(rank.index >= pd.Timestamp(since))
    out = np.full(len(r), np.nan)
    for i in range(len(r)):
        j = i - 62
        if j <= 0 or np.isnan(r[i]):
            continue
        m = ok[:j] & ~np.isnan(r[:j]) & ~np.isnan(fv[:j]); ps = r[:j][m]; pf = fv[:j][m]
        b = band; sel = np.abs(ps - r[i]) <= b
        while sel.sum() < minn and b < 50:
            b += 5; sel = np.abs(ps - r[i]) <= b
        if sel.sum() >= minn:
            out[i] = 100 - (pf[sel] > 0).mean() * 100
    return pd.Series(out, rank.index)


def fg_stage(v):
    for hi, nm in FG_STAGES:
        if v < hi:
            return nm
    return FG_STAGES[-1][1]


CNN_URL = "https://raw.githubusercontent.com/bluelagoon1222/FearGreed-Korea/main/data/us_feargreed.json"
# Linear map from our six 1y-percentile components to CNN's published index, fitted 2020-08..2026-12 on the S&P 500
# (R^2 0.71, MAE 7.5). Used to (a) fill days CNN has not published yet and (b) measure each theme's deviation.
FG_COEF = {"c": 14.519, "mom": 0.182, "str": 0.113, "breadth": 0.151, "junk": 0.010, "vix": 0.084, "safe": 0.121}


def fg_components(P, members, I=None):
    spy = P.SPY.ffill(); r20 = lambda s: s.ffill() / s.ffill().shift(20) - 1
    U = P[members]; ma50 = U.rolling(50).mean()
    base = I if I is not None else spy
    c = {"mom": base / base.rolling(125).mean() - 1,
         "str": base / base.rolling(252, min_periods=60).max() - 1,
         "breadth": (U > ma50).where(ma50.notna()).mean(axis=1),
         "junk": r20(P.HYG) - r20(P.IEF),
         "vix": -(P["^VIX"].ffill() / P["^VIX"].ffill().rolling(50).mean() - 1),
         "safe": r20(spy) - r20(P.TLT)}
    if I is not None:  # theme's own 20d volatility vs its 50d average replaces VIX
        rv = np.log(I).diff().rolling(20).std(); c["vix"] = -(rv / rv.rolling(50).mean() - 1)
    return pd.DataFrame({k: v.rolling(252, min_periods=200).rank(pct=True) * 100 for k, v in c.items()})


def fg_model(Z):
    return FG_COEF["c"] + sum(FG_COEF[k] * Z[k] for k in Z.columns)


def cnn_history(sess):
    try:
        r = sess.get(CNN_URL, timeout=30)
        d = r.json()
        s = pd.Series({pd.Timestamp(k): float(v) for k, v in d.items() if v is not None}).sort_index()
        # The history file keeps the first value it saw for a date (can be an intraday snapshot); CNN's current
        # close-of-day score lives in latest.json -> us.score for us.asof, so that one wins.
        try:
            us = sess.get(CNN_URL.replace("us_feargreed.json", "latest.json"), timeout=30).json().get("us") or {}
            if us.get("score") is not None and us.get("asof"):
                s.loc[pd.Timestamp(us["asof"])] = float(us["score"]); s = s.sort_index()
                s.attrs["latest"] = us
        except Exception as e:
            log("CNN latest unavailable:", e)
        log("CNN F&G", len(s), s.index.max().date(), s.iloc[-1]); return s
    except Exception as e:
        log("CNN F&G unavailable:", e); return pd.Series(dtype=float)


def stage(v):
    for hi, nm, act in STAGES:
        if v < hi:
            return nm, act
    return STAGES[-1][1:]


def rnd(x, n=1):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), n)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="out"); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    y = Yahoo()
    syms = MARKET + sorted({t for b in BASKETS for t in b["members"]})
    px = {}
    for s in syms:
        px[s] = y.chart(s); log(s, len(px[s]), px[s].index.max().date() if len(px[s]) else None)
        time.sleep(0.3)
    if len(px["SPY"]) < 2000:
        sys.exit("SPY history missing — abort")
    days = px["SPY"].index
    P = pd.DataFrame({s: v.reindex(days) for s, v in px.items()})
    F = {}
    for sid in FRED:
        f = fred(y.s, sid); log("FRED", sid, len(f), f.index.max().date() if len(f) else None)
        if len(f) < 500:
            sys.exit(f"FRED {sid} missing — abort")
        F[sid] = f
    # FRED forward-filled onto trading days; all components are lagged 2 trading days below (as in the backtest)
    def onto(f):
        return f.reindex(days.union(f.index)).ffill().reindex(days)
    FR = pd.DataFrame({k: onto(v) for k, v in F.items()})
    netliq = FR.WALCL / 1000 - FR.RRPONTSYD - FR.WTREGEN / 1000
    raw = {
        "vix": P["^VIX"].ffill(), "vixterm": (P["^VIX"] / P["^VIX3M"]).ffill(),
        "spyhigh": (P.SPY / P.SPY.rolling(252, min_periods=20).max() - 1) * 100,
        "ffr2y": (FR.DGS2 - FR.DFF) * 100, "y2chg": (FR.DGS2 - FR.DGS2.shift(60)) * 100,
        "realchg": (FR.DFII10 - FR.DFII10.shift(60)) * 100,
        "dxychg": (P["DX-Y.NYB"].ffill() / P["DX-Y.NYB"].ffill().shift(60) - 1) * 100,
        "liqchg": (netliq / netliq.shift(60) - 1) * 100,
    }
    LAG = 2
    raw = {k: v.shift(LAG) for k, v in raw.items()}
    greed = {"vix": -raw["vix"], "vixterm": -raw["vixterm"], "spyhigh": raw["spyhigh"], "ffr2y": raw["ffr2y"],
             "y2chg": raw["y2chg"], "realchg": raw["realchg"], "dxychg": raw["dxychg"], "liqchg": -raw["liqchg"]}
    G = pd.DataFrame({k: pr(v) for k, v in greed.items()})
    common = pr(G.mean(axis=1))
    # Display-only breakdown: market mood (true fear/greed) vs macro headwind. Not used in the score.
    sent = pr(G[["vix", "vixterm", "spyhigh"]].mean(axis=1))
    macro = pr(G[["ffr2y", "y2chg", "realchg", "dxychg", "liqchg"]].mean(axis=1))
    R = P.pct_change(fill_method=None)
    scores = {"ALL": common}; idx = {}; wts = {}
    for b in BASKETS:
        rr = R[b["members"]].clip(-0.6, 1.5)
        idx[b["id"]] = (1 + rr.mean(axis=1, skipna=True).fillna(0)).cumprod()
        scores[b["id"]], wts[b["id"]] = theme_score(G, idx[b["id"]])
    S = pd.DataFrame(scores)
    # Fear & greed gauge (display): overall = CNN's published index (model value on days CNN hasn't published);
    # theme = that anchor + (theme model - market model), with momentum/strength/breadth/volatility from the theme itself.
    stocks = sorted({t for b in BASKETS for t in b["members"]} - {"URA"})
    FGZ = fg_components(P, stocks); mkt_fg = fg_model(FGZ)
    cnn_raw = cnn_history(y.s); cnn_latest = cnn_raw.attrs.get("latest") or {}
    cnn = cnn_raw.reindex(days)
    anchor = cnn.fillna(mkt_fg)
    FG = {"ALL": anchor}
    for b in BASKETS:
        mem = [t for t in b["members"] if t != "URA"]
        FG[b["id"]] = (anchor + fg_model(fg_components(P, mem, idx[b["id"]])) - mkt_fg).clip(0, 100)
    FG = pd.DataFrame(FG)
    last = S.dropna().index.max()
    RK = S  # rank score (3y percentile of the weighted macro mean) — kept for reference
    S = pd.DataFrame({"ALL": calibrate(RK.ALL, P.SPY), **{b["id"]: calibrate(RK[b["id"]], idx[b["id"]]) for b in BASKETS}})
    log("calibrated", S.loc[last].round(1).to_dict())
    log("score date", last.date(), S.loc[last].round(1).to_dict())

    # Bucket statistics (fwd 60 trading days), 2015-01 .. now, same definition as the live score
    BANDS = [(0, 25, "0~25"), (25, 40, "25~40"), (40, 55, "40~55"), (55, 65, "55~65"), (65, 100.01, "65~100")]
    FG_BANDS = [(0, 25, "0~25"), (25, 45, "25~45"), (45, 55, "45~55"), (55, 75, "55~75"), (75, 100.01, "75~100")]
    def buckets(score, level, bands=BANDS):
        f = level.shift(-60) / level - 1
        d = pd.DataFrame({"s": score, "f": f}).loc["2015":].dropna()
        out = []
        for lo, hi, lab in bands:
            x = d.f[(d.s >= lo) & (d.s < hi)] if lo else d.f[d.s < hi]
            out.append({"b": lab, "mean": rnd(x.mean() * 100), "med": rnd(x.median() * 100),
                        "hit": rnd((x > 0).mean() * 100, 0), "n": int(len(x))})
        return out
    def ret(s, n):
        s = s.dropna()
        return rnd((s.iloc[-1] / s.iloc[-1 - n] - 1) * 100, 2) if len(s) > n else None
    def ago(s, n):
        s = s.loc[:last].dropna()
        return rnd(s.iloc[-1 - n]) if len(s) > n else None

    hist_from = last - pd.Timedelta(days=400)
    H = S.loc[hist_from:last].round(1)
    HF = FG.loc[hist_from:last].round(1)
    data = {
        "meta": {"priceDate": str(last.date()), "updatedKST": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
                 "updatedTs": int(time.time()), "fredDates": {k: str(v.index.max().date()) for k, v in F.items()},
                 "statsFrom": "2015-01-02", "statsTo": str((RK.dropna().index[-61]).date()) if len(RK.dropna()) > 61 else None},
        "overall": {"score": rnd(S.ALL[last]), "d1": ago(S.ALL, 1), "w1": ago(S.ALL, 5), "m1": ago(S.ALL, 21),
                    "stage": stage(S.ALL[last])[0], "action": stage(S.ALL[last])[1], "rank": rnd(RK.ALL[last]),
                    "sent": rnd(sent[last]), "macro": rnd(macro[last]),
                    "fg": rnd(FG.ALL[last]), "fgStage": fg_stage(FG.ALL[last]), "fgStats": buckets(FG.ALL, P.SPY, FG_BANDS),
                    "fgD1": ago(FG.ALL, 1), "fgW1": ago(FG.ALL, 5), "fgM1": ago(FG.ALL, 21),
                    "fgComp": {k: rnd(FGZ[k].loc[:last].dropna().iloc[-1], 0) for k in FGZ.columns},
                    "fgSrc": "CNN" if pd.notna(cnn.get(last)) else "model", "fgModel": rnd(mkt_fg[last]),
                    **({"fgD1": rnd(cl.get("prev")), "fgW1": rnd(cl.get("week")), "fgM1": rnd(cl.get("month"))}
                       if (cl := cnn_latest) and cl.get("asof") == last.strftime("%Y%m%d") else {}),
                    "stats": buckets(S.ALL, P.SPY), "statsLabel": "S&P500(SPY)",
                    "spy": {"px": rnd(P.SPY.dropna().iloc[-1], 2), "r1": ret(P.SPY, 1), "r5": ret(P.SPY, 5), "r20": ret(P.SPY, 20)}},
        "baskets": [], "components": [],
        "hist": {"d": [str(d.date()) for d in H.index], **{k: [rnd(v) for v in H[k]] for k in S.columns},
                 **{"FG_" + k: [rnd(v) for v in HF[k]] for k in FG.columns}},
    }
    for b in BASKETS:
        k = b["id"]; s = S[k]
        mem = []
        for t in b["members"]:
            p = P[t].dropna()
            if p.empty:
                continue
            mem.append({"t": t, "n": NAMES.get(t, t), "px": rnd(p.iloc[-1], 2), "d": str(p.index[-1].date()),
                        "r1": ret(p, 1), "r5": ret(p, 5), "r20": ret(p, 20), "r60": ret(p, 60), "r250": ret(p, 250)})
        data["baskets"].append({"id": k, "name": b["name"], "en": b["en"], "badge": b.get("badge"), "score": rnd(s[last]),
                                "d1": ago(s, 1), "w1": ago(s, 5), "m1": ago(s, 21),
                                "stage": stage(s[last])[0], "action": stage(s[last])[1], "rank": rnd(RK[k][last]),
                                "r1": ret(idx[k], 1), "r5": ret(idx[k], 5), "r20": ret(idx[k], 20), "r60": ret(idx[k], 60),
                                "dd": rnd((idx[k].loc[:last].iloc[-1] / idx[k].loc[:last].iloc[-252:].max() - 1) * 100),
                                "stats": buckets(s, idx[k]), "members": mem,
                                "fg": rnd(FG[k][last]), "fgStage": fg_stage(FG[k][last]), "fgStats": buckets(FG[k], idx[k], FG_BANDS),
                                "weights": {c: rnd(v * 100, 0) for c, v in wts[k].loc[:last].dropna().iloc[-1].items()}})
    units = {"vix": "", "vixterm": "", "spyhigh": "%", "ffr2y": "bp", "y2chg": "bp", "realchg": "bp", "dxychg": "%", "liqchg": "%"}
    for cid, nm, note, dirn in COMPONENTS:
        v = raw[cid].loc[:last].dropna()
        data["components"].append({"id": cid, "name": nm, "note": note, "dir": dirn, "unit": units[cid],
                                   "value": rnd(v.iloc[-1], 2), "prev20": rnd(v.iloc[-21], 2) if len(v) > 21 else None,
                                   "pctl": rnd(G[cid].loc[:last].dropna().iloc[-1], 0)})
    data["levels"] = {"netliqBn": rnd(netliq.dropna().iloc[-1], 0), "dgs2": rnd(FR.DGS2.dropna().iloc[-1], 2),
                      "dff": rnd(FR.DFF.dropna().iloc[-1], 2), "dfii10": rnd(FR.DFII10.dropna().iloc[-1], 2),
                      "dxy": rnd(P["DX-Y.NYB"].dropna().iloc[-1], 2), "vix": rnd(P["^VIX"].dropna().iloc[-1], 2),
                      "vix3m": rnd(P["^VIX3M"].dropna().iloc[-1], 2)}
    # Shadow model (2026-12-20, parallel run): logged for the weekly check, not shown on the page.
    try:
        import shadow_model as SM
        sidx = {"ALL": P.SPY, **{b["id"]: idx[b["id"]] for b in BASKETS}}
        smem = {b["id"]: P[b["members"]].notna().sum(axis=1) for b in BASKETS}
        SH = SM.run(G, P, FR, sidx, smem, pr).loc[:last]
        sl = SH.index.max(); HS = SH.loc[hist_from:sl].round(1)
        data["shadow"] = {"model": SM.MODEL, "date": str(sl.date()), "horizon": SM.H,
                          "themes": {k: {"p": rnd(SH[k][sl]), "stage": SM.stage(SH[k][sl])} for k in SH.columns},
                          "hist": {"d": [str(d.date()) for d in HS.index], **{k: [rnd(v) for v in HS[k]] for k in HS.columns}}}
        log("shadow", sl.date(), SH.loc[sl].round(1).to_dict())
    except Exception as e:
        log("shadow model failed (page unaffected):", repr(e))
    with open(os.path.join(a.out, "data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    log("wrote", os.path.join(a.out, "data.json"))


if __name__ == "__main__":
    main()
