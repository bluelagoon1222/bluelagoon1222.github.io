/**
 * 연금 ETF 제안서 메이커 - 공용 저장 목록 (Google Apps Script 웹 앱)
 *
 * 구글 시트 하나에 제안서를 저장하고, 누구나 목록을 보고 불러올 수 있게 합니다.
 * 저장·삭제는 팀 비밀번호가 맞을 때만 됩니다. 고객명·담당 PB 칸은 아예 받지 않습니다.
 *
 * 설치 (한 번만):
 *  1. 구글 시트를 새로 만들고 [확장 프로그램] > [Apps Script]
 *  2. 이 파일 내용을 통째로 붙여넣고 저장
 *  3. [프로젝트 설정](톱니바퀴) > [스크립트 속성 추가] : 속성 TEAM_PW , 값 = 팀 비밀번호
 *  4. [배포] > [새 배포] > 유형 [웹 앱] / 다음 사용자로 실행: 나 / 액세스 권한: 모든 사용자 > [배포]
 *  5. 나오는 웹 앱 URL(https://script.google.com/macros/s/.../exec)을 전달
 *
 * 사진으로 ETF 담기(선택) — 추가 설정:
 *  6. [프로젝트 설정] > [스크립트 속성 추가] : 속성 GEMINI_KEY , 값 = Google AI Studio에서 받은 API 키
 *  7. [배포] > [배포 관리] > 연필(수정) > 버전 [새 버전] > [배포]   (URL은 그대로 유지됨)
 *
 * 주식 종목 제안서(stock-proposal/)도 이 웹 앱 하나를 같이 씁니다 (2026-12 추가):
 *  - 저장 목록: 시트 'stock_proposals' (자동 생성), 요청에 kind=stock
 *  - news  : 구글 뉴스 RSS 최근 30일 기사 제목 → Gemini가 상승 근거·하락 리스크로 정리 (숫자는 기사 제목에 있는 것만 허용)
 *  - quote : 목록에 없는 종목의 Yahoo 일별 종가(5년) 조회, ysearch : Yahoo 종목 검색
 *  코드를 고친 뒤에는 7번(새 버전 배포)을 다시 해야 반영됩니다.
 */
const SHEET = 'proposals';
const SHEET_STOCK = 'stock_proposals';
const MAX_ROWS = 500;

function sheet_(name) {
  name = name || SHEET;
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(['id', 'title', 'type', 'n', 'updated', 'data']);
  }
  return sh;
}

function out_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function clean_(d) {
  // 허용한 칸만 다시 만든다: 고객명·PB명 같은 다른 칸이 들어와도 버려진다
  const items = (d.items || []).slice(0, 30).map(function (i) {
    return { c: String(i.c || '').slice(0, 12), w: i.w == null ? null : String(i.w).slice(0, 8), cm: i.cm == null ? null : String(i.cm).slice(0, 600) };
  });
  return {
    v: 1, type: d.type === 'ps' ? 'ps' : 'dc', title: String(d.title || '').slice(0, 60),
    market: String(d.market || '').slice(0, 3000), outlook: String(d.outlook || '').slice(0, 3000), mt: d.mt !== false, close: String(d.close || '').slice(0, 1500),
    useW: !!d.useW, layout: d.layout === 'p' ? 'p' : 'm', items: items
  };
}

function doGet(e) {
  const p = e.parameter || {};
  const sh = sheet_(p.kind === 'stock' ? SHEET_STOCK : SHEET);
  const rows = sh.getDataRange().getValues().slice(1);
  if (p.action === 'get') {
    const r = rows.filter(function (x) { return String(x[0]) === String(p.id); })[0];
    return out_(r ? { data: JSON.parse(r[5]) } : { error: '없는 제안서입니다' });
  }
  const items = rows.map(function (x) { return { id: String(x[0]), title: x[1], type: x[2], n: x[3], t: x[4] }; })
    .sort(function (a, b) { return a.t < b.t ? 1 : -1; });
  return out_({ items: items });
}

