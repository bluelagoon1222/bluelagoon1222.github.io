"""US Theme Thermometer — weekly signal check (does the gauge actually work out of sample?).

Usage: python weekly_check.py --data data.json --log <log_dir>
Reads   : data.json (today's page data; its hist = daily scores rebuilt walk-forward for ~400 days),
          <log_dir>/signals.csv (signals as actually published each day, from log_snapshot.py),
          Yahoo daily prices for every basket member + SPY (same basket index as fetch_thermo.py).
Writes  : <log_dir>/reports/<date>.json  (full numbers, read by the weekly Claude review)
          <log_dir>/scorecard.csv        (one row per theme per week: last week's signal vs realized return)
          <log_dir>/hist_snapshots/<date>.json (this week's hist, to detect restated past values next week)
Nothing here changes the live score. Two samples are kept apart:
  backfill = the page's hist (walk-forward rebuild; not what was shown on those days, but uses only past data)
  live     = signals.csv (exactly what was shown). Live 60-day outcomes exist only ~3 months after logging starts.
"""
import argparse, csv, glob, json, math, os, sys, datetime as dt
import numpy as np, pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_thermo import BASKETS, Yahoo, log  # noqa: E402

THEMES = ["ALL"] + [b["id"] for b in BASKETS]
H = [5, 20, 60]
STG = [(25, "매수 적기"), (40, "매수 우위"), (55, "중립"), (65, "경계"), (101, "매도 신호")]
# Shadow model (shadow_model.py) publishes P(up) in %; it is evaluated as score = 100 - P so the same code applies.
# Its stages on P: >=70 / 60-70 / 45-60 / 35-45 / <35  ->  on 100 - P: <30 / 30-40 / 40-55 / 55-65 / >=65.
SH_STG = [(30, "매수 적기"), (40, "매수 우위"), (55, "중립"), (65, "경계"), (101, "매도 신호")]
FGS = [(25, "극단적 공포"), (45, "공포"), (55, "중립"), (75, "탐욕"), (101, "극단적 탐욕")]


def stage(v, bands):
    for hi, nm in bands:
        if v < hi:
            return nm
    return bands[-1][1]


def r(x, n=2):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), n)


def spearman(a, b):
    m = a.notna() & b.notna()
    return a[m].rank().corr(b[m].rank()) if m.sum() >= 20 else np.nan


def prices(start):
    y = Yahoo(); px = {}
    syms = ["SPY"] + sorted({t for b in BASKETS for t in b["members"]})
    for s in syms:
        px[s] = y.chart(s, start=start)
        log(s, len(px[s]))
    days = px["SPY"].index
    P = pd.DataFrame({s: v.reindex(days) for s, v in px.items()})
    R = P.pct_change(fill_method=None)
    idx = {"ALL": P.SPY.ffill()}
    for b in BASKETS:
        rr = R[b["members"]].clip(-0.6, 1.5)
        idx[b["id"]] = (1 + rr.mean(axis=1, skipna=True).fillna(0)).cumprod()
    return pd.DataFrame(idx)


def fwd(I, h):
    return I.shift(-h) / I - 1


