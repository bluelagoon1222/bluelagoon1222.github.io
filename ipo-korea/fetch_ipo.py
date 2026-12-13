"""공모주 CHECK (ipo-korea/) collector — v0 discovery: dumps raw pages for parser development."""
import argparse, os, re, ssl, time, json, urllib.request, urllib.parse
ap = argparse.ArgumentParser(); ap.add_argument('--out', default='out'); ap.add_argument('--cache', default='cache')
a = ap.parse_args(); os.makedirs(a.out + '/debug', exist_ok=True)
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'}
CTX = ssl.create_default_context(); CTX.set_ciphers('DEFAULT:@SECLEVEL=0')
def get(u, enc='cp949'):
    r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40, context=CTX)
    return r.read().decode(enc, 'replace')
B = 'https://www.38.co.kr/html/fund/'
log = []
for n in ['2364', '2322', '2335', '1912', '2330']:
    d = get(B + f'?o=v&no={n}&l=&page=1'); open(f'{a.out}/debug/detail_{n}.html', 'w').write(d); time.sleep(2)
for k, q in []:
    s = get(B + 'index.htm?' + q); open(f'{a.out}/debug/list_{k}.html', 'w').write(s); time.sleep(2)
    nos = re.findall(r'o=v(?:&amp;|&)no=(\d+)', s)
    log.append(f'{k}: {len(s)} chars, nos={nos[:6]}')
    for n in nos[:2]:
        d = get(B + f'?o=v&no={n}&l='); open(f'{a.out}/debug/detail_{n}.html', 'w').write(d); time.sleep(2)
for name in ['엔키화이트햇', '루닛']:
    try:
        u = 'https://ac.stock.naver.com/ac?' + urllib.parse.urlencode({'q': name, 'target': 'stock'})
        log.append(name + ' ' + get(u, 'utf-8')[:400])
    except Exception as e: log.append(name + ' ERR ' + repr(e))
open(f'{a.out}/log.txt', 'w').write('\n'.join(log)); print('\n'.join(log))
json.dump({'v': 0}, open(f'{a.out}/status.json', 'w'))
