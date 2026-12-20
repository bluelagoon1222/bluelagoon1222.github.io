# One-off backtest data collector (temp branch) for the 2026-12 Theme Thermometer signal overhaul.
# Yahoo daily OHLCV (adj close) since 2009 + FRED series -> branch thermo-bt-data.
import time, csv, os, datetime as dt
from curl_cffi import requests as creq
S = creq.Session(impersonate="chrome")
TICKERS = """AAPL ACHR AFRM AMC AMD AMPX AMZN ANET ARKG ARKK ASTS AVGO BABA BB BBAI BEAM BIDU BILI BTC-USD BWXT BYND CCJ CIEN CL=F CLOV CLSK COHR COIN CRSP DELL DX-Y.NYB EDIT ENPH ENVX EOSE ETH-USD FCEL FLNC FXI GLD GME GOOGL HG=F HOOD HPE HUT HYG ICLN IEF IONQ IWM JD JOBY KOSS KWEB LCID LEU LI LIT LITE LQD MARA MCHI META MRVL MSFT MSTR MU MVST NIO NNE NOK NTES NTLA NVDA OKLO OPEN PDD PLTR PLUG QBTS QQQ QS QUBT RGTI RIOT RIVN RKLB RSP SHY SLDP SMCI SMH SMR SNDL SOFI SOUN SOXX SPCE SPY STEM TAN TCOM TLRY TLT TSLA TSM UEC UPST URA VRT WKHS XBI XLE XLF XLK XLU XPEV YUMC ^IRX ^TNX ^VIX ^VIX3M""".split()
os.makedirs("out", exist_ok=True)
p1 = int(dt.datetime(2009,1,1).timestamp()); p2 = int(time.time())+86400
w = csv.writer(open("out/prices.csv","w",newline="")); w.writerow(["sym","date","open","high","low","close","adj","vol"])
for t in TICKERS:
    for a in range(4):
        try:
            r = S.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}", params={"period1":p1,"period2":p2,"interval":"1d","includeAdjustedClose":"true"}, timeout=40)
            res = r.json()["chart"]["result"][0]; ts=res.get("timestamp") or []
            q=res["indicators"]["quote"][0]; adj=(res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
            off=res["meta"].get("gmtoffset") or 0; n=0
            for i,x in enumerate(ts):
                if q["close"][i] is None or adj[i] is None: continue
                d=dt.datetime.utcfromtimestamp(x+off).date()
                w.writerow([t,d,q["open"][i],q["high"][i],q["low"][i],q["close"][i],adj[i],q["volume"][i] or 0]); n+=1
            print(t,n,flush=True); break
        except Exception as e:
            print(t,"ERR",repr(e)[:200],flush=True); time.sleep(3)
    time.sleep(0.3)
FRED="DGS2 DFF DFII10 WALCL RRPONTSYD WTREGEN DGS10 DGS3MO T10YIE BAMLH0A0HYM2 BAMLC0A0CM NFCI STLFSI4 ICSA".split()
for s in FRED:
    for a in range(4):
        try:
            r = S.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id":s}, timeout=60)
            if r.status_code==200 and "," in r.text[:200]:
                open(f"out/fred_{s}.csv","w").write(r.text); print("FRED",s,len(r.text.splitlines()),flush=True); break
            print("FRED",s,"http",r.status_code)
        except Exception as e: print("FRED",s,"ERR",repr(e)[:200])
        time.sleep(3)