const OCR_MODELS = ['gemini-flash-lite-latest', 'gemini-2.5-flash-lite', 'gemini-flash-latest'];
const OCR_PROMPT = '이 이미지에서 한국 거래소에 상장된 ETF를 모두 찾아 주세요. 종목명과 6자리 종목코드(영문 포함 가능, 예: 0040X0)를 보이는 그대로 적고, ' +
  '보이지 않는 값은 빈 문자열로 두세요. 사람 이름·계좌번호·금액 등 다른 정보는 절대 출력하지 마세요. ' +
  'JSON 배열만 출력: [{"code":"069500","name":"KODEX 200"}]';

const OCR_PROMPT_STOCK = '이 이미지에서 주식 종목(한국·미국·일본·중국·홍콩 등 전세계)을 모두 찾아 주세요. 종목명과 종목코드/티커(예: 005930, AAPL, 7203, 0700)를 보이는 그대로 적고, ' +
  '보이지 않는 값은 빈 문자열로 두세요. 사람 이름·계좌번호·금액·수량 등 다른 정보는 절대 출력하지 마세요. ' +
  'JSON 배열만 출력: [{"code":"AAPL","name":"애플"}]';

function ocr_(body) {
  const key = PropertiesService.getScriptProperties().getProperty('GEMINI_KEY');
  if (!key) return { error: '사진 인식 설정(GEMINI_KEY)이 아직 없습니다' };
  const img = String(body.image || '');
  if (!img || img.length > 6000000) return { error: '사진이 없거나 너무 큽니다' };
  const mime = /^image\/(jpeg|png|webp)$/.test(body.mime) ? body.mime : 'image/jpeg';
  let last = '';
  for (let i = 0; i < OCR_MODELS.length; i++) {
    const r = UrlFetchApp.fetch('https://generativelanguage.googleapis.com/v1beta/models/' + OCR_MODELS[i] + ':generateContent?key=' + key, {
      method: 'post', contentType: 'application/json', muteHttpExceptions: true,
      payload: JSON.stringify({
        contents: [{ parts: [{ text: body.kind === 'stock' ? OCR_PROMPT_STOCK : OCR_PROMPT }, { inline_data: { mime_type: mime, data: img } }] }],
        generationConfig: { responseMimeType: 'application/json', temperature: 0 }
      })
    });
    const code = r.getResponseCode();
    if (code === 200) {
      try {
        const j = JSON.parse(r.getContentText());
        const arr = JSON.parse(j.candidates[0].content.parts[0].text);
        const items = (Array.isArray(arr) ? arr : []).slice(0, 60).map(function (x) {
          return { code: String(x.code || '').replace(/\s/g, '').slice(0, 8), name: String(x.name || '').slice(0, 60) };
        });
        return { items: items, model: OCR_MODELS[i] };
      } catch (err) { last = 'parse'; continue; }
    }
    last = 'http ' + code;
    if (code === 400 || code === 401 || code === 403) break;
  }
  return { error: '사진 인식 실패(' + last + ')' };
}

function doPost(e) {
  let pre = {};
  try { pre = JSON.parse(e.postData.contents || '{}'); } catch (err) { return out_({ error: 'bad request' }); }
  if (pre.action === 'ocr' || pre.action === 'news' || pre.action === 'quote' || pre.action === 'ysearch') {
    const tpw = PropertiesService.getScriptProperties().getProperty('TEAM_PW');
    if (!tpw || pre.pw !== tpw) return out_({ error: '팀 비밀번호가 맞지 않습니다' });
    if (pre.action === 'news') return out_(news_(pre));
    if (pre.action === 'quote') return out_(quote_(pre));
    if (pre.action === 'ysearch') return out_(ysearch_(pre));
    return out_(ocr_(pre));   // 사진은 저장하지 않고 바로 버린다
  }
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const body = JSON.parse(e.postData.contents || '{}');
    const pw = PropertiesService.getScriptProperties().getProperty('TEAM_PW');
    if (!pw || body.pw !== pw) return out_({ error: '팀 비밀번호가 맞지 않습니다' });
    const stock = body.kind === 'stock';
    const sh = sheet_(stock ? SHEET_STOCK : SHEET);
    const vals = sh.getDataRange().getValues();
    const now = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd HH:mm');
    if (body.action === 'delete') {
      for (let i = vals.length - 1; i >= 1; i--) if (String(vals[i][0]) === String(body.id)) sh.deleteRow(i + 1);
      return out_({ ok: true });
    }
    if (body.action === 'save') {
      const d = stock ? cleanStock_(body.data || {}) : clean_(body.data || {});
      if (!d.items.length) return out_({ error: stock ? '종목이 없습니다' : 'ETF가 없습니다' });
      if (JSON.stringify(d).length > 49000) return out_({ error: '내용이 너무 길어 저장할 수 없습니다. 종목 수나 문장을 줄여 주세요' });
      const row = [null, d.title, d.type, d.items.length, now, JSON.stringify(d)];
      for (let i = 1; i < vals.length; i++) {
        if (body.id && String(vals[i][0]) === String(body.id)) {
          row[0] = body.id;
          sh.getRange(i + 1, 1, 1, 6).setValues([row]);
          return out_({ id: body.id });
        }
      }
      if (vals.length > MAX_ROWS) return out_({ error: '저장 개수가 가득 찼습니다. 오래된 제안서를 지워 주세요' });
      row[0] = (stock ? 'S' : 'P') + Utilities.getUuid().slice(0, 8);
      sh.appendRow(row);
      return out_({ id: row[0] });
    }
    return out_({ error: 'unknown action' });
  } finally {
    lock.releaseLock();
  }
}

