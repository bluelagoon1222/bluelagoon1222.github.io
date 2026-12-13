import urllib.request, re, json, os, html, time
os.makedirs('probe', exist_ok=True)
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}
def get(u, enc=None):
    r=urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30)
    b=r.read()
    for e in ([enc] if enc else [])+['utf-8','cp949']:
        try: return r.status, b.decode(e)
        except Exception: pass
    return r.status, b.decode('utf-8','ignore')
def text(s):
    s=re.sub(r'(?is)<(script|style).*?</\1>','',s)
    s=re.sub(r'(?i)<br\s*/?>',' ',s); s=re.sub(r'(?i)</t[dh]>',' | ',s); s=re.sub(r'(?i)</tr>','\n',s)
    s=re.sub(r'<[^>]+>','',s); s=html.unescape(s)
    return '\n'.join(re.sub(r'[ \t\xa0]+',' ',l).strip() for l in s.splitlines() if l.strip())
res={}; raw={}
pages={
 '38_schedule':'https://www.38.co.kr/html/fund/index.htm?o=k',
 '38_demand':'https://www.38.co.kr/html/fund/index.htm?o=r1',
 '38_newlist':'https://www.38.co.kr/html/fund/index.htm?o=nw',
 '38_newlist_p20':'https://www.38.co.kr/html/fund/index.htm?o=nw&page=20',
 'kind_pubofr':'https://kind.krx.co.kr/listinvstg/pubofrprogcom.do?method=searchPubofrProgComMain',
 'dart_home':'https://opendart.fss.or.kr/',
 'naver_sise':'https://api.finance.naver.com/siseJson.naver?symbol=005930&requestType=1&startTime=20261201&endTime=20261212&timeframe=day',
}
for k,u in pages.items():
    try:
        st,s=get(u, 'cp949' if '38.co.kr' in u else None)
        raw[k]=s
        res[k]={'status':st,'len':len(s)}
        open(f'probe/{k}.txt','w').write(text(s)[:60000])
    except Exception as e:
        res[k]={'err':repr(e)}
    time.sleep(2)
try:
    nos=re.findall(r'o=v&no=(\d+)', raw.get('38_schedule',''))[:2]+re.findall(r'o=v&no=(\d+)', raw.get('38_newlist',''))[:2]
    res['38_detail_nos']=nos
    for n in nos:
        st,d=get(f'https://www.38.co.kr/html/fund/?o=v&no={n}&l=','cp949')
        open(f'probe/38_detail_{n}.txt','w').write(text(d)[:40000]); time.sleep(2)
except Exception as e: res['38_detail']={'err':repr(e)}
json.dump(res,open('probe/summary.json','w'),ensure_ascii=False,indent=1)
print(res)