def evaluate(S, FG, I, label, stg=STG):
    """S, FG: score frames (date x theme) on trading days; I: index levels. Forward returns from the signal day's close."""
    out = {"sample": label, "from": str(S.index.min().date()), "to": str(S.index.max().date()), "themes": {}, "cross": {}}
    spy = I["ALL"]
    for h in H:
        F = fwd(I, h).reindex(S.index); X = F.sub(fwd(I[["ALL"]], h).reindex(S.index)["ALL"], axis=0)
        # cross-sectional: each day, 3 lowest-score themes minus 3 highest (8 themes, ALL excluded)
        th = [t for t in THEMES if t != "ALL"]; spreads = []
        for d in S.index:
            s = S.loc[d, th].dropna(); f = F.loc[d, th]
            if len(s) < 6 or f[s.index].isna().any():
                continue
            o = s.sort_values().index
            spreads.append(f[o[:3]].mean() - f[o[-3:]].mean())
        sp = pd.Series(spreads, dtype=float)
        out["cross"][f"{h}d"] = {"n_days": int(len(sp)), "low3_minus_high3_pct": r(sp.mean() * 100),
                                 "share_positive": r((sp > 0).mean() * 100, 0) if len(sp) else None}
    for t in THEMES:
        res = {}
        for h in H:
            f = fwd(I[t], h).reindex(S.index); x = f - fwd(spy, h).reindex(S.index)
            d = pd.DataFrame({"s": S[t], "fg": FG[t], "f": f, "x": x}).dropna(subset=["s", "f"])
            if d.empty:
                res[f"{h}d"] = {"n": 0}; continue
            d["stg"] = d.s.map(lambda v: stage(v, stg)); d["fgst"] = d.fg.map(lambda v: stage(v, FGS) if pd.notna(v) else None)
            by = {}
            for nm in [b for _, b in stg]:
                z = d[d.stg == nm]
                if len(z):
                    by[nm] = {"n": int(len(z)), "mean": r(z.f.mean() * 100), "hit": r((z.f > 0).mean() * 100, 0),
                              "excess": r(z.x.mean() * 100) if t != "ALL" else None}
            byfg = {}
            for nm in [b for _, b in FGS]:
                z = d[d.fgst == nm]
                if len(z):
                    byfg[nm] = {"n": int(len(z)), "mean": r(z.f.mean() * 100), "hit": r((z.f > 0).mean() * 100, 0)}
            e = {"n": int(len(d)), "base_hit": r((d.f > 0).mean() * 100, 0), "base_mean": r(d.f.mean() * 100),
                 "ic_timing": r(spearman(d.s, d.f), 3), "ic_fg": r(spearman(d.fg, d.f), 3), "by_stage": by, "by_fg": byfg}
            if h == 60:  # the gauge claims P(up in 60d) = 100 - score: check that claim directly
                p = (100 - d.s) / 100; y = (d.f > 0).astype(float)
                e["calib"] = {"pred_hit": r(p.mean() * 100, 0), "real_hit": r(y.mean() * 100, 0),
                              "brier": r(((p - y) ** 2).mean(), 3), "brier_coinflip": 0.25,
                              "brier_base": r(((y.mean() - y) ** 2).mean(), 3)}
            res[f"{h}d"] = e
        out["themes"][t] = res
    return out