/* ====================================================================== 주식 종목 제안서 (stock-proposal/) */
function cleanStock_(d) {
  const str = function (v, n) { return String(v == null ? '' : v).slice(0, n); };
  const items = (d.items || []).slice(0, 20).map(function (i) {
    const pts = function (a) { return (a || []).slice(0, 4).map(function (x) { return str(x, 300); }); };
    // 출처는 제목·날짜·언론사만 (링크 주소는 길어서 저장하지 않음, PDF에서도 눌리지 않음)
    const src = (i.src || []).slice(0, 6).map(function (x) { return { t: str(x.t, 160), d: str(x.d, 10), m: str(x.m, 30) }; });
    return { s: str(i.s, 20), w: i.w == null ? null : str(i.w, 8), up: pts(i.up), dn: pts(i.dn), one: str(i.one, 300), src: src, nd: str(i.nd, 10),
      q: i.q ? { n: str(i.q.n, 80), cur: str(i.q.cur, 6) } : null };
  });
  return {
    v: 1, kind: 'stock', title: str(d.title, 60), mt: d.mt !== false, cmtMode: ['def', 'own', 'off'].indexOf(d.cmtMode) >= 0 ? d.cmtMode : 'def',
    close: str(d.close, 1500), useW: !!d.useW, layout: d.layout === 'p' ? 'p' : 'm', items: items
  };
}

const NEWS_MODELS = ['gemini-flash-latest', 'gemini-2.5-flash', 'gemini-flash-lite-latest', 'gemini-2.5-flash-lite'];
const BAN_RE = /(매수하세요|매도하세요|추천합니다|강력\s*추천|보장|확실|반드시|무조건|대박)/;

function rss_(q, ko) {
  const url = 'https://news.google.com/rss/search?q=' + encodeURIComponent(q) + (ko ? '&hl=ko&gl=KR&ceid=KR:ko' : '&hl=en-US&gl=US&ceid=US:en');
  const r = UrlFetchApp.fetch(url, { muteHttpExceptions: true, headers: { 'User-Agent': 'Mozilla/5.0' } });
  if (r.getResponseCode() !== 200) return [];
  const doc = XmlService.parse(r.getContentText());
  const ch = doc.getRootElement().getChild('channel');
  if (!ch) return [];
  return ch.getChildren('item').slice(0, 25).map(function (it) {
    const src = it.getChild('source');
    const m = src ? src.getText() : '';
    let t = it.getChildText('title') || '';
    if (m && t.slice(-(m.length + 3)) === ' - ' + m) t = t.slice(0, -(m.length + 3));
    const pd = new Date(it.getChildText('pubDate'));
    return { t: t.trim(), u: it.getChildText('link') || '', d: isNaN(pd) ? '' : Utilities.formatDate(pd, 'Asia/Seoul', 'yyyy-MM-dd'), ts: isNaN(pd) ? 0 : pd.getTime(), m: m };
  });
}

