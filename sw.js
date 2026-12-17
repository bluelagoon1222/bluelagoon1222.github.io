// SJ Market Desk service worker
// Strategy (v7, 2026-12-18): every navigation, the hub shell included, is network-first
// with a short timeout and falls back to the last saved copy when offline or slow.
// Other same-origin GETs stay network-first and fall back to the saved copy offline.
// v6 bug fixed here: the app launches at /?source=pwa; the refreshed copy was saved under
// that URL, but cache.match(..., {ignoreSearch:true}) returned the install-time '/' entry
// first, so the installed app kept showing the page as it was when sw.js last changed.
// Shell pages are now saved under their bare path, so one key per page.
// Single version source: bump VERSION when any precached file changes. The cache
// name and the ?v= query strings below all derive from this one value, so the
// manifest v3 / icons v3 / SW cache v4 / tour.js v2 drift cannot recur.
// NOTE: icon filenames keep their own "-v3" suffix; that is the file name, not the hub version.
const VERSION = '7';
const CACHE = 'sj-desk-v' + VERSION;
const QS = '?v=' + VERSION;
const MAX_ITEMS = 80;
const PRECACHE = [
  '/',
  '/index.html',
  '/install.html',
  '/offline.html',
  '/manifest.json' + QS,
  '/icons/icon-192-v3.png' + QS,
  '/icons/icon-512-v3.png' + QS,
  '/icons/icon-maskable-512-v3.png' + QS,
  '/icons/qr-install.png' + QS,
  '/tour/tour.js' + QS
];

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => Promise.all(PRECACHE.map((u) => c.add(u).catch(() => null))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    const keys = await caches.keys();
    const old = keys.filter((k) => k !== CACHE);
    await Promise.all(old.map((k) => caches.delete(k)));
    await self.clients.claim();
    // Upgrading from an older version: reload open hub pages once so a stale copy
    // already on screen (e.g. an installed app resumed from memory) is replaced now.
    if (old.length) {
      const wins = await self.clients.matchAll({ type: 'window' });
      for (const c of wins) {
        if (c.frameType !== 'top-level') continue;
        const p = new URL(c.url).pathname;
        if (p === '/' || p === '/index.html') c.navigate(c.url).catch(() => {});
      }
    }
  })());
});

async function trim(cache) {
  const keys = await cache.keys();
  if (keys.length > MAX_ITEMS) {
    for (let i = 0; i < keys.length - MAX_ITEMS; i++) await cache.delete(keys[i]);
  }
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return; // leave CDN / API calls alone

  // 2026-12-11: only the hub's own shell pages use stale-while-revalidate.
  // Every other page (the sites under /<repo>/ opened in the hub frame or directly)
  // must show today's data, so it goes network-first and falls back to the cache offline.
  // (Before this, the framed sites showed the previous visit's copy first.)
  const SHELL = ['/', '/index.html', '/install.html'];
  if (req.mode === 'navigate' && !SHELL.includes(url.pathname)) {
    e.respondWith((async () => {
      const cache = await caches.open(CACHE);
      try {
        const res = await fetch(req, { cache: 'no-store' });
        if (res && res.ok) cache.put(req, res.clone()).then(() => trim(cache)).catch(() => {});
        return res;
      } catch (err) {
        const hit = await cache.match(req, { ignoreSearch: true });
        if (hit) return hit;
        const off = await cache.match('/offline.html');
        if (off) return off;
        return new Response('', { status: 504, statusText: 'Offline' });
      }
    })());
    return;
  }

  if (req.mode === 'navigate') {
    // Hub shell: network-first with a 4-second timeout; saved under its bare path.
    e.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const key = url.origin + (url.pathname === '/index.html' ? '/' : url.pathname);
      const network = fetch(req, { cache: 'no-store' }).then((res) => {
        if (res && res.ok) cache.put(key, res.clone()).then(() => trim(cache)).catch(() => {});
        return res;
      }).catch(() => null);
      const timeout = new Promise((r) => setTimeout(() => r(null), 4000));
      const res = await Promise.race([network, timeout]);
      if (res && res.ok) return res;
      const hit = await cache.match(key);
      if (hit) return hit;
      const late = await network;
      if (late) return late;
      const off = await cache.match('/offline.html');
      if (off) return off;
      return new Response('', { status: 504, statusText: 'Offline' });
    })());
    return;
  }

  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const res = await fetch(req, { cache: 'no-store' });
      if (res && res.ok) {
        cache.put(req, res.clone()).then(() => trim(cache));
      }
      return res;
    } catch (err) {
      // Exact match first; then ignore the query string so a plain-URL request
      // (e.g. offline.html's icon) can hit a ?v=-precached entry.
      const hit = await cache.match(req)
        || await cache.match(req, { ignoreSearch: true });
      if (hit) return hit;
      return new Response('', { status: 504, statusText: 'Offline' });
    }
  })());
});