def scorecard(LS, S, FG, I, start, end, stg, cp):
    """Week card: signal at `start` close (live log if present, else backfill) vs return to `end`. Appends to cp."""
    src = "live" if LS is not None and start in LS.index else "backfill"
    sig = (LS if src == "live" else S)
    card = []
    for t in THEMES:
        if start not in sig.index or pd.isna(sig.loc[start, t]):
            continue
        s0 = sig.loc[start, t]; ret = I[t][end] / I[t][start] - 1; ex = ret - (I["ALL"][end] / I["ALL"][start] - 1)
        side = "buy" if s0 < 40 else "sell" if s0 >= 55 else "neutral"
        ok = None if side == "neutral" else bool(ret > 0 if side == "buy" else ret < 0)
        card.append({"week_start": str(start.date()), "week_end": str(end.date()), "theme": t, "signal_src": src,
                     "score": r(s0, 1), "stage": stage(s0, stg), "fg": r(FG.loc[start, t], 1) if start in FG.index else None,
                     "ret_pct": r(ret * 100), "excess_pct": r(ex * 100) if t != "ALL" else None,
                     "side": side, "dir_ok": ok})
    old = pd.read_csv(cp) if os.path.exists(cp) else pd.DataFrame()
    if not old.empty:
        old = old[(old.week_end != str(end.date())) & (old.week_start != str(start.date()))]  # a mid-week rerun is replaced
    pd.concat([old, pd.DataFrame(card)], ignore_index=True).to_csv(cp, index=False)
    sc = pd.read_csv(cp)
    dec = sc[sc.side != "neutral"]
    cum = {"weeks": int(sc.week_end.nunique()), "directional_calls": int(len(dec)),
           "dir_hit_pct": r(dec.dir_ok.astype(str).eq("True").mean() * 100, 0) if len(dec) else None,
           "by_side": {k: {"n": int(len(g)), "hit_pct": r(g.dir_ok.astype(str).eq("True").mean() * 100, 0)}
                       for k, g in dec.groupby("side")}}
    return card, cum


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--log", required=True)
    a = ap.parse_args()
    D = json.load(open(a.data, encoding="utf-8"))
    hd = pd.to_datetime(D["hist"]["d"])
    S = pd.DataFrame({t: D["hist"][t] for t in THEMES}, index=hd, dtype=float)
    FG = pd.DataFrame({t: D["hist"]["FG_" + t] for t in THEMES}, index=hd, dtype=float)
    I = prices(dt.datetime(int(hd.min().year) - 1, 1, 1))
    last_px = I.dropna(how="all").index.max()
    asof = D["meta"]["priceDate"]
    rep = {"asof": asof, "price_last": str(last_px.date()), "generated_utc": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
           "current": {t: {"score": r(S[t].iloc[-1], 1), "stage": stage(S[t].iloc[-1], STG),
                           "fg": r(FG[t].iloc[-1], 1), "fg_stage": stage(FG[t].iloc[-1], FGS)} for t in THEMES}}
    rep["backfill"] = evaluate(S, FG, I, "backfill (walk-forward rebuild)")

    # live log
    lp = os.path.join(a.log, "signals.csv")
    if os.path.exists(lp):
        L = pd.read_csv(lp, parse_dates=["date"])
        LS = L.pivot_table(index="date", columns="theme", values="score").reindex(columns=THEMES)
        LF = L.pivot_table(index="date", columns="theme", values="fg").reindex(columns=THEMES)
        rep["live_days"] = int(len(LS)); rep["live_from"] = str(LS.index.min().date())
        rep["live_models"] = sorted(L.model.unique().tolist())
        rep["live"] = evaluate(LS, LF, I, "live (as published)") if len(LS) >= 1 else None
    else:
        LS = None; rep["live_days"] = 0

    # last week scorecard: signal at the last close of the previous week -> return to the last close of this week
    wk = pd.Series(I.index, index=I.index).loc[:last_px]
    week_end = wk.groupby(wk.index.to_period("W-FRI")).max()
    end = week_end.iloc[-1]; start = week_end.iloc[-2]
    rep["week"], rep["scorecard_cum"] = scorecard(LS, S, FG, I, start, end, STG, os.path.join(a.log, "scorecard.csv"))

    # shadow model (parallel run since 2026-12-20; not shown on the page)
    sh = D.get("shadow")
    SS = LSS = None
    if sh:
        SS = 100 - pd.DataFrame({t: sh["hist"][t] for t in THEMES if t in sh["hist"]}, index=pd.to_datetime(sh["hist"]["d"]),
                                dtype=float).reindex(columns=THEMES)
        rep["shadow_model"] = sh["model"]
        rep["shadow_current"] = {t: v for t, v in sh["themes"].items()}
        rep["shadow_backfill"] = evaluate(SS, FG.reindex(SS.index), I, "shadow backfill (walk-forward, score = 100 - P)", SH_STG)
    sp = os.path.join(a.log, "signals_shadow.csv")
    if os.path.exists(sp):
        L2 = pd.read_csv(sp, parse_dates=["date"])
        LSS = 100 - L2.pivot_table(index="date", columns="theme", values="p").reindex(columns=THEMES)
        rep["shadow_live_days"] = int(len(LSS)); rep["shadow_live_from"] = str(LSS.index.min().date())
        rep["shadow_live"] = evaluate(LSS, FG.reindex(LSS.index), I, "shadow live (as logged, score = 100 - P)", SH_STG)
    if SS is not None:
        rep["week_shadow"], rep["scorecard_shadow_cum"] = scorecard(LSS, SS, FG, I, start, end, SH_STG,
                                                                    os.path.join(a.log, "scorecard_shadow.csv"))

    # restatement check vs last week's hist snapshot
    os.makedirs(os.path.join(a.log, "hist_snapshots"), exist_ok=True)
    prev = sorted(glob.glob(os.path.join(a.log, "hist_snapshots", "*.json")))
    prev = [p for p in prev if os.path.basename(p) != f"{asof}.json"]
    if prev:
        P0 = json.load(open(prev[-1], encoding="utf-8"))
        S0 = pd.DataFrame({t: P0[t] for t in THEMES if t in P0}, index=pd.to_datetime(P0["d"]), dtype=float)
        common = S0.index.intersection(S.index)
        diff = (S.loc[common, S0.columns] - S0.loc[common]).abs()
        rep["restatement"] = {"vs": os.path.basename(prev[-1])[:-5], "days": int(len(common)),
                              "max_abs": r(diff.max().max(), 1), "mean_abs": r(diff.stack().mean(), 2),
                              "worst": {t: r(diff[t].max(), 1) for t in diff.columns}}
    json.dump({k: v for k, v in D["hist"].items()}, open(os.path.join(a.log, "hist_snapshots", f"{asof}.json"), "w"))

    os.makedirs(os.path.join(a.log, "reports"), exist_ok=True)
    out = os.path.join(a.log, "reports", f"{asof}.json")
    json.dump(rep, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(rep, open(os.path.join(a.log, "reports", "latest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("wrote", out)


if __name__ == "__main__":
    main()
