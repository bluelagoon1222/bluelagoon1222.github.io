/* ===== Seminar Desk core (shared by Apps Script server and browser demo) ===== */
var SD_SCHEMA = {
  events: ['id', 'title', 'date', 'time', 'place', 'address', 'parking', 'program', 'capacity', 'gift', 'deadline', 'status', 'memo', 'costs', 'templates', 'createdAt', 'closedAt'],
  guests: ['id', 'eventId', 'slot', 'pb', 'name', 'title', 'phone', 'companions', 'car', 'carNo', 'status', 'memo', 'sent', 'checkin', 'replacedAt', 'updatedAt', 'updatedBy'],
  tasks: ['id', 'eventId', 'order', 'area', 'title', 'owner', 'due', 'done', 'doneBy', 'doneAt', 'memo'],
  files: ['id', 'eventId', 'name', 'url', 'driveId', 'uploader', 'uploadedAt', 'final', 'size'],
  logs: ['id', 'eventId', 'at', 'who', 'text'],
  demand: ['id', 'who', 'count', 'memo', 'at'],
  staff: ['id', 'name', 'phone', 'role']
};
var SD_WRITABLE = ['events', 'guests', 'tasks', 'files', 'demand', 'staff'];

var SD_DEFAULT_TEMPLATES = [
  { key: 't1', name: '① 참석 확정 안내', body: '[미래에셋증권 대치WM] {고객명}, 안녕하세요. {PB명}입니다.\n{행사명} 참석이 확정되어 안내드립니다.\n\n■ 일시: {일시}\n■ 장소: {장소}\n{주소}\n■ 프로그램\n{프로그램}\n\n차량으로 오시면 차량번호를 회신해 주세요. 주차 등록해 드리겠습니다.\n문의: {PB명} {PB연락처}' },
  { key: 't2', name: '② 리마인드 (전날)', body: '[미래에셋증권 대치WM] {고객명}, 내일 {일시} 세미나를 다시 한번 안내드립니다.\n■ 장소: {장소}\n{주소}\n■ 주차: {주차안내}\n일정에 변동이 생기시면 편하게 말씀해 주세요.\n{PB명} {PB연락처}' },
  { key: 't3', name: '③ 당일 오시는 길', body: '[미래에셋증권 대치WM] {고객명}, 오늘 {시간} 세미나에서 뵙겠습니다.\n■ 장소: {장소}\n{주소}\n■ 주차: {주차안내}\n도착하시면 {PB명} {PB연락처}로 연락 주세요.' },
  { key: 't4', name: '④ 감사 인사', body: '[미래에셋증권 대치WM] {고객명}, 오늘 바쁘신 중에 세미나에 함께해 주셔서 감사합니다.\n세미나 내용 관련 궁금하신 점이나 포트폴리오 상담이 필요하시면 언제든 연락 주세요.\n{PB명} {PB연락처}' }
];

function sdUid() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

function sdDays(a, b) { // days from date string a to b (yyyy-MM-dd)
  var pa = String(a).slice(0, 10).split('-'), pb = String(b).slice(0, 10).split('-');
  var da = Date.UTC(+pa[0], +pa[1] - 1, +pa[2]), db = Date.UTC(+pb[0], +pb[1] - 1, +pb[2]);
  return Math.round((db - da) / 86400000);
}
function sdAddDays(d, n) {
  var p = String(d).slice(0, 10).split('-');
  var t = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]) + n * 86400000);
  return t.getUTCFullYear() + '-' + ('0' + (t.getUTCMonth() + 1)).slice(-2) + '-' + ('0' + t.getUTCDate()).slice(-2);
}

