"""공모주 CHECK (ipo-korea/) data collector.

Sources (all public, free):
  - 38커뮤니케이션 (www.38.co.kr): 공모주 청약일정(o=k), 수요예측 결과(o=r1), 신규상장(o=nw) list pages and
    each company's detail page (o=v&no=N): 종목코드, 시장, 청약기간, 환불일, 상장일, 공모가, 청약경쟁률(통합·비례),
    주간사별 배정 주식수·청약한도, 일반청약자 배정 주식수·증거금률, 기관경쟁률, 의무보유확약.
    The site uses an old TLS setup (small DH key), so we lower OpenSSL's security level for this host only.
  - Naver daily prices (api.finance.naver.com/siseJson.naver): 상장일 시가·고가·저가·종가 and the latest close.
    Naver returns adjusted prices; when a later split / bonus issue changed them, the listing-day open no longer
    matches 38's 시초가, and the listing-day row is rescaled by 38시초가 / Naver시가 (flagged as adj).

Output (written to --out, published to the orphan branch ipo-korea-data):
  ipo.json     {meta, items:[...]}  one item per 38 company id (no)
  details.json cache of parsed detail pages (finished IPOs are not fetched again)
  prices.json  cache of listing-day OHLC per code
  log.txt      run log incl. cross-check warnings
"""
import argparse, datetime as dt, html, json, os, re, ssl, sys, time, urllib.parse, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument('--out', default='out')
ap.add_argument('--cache', default='cache')
ap.add_argument('--since', default='2023-05-01', help='oldest 청약/상장 date to collect')
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

KST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime.now(KST)
TODAY = NOW.date()
SINCE = dt.date.fromisoformat(a.since)
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'}
CTX38 = ssl.create_default_context()
CTX38.set_ciphers('DEFAULT:@SECLEVEL=0')
LOG = []


def log(*m):
    s = ' '.join(str(x) for x in m)
    print(s, flush=True)
    LOG.append(s)


def fetch(u, enc='utf-8', ctx=None, tries=3, pause=0.0):
    last = None
    for i in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40, context=ctx)
            b = r.read()
            if pause:
                time.sleep(pause)
            return b.decode(enc, 'replace')
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise last


def get38(path):
    return fetch('https://www.38.co.kr/html/fund/' + path, 'cp949', CTX38, pause=1.2)


def load(name, default):
    try:
        return json.load(open(os.path.join(a.cache, name)))
    except Exception:  # noqa: BLE001
        return default


