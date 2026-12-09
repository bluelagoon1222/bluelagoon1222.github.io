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
 */
const SHEET = 'proposals';
const MAX_ROWS = 500;

function sheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(SHEET);
  if (!sh) {
    sh = ss.insertSheet(SHEET);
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
  const sh = sheet_();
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
        contents: [{ parts: [{ text: OCR_PROMPT }, { inline_data: { mime_type: mime, data: img } }] }],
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
  if (pre.action === 'ocr') {
    const tpw = PropertiesService.getScriptProperties().getProperty('TEAM_PW');
    if (!tpw || pre.pw !== tpw) return out_({ error: '팀 비밀번호가 맞지 않습니다' });
    return out_(ocr_(pre));   // 사진은 저장하지 않고 바로 버린다
  }
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const body = JSON.parse(e.postData.contents || '{}');
    const pw = PropertiesService.getScriptProperties().getProperty('TEAM_PW');
    if (!pw || body.pw !== pw) return out_({ error: '팀 비밀번호가 맞지 않습니다' });
    const sh = sheet_();
    const vals = sh.getDataRange().getValues();
    const now = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd HH:mm');
    if (body.action === 'delete') {
      for (let i = vals.length - 1; i >= 1; i--) if (String(vals[i][0]) === String(body.id)) sh.deleteRow(i + 1);
      return out_({ ok: true });
    }
    if (body.action === 'save') {
      const d = clean_(body.data || {});
      if (!d.items.length) return out_({ error: 'ETF가 없습니다' });
      const row = [null, d.title, d.type, d.items.length, now, JSON.stringify(d)];
      for (let i = 1; i < vals.length; i++) {
        if (body.id && String(vals[i][0]) === String(body.id)) {
          row[0] = body.id;
          sh.getRange(i + 1, 1, 1, 6).setValues([row]);
          return out_({ id: body.id });
        }
      }
      if (vals.length > MAX_ROWS) return out_({ error: '저장 개수가 가득 찼습니다. 오래된 제안서를 지워 주세요' });
      row[0] = 'P' + Utilities.getUuid().slice(0, 8);
      sh.appendRow(row);
      return out_({ id: row[0] });
    }
    return out_({ error: 'unknown action' });
  } finally {
    lock.releaseLock();
  }
}
