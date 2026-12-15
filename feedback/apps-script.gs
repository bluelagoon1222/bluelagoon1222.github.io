/**
 * SJ Market Desk 공용 의견함 '이거 고쳐줘 🙋' (Google Apps Script 웹 앱)
 *
 * 각 사이트 왼쪽 위 버튼으로 들어온 의견을 이 구글 시트 '의견함' 탭에 한 줄씩 쌓습니다.
 * 시트와 관리 페이지(/feedback/admin.html)는 소유자만 봅니다. 사용자는 보내기만 할 수 있습니다.
 *
 * 설치 (한 번만):
 *  1. 구글 시트를 새로 만들고 [확장 프로그램] > [Apps Script]
 *  2. 이 파일 내용을 통째로 붙여넣고 저장(디스크 아이콘)
 *  3. 위쪽 함수 선택에서 setup 을 고르고 [실행] > 권한 검토 > 계정 선택 > [고급] > [(안전하지 않은 페이지)로 이동] > [허용]
 *  4. [프로젝트 설정](톱니바퀴) > [스크립트 속성 추가] : 속성 ADMIN_PW , 값 = 관리 페이지 비밀번호
 *  5. [배포] > [새 배포] > 유형 [웹 앱] / 다음 사용자로 실행: 나 / 액세스 권한: 모든 사용자 > [배포]
 *  6. 나오는 웹 앱 URL(https://script.google.com/macros/s/.../exec)을 전달
 *
 * 새 의견 메일 알림: 기본 켜짐(이 스크립트 소유자 Gmail로). 끄려면 스크립트 속성 NOTIFY = off
 * 코드를 바꾼 뒤에는 [배포] > [배포 관리] > 연필 > 버전 [새 버전] > [배포] (URL은 그대로)
 */
const SHEET = '의견함';
const HEAD = ['ID', '접수시각', '사이트', '분류', '내용', '연락처', '화면', '주소', '기기', '상태', '처리 메모', '완료시각', '보낸 기기 ID'];
const COL = { id: 1, at: 2, site: 3, cat: 4, text: 5, contact: 6, page: 7, url: 8, dev: 9, status: 10, memo: 11, done: 12, cid: 13 };
const STATUS = ['접수', '진행중', '완료', '보류'];
const CATS = { bug: '안 돼요', wrong: '숫자·내용 이상', idea: '기능 요청', talk: '쓴소리·조언' };
const DAY_CAP = 300;      // 하루 전체 접수 상한
const CID_DAY_CAP = 10;   // 같은 기기 하루 상한
const CID_GAP_SEC = 15;   // 같은 기기 연속 전송 간격

function sheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(SHEET);
  if (!sh) sh = ss.insertSheet(SHEET, 0);
  if (sh.getLastRow() === 0) {
    sh.appendRow(HEAD);
    sh.setFrozenRows(1);
    sh.getRange(1, 1, 1, HEAD.length).setFontWeight('bold').setBackground('#0B2D5B').setFontColor('#ffffff');
    sh.setColumnWidth(COL.text, 420); sh.setColumnWidth(COL.memo, 240); sh.setColumnWidth(COL.site, 170);
    sh.getRange(2, COL.text, sh.getMaxRows() - 1, 1).setWrap(true);
    const rule = SpreadsheetApp.newDataValidation().requireValueInList(STATUS, true).setAllowInvalid(false).build();
    sh.getRange(2, COL.status, sh.getMaxRows() - 1, 1).setDataValidation(rule);
  }
  return sh;
}

/** 처음 한 번 실행: 시트 탭 만들기 + 권한 허용(메일 알림 포함) */
function setup() {
  sheet_();
  MailApp.getRemainingDailyQuota();
  SpreadsheetApp.getActiveSpreadsheet().toast('의견함 준비 완료. 이제 [배포] > [새 배포]를 진행하세요.');
}

function out_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

/* 시트 수식 주입 방지: = + - @ 로 시작하면 글자로 저장 */
function safe_(v, n) {
  let s = String(v == null ? '' : v).replace(/\r/g, '').slice(0, n);
  if (/^[=+\-@]/.test(s)) s = "'" + s;
  return s;
}

function kst_(d) { return Utilities.formatDate(d || new Date(), 'Asia/Seoul', 'yyyy-MM-dd HH:mm'); }

function doGet() {
  return out_({ ok: true, msg: 'SJ 의견함 동작 중' });
}

function doPost(e) {
  let d;
  try { d = JSON.parse(e.postData.contents); } catch (err) { return out_({ ok: false, msg: '잘못된 요청' }); }
  if (d.action === 'submit') return submit_(d);
  if (d.action === 'list' || d.action === 'update') {
    const pw = PropertiesService.getScriptProperties().getProperty('ADMIN_PW');
    if (!pw || String(d.pw || '') !== pw) {
      Utilities.sleep(800);
      return out_({ ok: false, msg: '비밀번호가 맞지 않습니다' });
    }
    return d.action === 'list' ? list_() : update_(d);
  }
  return out_({ ok: false, msg: '알 수 없는 요청' });
}