function engName_(e) {
  return String(e || '').replace(/[,.]/g, ' ').replace(/\b(Inc|Corp|Corporation|Co|Ltd|Limited|PLC|Holdings?|Group|Class [A-C]|ADR|N\.?V|S\.?A|AG|SE|Company|The)\b/gi, ' ').replace(/\s+/g, ' ').trim();
}

function nums_(t) { return (String(t).match(/\d[\d,]*(\.\d+)?/g) || []).map(function (x) { return x.replace(/,/g, ''); }); }

function news_(b) {
  const key = PropertiesService.getScriptProperties().getProperty('GEMINI_KEY');
  if (!key) return { error: 'AI 설정(GEMINI_KEY)이 아직 없습니다' };
  const sym = String(b.sym || '').slice(0, 20), n = String(b.n || '').slice(0, 60), e = engName_(b.e).slice(0, 60), mk = String(b.mk || '');
  if (!sym || !n) return { error: '종목 정보가 없습니다' };
  const cache = CacheService.getScriptCache(), ck = 'nw2_' + sym;
  if (!b.fresh) { const c = cache.get(ck); if (c) return JSON.parse(c); }
  let items = [];
  try { items = items.concat(rss_('"' + n + '" when:30d', true)); } catch (err) {}
  if (e && mk !== 'KR') { try { items = items.concat(rss_('"' + e + '" stock when:30d', false)); } catch (err) {} }
  const seen = {};
  items = items.filter(function (x) { const k = x.t.replace(/\s+/g, '').slice(0, 40); if (!x.t || seen[k]) return false; seen[k] = 1; return true; })
    .sort(function (a, c) { return c.ts - a.ts; }).slice(0, 24);
  if (items.length < 3) return { error: '최근 30일 기사가 거의 없어 정리할 수 없습니다 (' + items.length + '건)', n: items.length };
  const list = items.map(function (x, i) { return '[' + (i + 1) + '] (' + x.d + ', ' + x.m + ') ' + x.t; }).join('\n');
  const prompt = '당신은 증권사 PB(프라이빗 뱅커)를 돕는 애널리스트입니다. 아래는 "' + n + (e ? ' / ' + e : '') + '" 관련 최근 30일 뉴스 기사 제목 목록입니다.\n' +
    '기사 제목에 나온 사실만 근거로, 고객 제안서에 넣을 문장을 한국어로 작성하세요.\n' +
    '- up: 주가 상승 요인(긍정 근거) 최대 3개, dn: 하락 위험 요인(리스크) 최대 3개, one: 최근 흐름 한 줄 요약.\n' +
    '- 각 문장은 70자 안팎 1문장, \'~입니다/~습니다\'체. 서로 겹치지 않게. 근거가 부족하면 개수를 줄이세요(지어내지 말 것).\n' +
    '- 숫자(금액·비율·날짜·순위)는 근거 기사 제목에 그대로 있는 것만 쓰세요. 기사에 없는 숫자·전망치·목표가는 절대 쓰지 마세요.\n' +
    '- 매수·매도 권유, 추천, 보장, 확실, 반드시 같은 단정 표현 금지. 이모지·머리표 금지.\n' +
    '- s: 그 문장의 근거 기사 번호 배열(1~3개).\n' +
    '출력 JSON만: {"up":[{"t":"...","s":[1]}],"dn":[{"t":"...","s":[2]}],"one":"...","s1":[1,2]}\n\n' + list;
  let last = '';
  for (let i = 0; i < NEWS_MODELS.length; i++) {
    const r = UrlFetchApp.fetch('https://generativelanguage.googleapis.com/v1beta/models/' + NEWS_MODELS[i] + ':generateContent?key=' + key, {
      method: 'post', contentType: 'application/json', muteHttpExceptions: true,
      payload: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }], generationConfig: { responseMimeType: 'application/json', temperature: 0.2 } })
    });
    const code = r.getResponseCode();
    if (code !== 200) { last = 'http ' + code; if (code === 400 || code === 401 || code === 403) break; continue; }
    let j;
    try { j = JSON.parse(JSON.parse(r.getContentText()).candidates[0].content.parts[0].text); } catch (err) { last = 'parse'; continue; }
    let dropped = 0;
    const fix = function (arr) {
      return (Array.isArray(arr) ? arr : []).slice(0, 3).map(function (x) {
        const t = String(x && x.t || '').replace(/\s+/g, ' ').trim();
        const s = (Array.isArray(x && x.s) ? x.s : []).map(Number).filter(function (k) { return k >= 1 && k <= items.length; }).slice(0, 3);
        if (!t || !s.length || t.length > 160 || BAN_RE.test(t)) { dropped++; return null; }
        const pool = s.map(function (k) { return items[k - 1].t; }).join(' ');
        const have = nums_(pool);
        if (nums_(t).some(function (v) { return have.indexOf(v) < 0; })) { dropped++; return null; }   // 기사 제목에 없는 숫자
        return { t: t, s: s };
      }).filter(Boolean);
    };
    const up = fix(j.up), dn = fix(j.dn);
    let one = String(j.one || '').replace(/\s+/g, ' ').trim().slice(0, 160);
    const allNums = nums_(items.map(function (x) { return x.t; }).join(' '));
    if (BAN_RE.test(one) || nums_(one).some(function (v) { return allNums.indexOf(v) < 0; })) one = '';
    if (!up.length && !dn.length) { last = 'empty'; continue; }
    const res = { up: up, dn: dn, one: one, src: items.map(function (x) { return { t: x.t, u: x.u, d: x.d, m: x.m }; }), n: items.length, dropped: dropped,
      nd: Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd'), model: NEWS_MODELS[i] };
    try { cache.put(ck, JSON.stringify(res), 21600); } catch (err) {}
    return res;
  }
  return { error: 'AI 정리 실패(' + last + '). 잠시 후 다시 눌러 주세요' };
}

