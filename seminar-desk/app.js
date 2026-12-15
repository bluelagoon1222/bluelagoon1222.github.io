/* Seminar Desk – mobile web app */
(function () {
  'use strict';
  var API = (window.SD_API_URL || '').trim();
  var DEMO = !API;
  var UA = navigator.userAgent;
  var IOS = /iPhone|iPad|iPod/i.test(UA), ANDROID = /Android/i.test(UA);
  var KAKAO = /KAKAOTALK/i.test(UA);
  var INAPP = KAKAO || /NAVER\(inapp|Line\/|Instagram|FBAN|FBAV|DaumApps|BAND\//i.test(UA);
  // KakaoTalk's in-app browser has no share sheet: reopen this page in the phone's normal browser once.
  if (KAKAO) { try { if (!sessionStorage.getItem('sd_ext')) { sessionStorage.setItem('sd_ext', '1'); location.href = 'kakaotalk://web/openExternal?url=' + encodeURIComponent(location.href.split('#')[0]); } } catch (e) { } }
  var S = {
    pin: window.SD_PIN || localStorage.getItem('sd_pin') || '', me: localStorage.getItem('sd_me') || '',
    staff: [], events: [], demand: [], ev: null, guests: [], tasks: [], files: [], logs: [],
    tab: 'home', gFilter: 'all', tFilter: 'all', tpl: 0, msgGuest: '', busy: false, modal: false
  };
  var $app = document.getElementById('app');
  var CACHE = {};

  /* ---------- utils ---------- */
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function pad(n) { return ('0' + n).slice(-2); }
  function today() { var d = new Date(); return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function nowStr() { var d = new Date(); return today() + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()); }
  var WD = ['일', '월', '화', '수', '목', '금', '토'];
  function fmtDate(d) { if (!d) return ''; var p = d.slice(0, 10).split('-'); var dt = new Date(+p[0], +p[1] - 1, +p[2]); return (+p[1]) + '/' + (+p[2]) + '(' + WD[dt.getDay()] + ')'; }
  function fmtDateLong(d) { if (!d) return ''; var p = d.slice(0, 10).split('-'); var dt = new Date(+p[0], +p[1] - 1, +p[2]); return (+p[1]) + '월 ' + (+p[2]) + '일(' + WD[dt.getDay()] + ')'; }
  function fmtTime(t) { if (!t) return ''; var p = t.split(':'), h = +p[0], m = +p[1]; return (h < 12 ? '오전 ' : '오후 ') + (h % 12 || 12) + '시' + (m ? ' ' + m + '분' : ''); }
  function dday(d) { var n = sdDays(today(), d); return n === 0 ? 'D-DAY' : n > 0 ? 'D-' + n : 'D+' + (-n); }
  function honor(g) { var t = (g.title || '').trim(); if (!t || t === '고객') return '고객님'; return /님$/.test(t) ? t : t + '님'; }
  function fullName(g) { return g.name + ' ' + honor(g); }
  function blind(n) { n = String(n || ''); if (n.length <= 1) return n; if (n.length === 2) return n[0] + '*'; return n[0] + '*'.repeat(n.length - 2) + n.slice(-1); }
  function maskPhone(p) { var d = String(p || '').replace(/\D/g, ''); if (d.length < 8) return p || ''; return d.slice(0, 3) + '-****-' + d.slice(-4); }
  function fmtPhone(p) { var d = String(p || '').replace(/\D/g, ''); if (d.length === 11) return d.slice(0, 3) + '-' + d.slice(3, 7) + '-' + d.slice(7); if (d.length === 10) return d.slice(0, 3) + '-' + d.slice(3, 6) + '-' + d.slice(6); return p; }
  function staffPhone(name) { var s = S.staff.filter(function (x) { return x.name === name; })[0]; return s && s.phone ? s.phone : ''; }
  function isAdmin() { var s = S.staff.filter(function (x) { return x.name === S.me; })[0]; return s && /관리자|총괄/.test(s.role || ''); }
  function toast(msg) { var t = document.createElement('div'); t.className = 'toast'; t.textContent = msg; document.body.appendChild(t); setTimeout(function () { t.classList.add('on'); }, 10); setTimeout(function () { t.classList.remove('on'); setTimeout(function () { t.remove(); }, 300); }, 2200); }
  function templates() { try { var t = JSON.parse(S.ev.templates || ''); if (t && t.length) return t; } catch (e) { } return JSON.parse(JSON.stringify(SD_DEFAULT_TEMPLATES)); }
  function RO() { return S.ev && S.ev.status === '종료'; }

  /* ---------- data layer ---------- */
  var LocalStore = {
    db: function () { try { return JSON.parse(localStorage.getItem('sd_demo_db')) || null; } catch (e) { return null; } },
    save: function (db) { localStorage.setItem('sd_demo_db', JSON.stringify(db)); },
    all: function (n) { var db = this.db(); return (db[n] || []).slice(); },
    upsert: function (n, row) {
      var db = this.db(); db[n] = db[n] || []; var i = db[n].findIndex(function (r) { return r.id === row.id; });
      var cur = i >= 0 ? db[n][i] : {}; var o = {}; SD_SCHEMA[n].forEach(function (k) { o[k] = (k in row) ? row[k] : (cur[k] || ''); });
      if (i >= 0) db[n][i] = o; else db[n].push(o); this.save(db); return o;
    },
    remove: function (n, id) { var db = this.db(); db[n] = (db[n] || []).filter(function (r) { return r.id !== id; }); this.save(db); }
  };
  function demoSeed() {
    if (LocalStore.db()) return;
    var db = {}; Object.keys(SD_SCHEMA).forEach(function (k) { db[k] = []; }); LocalStore.save(db);
    ['샘플PB가', '샘플PB나', '샘플PB다'].forEach(function (n, i) { LocalStore.upsert('staff', { id: sdUid(), name: n, phone: '010-0000-000' + i, role: i ? '' : '관리자' }); });
    var ev = { id: sdUid(), title: '샘플 세미나 (데모)', date: sdAddDays(today(), 10), time: '15:30', place: '샘플 지점 3층', address: '서울 강남구 샘플로 1', parking: '건물 주차장, 차량번호 사전 등록', program: '1부 시장 전망\n2부 상품 소개', capacity: '8', gift: '와인', deadline: sdAddDays(today(), 9), status: '준비중', memo: '', costs: '', templates: JSON.stringify(SD_DEFAULT_TEMPLATES), createdAt: nowStr(), closedAt: '' };
    LocalStore.upsert('events', ev);
    ['홍길동|대표', '김샘플|고객', '이예시|교수', '박데모|'].forEach(function (x, i) {
      var p = x.split('|'); LocalStore.upsert('guests', { id: sdUid(), eventId: ev.id, slot: String(i + 1), pb: ['샘플PB가', '샘플PB나'][i % 2], name: p[0], title: p[1], phone: '01012345678', companions: '0', car: i % 2 ? 'Y' : '', carNo: i === 1 ? '12가3456' : '', status: i ? '신청' : '확정', memo: '', sent: '', checkin: '' });
    });
    [['자료', '세미나 자료 준비', '샘플PB가', -1], ['케이터링', '케이터링 예약', '샘플PB나', 2], ['주차', '주차 사전 등록', '샘플PB다', 9]].forEach(function (t, i) {
      LocalStore.upsert('tasks', { id: sdUid(), eventId: ev.id, order: String(i + 1), area: t[0], title: t[1], owner: t[2], due: sdAddDays(today(), t[3]), done: '', doneBy: '', doneAt: '', memo: '' });
    });
  }
  function call(action, payload) {
    var req = Object.assign({ action: action, pin: S.pin, who: S.me }, payload || {});
    if (DEMO) {
      return new Promise(function (res, rej) {
        try {
          demoSeed();
          res(sdHandle(LocalStore, req, { pin: S.pin || '0000', now: nowStr, saveFile: function (n) { return { id: '', url: '#demo-' + encodeURIComponent(n) }; } }));
        } catch (e) { rej(e); }
      });
    }
    return fetch(API, { method: 'POST', body: JSON.stringify(req) }).then(function (r) { return r.json(); }).then(function (j) {
      if (!j.ok) throw new Error(j.error || '오류'); return j.data;
    });
  }
  function run(p, okMsg) {
    S.busy = true; spin(true);
    return p.then(function (d) { S.busy = false; spin(false); if (okMsg) toast(okMsg); return d; })
      .catch(function (e) { S.busy = false; spin(false); toast('⚠ ' + e.message); if (/PIN/.test(e.message) && !window.SD_PIN) { logout(); } throw e; });
  }
  function spin(on) { document.body.classList.toggle('loading', !!on); }

  function loadHome() {
    return run(call('bootstrap')).then(function (d) { S.staff = d.staff; S.events = d.events; S.demand = d.demand; });
  }
  function loadEvent(id, quiet) {
    var p = call('event', { eventId: id });
    return (quiet ? p : run(p)).then(function (d) {
      CACHE[d.event.id] = d;
      if (S.tab === 'home' && !S.opening) return; // user already went back to the list
      S.ev = d.event; S.guests = d.guests; S.tasks = d.tasks; S.files = d.files; S.logs = d.logs;
      var i = S.events.findIndex(function (e) { return e.id === d.event.id; }); if (i >= 0) S.events[i] = d.event;
    });
  }
  function save(sheet, row, log, msg) {
    return run(call('upsert', { sheet: sheet, row: row, log: log }), msg).then(function (r) { return refreshAfter().then(function () { return r; }); });
  }
  function refreshAfter() { return S.ev ? loadEvent(S.ev.id, true).then(render) : loadHome().then(render); }

  /* ---------- derived ---------- */
  function active() { return S.guests.filter(function (g) { return g.status !== '교체됨'; }); }
  function stats() {
    var a = active(), cap = +S.ev.capacity || 0;
    var going = a.filter(function (g) { return g.status !== '불참'; });
    var st = {
      cap: cap, total: a.length, confirmed: a.filter(function (g) { return g.status === '확정'; }).length,
      applied: a.filter(function (g) { return g.status === '신청'; }).length, absent: a.filter(function (g) { return g.status === '불참'; }).length,
      heads: going.reduce(function (s, g) { return s + 1 + (+g.companions || 0); }, 0),
      cars: going.filter(function (g) { return g.car === 'Y'; }).length,
      carMissing: going.filter(function (g) { return g.car === 'Y' && !g.carNo; }).length,
      noPhone: going.filter(function (g) { return !g.phone; }).length,
      checkin: a.filter(function (g) { return g.checkin; }).length,
      tasksDone: S.tasks.filter(function (t) { return t.done; }).length, tasks: S.tasks.length
    };
    st.empty = Math.max(0, cap - going.length);
    return st;
  }
  function warnings() {
    var w = [], t = today(), st = stats();
    S.tasks.forEach(function (k) { if (!k.done && k.due && k.due < t) w.push('업무 마감 지남: ' + k.title + ' (' + k.owner + ', ' + fmtDate(k.due) + ')'); });
    if (st.empty) w.push('빈 자리 ' + st.empty + '석');
    if (st.carMissing) w.push('차량번호 미입력 ' + st.carMissing + '명');
    if (st.noPhone) w.push('연락처 미입력 ' + st.noPhone + '명');
    if (S.ev.deadline && t >= sdAddDays(S.ev.deadline, -1) && st.applied) w.push('최종 확정 안 된 고객 ' + st.applied + '명');
    return w;
  }

  /* ---------- render ---------- */
  function render() {
    if (!S.pin || !S.me) return renderLogin();
    if (S.tab === 'home' || !S.ev) { saveNav(); return renderHome(); }
    renderEvent(); saveNav();
  }
  // Remember where the user was, so that coming back after sharing to KakaoTalk (or after the phone
  // closed the page) reopens the same seminar, tab, message and customer.
  function saveNav() {
    try { localStorage.setItem('sd_nav', JSON.stringify({ ev: S.ev ? S.ev.id : '', tab: S.ev ? S.tab : 'home', tpl: S.tpl, g: S.msgGuest, gf: S.gFilter, at: Date.now() })); } catch (e) { }
  }
  function loadNav() {
    try { var n = JSON.parse(localStorage.getItem('sd_nav') || 'null'); if (n && Date.now() - n.at < 3 * 3600 * 1000) return n; } catch (e) { }
    return null;
  }
  function shell(head, body, nav) {
    var ext = KAKAO ? 'kakaotalk://web/openExternal?url=' + encodeURIComponent(location.href.split('#')[0]) : '';
    var inapp = INAPP ? '<div class="demo">카톡·앱 안에서 열린 화면이라 [카톡·공유]가 안 됩니다. ' + (KAKAO ? '<a href="' + ext + '"><b>크롬·사파리로 열기</b></a>' : '오른쪽 위 ⋮ 메뉴 → <b>다른 브라우저로 열기</b>') + '</div>' : '';
    $app.innerHTML = inapp + (DEMO ? '<div class="demo">데모 모드 — 서버 연결 전 미리보기입니다 (샘플 데이터)</div>' : '') + head + '<main>' + body + '</main>' + (nav || '');
  }

  function renderLogin() {
    if (S.pin && !S.staff.length && !S.loadingStaff) { S.loadingStaff = true; loadHome().then(function () { S.loadingStaff = false; render(); }).catch(function () { S.loadingStaff = false; }); }
    var step2 = S.pin && S.staff.length;
    shell('<header class="top center"><div class="brand">대치WM <b>Seminar Desk</b></div></header>',
      '<div class="card login">' +
      (step2 ? '<h2>본인 이름을 선택하세요</h2><div class="names">' + S.staff.map(function (s) { return '<button class="chip big" data-me="' + esc(s.name) + '">' + esc(s.name) + '</button>'; }).join('') + '</div>' +
        '<p class="hint">선택한 이름으로 입력·체크 기록이 남습니다.</p>'
        : '<h2>지점 공용 PIN 입력</h2><input id="pin" type="password" inputmode="numeric" placeholder="숫자 비밀번호" autocomplete="off">' +
        '<button class="btn primary full" id="pinGo">들어가기</button>' + (DEMO ? '<p class="hint">데모 모드: 아무 숫자나 입력하세요.</p>' : '')) +
      '</div>');
    if (step2) {
      $app.querySelectorAll('[data-me]').forEach(function (b) { b.onclick = function () { S.me = b.dataset.me; localStorage.setItem('sd_me', S.me); S.tab = 'home'; enter(); }; });
    } else {
      var go = function () {
        var v = document.getElementById('pin').value.trim(); if (!v) return;
        S.pin = v; if (DEMO) { localStorage.setItem('sd_demo_pin', v); }
        loadHome().then(function () { localStorage.setItem('sd_pin', v); render(); }).catch(function () { S.pin = ''; });
      };
      document.getElementById('pinGo').onclick = go;
      document.getElementById('pin').onkeydown = function (e) { if (e.key === 'Enter') go(); };
    }
  }
  function logout() { S.pin = window.SD_PIN || ''; S.me = ''; localStorage.removeItem('sd_pin'); localStorage.removeItem('sd_me'); S.tab = 'home'; S.ev = null; render(); }

  function renderHome() {
    var evs = S.events.slice().sort(function (a, b) { return a.date < b.date ? 1 : -1; });
    var open = evs.filter(function (e) { return e.status !== '종료'; }).sort(function (a, b) { return a.date < b.date ? -1 : 1; }), closed = evs.filter(function (e) { return e.status === '종료'; });
    function card(e) {
      var cs = {}; try { cs = JSON.parse(e.costs || '{}'); } catch (x) { }
      return '<button class="evcard ' + (e.status === '종료' ? 'closed' : '') + '" data-ev="' + e.id + '">' +
        '<div class="evtop"><span class="dd">' + (e.status === '종료' ? '종료' : dday(e.date)) + '</span><span class="muted">' + fmtDate(e.date) + ' ' + esc(e.time) + '</span></div>' +
        '<div class="evtitle">' + esc(e.title) + '</div><div class="muted">' + esc(e.place) + ' · 정원 ' + esc(e.capacity) + '명' +
        (cs.attended ? ' · 실제 참석 ' + cs.attended + '명' : '') + '</div></button>';
    }
    shell('<header class="top"><div class="brand">대치WM <b>Seminar Desk</b></div><button class="icon" id="settings" aria-label="설정">⚙</button></header>',
      '<div class="hello">' + esc(S.me) + '님, 안녕하세요.</div>' +
      '<div class="sec-h"><h3>진행 중인 세미나</h3><button class="btn sm primary" id="newEv">+ 새 세미나</button></div>' +
      (open.length ? open.map(card).join('') : '<div class="empty">진행 중인 세미나가 없습니다.</div>') +
      '<div class="sec-h"><h3>다음 세미나 수요</h3><button class="btn sm" id="addDem">+ 추가</button></div>' +
      '<div class="card">' + (S.demand.length ? '<table class="tbl"><tr><th>직원</th><th>인원</th><th>메모</th><th></th></tr>' + S.demand.map(function (d) {
        return '<tr><td>' + esc(d.who) + '</td><td>' + esc(d.count) + '</td><td class="muted">' + esc(d.memo) + '</td><td><button class="x" data-deldem="' + d.id + '">×</button></td></tr>';
      }).join('') + '</table>' : '<div class="muted">등록된 수요가 없습니다.</div>') + '</div>' +
      '<div class="sec-h"><h3>보관함 (종료된 세미나)</h3></div>' +
      (closed.length ? closed.map(card).join('') : '<div class="empty">아직 종료된 세미나가 없습니다.</div>'));
    $app.querySelectorAll('[data-ev]').forEach(function (b) { b.onclick = function () { openEvent(b.dataset.ev); }; });
    document.getElementById('newEv').onclick = newEventModal;
    document.getElementById('settings').onclick = settingsModal;
    document.getElementById('addDem').onclick = function () {
      modal('<h3>다음 세미나 수요 추가</h3>' + field('who', '직원', S.me) + field('count', '초대 가능 인원', '', 'text', '예: 2명') + field('memo', '메모', ''), function (v) {
        return save('demand', { who: v.who, count: v.count, memo: v.memo }, '', '추가했습니다');
      });
    };
    $app.querySelectorAll('[data-deldem]').forEach(function (b) { b.onclick = function () { if (confirm('삭제할까요?')) run(call('delete', { sheet: 'demand', id: b.dataset.deldem })).then(refreshAfter); }; });
  }
  function openEvent(id, noPush, tab) {
    if (S.opening) return;
    if (!noPush) { try { history.pushState({ ev: id }, '', '#event'); } catch (e) { } }
    var c = CACHE[id];
    if (c) { // show the last copy instantly, refresh quietly
      S.ev = c.event; S.guests = c.guests; S.tasks = c.tasks; S.files = c.files; S.logs = c.logs;
      S.tab = tab || 'dash'; render(); window.scrollTo(0, 0);
      loadEvent(id, true).then(function () { if (S.ev && S.ev.id === id && !S.modal) render(); }).catch(function () { });
      return;
    }
    S.opening = true; S.tab = tab || 'dash';
    $app.querySelector('main') && ($app.querySelector('main').innerHTML = '<div class="loadingbox"><div class="spinner"></div>세미나 불러오는 중…</div>');
    loadEvent(id).then(function () { S.opening = false; S.tab = tab || 'dash'; render(); window.scrollTo(0, 0); })
      .catch(function () { S.opening = false; S.tab = 'home'; S.ev = null; render(); });
  }
  function goHome() {
    closeModal(); S.tab = 'home'; S.ev = null; render(); window.scrollTo(0, 0);
    loadHome().then(function () { if (S.tab === 'home') render(); }).catch(function () { });
  }
  window.addEventListener('popstate', function () { if (S.modal) { closeModal(); return; } if (S.ev) goHome(); });

  var TABS = [['dash', '현황', '◎'], ['guests', '고객명단', '☰'], ['tasks', '업무', '✓'], ['files', '자료실', '⇩'], ['msg', '문자', '✉']];
  function renderEvent() {
    var e = S.ev;
    var head = '<header class="top"><button class="icon" id="back" aria-label="목록">‹</button><div class="ttl"><div class="evt">' + esc(e.title) + '</div><div class="muted sm">' +
      fmtDate(e.date) + ' ' + esc(e.time) + ' · ' + (RO() ? '종료됨(읽기 전용)' : dday(e.date)) + '</div></div><button class="icon" id="evMenu" aria-label="행사 관리">⋯</button></header>';
    var nav = '<nav class="tabs">' + TABS.map(function (t) { return '<button class="' + (S.tab === t[0] ? 'on' : '') + '" data-tab="' + t[0] + '"><span>' + t[2] + '</span>' + t[1] + '</button>'; }).join('') + '</nav>';
    var body = { dash: viewDash, guests: viewGuests, tasks: viewTasks, files: viewFiles, msg: viewMsg }[S.tab]();
    shell(head, body, nav);
    document.getElementById('back').onclick = function () { if (history.state && history.state.ev) history.back(); else goHome(); };
    document.getElementById('evMenu').onclick = eventMenu;
    $app.querySelectorAll('[data-tab]').forEach(function (b) { b.onclick = function () { S.tab = b.dataset.tab; render(); window.scrollTo(0, 0); }; });
    ({ dash: bindDash, guests: bindGuests, tasks: bindTasks, files: bindFiles, msg: bindMsg }[S.tab])();
  }

  /* ----- 현황 ----- */
  function viewDash() {
    var st = stats(), w = warnings(), e = S.ev, pct = st.tasks ? Math.round(st.tasksDone / st.tasks * 100) : 0;
    var tpl = templates();
    var going = active().filter(function (g) { return g.status !== '불참'; });
    return '<div class="kpis">' +
      kpi('참석 확정', st.confirmed + '<small>/' + st.cap + '</small>', '신청 ' + st.applied + ' · 불참 ' + st.absent) +
      kpi('총 인원', st.heads + '<small>명</small>', '동반 포함') +
      kpi('주차', st.cars + '<small>대</small>', st.carMissing ? '<span class="red">번호 미입력 ' + st.carMissing + '</span>' : '번호 입력 완료') +
      kpi('업무 완료', pct + '<small>%</small>', st.tasksDone + '/' + st.tasks + '건') +
      '</div>' +
      '<div class="card ' + (w.length ? 'warn' : 'ok') + '"><h4>' + (w.length ? '확인 필요 ' + w.length + '건' : '누락 없음 ✓') + '</h4>' +
      (w.length ? '<ul>' + w.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>' : '') + '</div>' +
      '<div class="card"><h4>문자 발송 현황</h4><div class="sent-grid">' + tpl.map(function (t) {
        var n = going.filter(function (g) { return (g.sent || '').split(',').indexOf(t.key) >= 0; }).length;
        return '<div><span>' + esc(t.name) + '</span><b>' + n + '/' + going.length + '</b></div>';
      }).join('') + '</div></div>' +
      (sdDays(today(), e.date) <= 0 ? '<div class="card"><h4>당일 도착 체크</h4><div class="big-num">' + st.checkin + ' / ' + (st.confirmed + st.applied) + '명</div><p class="hint">고객명단 탭에서 [도착] 버튼으로 체크</p></div>' : '') +
      '<div class="card"><h4>행사 정보</h4><dl class="info">' +
      '<dt>일시</dt><dd>' + fmtDateLong(e.date) + ' ' + fmtTime(e.time) + '</dd><dt>장소</dt><dd>' + esc(e.place) + '<br><span class="muted">' + esc(e.address) + '</span></dd>' +
      '<dt>프로그램</dt><dd>' + esc(e.program).replace(/\n/g, '<br>') + '</dd><dt>주차</dt><dd>' + esc(e.parking) + '</dd><dt>사은품</dt><dd>' + esc(e.gift) + '</dd>' +
      '<dt>준비 마감</dt><dd>' + fmtDate(e.deadline) + '</dd>' + (e.memo ? '<dt>메모</dt><dd>' + esc(e.memo) + '</dd>' : '') + '</dl></div>' +
      '<div class="card"><h4>최근 변경</h4><ul class="log">' + (S.logs.slice(0, 12).map(function (l) {
        return '<li><span class="muted">' + esc(l.at.slice(5)) + '</span> <b>' + esc(l.who) + '</b> ' + esc(l.text) + '</li>';
      }).join('') || '<li class="muted">기록 없음</li>') + '</ul></div>';
  }
  function kpi(label, val, sub) { return '<div class="kpi"><div class="kl">' + label + '</div><div class="kv">' + val + '</div><div class="ks">' + sub + '</div></div>'; }
  function bindDash() { }

  /* ----- 고객명단 ----- */
  var GF = [['all', '전체'], ['mine', '내 고객'], ['신청', '신청'], ['확정', '확정'], ['불참', '불참'], ['car', '차량']];
  function viewGuests() {
    var a = active(), cap = +S.ev.capacity || 0, f = S.gFilter;
    var bySlot = {}; a.forEach(function (g) { bySlot[g.slot] = g; });
    var slots = []; var maxSlot = cap; a.forEach(function (g) { if (+g.slot > maxSlot) maxSlot = +g.slot; });
    for (var i = 1; i <= maxSlot; i++) slots.push(i);
    var cards = slots.map(function (n) {
      var g = bySlot[String(n)];
      if (!g) return f === 'all' ? '<div class="gcard emptyslot"><span class="slot">' + n + '</span><span class="muted">빈 자리</span>' + (RO() ? '' : '<button class="btn sm" data-addslot="' + n + '">고객 입력</button>') + '</div>' : '';
      if (f === 'mine' && g.pb !== S.me) return '';
      if (['신청', '확정', '불참'].indexOf(f) >= 0 && g.status !== f) return '';
      if (f === 'car' && g.car !== 'Y') return '';
      var mine = g.pb === S.me;
      return '<div class="gcard st-' + g.status + (g.checkin ? ' arrived' : '') + '"><span class="slot">' + n + '</span><div class="gmain">' +
        '<div class="gname">' + esc(g.name) + ' <span class="muted">' + esc(g.title) + '</span> <span class="badge b-' + g.status + '">' + g.status + '</span>' + (g.checkin ? ' <span class="badge b-in">도착</span>' : '') + '</div>' +
        '<div class="gsub">담당 ' + esc(g.pb) + (+g.companions ? ' · 동반 ' + g.companions + '명' : '') +
        (g.car === 'Y' ? ' · 🚗 ' + (g.carNo ? esc(g.carNo) : '<span class="red">번호 미입력</span>') : '') + '</div>' +
        '<div class="gsub">' + (g.phone ? (mine ? '<a href="tel:' + esc(g.phone) + '">' + esc(fmtPhone(g.phone)) + '</a>' : esc(maskPhone(g.phone))) : '<span class="muted">연락처 없음</span>') +
        (g.memo ? ' · ' + esc(g.memo) : '') + '</div></div>' +
        (RO() ? '' : '<div class="gact"><button class="btn sm ' + (g.status === '확정' ? 'ok' : 'confirm') + '" data-conf="' + g.id + '">' + (g.status === '확정' ? '✓ 확정됨' : '참석 확정') + '</button><button class="btn sm" data-edit="' + g.id + '">수정</button><button class="btn sm ghost" data-rep="' + g.id + '">교체</button>' +
          '<button class="btn sm ' + (g.checkin ? 'primary' : 'ghost') + '" data-in="' + g.id + '">도착</button></div>') + '</div>';
    }).join('');
    var hist = S.guests.filter(function (g) { return g.status === '교체됨'; });
    return '<div class="chips">' + GF.map(function (x) { return '<button class="chip ' + (f === x[0] ? 'on' : '') + '" data-gf="' + x[0] + '">' + x[1] + '</button>'; }).join('') + '</div>' +
      (cards || '<div class="empty">해당 고객이 없습니다.</div>') +
      (RO() ? '' : '<button class="btn full" id="addGuest">+ 자리 추가 (정원 초과 시)</button>') +
      '<div class="card"><h4>내보내기</h4><button class="btn full" id="blindCopy">본사 발송용 블라인드 명단 복사</button><button class="btn full ghost" id="csv">명단 엑셀(CSV) 다운로드 · 내부용</button></div>' +
      (hist.length ? '<details class="card"><summary>교체 이력 ' + hist.length + '건</summary><ul class="log">' + hist.map(function (g) {
        return '<li>' + esc(g.slot) + '번 ' + esc(g.name) + ' ' + esc(g.title) + ' <span class="muted">(' + esc(g.pb) + ', ' + esc(g.replacedAt) + ' 교체)</span></li>';
      }).join('') + '</ul></details>' : '');
  }
  function guestForm(g, title) {
    g = g || {};
    var pbOpts = S.staff.map(function (s) { return '<option ' + ((g.pb || S.me) === s.name ? 'selected' : '') + '>' + esc(s.name) + '</option>'; }).join('');
    return '<h3>' + title + '</h3>' +
      '<label>관리 PB<select name="pb">' + pbOpts + '</select></label>' +
      '<div class="row2">' + field('name', '고객명', g.name) + field('title', '호칭', g.title, 'text', '대표, 교수, 고객 등') + '</div>' +
      field('phone', '휴대폰', g.phone, 'tel', '01012345678') +
      '<div class="row2"><label>동반 인원<select name="companions">' + [0, 1, 2, 3].map(function (n) { return '<option ' + (String(g.companions || 0) === String(n) ? 'selected' : '') + '>' + n + '</option>'; }).join('') + '</select></label>' +
      '<label>차량<select name="car"><option value="">없음</option><option value="Y" ' + (g.car === 'Y' ? 'selected' : '') + '>있음</option></select></label></div>' +
      field('carNo', '차량번호', g.carNo, 'text', '12가3456') +
      '<label>참석 상태<select name="status">' + ['신청', '확정', '불참'].map(function (s) { return '<option ' + ((g.status || '신청') === s ? 'selected' : '') + '>' + s + '</option>'; }).join('') + '</select></label>' +
      field('memo', '특이사항', g.memo, 'text', '식이 제한, 휠체어 등');
  }
  function bindGuests() {
    $app.querySelectorAll('[data-gf]').forEach(function (b) { b.onclick = function () { S.gFilter = b.dataset.gf; render(); }; });
    $app.querySelectorAll('[data-edit]').forEach(function (b) {
      b.onclick = function () {
        var g = S.guests.filter(function (x) { return x.id === b.dataset.edit; })[0];
        modal(guestForm(g, g.slot + '번 고객 수정'), function (v) {
          if (!v.name) { toast('고객명을 입력하세요'); return false; }
          v.id = g.id; v.phone = v.phone.replace(/\D/g, '');
          var chg = []; ['status', 'carNo', 'phone', 'companions', 'name'].forEach(function (k) { if ((g[k] || '') !== (v[k] || '') && !(k === 'companions' && (g[k] || '0') === v[k])) chg.push({ status: '상태 ' + v.status, carNo: '차량번호', phone: '연락처', companions: '동반 ' + v.companions + '명', name: '이름' }[k]); });
          return save('guests', v, chg.length ? g.slot + '번 ' + v.name + ': ' + chg.join(', ') : '', '저장했습니다');
        });
      };
    });
    $app.querySelectorAll('[data-rep]').forEach(function (b) {
      b.onclick = function () {
        var g = S.guests.filter(function (x) { return x.id === b.dataset.rep; })[0];
        modal(guestForm({ pb: g.pb }, g.slot + '번 자리 교체: ' + g.name + ' → 새 고객') + '<p class="hint">기존 고객은 교체 이력에 남습니다.</p>', function (v) {
          if (!v.name) { toast('새 고객명을 입력하세요'); return false; }
          v.phone = v.phone.replace(/\D/g, '');
          return run(call('replace', { id: g.id, row: v }), '교체했습니다').then(refreshAfter);
        });
      };
    });
    $app.querySelectorAll('[data-conf]').forEach(function (b) {
      b.onclick = function () {
        var g = S.guests.filter(function (x) { return x.id === b.dataset.conf; })[0];
        var to = g.status === '확정' ? '신청' : '확정';
        g.status = to; render(); // show the change at once, then save
        save('guests', { id: g.id, status: to }, g.slot + '번 ' + g.name + (to === '확정' ? ' 참석 확정' : ' 확정 취소'), to === '확정' ? g.name + ' 참석 확정' : '확정을 취소했습니다');
      };
    });
    $app.querySelectorAll('[data-in]').forEach(function (b) {
      b.onclick = function () {
        var g = S.guests.filter(function (x) { return x.id === b.dataset.in; })[0];
        var on = !g.checkin;
        save('guests', { id: g.id, checkin: on ? nowStr() : '', status: on && g.status === '신청' ? '확정' : g.status }, g.name + (on ? ' 도착' : ' 도착 취소'));
      };
    });
    var addSlot = function (n) {
      modal(guestForm({}, n + '번 자리 고객 입력'), function (v) {
        if (!v.name) { toast('고객명을 입력하세요'); return false; }
        v.eventId = S.ev.id; v.slot = String(n); v.phone = v.phone.replace(/\D/g, ''); v.sent = ''; v.checkin = '';
        return save('guests', v, n + '번 ' + v.name + ' 등록', '등록했습니다');
      });
    };
    $app.querySelectorAll('[data-addslot]').forEach(function (b) { b.onclick = function () { addSlot(b.dataset.addslot); }; });
    var ag = document.getElementById('addGuest');
    if (ag) ag.onclick = function () { var m = 0; S.guests.forEach(function (g) { m = Math.max(m, +g.slot); }); addSlot(Math.max(m, +S.ev.capacity) + 1); };
    document.getElementById('blindCopy').onclick = function () {
      var a = active().filter(function (g) { return g.status !== '불참'; }).sort(function (x, y) { return x.slot - y.slot; });
      var cnt = {}; a.forEach(function (g) { cnt[g.pb] = (cnt[g.pb] || 0) + 1; });
      var txt = '[' + S.ev.title + '] 참석 고객 명단 (' + fmtDate(S.ev.date) + ')\n총 ' + a.length + '명 (동반 포함 ' + stats().heads + '명)\n\n' +
        a.map(function (g, i) { return (i + 1) + '. ' + blind(g.name) + ' ' + (g.title || '') + ' (담당 ' + g.pb + ')'; }).join('\n') +
        '\n\n담당별: ' + Object.keys(cnt).map(function (k) { return k + ' ' + cnt[k]; }).join(', ');
      copy(txt).then(function () { toast('블라인드 명단을 복사했습니다'); });
    };
    document.getElementById('csv').onclick = function () {
      var rows = [['자리', '관리PB', '고객명', '호칭', '휴대폰', '동반', '차량', '차량번호', '상태', '도착', '특이사항']];
      S.guests.slice().sort(function (x, y) { return x.slot - y.slot; }).forEach(function (g) { rows.push([g.slot, g.pb, g.name, g.title, fmtPhone(g.phone), g.companions, g.car === 'Y' ? '있음' : '', g.carNo, g.status, g.checkin, g.memo]); });
      var csv = '﻿' + rows.map(function (r) { return r.map(function (c) { return '"' + String(c || '').replace(/"/g, '""') + '"'; }).join(','); }).join('\r\n');
      var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' })); a.download = S.ev.date + '_세미나명단.csv'; a.click();
    };
  }

  /* ----- 업무 ----- */
  function viewTasks() {
    var t = today(), f = S.tFilter;
    var list = S.tasks.slice().sort(function (a, b) { return (+a.order || 0) - (+b.order || 0); });
    if (f === 'mine') list = list.filter(function (k) { return (k.owner || '').indexOf(S.me) >= 0 || /각 WM|전원/.test(k.owner); });
    if (f === 'todo') list = list.filter(function (k) { return !k.done; });
    var st = stats();
    return '<div class="progress"><div style="width:' + (st.tasks ? st.tasksDone / st.tasks * 100 : 0) + '%"></div></div><div class="muted sm center">' + st.tasksDone + ' / ' + st.tasks + '건 완료</div>' +
      '<div class="chips">' + [['all', '전체'], ['mine', '내 업무'], ['todo', '미완료']].map(function (x) { return '<button class="chip ' + (f === x[0] ? 'on' : '') + '" data-tf="' + x[0] + '">' + x[1] + '</button>'; }).join('') + '</div>' +
      list.map(function (k) {
        var late = !k.done && k.due && k.due < t;
        return '<div class="task ' + (k.done ? 'done' : '') + (late ? ' late' : '') + '"><button class="check" data-chk="' + k.id + '" ' + (RO() ? 'disabled' : '') + '>' + (k.done ? '✓' : '') + '</button>' +
          '<div class="tmain" data-tedit="' + k.id + '"><div class="ttitle"><span class="area">' + esc(k.area) + '</span> ' + esc(k.title) + '</div>' +
          '<div class="tsub">' + esc(k.owner) + ' · 마감 ' + fmtDate(k.due) + (late ? ' <b class="red">지남</b>' : '') + '</div>' +
          (k.done ? '<div class="tsub okc">완료: ' + esc(k.doneBy) + ' ' + esc(k.doneAt.slice(5)) + '</div>' : '') +
          (k.memo ? '<div class="tsub">📝 ' + esc(k.memo) + '</div>' : '') + '</div></div>';
      }).join('') +
      (RO() ? '' : '<button class="btn full" id="addTask">+ 업무 추가</button>');
  }
  function taskForm(k) {
    k = k || {};
    return field('area', '분야', k.area, 'text', '케이터링, 자료, 주차 등') + field('title', '할 일', k.title) + field('owner', '담당자', k.owner) +
      field('due', '마감일', k.due, 'date') + field('memo', '메모', k.memo);
  }
  function bindTasks() {
    $app.querySelectorAll('[data-tf]').forEach(function (b) { b.onclick = function () { S.tFilter = b.dataset.tf; render(); }; });
    $app.querySelectorAll('[data-chk]').forEach(function (b) {
      b.onclick = function () {
        var k = S.tasks.filter(function (x) { return x.id === b.dataset.chk; })[0];
        var on = !k.done;
        save('tasks', { id: k.id, done: on ? 'Y' : '', doneBy: on ? S.me : '', doneAt: on ? nowStr() : '' }, (on ? '완료: ' : '완료 취소: ') + k.title, on ? '완료 체크했습니다' : '체크를 취소했습니다');
      };
    });
    if (RO()) return;
    $app.querySelectorAll('[data-tedit]').forEach(function (b) {
      b.onclick = function () {
        var k = S.tasks.filter(function (x) { return x.id === b.dataset.tedit; })[0];
        modal('<h3>업무 수정</h3>' + taskForm(k) + (isAdmin() ? '<button type="button" class="btn full danger" id="delTask">이 업무 삭제</button>' : '<p class="hint">삭제는 관리자·총괄만 가능합니다.</p>'), function (v) {
          v.id = k.id; return save('tasks', v, '업무 수정: ' + v.title, '저장했습니다');
        }, function (box) {
          var d = box.querySelector('#delTask'); if (d) d.onclick = function () { if (confirm('삭제할까요?')) { closeModal(); run(call('delete', { sheet: 'tasks', id: k.id, log: '업무 삭제: ' + k.title }), '삭제했습니다').then(refreshAfter); } };
        });
      };
    });
    document.getElementById('addTask').onclick = function () {
      modal('<h3>업무 추가</h3>' + taskForm({ due: S.ev.deadline }), function (v) {
        if (!v.title) { toast('할 일을 입력하세요'); return false; }
        var m = 0; S.tasks.forEach(function (x) { m = Math.max(m, +x.order || 0); });
        v.eventId = S.ev.id; v.order = String(m + 1); v.done = '';
        return save('tasks', v, '업무 추가: ' + v.title, '추가했습니다');
      });
    };
  }

  /* ----- 자료실 ----- */
  function viewFiles() {
    var list = S.files.slice().sort(function (a, b) { return a.uploadedAt < b.uploadedAt ? 1 : -1; });
    return (RO() ? '' : '<div class="card"><label class="upload"><input type="file" id="up" hidden><span>＋ 파일 올리기</span><small>PPT, PDF, 이미지 · 25MB 이하</small></label>' +
      '<button class="btn full ghost" id="addLink">링크로 등록 (구글드라이브·사내 링크 등)</button></div>') +
      (list.length ? list.map(function (f) {
        var sz = +f.size ? (f.size > 1048576 ? (f.size / 1048576).toFixed(1) + 'MB' : Math.round(f.size / 1024) + 'KB') : '';
        return '<div class="file ' + (f.final ? 'final' : '') + '"><div class="fmain"><a href="' + esc(f.url) + '" target="_blank" rel="noopener">' + esc(f.name) + '</a>' +
          (f.final ? ' <span class="badge b-final">FINAL</span>' : '') + '<div class="tsub">' + esc(f.uploader) + ' · ' + esc(f.uploadedAt.slice(5)) + (sz ? ' · ' + sz : '') + '</div></div>' +
          (RO() ? '' : '<div class="gact"><button class="btn sm ghost" data-final="' + f.id + '">' + (f.final ? 'FINAL 해제' : 'FINAL') + '</button><button class="x" data-delf="' + f.id + '">×</button></div>') + '</div>';
      }).join('') : '<div class="empty">등록된 자료가 없습니다.</div>');
  }
  function bindFiles() {
    if (RO()) return;
    document.getElementById('up').onchange = function (ev) {
      var f = ev.target.files[0]; if (!f) return;
      if (f.size > 25 * 1048576) { toast('25MB 이하 파일만 올릴 수 있습니다'); return; }
      var r = new FileReader();
      r.onload = function () {
        var b64 = String(r.result).split(',')[1];
        run(call('upload', { eventId: S.ev.id, name: f.name, mime: f.type, data: b64, size: f.size }), '업로드했습니다').then(refreshAfter);
      };
      r.readAsDataURL(f);
    };
    document.getElementById('addLink').onclick = function () {
      modal('<h3>링크로 자료 등록</h3>' + field('name', '자료 이름', '') + field('url', '링크 주소', '', 'url', 'https://'), function (v) {
        if (!v.name || !v.url) { toast('이름과 주소를 입력하세요'); return false; }
        return save('files', { eventId: S.ev.id, name: v.name, url: v.url, uploader: S.me, uploadedAt: nowStr(), final: '', size: '' }, '자료 링크 등록: ' + v.name, '등록했습니다');
      });
    };
    $app.querySelectorAll('[data-final]').forEach(function (b) {
      b.onclick = function () { var f = S.files.filter(function (x) { return x.id === b.dataset.final; })[0]; save('files', { id: f.id, final: f.final ? '' : 'Y' }, (f.final ? 'FINAL 해제: ' : 'FINAL 지정: ') + f.name); };
    });
    $app.querySelectorAll('[data-delf]').forEach(function (b) {
      b.onclick = function () { var f = S.files.filter(function (x) { return x.id === b.dataset.delf; })[0]; if (confirm(f.name + ' 을(를) 목록에서 삭제할까요?')) run(call('delete', { sheet: 'files', id: f.id, log: '자료 삭제: ' + f.name }), '삭제했습니다').then(refreshAfter); };
    });
  }

  /* ----- 문자 ----- */
  function fill(body, g) {
    var e = S.ev, pbName = g ? g.pb : S.me;
    var map = {
      '고객명': g ? fullName(g) : '고객님', 'PB명': pbName, 'PB연락처': fmtPhone(staffPhone(pbName)) || '',
      '행사명': e.title, '일시': fmtDateLong(e.date) + ' ' + fmtTime(e.time), '시간': fmtTime(e.time), '장소': e.place, '주소': e.address,
      '프로그램': e.program, '주차안내': e.parking + (g && g.carNo ? ' (차량 ' + g.carNo + ' 등록)' : ''), '차량번호': g && g.carNo ? g.carNo : '', '사은품': e.gift
    };
    return body.replace(/\{([^}]+)\}/g, function (m, k) { return k in map ? map[k] : m; }).replace(/\n{3,}/g, '\n\n');
  }
  function viewMsg() {
    var tpl = templates(), t = tpl[S.tpl] || tpl[0];
    var cand = active().filter(function (g) { return g.status !== '불참'; }).sort(function (x, y) { return x.slot - y.slot; });
    var mine = cand.filter(function (g) { return g.pb === S.me; });
    var list = mine.length ? mine : cand;
    if (S.msgGuest !== 'none' && (!S.msgGuest || !cand.some(function (g) { return g.id === S.msgGuest; }))) S.msgGuest = list[0] ? list[0].id : 'none';
    var g = cand.filter(function (x) { return x.id === S.msgGuest; })[0];
    var text = fill(t.body, g);
    function opt(x) { var sent = (x.sent || '').split(',').indexOf(t.key) >= 0; return '<option value="' + x.id + '" ' + (x.id === S.msgGuest ? 'selected' : '') + '>' + (sent ? '✓ ' : '') + x.slot + '. ' + esc(fullName(x)) + ' (' + esc(x.pb) + ')</option>'; }
    var sentMine = list.filter(function (x) { return (x.sent || '').split(',').indexOf(t.key) >= 0; }).length;
    return '<div class="chips wrap">' + tpl.map(function (x, i) { return '<button class="chip ' + (i === S.tpl ? 'on' : '') + '" data-tpl="' + i + '">' + esc(x.name) + '</button>'; }).join('') + '</div>' +
      '<label class="lbl">받는 고객 ' + (mine.length ? '<span class="muted">(내 고객 ' + sentMine + '/' + mine.length + ' 발송)</span>' : '') + '<select id="mg">' +
      (mine.length ? '<optgroup label="내 고객">' + mine.map(opt).join('') + '</optgroup><optgroup label="전체">' + cand.filter(function (x) { return x.pb !== S.me; }).map(opt).join('') + '</optgroup>' : cand.map(opt).join('')) +
      '<option value="none" ' + (S.msgGuest === 'none' ? 'selected' : '') + '>— 고객 지정 없이 보내기 (명단에 없는 고객·단체 안내) —</option></select></label>' +
      '<div class="preview" id="pv">' + esc(text) + '</div>' +
      (!g ? '<p class="hint">고객 지정 없이 보내면 {고객명} 자리에 \'고객님\'이 들어가고, [문자]를 누른 뒤 받는 사람을 직접 고르면 됩니다.</p>' : '') +
      (g && !g.phone ? '<p class="hint red">이 고객은 연락처가 없어 [문자] 버튼을 누르면 받는 사람을 직접 고르셔야 합니다.</p>' : '') +
      (/\{[^}]+\}/.test(text) ? '<p class="hint red">채워지지 않은 칸이 있습니다: ' + esc(text.match(/\{[^}]+\}/g).join(' ')) + '</p>' : '') +
      (!staffPhone(g ? g.pb : S.me) ? '<p class="hint red">PB 연락처가 비어 있습니다. 홈 ⚙ 설정에서 직원 연락처를 입력하세요.</p>' : '') +
      '<div class="sendbar"><button class="btn" id="cp">복사</button><a class="btn primary" id="sms" href="#">문자 보내기</a><button class="btn kakao" id="share">카톡·공유</button></div>' +
      (RO() ? '' : '<button class="btn full ghost" id="editTpl">이 안내문 문구 수정</button>') +
      '<p class="hint">보내고 나면 해당 고객에 ✓ 표시가 남고 현황 탭에 집계됩니다. 회사 태블릿은 복사가 막혀 있으니 개인 휴대폰에서 보내세요.</p>';
  }
  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).catch(fallback);
    return fallback();
    function fallback() { return new Promise(function (res) { var ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); } catch (e) { } ta.remove(); res(); }); }
  }
  function markSent(g, key) {
    if (!g || RO()) return;
    var arr = (g.sent || '').split(',').filter(Boolean); if (arr.indexOf(key) >= 0) return;
    arr.push(key); g.sent = arr.join(',');
    call('upsert', { sheet: 'guests', row: { id: g.id, sent: g.sent }, log: g.name + ' ' + (templates()[S.tpl] || {}).name + ' 발송' }).then(function () { loadEvent(S.ev.id, true); }).catch(function () { });
  }
  function bindMsg() {
    var tpl = templates(), t = tpl[S.tpl] || tpl[0];
    var g = S.guests.filter(function (x) { return x.id === S.msgGuest; })[0];
    var text = fill(t.body, g);
    $app.querySelectorAll('[data-tpl]').forEach(function (b) { b.onclick = function () { S.tpl = +b.dataset.tpl; render(); }; });
    document.getElementById('mg').onchange = function (e) { S.msgGuest = e.target.value; render(); };
    document.getElementById('cp').onclick = function () { copy(text).then(function () { toast('복사했습니다'); markSent(g, t.key); }); };
    var phone = g ? String(g.phone || '').replace(/\D/g, '') : '';
    var sms = document.getElementById('sms');
    sms.href = 'sms:' + phone + (IOS ? '&' : '?') + 'body=' + encodeURIComponent(text);
    sms.onclick = function () { markSent(g, t.key); };
    document.getElementById('share').onclick = function () {
      if (navigator.share) { navigator.share({ text: text }).then(function () { markSent(g, t.key); }).catch(function () { }); return; }
      copy(text).then(function () {
        markSent(g, t.key);
        if (ANDROID && !INAPP) { // Android browsers without the Web Share API: open the system share sheet directly
          location.href = 'intent:#Intent;action=android.intent.action.SEND;type=text/plain;S.android.intent.extra.TEXT=' + encodeURIComponent(text) + ';end';
          return;
        }
        toast(INAPP ? '앱 안 브라우저라 공유창을 열 수 없어 복사했습니다. 위 [크롬·사파리로 열기]를 눌러 주세요' : '복사했습니다. 카톡 대화방에 붙여넣으세요');
      });
    };
    var et = document.getElementById('editTpl');
    if (et) et.onclick = function () {
      modal('<h3>' + esc(t.name) + ' 문구 수정</h3><label>문구<textarea name="body" rows="12">' + esc(t.body) + '</textarea></label>' +
        '<p class="hint">자동으로 채워지는 칸: {고객명} {PB명} {PB연락처} {행사명} {일시} {시간} {장소} {주소} {프로그램} {주차안내} {차량번호} {사은품}</p>', function (v) {
          tpl[S.tpl].body = v.body;
          return save('events', { id: S.ev.id, templates: JSON.stringify(tpl) }, '안내문 수정: ' + t.name, '저장했습니다');
        });
    };
  }

  /* ----- 행사 관리 ----- */
  function eventForm(e) {
    e = e || {};
    return field('title', '행사명', e.title) + '<div class="row2">' + field('date', '날짜', e.date, 'date') + field('time', '시작 시간', e.time || '15:30', 'time') + '</div>' +
      field('place', '장소', e.place) + field('address', '주소·오시는 길', e.address) + field('parking', '주차 안내', e.parking) +
      '<label>프로그램<textarea name="program" rows="3">' + esc(e.program) + '</textarea></label>' +
      '<div class="row2">' + field('capacity', '정원', e.capacity || '20', 'number') + field('deadline', '준비 마감일', e.deadline, 'date') + '</div>' +
      field('gift', '사은품', e.gift) + field('memo', '메모', e.memo);
  }
  function eventMenu() {
    var e = S.ev, cs = {}; try { cs = JSON.parse(e.costs || '{}'); } catch (x) { }
    var st = stats();
    modal('<h3>행사 관리</h3>' +
      (RO() ? '' : '<button type="button" class="btn full" id="mInfo">행사 정보 수정</button>') +
      '<button type="button" class="btn full" id="mCost">결산 입력·보기</button>' +
      '<button type="button" class="btn full ghost" id="mPurge">개인정보 정리 (연락처·차량번호 삭제)</button>' +
      (e.status === '종료' ? (isAdmin() ? '<button type="button" class="btn full ghost" id="mReopen">다시 열기</button>' : '')
        : '<button type="button" class="btn full danger" id="mClose">행사 종료 → 보관함으로</button>') +
      '<p class="hint">종료하면 수정할 수 없는 기록으로 보관됩니다. 확정 ' + st.confirmed + '명 · 도착 ' + st.checkin + '명' + (cs.total ? ' · 총비용 ' + Number(cs.total).toLocaleString() + '원' : '') + '</p>', null, function (box) {
        var b;
        if ((b = box.querySelector('#mInfo'))) b.onclick = function () {
          closeModal(); modal('<h3>행사 정보 수정</h3>' + eventForm(e), function (v) { v.id = e.id; return save('events', v, '행사 정보 수정', '저장했습니다'); });
        };
        box.querySelector('#mCost').onclick = function () { closeModal(); costModal(); };
        box.querySelector('#mPurge').onclick = function () {
          if (confirm('이 행사 고객의 휴대폰·차량번호를 모두 지웁니다. 되돌릴 수 없습니다. 진행할까요?')) { closeModal(); run(call('purge', { eventId: e.id }), '정리했습니다').then(refreshAfter); }
        };
        if ((b = box.querySelector('#mClose'))) b.onclick = function () {
          if (!confirm('행사를 종료하고 보관함으로 옮길까요? 이후에는 읽기 전용입니다.')) return;
          closeModal(); save('events', { id: e.id, status: '종료', closedAt: nowStr() }, '행사 종료(보관)', '보관함으로 옮겼습니다');
        };
        if ((b = box.querySelector('#mReopen'))) b.onclick = function () { closeModal(); save('events', { id: e.id, status: '준비중', closedAt: '' }, '행사 다시 열기', '다시 열었습니다'); };
      });
  }
  function costModal() {
    var e = S.ev, cs = {}; try { cs = JSON.parse(e.costs || '{}'); } catch (x) { }
    var st = stats();
    var att = cs.attended || st.checkin || '';
    modal('<h3>결산</h3><div class="row2">' + field('invited', '신청 인원', cs.invited || (st.total - st.absent), 'number') + field('attended', '실제 참석', att, 'number') + '</div>' +
      '<p class="hint">도착 체크 ' + st.checkin + '명 기준 자동 입력. 노쇼 = 신청 − 실제 참석</p>' +
      '<div class="row2">' + field('catering', '케이터링(원)', cs.catering, 'number') + field('gift', '사은품(원)', cs.gift, 'number') + '</div>' +
      '<div class="row2">' + field('lecture', '강사료(원)', cs.lecture, 'number') + field('etc', '기타(원)', cs.etc, 'number') + '</div>' +
      '<label>잘된 점 · 개선할 점<textarea name="review" rows="4">' + esc(cs.review || '') + '</textarea></label>', RO() ? null : function (v) {
        v.total = ['catering', 'gift', 'lecture', 'etc'].reduce(function (s, k) { return s + (+v[k] || 0); }, 0);
        return save('events', { id: e.id, costs: JSON.stringify(v) }, '결산 입력', '저장했습니다');
      });
  }
  function newEventModal() {
    var src = S.events.slice().sort(function (a, b) { return a.date < b.date ? 1 : -1; });
    modal('<h3>새 세미나 만들기</h3>' + eventForm({}) +
      '<label>복사해 올 이전 세미나<select name="from"><option value="">없음 (기본 안내문만)</option>' + src.map(function (e, i) { return '<option value="' + e.id + '" ' + (i === 0 ? 'selected' : '') + '>' + fmtDate(e.date) + ' ' + esc(e.title) + '</option>'; }).join('') + '</select></label>' +
      '<p class="hint">업무 체크리스트와 문자 안내문을 가져오고, 마감일은 새 날짜 기준으로 다시 계산합니다. 고객명단은 가져오지 않습니다.</p>', function (v) {
        if (!v.title || !v.date) { toast('행사명과 날짜를 입력하세요'); return false; }
        var from = v.from; delete v.from;
        return run(call('clone', { fromId: from, event: v }), '만들었습니다').then(function (ne) { return loadHome().then(function () { openEvent(ne.id); }); });
      });
  }
  function settingsModal() {
    modal('<h3>설정</h3><p>현재 사용자: <b>' + esc(S.me) + '</b></p>' +
      '<h4>직원 목록 · 문자에 쓰일 연락처</h4><div class="stafflist">' + S.staff.map(function (s) {
        return '<div class="srow"><span>' + esc(s.name) + (s.role ? ' <small class="muted">' + esc(s.role) + '</small>' : '') + '</span><span class="muted">' + esc(fmtPhone(s.phone) || '연락처 없음') + '</span><button type="button" class="btn sm ghost" data-sedit="' + s.id + '">수정</button></div>';
      }).join('') + '</div><button type="button" class="btn full" id="sAdd">+ 직원 추가</button>' +
      '<button type="button" class="btn full ghost" id="sMe">사용자 이름 바꾸기</button><button type="button" class="btn full ghost" id="sOut">로그아웃</button>' +
      (DEMO ? '<button type="button" class="btn full danger" id="sReset">데모 데이터 초기화</button>' : ''), null, function (box) {
        function staffForm(s) {
          return field('name', '이름', s.name) + field('phone', '휴대폰 (고객 문자에 표시)', s.phone, 'tel') +
            (isAdmin() ? '<label>권한<select name="role">' + ['', '관리자', '총괄'].map(function (r) { return '<option value="' + r + '" ' + ((s.role || '') === r ? 'selected' : '') + '>' + (r || '일반') + '</option>'; }).join('') + '</select></label>' : '');
        }
        box.querySelectorAll('[data-sedit]').forEach(function (b) {
          b.onclick = function () {
            var s = S.staff.filter(function (x) { return x.id === b.dataset.sedit; })[0];
            closeModal(); modal('<h3>직원 정보</h3>' + staffForm(s), function (v) { v.id = s.id; return save('staff', v, '', '저장했습니다').then(loadHome); });
          };
        });
        box.querySelector('#sAdd').onclick = function () { closeModal(); modal('<h3>직원 추가</h3>' + staffForm({}), function (v) { if (!v.name) return false; return save('staff', v, '', '추가했습니다').then(loadHome); }); };
        box.querySelector('#sMe').onclick = function () { closeModal(); S.me = ''; localStorage.removeItem('sd_me'); render(); };
        box.querySelector('#sOut').onclick = function () { closeModal(); logout(); };
        var r = box.querySelector('#sReset'); if (r) r.onclick = function () { localStorage.removeItem('sd_demo_db'); location.reload(); };
      });
  }

  /* ---------- modal & form ---------- */
  function field(name, label, val, type, ph) {
    return '<label>' + label + '<input name="' + name + '" type="' + (type || 'text') + '" value="' + esc(val || '') + '" placeholder="' + esc(ph || '') + '"' + (type === 'tel' || type === 'number' ? ' inputmode="numeric"' : '') + '></label>';
  }
  function modal(html, onSave, onMount) {
    closeModal(); S.modal = true;
    var w = document.createElement('div'); w.className = 'modal-bg'; w.id = 'modal';
    w.innerHTML = '<form class="modal">' + html + '<div class="mbtns"><button type="button" class="btn ghost" id="mCancel">' + (onSave ? '취소' : '닫기') + '</button>' + (onSave ? '<button type="submit" class="btn primary">저장</button>' : '') + '</div></form>';
    document.body.appendChild(w); document.body.classList.add('noscroll');
    w.querySelector('#mCancel').onclick = closeModal;
    w.onclick = function (e) { if (e.target === w) closeModal(); };
    w.querySelector('form').onsubmit = function (e) {
      e.preventDefault(); if (!onSave) return;
      var v = {}; new FormData(e.target).forEach(function (val, k) { v[k] = String(val).trim(); });
      var r = onSave(v); if (r === false) return;
      closeModal(); if (r && r.catch) r.catch(function () { });
    };
    if (onMount) onMount(w);
  }
  function closeModal() { var m = document.getElementById('modal'); if (m) m.remove(); S.modal = false; document.body.classList.remove('noscroll'); }

  function enter() {
    var n = loadNav();
    if (n && n.ev && S.events.some(function (e) { return e.id === n.ev; })) {
      S.tpl = n.tpl || 0; S.msgGuest = n.g || ''; S.gFilter = n.gf || 'all';
      return openEvent(n.ev, false, n.tab && n.tab !== 'home' ? n.tab : 'dash');
    }
    if (n && n.tab === 'home') return render();
    var open = S.events.filter(function (e) { return e.status !== '종료'; });
    if (open.length === 1) openEvent(open[0].id); else render();
  }
  /* ---------- boot ---------- */
  setInterval(function () {
    if (document.hidden || S.modal || S.busy || !S.ev || !S.pin || S.tab === 'msg') return;
    loadEvent(S.ev.id, true).then(render).catch(function () { });
  }, 30000);
  document.addEventListener('visibilitychange', function () { if (!document.hidden && S.ev && !S.modal && S.tab !== 'msg') loadEvent(S.ev.id, true).then(render).catch(function () { }); });
  if ('serviceWorker' in navigator && location.protocol === 'https:') navigator.serviceWorker.register('sw.js').catch(function () { });

  if (S.pin) {
    loadHome().then(function () {
      if (!S.me) return render();
      enter();
    }).catch(function () { render(); });
  } else render();
})();
