# One-off backtest data collector (temp branch). Yahoo daily adj close since 2010 + FRED series.
import time, csv, sys, os, io, datetime as dt
from curl_cffi import requests as creq
S = creq.Session(impersonate="chrome")
TICKERS = """CEG VST NRG GEV ETN PWR TLN EME CCJ URA LEU UEC BWXT DHI LEN PHM TOL NVR ITB XHB KRE ZION WAL CLSK HUT IBIT
CRWD PANW ZS FTNT NET S OKTA NOW CRM SNOW DDOG MDB LMT RTX NOC GD LHX GDX GDXJ NEM AEM LLY NVO VKTX XLRE O AMT
KWEB BABA PDD JD BIDU ISRG TER SYM BOTZ LUNR RDW PL AMAT LRCX KLAC ASML XLV XLY XLP XLI XLE XME
^GSPC SPY""".split()
os.makedirs("out", exist_ok=True)
p1 = int(dt.datetime(2009,1,1).timestamp()); p2 = int(time.time())+86400
w = csv.writer(open("out/prices.csv","w",newline="")); w.writerow(["sym","date","close","adj","vol"])
for t in TICKERS:
    ok=False
    for a in range(3):
        try:
            r = S.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}", params={"period1":p1,"period2":p2,"interval":"1d","includeAdjustedClose":"true"}, timeout=40)
            res = r.json()["chart"]["result"][0]; ts=res.get("timestamp") or []
            q=res["indicators"]["quote"][0]; adj=(res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
            n=0
            for i,x in enumerate(ts):
                if q["close"][i] is None or adj[i] is None: continue
                d=dt.datetime.utcfromtimestamp(x+ (res["meta"].get("gmtoffset") or 0)).date()
                w.writerow([t,d,q["close"][i],adj[i],q["volume"][i] or 0]); n+=1
            print(t,n,flush=True); ok=True; break
        except Exception as e:
            print(t,"ERR",repr(e)[:200],flush=True); time.sleep(3)
    time.sleep(0.4)
FRED="CPILFESL PPIFIS PPIACO PCEPILFE T10YIE DGS1 DGS5 DGS30 MORTGAGE30US FEDFUNDS DGS10 DGS2 DGS3MO T10Y2Y T10Y3M DFII10 T5YIE BAMLH0A0HYM2 BAMLC0A0CM WALCL RRPONTSYD WTREGEN NFCI ANFCI DFF SOFR M2SL ICSA UNRATE CPIAUCSL STLFSI4 VIXCLS DTWEXBGS".split()
for s in FRED:
    for a in range(3):
        try:
            r = S.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id":s}, timeout=60)
            if r.status_code==200 and "," in r.text[:200]:
                open(f"out/fred_{s}.csv","w").write(r.text); print("FRED",s,len(r.text.splitlines()),flush=True); break
            print("FRED",s,"http",r.status_code)
        except Exception as e: print("FRED",s,"ERR",repr(e)[:200])
        time.sleep(3)
