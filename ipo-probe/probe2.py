import urllib.request, urllib.parse, re, json, os, html, time, ssl
os.makedirs('probe2', exist_ok=True)
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}
ctx=ssl.create_default_context(); ctx.set_ciphers('DEFAULT:@SECLEVEL=0')
try: ctx.minimum_version=ssl.TLSVersion.TLSv1
except Exception: pass
def get(u, enc=None, data=None, ref=None):
    h=dict(UA)
    if ref: h['Referer']=ref
    if data is not None: data=urllib.parse.urlencode(data).encode(); h['Content-Type']='application/x-www-form-urlencoded; charset=UTF-8'; h['X-Requested-With']='XMLHttpRequest'
    r=urllib.request.urlopen(urllib.request.Request(u, data=data, headers=h), timeout=40, context=ctx)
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
res={}
def save(k,s,raw=False):
    open(f'probe2/{k}.txt','w').write((s if raw else text(s))[:80000])
# 38
raw38={}
for k,u in {'38_schedule':'https://www.38.co.kr/html/fund/index.htm?o=k','38_demand':'https://www.38.co.kr/html/fund/index.htm?o=r1','38_newlist':'https://www.38.co.kr/html/fund/index.htm?o=nw','38_newlist_p25':'https://www.38.co.kr/html/fund/index.htm?o=nw&page=25'}.items():
    for uu in (u, u.replace('https://','http://')):
        try:
            st,s=get(uu,'cp949'); raw38[k]=s; res[k]={'status':st,'len':len(s),'url':uu}; save(k,s); break
        except Exception as e: res[k]={'err':repr(e)}
    time.sleep(2)
nos=[]
for k in ('38_schedule','38_newlist','38_newlist_p25'):
    nos+=re.findall(r'o=v&no=(\d+)', raw38.get(k,''))[:2]
res['38_nos']=nos
for n in nos:
    try:
        u=res['38_schedule'].get('url','https://www.38.co.kr/').split('/html')[0]+f'/html/fund/?o=v&no={n}&l='
        st,d=get(u,'cp949'); save(f'38_detail_{n}',d)
    except Exception as e: res[f'38_detail_{n}']=repr(e)
    time.sleep(2)
# KIND
B='https://kind.krx.co.kr'
try:
    st,m=get(B+'/listinvstg/pubofrprogcom.do?method=searchPubofrProgComMain')
    links=sorted(set(re.findall(r'/listinvstg/[a-zA-Z]+\.do\?method=\w+', m)))
    res['kind_links']=links
    for l in links:
        try:
            st,p=get(B+l); time.sleep(1)
            subs=sorted(set(re.findall(r'method=(\w+Sub)\b', p)))
            forms=re.findall(r'<input[^>]+name="(\w+)"[^>]*value="([^"]*)"', p)
            key=l.split('/')[-1].replace('.do?method=','_')
            res[key]={'subs':subs,'n_inputs':len(forms)}
            save(key+'_main', p, raw=True)
            for sname in subs[:2]:
                data={k:v for k,v in forms}; data.update({'method':sname,'currentPageSize':'100','pageIndex':'1'})
                try:
                    st,q=get(B+l.split('?')[0], data=data, ref=B+l); save(key+'__'+sname, q); res[key][sname]=len(q)
                except Exception as e: res[key][sname]=repr(e)
                time.sleep(1)
        except Exception as e: res[l]=repr(e)
except Exception as e: res['kind']=repr(e)
json.dump(res,open('probe2/summary.json','w'),ensure_ascii=False,indent=1)
