"""Cross-check meme-us returns against independent price sources (run in Actions).

Usage: python meme-us/audit_returns.py <dir with data.json + hist/>
Sources: Nasdaq.com historical (unadjusted close, 1D..1Y) and Stooq daily CSV (split-adjusted, all
periods). Prints every ticker/period whose return differs by more than the tolerance and writes
audit.json next to data.json.
"""
import csv, io, json, os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from fetch_meme import PERIODS, sub_months, returns  # noqa: E402
from curl_cffi import requests as cr

S = cr.Session(impersonate="chrome")


def nasdaq(t):
    r = S.get(f"https://api.nasdaq.com/api/quote/{t}/historical",
              params={"assetclass": "stocks", "fromdate": (dt.date.today() - dt.timedelta(days=400)).isoformat(),
                      "todate": dt.date.today().isoformat(), "limit": 400}, timeout=15)
    rows = ((r.json().get("data") or {}).get("tradesTable") or {}).get("rows") or []
    out = []
    for x in rows:
        try:
            c = float(x["close"].replace("$", "").replace(",", ""))
            out.append((dt.datetime.strptime(x["date"], "%m/%d/%Y").date(), c, c, 0))
        except Exception:
            pass
    return sorted(out)


def stooq(t):
    r = S.get("https://stooq.com/q/d/l/", params={"s": t.lower() + ".us", "i": "d"}, timeout=15)
    out = []
    for x in csv.DictReader(io.StringIO(r.text)):
        try:
            c = float(x["Close"])
            out.append((dt.date.fromisoformat(x["Date"]), c, c, 0))
        except Exception:
            pass
    return sorted(out)


def main(d):
    for t in filter(None, os.environ.get("AUDIT_SHOW", "").split(",")):
        print(t, "nasdaq last 8:", nasdaq(t)[-8:])
        print(t, "stooq last 8:", stooq(t)[-8:])
        h = json.load(open(os.path.join(d, "hist", t + ".json")))
        d0 = dt.date.fromisoformat(h["d0"])
        print(t, "ours last 8:", [((d0 + dt.timedelta(days=x)).isoformat(), c) for x, c in zip(h["d"][-8:], h["c"][-8:])])
    data = json.load(open(os.path.join(d, "data.json")))
    res, bad = [], []
    fails = {"nasdaq": 0, "stooq": 0}
    for row in data["rows"]:
        t = row["t"]
        ours = row["r"]
        ent = {"t": t, "pd": row["pd"], "ours": ours}
        for name, fn, keys in (("nasdaq", nasdaq, ["1D", "1W", "1M", "3M", "6M", "1Y"]),
                               ("stooq", stooq, [k for k, _ in PERIODS])):
            if fails[name] >= 4:
                ent[name] = None
                continue
            try:
                rows = fn(t)
                fails[name] = 0 if rows else fails[name] + 1
            except Exception as e:
                rows = []
                fails[name] += 1
                ent[name + "_err"] = repr(e)[:120]
                print(f"{t} {name} error {e!r}"[:200], flush=True)
            rows = [r for r in rows if r[0] <= dt.date.fromisoformat(row["pd"])]
            if len(rows) < 2 or rows[-1][0].isoformat() != row["pd"]:
                ent[name] = None
                continue
            theirs = returns(rows)
            ent[name] = {k: theirs.get(k) for k in keys}
            ent[name + "_px"] = rows[-1][1]
            for k in keys:
                a, b = ours.get(k), theirs.get(k)
                if a is None or b is None:
                    continue
                tol = max(1.5, 0.03 * max(abs(a), abs(b)))
                if abs(a - b) > tol:
                    bad.append((t, name, k, a, b))
            time.sleep(0.3)
        res.append(ent)
    n_cmp = {s: sum(1 for e in res if e.get(s)) for s in ("nasdaq", "stooq")}
    print(f"compared: {n_cmp} of {len(res)} tickers")
    for t, src, k, a, b in bad:
        print(f"MISMATCH {t:6} {src:6} {k:3} ours {a:+9.2f}%  {src} {b:+9.2f}%")
    json.dump({"at": dt.datetime.utcnow().isoformat(), "compared": n_cmp,
               "mismatch": [dict(zip(("t", "src", "k", "ours", "theirs"), x)) for x in bad], "rows": res},
              open(os.path.join(d, "audit.json"), "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