function submit_(d) {
  if (d.hp) return out_({ ok: true });                       // 자동입력 봇(숨은 칸 채움): 저장 안 하고 성공처럼 응답
  const text = String(d.text || '').trim();
  if (text.length < 2) return out_({ ok: false, msg: '내용을 적어 주세요' });
  if (Number(d.ms || 0) < 1500) return out_({ ok: false, msg: '너무 빨리 보냈습니다. 다시 눌러 주세요' });
  if ((text.match(/https?:\/\//g) || []).length > 3) return out_({ ok: false, msg: '링크가 너무 많습니다' });
  const cid = String(d.cid || 'none').replace(/[^a-z0-9]/gi, '').slice(0, 30) || 'none';
  const today = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyyMMdd');
  const cache = CacheService.getScriptCache();
  const props = PropertiesService.getScriptProperties();
  const lock = LockService.getScriptLock();
  try { lock.waitLock(10000); } catch (err) { return out_({ ok: false, msg: '잠시 뒤 다시 시도해 주세요' }); }
  try {
    if (cache.get('g_' + cid)) return out_({ ok: false, msg: '조금 뒤에 다시 보내 주세요' });
    const cnt = Number(cache.get('d_' + cid + today) || 0);
    if (cnt >= CID_DAY_CAP) return out_({ ok: false, msg: '오늘은 이 기기에서 더 보낼 수 없습니다' });
    const dayKey = 'day_' + today, day = Number(props.getProperty(dayKey) || 0);
    if (day >= DAY_CAP) return out_({ ok: false, msg: '오늘 접수량이 많아 잠시 닫혔습니다. 내일 다시 보내 주세요' });

    const sh = sheet_();
    const id = 'F' + Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyMMddHHmmss') + Math.floor(Math.random() * 90 + 10);
    const row = [id, kst_(), safe_(d.site, 60), CATS[d.cat] || '', safe_(text, 1000), safe_(d.contact, 60),
      safe_(d.page, 80), safe_(d.url, 300), safe_(d.dev, 40), '접수', '', '', cid];
    sh.appendRow(row);
    cache.put('g_' + cid, '1', CID_GAP_SEC);
    cache.put('d_' + cid + today, String(cnt + 1), 21600);
    props.setProperty(dayKey, String(day + 1));
    if (day === 0) props.getKeys().forEach(function (k) { if (/^day_/.test(k) && k !== dayKey) props.deleteProperty(k); });
    notify_(row);
    return out_({ ok: true, id: id });
  } finally {
    lock.releaseLock();
  }
}

function notify_(row) {
  try {
    if (String(PropertiesService.getScriptProperties().getProperty('NOTIFY') || '').toLowerCase() === 'off') return;
    const to = Session.getEffectiveUser().getEmail();
    if (!to) return;
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    MailApp.sendEmail({
      to: to,
      subject: '[이거 고쳐줘] ' + row[2] + (row[3] ? ' · ' + row[3] : ''),
      body: '사이트: ' + row[2] + '\n분류: ' + (row[3] || '-') + '\n시각: ' + row[1] + '\n화면: ' + row[6] + '\n주소: ' + row[7] +
        '\n기기: ' + row[8] + '\n연락처: ' + (row[5] || '-') + '\n\n' + row[4] + '\n\n시트 열기: ' + ss.getUrl() +
        '\n관리 페이지: https://bluelagoon1222.github.io/feedback/admin.html'
    });
  } catch (err) { /* 알림 실패해도 접수는 유지 */ }
}

function list_() {
  const sh = sheet_();
  const n = sh.getLastRow() - 1;
  if (n < 1) return out_({ ok: true, items: [] });
  const v = sh.getRange(2, 1, n, HEAD.length).getDisplayValues();
  const items = v.filter(function (r) { return r[0]; }).map(function (r) {
    return { id: r[0], at: r[1], site: r[2], cat: r[3], text: r[4], contact: r[5], page: r[6], url: r[7], dev: r[8], status: r[9] || '접수', memo: r[10], done: r[11] };
  }).reverse();
  return out_({ ok: true, items: items, sheet: SpreadsheetApp.getActiveSpreadsheet().getUrl() });
}

function update_(d) {
  const sh = sheet_();
  const n = sh.getLastRow() - 1;
  if (n < 1) return out_({ ok: false, msg: '없는 항목' });
  const ids = sh.getRange(2, COL.id, n, 1).getValues();
  for (let i = 0; i < ids.length; i++) {
    if (String(ids[i][0]) !== String(d.id)) continue;
    const r = i + 2;
    if (d.status != null) {
      if (STATUS.indexOf(d.status) < 0) return out_({ ok: false, msg: '상태 값 오류' });
      sh.getRange(r, COL.status).setValue(d.status);
      sh.getRange(r, COL.done).setValue(d.status === '완료' ? kst_() : '');
    }
    if (d.memo != null) sh.getRange(r, COL.memo).setValue(safe_(d.memo, 500));
    return out_({ ok: true });
  }
  return out_({ ok: false, msg: '없는 항목' });
}

/* 시트에서 직접 상태를 '완료'로 바꿔도 완료시각이 자동으로 찍힘 */
function onEdit(e) {
  try {
    const sh = e.range.getSheet();
    if (sh.getName() !== SHEET || e.range.getColumn() !== COL.status || e.range.getRow() < 2) return;
    sh.getRange(e.range.getRow(), COL.done).setValue(e.value === '완료' ? kst_() : '');
  } catch (err) { }
}
