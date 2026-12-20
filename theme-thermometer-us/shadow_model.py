"""Shadow timing model (candidate "GB-2026-12-20") — computed daily, logged, NOT shown on the page.

Why: the 2026-12-20 backtest (2019-2026, out of sample) found this model beats the live timing score
(60-trading-day AUC 0.58 -> 0.65; sell/caution calls right 57% -> 82%). The user chose to run it in parallel
for 8 weeks (until ~2027-02-14) before deciding whether it replaces the live gauge.

What it outputs: P(basket higher 60 trading days later), in %.
  1. Pooled classifier: gradient-boosted trees on 13 market features, trained on all 9 baskets together
     (8 component percentiles + their re-percentiled mean, S&P500 vs 200-day average, HYG-IEF 20d,
     10y-2y curve, VIX level, VIX 20d change). Theme-specific price features were tested and added nothing.
  2. Walk-forward: for each calendar year Y the model is fitted only on days whose 60-day outcome was known
     by 62 trading days before Jan 1 of Y, then used for every day of Y.
  3. Per-theme calibration: isotonic map from the pooled probability to that theme's past outcomes
     (same walk-forward rule), blended 50/50 with the pooled probability.
  4. 10-trading-day average (backtest: same accuracy, weekly swings 5.6pp -> 2.9pp).
Stages on the probability: >=70 매수 적기, 60-70 매수 우위, 45-60 중립, 35-45 경계, <35 매도 신호.
"""
import numpy as np, pandas as pd

MODEL = "GB-2026-12-20"
H = 60
STAGES = [(70, "매수 적기"), (60, "매수 우위"), (45, "중립"), (35, "경계"), (-1, "매도 신호")]


def stage(p):
    for lo, nm in STAGES:
        if p >= lo:
            return nm
    return STAGES[-1][1]


def _pct3(x):
    return x.rolling(756, min_periods=252).rank(pct=True)


def features(G, P, FR, pr):
    """Market features, identical to the backtest (feat.py)."""
    f = pd.DataFrame(index=G.index)
    for k in G:
        f["g_" + k] = G[k] / 100
    f["g_mean"] = pr(G.mean(axis=1)) / 100
    spy = P.SPY.ffill()
    f["spy_ma200"] = _pct3(np.log(spy / spy.rolling(200).mean()))
    f["credit20"] = _pct3(P.HYG.ffill().pct_change(20, fill_method=None) - P.IEF.ffill().pct_change(20, fill_method=None))
    f["curve"] = _pct3((FR.DGS10 - FR.DGS2).shift(2))
    f["vix_lvl"] = _pct3(P["^VIX"].ffill())
    f["vix_chg20"] = _pct3(np.log(P["^VIX"].ffill()).diff(20))
    return f


def run(G, P, FR, idx, members, pr, first_year=2016):
    """idx: dict theme -> index level (ALL = SPY). members: dict theme -> member count series (ALL excluded).
    Returns DataFrame date x theme of P(up in 60d) in % (10-day mean), from first_year+3 on."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.isotonic import IsotonicRegression
    X = features(G, P, FR, pr)
    cols = list(X.columns)
    themes = list(idx)
    rows = []
    for t in themes:
        I = idx[t].ffill(); f = I.shift(-H) / I - 1
        d = X.copy(); d["y"] = (f > 0).astype(float).where(f.notna()); d["theme"] = t
        d["nmem"] = 99 if t == "ALL" else members[t]
        rows.append(d.loc["2012":])
    D = pd.concat(rows).rename_axis("date").reset_index()
    D = D[D.nmem >= 3].dropna(subset=cols)
    last_year = int(D.date.max().year)
    preds = []
    for yv in range(first_year, last_year + 1):
        t0 = pd.Timestamp(f"{yv}-01-01"); cut = t0 - pd.tseries.offsets.BDay(H + 2)
        tr = D[(D.date < cut) & D.y.notna()]
        te = D[(D.date >= t0) & (D.date < pd.Timestamp(f"{yv + 1}-01-01"))]
        if te.empty or len(tr) < 1000:
            continue
        m = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.04, max_iter=150, min_samples_leaf=400,
                                           l2_regularization=1.0, early_stopping=False, random_state=0)
        m.fit(tr[cols].values, tr.y.values)
        te = te[["date", "theme"]].copy(); te["p"] = m.predict_proba(D.loc[te.index, cols].values)[:, 1]
        preds.append(te)
    PM = pd.concat(preds).pivot(index="date", columns="theme", values="p")
    out = {}
    for t in themes:
        if t not in PM:
            continue
        p = PM[t].dropna(); I = idx[t].ffill(); f = (I.shift(-H) / I - 1).reindex(p.index)
        y = (f > 0).astype(float).where(f.notna())
        res = []
        for yv in range(first_year + 3, last_year + 1):
            t0 = pd.Timestamp(f"{yv}-01-01"); cut = t0 - pd.tseries.offsets.BDay(H + 2)
            tr = pd.DataFrame({"p": p, "y": y}).loc[:cut].dropna()
            te = p.loc[t0:f"{yv}-12-31"]
            if len(tr) < 250 or te.empty:
                continue
            ir = IsotonicRegression(out_of_bounds="clip", y_min=0.02, y_max=0.98).fit(tr.p.values, tr.y.values)
            res.append(pd.Series(0.5 * ir.predict(te.values) + 0.5 * te.values, te.index))
        if res:
            out[t] = pd.concat(res).rolling(10, min_periods=1).mean() * 100
    return pd.DataFrame(out)
