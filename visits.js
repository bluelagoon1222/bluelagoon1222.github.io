/* SJ Market Desk — 오늘 방문자 수 (페이지별·날짜별)
 * Counter: CountAPI (https://countapi.mileshilliard.com) — 무료, 가입 없음.
 * 키: sjdesk-<slug>-<YYYY-MM-DD> (KST 기준 날짜). 세션당 1회만 카운트하고,
 * 새로고침은 /get 으로 읽기만 합니다. 카운터가 안 되면 배지를 숨기고
 * 페이지는 그대로 둡니다. 서비스워커 사전 캐시에 넣지 않습니다.
 */
(function () {
  'use strict';
  try {
    var API = 'https://countapi.mileshilliard.com/api/v1';

    function kstDate() {
      try {
        var parts = new Intl.DateTimeFormat('en-CA', {
          timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit'
        }).formatToParts(new Date());
        var y, m, d;
        parts.forEach(function (p) {
          if (p.type === 'year') y = p.value;
          else if (p.type === 'month') m = p.value;
          else if (p.type === 'day') d = p.value;
        });
        if (y && m && d) return y + '-' + m + '-' + d;
      } catch (e) { /* fall through */ }
      var n = new Date(Date.now() + 9 * 60 * 60 * 1000);
      return n.getUTCFullYear() + '-' +
        String(n.getUTCMonth() + 1).padStart(2, '0') + '-' +
        String(n.getUTCDate()).padStart(2, '0');
    }

    function slug() {
      try {
        var p = (window.location.pathname || '/').replace(/\/+$/, '');
        if (!p || p === '/index.html') return 'hub';
        var seg = p.split('/').filter(Boolean);
        var last = seg[seg.length - 1] || 'hub';
        if (/^index\.html?$/i.test(last)) last = seg[seg.length - 2] || 'hub';
        else last = last.replace(/\.html?$/i, '');
        return (last || 'hub').toLowerCase().replace(/[^a-z0-9-]+/g, '-') || 'hub';
      } catch (e) { return 'hub'; }
    }

    function ensureStyle() {
      try {
        if (document.getElementById('todayVisitsStyle')) return;
        var st = document.createElement('style');
        st.id = 'todayVisitsStyle';
        st.textContent =
          '.today-visits{position:fixed;top:8px;right:10px;z-index:9999;' +
          'font-family:Pretendard,"Noto Sans KR",sans-serif;' +
          'font-size:11px;line-height:1.5;font-weight:600;color:#334155;' +
          'background:rgba(255,255,255,.92);border:1px solid rgba(15,23,42,.12);' +
          'border-radius:999px;padding:2px 8px;white-space:nowrap;' +
          'box-shadow:0 1px 3px rgba(15,23,42,.08);pointer-events:none}' +
          '.today-visits.today-visits-fixed{position:fixed;top:8px;right:10px;z-index:9999}';
          '@media (max-width:700px){.today-visits{top:48px}}' +
        document.head.appendChild(st);
      } catch (e) { /* style is cosmetic only */ }
    }

    function findOrCreateBadge() {
      var el = document.querySelector('.today-visits');
      if (el) return el;
      var header = document.querySelector('header');
      if (header) {
        el = document.createElement('span');
        el.className = 'today-visits';
        el.setAttribute('aria-label', '오늘 방문자 수');
        el.hidden = true;
        header.appendChild(el);
        return el;
      }
      return null;
    }

    function run() {
      ensureStyle();
      var badge = findOrCreateBadge();
      if (!badge) {
        // SPA처럼 헤더가 나중에 그려지는 페이지(seminar-desk): 최대 5초 재시도
        var tries = 0;
        var timer = setInterval(function () {
          tries++;
          badge = findOrCreateBadge();
          if (badge || tries >= 10) {
            clearInterval(timer);
            if (badge) count(badge);
            else showFixedFallback();
          }
        }, 500);
        return;
      }
      count(badge);
    }

    function showFixedFallback() {
      try {
        ensureStyle();
        var el = document.createElement('span');
        el.className = 'today-visits today-visits-fixed';
        el.setAttribute('aria-label', '오늘 방문자 수');
        el.hidden = true;
        document.body.appendChild(el);
        count(el);
      } catch (e) { /* never break the page */ }
    }

    function count(badge) {
      var date = kstDate();
      var key = 'sjdesk-' + slug() + '-' + date;
      var storeKey = 'sjdesk-visits-' + key;
      var counted = false;
      try { counted = !!window.sessionStorage.getItem(storeKey); } catch (e) {}
      var url = API + (counted ? '/get/' : '/hit/') + encodeURIComponent(key);
      var done = false;
      function finish(ok, value) {
        if (done) return;
        done = true;
        try {
          if (ok && typeof value === 'number' && isFinite(value)) {
            badge.textContent = '오늘 ' + value.toLocaleString('ko-KR') + '명';
            badge.hidden = false;
            if (!counted) {
              try { window.sessionStorage.setItem(storeKey, '1'); } catch (e) {}
            }
          } else if (badge.parentNode) {
            badge.parentNode.removeChild(badge);
          }
        } catch (e) { /* never break the page */ }
      }
      try {
        var ctrl = null;
        var opts = { cache: 'no-store' };
        if (typeof AbortController !== 'undefined') {
          ctrl = new AbortController();
          opts.signal = ctrl.signal;
          setTimeout(function () { try { ctrl.abort(); } catch (e) {} }, 5000);
        }
        fetch(url, opts).then(function (r) {
          if (!r || !r.ok) throw new Error('bad status');
          return r.json();
        }).then(function (data) {
          finish(true, data && data.value);
        }).catch(function () { finish(false); });
        // 혹시 fetch가 멈추면 6초 뒤 배지 숨김
        setTimeout(function () { finish(false); }, 6000);
      } catch (e) { finish(false); }
    }

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', run);
    } else {
      run();
    }
  } catch (e) { /* never break the page */ }
})();