function yget_(url) {
  const r = UrlFetchApp.fetch(url, { muteHttpExceptions: true, headers: { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36' } });
  if (r.getResponseCode() !== 200) throw new Error('Yahoo HTTP ' + r.getResponseCode());
  return JSON.parse(r.getContentText());
}

function ysearch_(b) {
  const q = String(b.q || '').slice(0, 40);
  if (!q) return { items: [] };
  try {
    const j = yget_('https://query2.finance.yahoo.com/v1/finance/search?quotesCount=8&newsCount=0&listsCount=0&q=' + encodeURIComponent(q));
    return { items: (j.quotes || []).filter(function (x) { return x.quoteType === 'EQUITY'; }).slice(0, 8)
      .map(function (x) { return { s: x.symbol, n: x.longname || x.shortname || x.symbol, ex: x.exchDisp || x.exchange || '' }; }) };
  } catch (err) { return { error: '종목 검색 실패: ' + err.message }; }
}

function quote_(b) {
  const sym = String(b.sym || '').toUpperCase().replace(/[^A-Z0-9.\-^=]/g, '').slice(0, 20);
  if (!sym) return { error: '티커가 없습니다' };
  try {
    const j = yget_('https://query1.finance.yahoo.com/v8/finance/chart/' + encodeURIComponent(sym) + '?range=5y&interval=1d&includePrePost=false');
    const res = (j.chart && j.chart.result || [])[0];
    if (!res) return { error: '없는 티커입니다: ' + sym };
    const m = res.meta || {}, off = m.gmtoffset || 0, ts = res.timestamp || [], cl = ((res.indicators || {}).quote || [{}])[0].close || [];
    const reg = (m.currentTradingPeriod || {}).regular || {};
    const t = [], c = [];
    for (let i = 0; i < ts.length; i++) {
      if (cl[i] == null || cl[i] <= 0) continue;
      const d = Utilities.formatDate(new Date((ts[i] + off) * 1000), 'UTC', 'yyyy-MM-dd');
      if (t.length && t[t.length - 1] === d) { c[c.length - 1] = cl[i]; continue; }
      t.push(d); c.push(cl[i]);
    }
    if (t.length && reg.start && reg.end && Date.now() / 1000 < reg.end && ts[ts.length - 1] >= reg.start) { t.pop(); c.pop(); }   // 장중 봉 제외
    return { s: sym, n: m.longName || m.shortName || sym, cur: m.currency || '', ex: m.fullExchangeName || m.exchangeName || '', t: t, c: c };
  } catch (err) { return { error: '시세 조회 실패: ' + err.message }; }
}