function sdHandle(store, req, env) {
  if (String(req.pin || '') !== String(env.pin)) throw new Error('PIN이 올바르지 않습니다');
  var a = req.action, who = req.who || '';
  function log(eventId, text) {
    if (!text) return;
    store.upsert('logs', { id: sdUid(), eventId: eventId || '', at: env.now(), who: who, text: text });
  }
  function byEvent(sheet, id) { return store.all(sheet).filter(function (r) { return r.eventId === id; }); }

  if (a === 'ping') return { pong: true };
  if (a === 'bootstrap') {
    return { staff: store.all('staff'), events: store.all('events'), demand: store.all('demand') };
  }
  if (a === 'event') {
    var id = req.eventId;
    var ev = store.all('events').filter(function (e) { return e.id === id; })[0];
    if (!ev) throw new Error('행사를 찾을 수 없습니다');
    var logs = byEvent('logs', id).sort(function (x, y) { return x.at < y.at ? 1 : -1; }).slice(0, 80);
    return { event: ev, guests: byEvent('guests', id), tasks: byEvent('tasks', id), files: byEvent('files', id), logs: logs };
  }
  if (a === 'upsert') {
    if (SD_WRITABLE.indexOf(req.sheet) < 0) throw new Error('잘못된 요청');
    var row = {}; var src = req.row || {};
    SD_SCHEMA[req.sheet].forEach(function (k) { if (k in src) row[k] = src[k] == null ? '' : String(src[k]); });
    if (!row.id) row.id = sdUid();
    if (req.sheet === 'guests') { row.updatedAt = env.now(); row.updatedBy = who; }
    if (req.sheet === 'events' && !src.id) row.createdAt = env.now();
    if (req.sheet === 'demand' && !src.id) row.at = env.now();
    var saved = store.upsert(req.sheet, row);
    log(saved.eventId || (req.sheet === 'events' ? saved.id : ''), req.log);
    return saved;
  }
  if (a === 'delete') {
    if (SD_WRITABLE.indexOf(req.sheet) < 0) throw new Error('잘못된 요청');
    var old = store.all(req.sheet).filter(function (r) { return r.id === req.id; })[0];
    store.remove(req.sheet, req.id);
    log(old && old.eventId, req.log);
    return { id: req.id };
  }
  if (a === 'replace') { // replace guest in a slot, keep history
    var g = store.all('guests').filter(function (r) { return r.id === req.id; })[0];
    if (!g) throw new Error('고객을 찾을 수 없습니다');
    store.upsert('guests', { id: g.id, status: '교체됨', replacedAt: env.now(), updatedAt: env.now(), updatedBy: who });
    var n = req.row || {};
    var nr = { id: sdUid(), eventId: g.eventId, slot: g.slot, pb: n.pb || g.pb, name: n.name || '', title: n.title || '',
      phone: n.phone || '', companions: n.companions || '0', car: n.car || '', carNo: n.carNo || '', status: n.status || '신청',
      memo: n.memo || '', sent: '', checkin: '', updatedAt: env.now(), updatedBy: who };
    store.upsert('guests', nr);
    log(g.eventId, g.slot + '번 ' + g.name + ' → ' + nr.name + ' 교체');
    return nr;
  }
  if (a === 'upload') {
    var f = env.saveFile(req.name, req.mime, req.data);
    var fr = { id: sdUid(), eventId: req.eventId, name: req.name, url: f.url, driveId: f.id || '', uploader: who,
      uploadedAt: env.now(), final: '', size: String(req.size || '') };
    store.upsert('files', fr);
    log(req.eventId, '자료 업로드: ' + req.name);
    return fr;
  }
  if (a === 'purge') { // remove phone/car numbers after the event
    var list = byEvent('guests', req.eventId), cnt = 0;
    list.forEach(function (x) {
      if (x.phone || x.carNo) { store.upsert('guests', { id: x.id, phone: '', carNo: '' }); cnt++; }
    });
    log(req.eventId, '개인정보 정리: 연락처·차량번호 ' + cnt + '건 삭제');
    return { count: cnt };
  }
  if (a === 'clone') {
    var srcEv = store.all('events').filter(function (e) { return e.id === req.fromId; })[0];
    var ne = {}; var inp = req.event || {};
    SD_SCHEMA.events.forEach(function (k) { if (k in inp) ne[k] = String(inp[k] == null ? '' : inp[k]); });
    ne.id = sdUid(); ne.status = '준비중'; ne.createdAt = env.now(); ne.costs = ''; ne.closedAt = '';
    ne.templates = srcEv && srcEv.templates ? srcEv.templates : JSON.stringify(SD_DEFAULT_TEMPLATES);
    store.upsert('events', ne);
    if (srcEv) {
      byEvent('tasks', srcEv.id).forEach(function (t) {
        var due = '';
        if (t.due && srcEv.date && ne.date) due = sdAddDays(ne.date, sdDays(srcEv.date, t.due));
        store.upsert('tasks', { id: sdUid(), eventId: ne.id, order: t.order, area: t.area, title: t.title, owner: t.owner,
          due: due, done: '', doneBy: '', doneAt: '', memo: '' });
      });
    }
    log(ne.id, '행사 생성' + (srcEv ? ' (' + srcEv.title + ' 복제)' : ''));
    return ne;
  }
  throw new Error('알 수 없는 요청: ' + a);
}