def clean(s):
    s = html.unescape(re.sub(r'<[^>]+>', '', s)).replace('\xa0', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def num(s):
    """'15,300 원' -> 15300 ; '-' -> None"""
    if s is None:
        return None
    m = re.search(r'-?[\d,]+(?:\.\d+)?', s.replace(' ', ''))
    if not m or m.group(0) in ('-', ''):
        return None
    v = m.group(0).replace(',', '')
    try:
        return float(v) if '.' in v else int(v)
    except ValueError:
        return None


def ratio(s):
    """'1253.39:1 (비례 2507:1)' -> (1253.39, 2507.0); '145.33' -> (145.33, None)"""
    if not s:
        return None, None
    m = re.search(r'([\d,]+(?:\.\d+)?)\s*(?::\s*1)?', s)
    main = float(m.group(1).replace(',', '')) if m else None
    p = re.search(r'비례\s*([\d,]+(?:\.\d+)?)', s)
    return main, (float(p.group(1).replace(',', '')) if p else None)


def pct(s):
    m = re.search(r'(-?[\d.]+)\s*%', s or '')
    return float(m.group(1)) if m else None


def d8(s):
    """'2026.10.20' / '2026/10/20' -> '2026-10-20'"""
    m = re.search(r'(\d{4})[./-](\d{1,2})[./-](\d{1,2})', s or '')
    return f'{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}' if m else None


def span(s):
    """'2026.10.20 ~ 2026.10.21' or '2027.01.25~01.26' -> ('2026-10-20','2026-10-21')"""
    if not s:
        return None, None
    m = re.search(r'(\d{4})[./](\d{1,2})[./](\d{1,2})\s*~\s*(?:(\d{4})[./])?(\d{1,2})[./](\d{1,2})', s)
    if not m:
        d = d8(s)
        return d, d
    y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
    y2 = int(m.group(4)) if m.group(4) else (y + 1 if int(m.group(5)) < mo else y)
    return f'{y:04d}-{mo:02d}-{da:02d}', f'{y2:04d}-{int(m.group(5)):02d}-{int(m.group(6)):02d}'


# ---------------------------------------------------------------- 38 list pages
def rows38(page_html):
    out = []
    for r in re.findall(r'(?is)<tr[^>]*>(.*?)</tr>', page_html):
        no = re.search(r'o=v(?:&amp;|&)no=(\d+)', r)
        cells = [clean(c) for c in re.findall(r'(?is)<td[^>]*>(.*?)</td>', r)]
        if no and len(cells) >= 6 and re.search(r'\d{4}[./]\d{2}', ' '.join(cells[:3])):
            out.append((no.group(1), cells))
    return out


def crawl(q, date_col, max_pages=40):
    """Walk list pages until every row on a page is older than SINCE."""
    got = {}
    for p in range(1, max_pages + 1):
        try:
            rows = rows38(get38(f'index.htm?{q}&page={p}'))
        except Exception as e:  # noqa: BLE001
            log(f'WARN list {q} page {p}: {e!r}')
            break
        if not rows:
            break
        new = 0
        old = True
        for no, c in rows:
            if no in got:
                continue
            got[no] = c
            new += 1
            d = span(c[date_col])[0] or d8(c[date_col])
            if d and dt.date.fromisoformat(d) >= SINCE:
                old = False
        if old or not new:
            break
    log(f'list {q}: {len(got)} rows')
    return got


# ---------------------------------------------------------------- 38 detail page
def detail_lines(page_html):
    s = re.sub(r'(?is)<(script|style).*?</\1>', '', page_html)
    s = re.sub(r'(?is)<!--.*?-->', '', s)
    s = re.sub(r'(?i)<br\s*/?>', ' ', s)
    s = re.sub(r'(?i)</t[dh]>', '\n', s)
    s = re.sub(r'(?i)</tr>', '\n', s)
    s = html.unescape(re.sub(r'<[^>]+>', '', s)).replace('\xa0', ' ')
    lines = [re.sub(r'\s+', ' ', x).strip() for x in s.splitlines()]
    lines = [x for x in lines if x and x != '|']
    i = next((k for k, x in enumerate(lines) if x == '종목명'), 0)
    j = next((k for k, x in enumerate(lines) if '재 무 비 율' in x), len(lines))
    return lines[i:j]


def after(lines, label, start=0, n=1):
    for k in range(start, len(lines)):
        if lines[k] == label:
            return lines[k + n] if k + n < len(lines) else None
    return None


def idx(lines, label, start=0):
    for k in range(start, len(lines)):
        if lines[k] == label:
            return k
    return -1


def parse_detail(page_html):
    L = detail_lines(page_html)
    if len(L) < 20:
        return None
    d = {}
    d['name'] = after(L, '종목명')
    d['stage'] = after(L, '진행상황')
    d['market'] = after(L, '시장구분')
    code = after(L, '종목코드') or ''
    d['code'] = code if re.fullmatch(r'[0-9A-Z]{6}', code) else None
    d['sector'] = after(L, '업종')
    d['shares'] = num(after(L, '총공모주식수'))
    d['band'] = after(L, '희망공모가액')
    comp = after(L, '청약경쟁률')
    if comp and re.search(r'\d', comp) and comp != '확정공모가':
        d['comp'], d['compProp'] = ratio(comp)
    else:
        d['comp'] = d['compProp'] = None
    fp = after(L, '확정공모가')
    d['price'] = num(fp) if fp and '원' in fp else None
    d['amountM'] = num(after(L, '공모금액'))
    k = idx(L, '주간사')
    d['leads'] = L[k + 1] if k >= 0 else None
    # 주간사별 배정: header '인수회사','주식수','청약한도','기타' then groups until '주요일정'
    brokers = []
    k = idx(L, '인수회사')
    end = idx(L, '주요일정')
    if k >= 0 and end > k:
        body = L[k + 4:end] if L[k + 1:k + 4] == ['주식수', '청약한도', '기타'] else L[k + 1:end]
        cur = None
        for x in body:
            if re.search(r'(증권|투자|금융|은행|캐피탈)', x) and not re.search(r'\d', x):
                cur = {'name': x, 'shares': None, 'limit': None, 'role': None}
                brokers.append(cur)
            elif cur is not None:
                if cur['shares'] is None and '주' in x:
                    cur['shares'] = x.replace(' 주', '').strip()
                elif cur['limit'] is None and '주' in x:
                    cur['limit'] = x.replace(' 주', '').strip()
                elif not re.search(r'\d', x):
                    cur['role'] = x
    # 대표주간사 summary line: '주식수: 600,000 주 / 청약한도: 20,000~24,000 주'
    k = idx(L, '주간사')
    if k >= 0:
        for x in L[k + 1:k + 4]:
            m = re.search(r'주식수:\s*([^/]+?)\s*주\s*/\s*청약한도:\s*(.+?)\s*주', x)
            if m:
                leads = [s.strip() for s in (d['leads'] or '').split(',') if s.strip()]
                names = {b['name'] for b in brokers}
                for nm in leads:
                    if nm not in names:
                        brokers.insert(0, {'name': nm, 'shares': m.group(1).strip() if len(leads) == 1 else None,
                                           'limit': m.group(2).strip(), 'role': '대표'})
                d['retailSharesLead'] = m.group(1).strip()
                break
    d['brokers'] = brokers
    d['demandStart'], d['demandEnd'] = span(after(L, '수요예측일'))
    d['subStart'], d['subEnd'] = span(after(L, '공모청약일'))
    d['refund'] = d8(after(L, '환불일'))
    d['listDate'] = d8(after(L, '상장일'))
    k = idx(L, '일반청약자')
    if k >= 0:
        d['retailShares'] = num(L[k + 1].split('주')[0]) if '주' in L[k + 1] else None
        seg = ' '.join(L[k:k + 6])
        m = re.search(r'청약증거금율\s*:\s*([\d.]+)\s*%', seg)
        d['marginRate'] = float(m.group(1)) if m else None
        m = re.search(r'청약 최고한도\s*:\s*([^|]+?)\s*주', seg)
        d['retailLimit'] = m.group(1).strip() if m else None
    inst = after(L, '기관경쟁률')
    d['instComp'] = ratio(inst)[0] if inst and re.search(r'\d', inst) and ':' in inst else None
    lock = after(L, '의무보유확약')
    d['lockup'] = pct(lock) if lock and '%' in lock and d['instComp'] is not None else None
    return d



# ---------------------------------------------------------------- price adjustment
def tick(p):
    """Round to the KRX tick size (unified KOSPI/KOSDAQ table since 2023-01-25)."""
    t = 1 if p < 2000 else 5 if p < 5000 else 10 if p < 20000 else 50 if p < 50000 else 100 if p < 200000 else 500 if p < 500000 else 1000
    return int(round(p / t) * t)


def snap(r):
    """Snap a ratio to a simple fraction p/q (q<=10) when within 1%; None otherwise."""
    best = None
    for q in range(1, 11):
        pp = round(r * q)
        if pp <= 0:
            continue
        f = pp / q
        err = abs(f - r) / r
        if err <= 0.01 and (best is None or err < best[1]):
            best = (f, err)
    return best[0] if best else None


def detect_adj(day, ref):
    """Naver returns prices adjusted for later splits, bonus issues, rights offerings and SPAC mergers.
    38's 시초가·첫날 종가 are as traded. When both point to the same factor, Naver's listing-day row is scaled
    back by that empirical factor (then rounded to the KRX tick; high/low may be off by one tick).
    A mismatch in only one of them is treated as a 38 entry error and Naver's numbers are kept."""
    ro = ref.get('open') / day['o'] if ref.get('open') and day['o'] else None
    rc = ref.get('close') / day['c'] if ref.get('close') and day['c'] else None
    if ro is None:
        return 1.0, ''
    if abs(ro - 1) <= 0.005 and (rc is None or abs(rc - 1) <= 0.005):
        return 1.0, ''
    if rc is not None:
        agree = abs(rc - ro) / ro
        f = (ro + rc) / 2
        if abs(f - 1) > 0.005 and (agree <= 0.002 or (agree <= 0.015 and snap(f) and snap(f) != 1)):
            return f, f'38 open {ref.get("open")} close {ref.get("close")} vs Naver {day["o"]}/{day["c"]} -> x{f:.4f}'
    elif abs(ro - 1) > 0.2 and snap(ro) and snap(ro) != 1:
        return ro, f'38 open {ref.get("open")} vs Naver {day["o"]} -> x{ro:.4f} (close n/a)'
    return 1.0, f'38 vs Naver mismatch open x{ro:.4f} close x{(rc or 0):.4f} (Naver kept)'


# ---------------------------------------------------------------- Naver prices
def naver_rows(code, start, end):
    u = ('https://api.finance.naver.com/siseJson.naver?' +
         urllib.parse.urlencode({'symbol': code, 'requestType': 1, 'startTime': start.replace('-', ''),
                                 'endTime': end.replace('-', ''), 'timeframe': 'day'}))
    t = fetch(u, 'utf-8', pause=0.15)
    rows = []
    for m in re.finditer(r'\["(\d{8})",\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', t):
        ds = m.group(1)
        rows.append({'d': f'{ds[:4]}-{ds[4:6]}-{ds[6:]}', 'o': float(m.group(2)), 'h': float(m.group(3)),
                     'l': float(m.group(4)), 'c': float(m.group(5)), 'v': float(m.group(6))})
    return rows


def naver_code(name):
    try:
        t = fetch('https://ac.stock.naver.com/ac?' + urllib.parse.urlencode({'q': name, 'target': 'stock'}), pause=0.2)
        for it in json.loads(t).get('items', []):
            if it.get('nationCode') == 'KOR' and it.get('name', '').replace(' ', '') == name.replace(' ', ''):
                return it.get('code')
    except Exception as e:  # noqa: BLE001
        log(f'WARN naver ac {name}: {e!r}')
    return None


def base_name(n):
    return re.sub(r'\(구\..*?\)', '', n or '').strip()


# ================================================================ main
def main():
    t0 = time.time()
    details = load('details.json', {})
    pcache = load('prices.json', {})

    lk = crawl('o=k', 1)        # 종목명, 공모주일정, 확정공모가, 희망공모가, 청약경쟁률, 주간사
    lr = crawl('o=r1', 1)       # 기업명, 예측일, 공모희망가, 공모가, 공모금액, 기관경쟁률, 의무보유확약, 주간사
    ln = crawl('o=nw', 1)       # 기업명, 신규상장일, 현재가, 전일비, 공모가, 공모가대비, 시초가, 시초/공모, 첫날종가
    if not (lk or ln):
        raise SystemExit('38 list pages returned nothing')
    nos = sorted(set(lk) | set(lr) | set(ln), key=int, reverse=True)
    log(f'companies: {len(nos)}')

    # detail pages: refetch unless the IPO is finished (listed > 10 days ago with 경쟁률 known)
    fetched = 0
    for no in nos:
        old = details.get(no)
        done = (old and old.get('listDate') and old.get('comp') is not None and old.get('price')
                and dt.date.fromisoformat(old['listDate']) < TODAY - dt.timedelta(days=10))
        if done:
            continue
        try:
            d = parse_detail(get38(f'?o=v&no={no}&l=&page=1'))
        except Exception as e:  # noqa: BLE001
            log(f'WARN detail {no}: {e!r}')
            continue
        if d:
            details[no] = d
            fetched += 1
        if time.time() - t0 > 35 * 60:
            log('WARN time budget reached during detail fetch; rest next run')
            break
    log(f'detail pages fetched: {fetched}')

    items = []
    for no in nos:
        d = details.get(no) or {}
        k, r, n = lk.get(no), lr.get(no), ln.get(no)
        name = d.get('name') or (k or r or n)[0]
        it = {'no': int(no), 'name': name, 'code': d.get('code'), 'market': d.get('market'),
              'sector': d.get('sector'), 'stage': d.get('stage')}
        s1, s2 = d.get('subStart'), d.get('subEnd')
        if not s1 and k:
            s1, s2 = span(k[1])
        it.update(subStart=s1, subEnd=s2, refund=d.get('refund'),
                  listDate=d.get('listDate') or (d8(n[1]) if n else None))
        it['band'] = d.get('band') or (k[3] if k else (r[2] if r else None))
        price = d.get('price') or (num(k[2]) if k else None) or (num(r[3]) if r else None) or (num(n[4]) if n else None)
        it['price'] = price
        it['amountM'] = d.get('amountM') or (num(r[4]) if r else None)
        it['shares'] = d.get('shares')
        comp, compP = d.get('comp'), d.get('compProp')
        if comp is None and k and k[4]:
            comp = ratio(k[4])[0]
        it['comp'], it['compProp'] = comp, compP
        inst = d.get('instComp')
        if inst is None and r and ':' in (r[5] or ''):
            inst = ratio(r[5])[0]
        it['instComp'] = inst
        lock = d.get('lockup')
        if lock is None and inst is not None and r and '%' in (r[6] or ''):
            lock = pct(r[6])
        it['lockup'] = lock
        it['leads'] = d.get('leads') or (k[5] if k else (r[7] if r else None))
        it['brokers'] = d.get('brokers') or []
        it['retailShares'] = d.get('retailShares')
        it['marginRate'] = d.get('marginRate')
        it['retailLimit'] = d.get('retailLimit')
        it['demandEnd'] = d.get('demandEnd')
        nm = base_name(name)
        it['spac'] = bool(re.search(r'스팩|기업인수목적', nm))
        it['reit'] = bool(re.search(r'리츠|REIT', nm, re.I))
        if n:  # 38 신규상장 first-day reference values (cross-check)
            it['ref'] = {'open': num(n[6]), 'close': num(n[8]) if re.search(r'\d', n[8] or '') else None}
        items.append(it)

    # codes for listed items missing one
    for it in items:
        if not it['code'] and it['listDate'] and it['listDate'] <= TODAY.isoformat():
            it['code'] = naver_code(base_name(it['name']))

    # Naver prices: listing-day OHLC (cached) + latest close
    warn = 0
    for it in items:
        ld, code = it['listDate'], it['code']
        if not code or not ld or ld > TODAY.isoformat():
            continue
        key = f'{code}:{ld}'
        day = pcache.get(key)
        if not day:
            try:
                rows = naver_rows(code, ld, ld)
            except Exception as e:  # noqa: BLE001
                log(f'WARN naver {it["name"]} {code}: {e!r}')
                rows = []
            if rows and rows[0]['d'] == ld:
                day = rows[0]
                if ld < TODAY.isoformat() or NOW.hour >= 16:
                    pcache[key] = day
        if day:
            adj, why = detect_adj(day, it.get('ref') or {})
            if adj != 1.0:
                warn += 1
                log(f'ADJ {it["name"]} {ld}: {why}')
            elif why:
                log(f'NOTE {it["name"]} {ld}: {why}')
            it['day1'] = {'open': tick(day['o'] * adj), 'high': tick(day['h'] * adj), 'low': tick(day['l'] * adj),
                          'close': tick(day['c'] * adj), 'adj': round(adj, 6) if adj != 1.0 else None}
        try:
            rec = naver_rows(code, (TODAY - dt.timedelta(days=12)).isoformat(), TODAY.isoformat())
            if rec:
                it['last'] = {'d': rec[-1]['d'], 'c': rec[-1]['c']}
        except Exception as e:  # noqa: BLE001
            log(f'WARN naver last {it["name"]}: {e!r}')

    for it in items:
        p, d1 = it.get('price'), it.get('day1')
        if p and d1:
            it['retHigh'] = round((d1['high'] - p) / p * 100, 2)
            it['retOpen'] = round((d1['open'] - p) / p * 100, 2)
            it['retClose'] = round((d1['close'] - p) / p * 100, 2)
        if p and it.get('last'):
            it['retNow'] = round((it['last']['c'] - p) / p * 100, 2)

    items.sort(key=lambda x: (x.get('subStart') or x.get('listDate') or ''), reverse=True)
    meta = {'updated': NOW.strftime('%Y-%m-%d %H:%M'), 'since': a.since, 'count': len(items),
            'listed': sum(1 for x in items if x.get('day1')), 'adjusted': warn,
            'sources': ['38커뮤니케이션 공모주 청약일정·수요예측 결과·신규상장·종목 상세', '네이버 일별 시세']}
    json.dump({'meta': meta, 'items': items}, open(os.path.join(a.out, 'ipo.json'), 'w'), ensure_ascii=False,
              separators=(',', ':'))
    json.dump(details, open(os.path.join(a.out, 'details.json'), 'w'), ensure_ascii=False, separators=(',', ':'))
    json.dump(pcache, open(os.path.join(a.out, 'prices.json'), 'w'), ensure_ascii=False, separators=(',', ':'))
    json.dump({'updated': meta['updated'], 'count': len(items)}, open(os.path.join(a.out, 'status.json'), 'w'))
    log(f'done: {len(items)} items, {meta["listed"]} with day-1 prices, {time.time() - t0:.0f}s')


def probe_sources():
    """Temporary: compare listing-day prices from other free sources for two stocks (log only)."""
    for code, ld in [('0147B0', '2026-11-03'), ('0091L0', '2026-12-11'), ('0053F0', '2026-10-29')]:
        try:
            t = fetch(f'https://m.stock.naver.com/api/stock/{code}/price?pageSize=60&page=1', pause=0.3)
            rows = [r for r in json.loads(t) if r.get('localTradedAt', '').startswith(ld)]
            log(f'PROBE m.naver {code} {ld}: {rows[:1]}')
        except Exception as e:  # noqa: BLE001
            log(f'PROBE m.naver {code} ERR {e!r}')
        try:
            t = fetch(f'https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count=40&requestType=0', 'cp949', pause=0.3)
            rows = [x for x in re.findall(r'data="([^"]+)"', t) if x.startswith(ld.replace('-', ''))]
            log(f'PROBE fchart {code} {ld}: {rows}')
        except Exception as e:  # noqa: BLE001
            log(f'PROBE fchart {code} ERR {e!r}')
        try:
            body = urllib.parse.urlencode({'bld': 'dbms/comm/finder/finder_stkisu', 'searchText': code, 'mktsel': 'ALL'}).encode()
            req = urllib.request.Request('https://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd', data=body,
                                         headers={**UA, 'Referer': 'https://data.krx.co.kr/contents/MDC/MDI/mdiLoader/index.cmd'})
            j = json.loads(urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace'))
            isin = (j.get('block1') or [{}])[0].get('full_code')
            body = urllib.parse.urlencode({'bld': 'dbms/MDC/STAT/standard/MDCSTAT01701', 'isuCd': isin, 'strtDd': ld.replace('-', ''),
                                           'endDd': ld.replace('-', ''), 'adjStkPrc': '1'}).encode()
            req = urllib.request.Request('https://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd', data=body,
                                         headers={**UA, 'Referer': 'https://data.krx.co.kr/contents/MDC/MDI/mdiLoader/index.cmd'})
            log(f'PROBE krx {code} {isin}: {urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")[:500]}')
        except Exception as e:  # noqa: BLE001
            log(f'PROBE krx {code} ERR {e!r}')


try:
    probe_sources()
    main()
finally:
    open(os.path.join(a.out, 'log.txt'), 'w').write('\n'.join(LOG) + '\n')
