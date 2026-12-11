// SJ Market Desk service worker
// Strategy: navigation requests are stale-while-revalidate (serve the cached page
// immediately, refresh it in the background); other same-origin GETs stay
// network-first and fall back to the last saved copy when offline.
// Single version source: bump VERSION when any precached file changes. The cache
// name and the ?v= query strings below all derive from this one value, so the
// manifest v3 / icons v3 / SW cache v4 / tour.js v2 drift cannot recur.
// NOTE: icon filenames keep their own "-v3" suffix; that is the file name, not the hub version.
const VERSION = '6';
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
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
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
    // Stale-while-revalidate: cached page first, network refresh in the background.
    e.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const network = fetch(req, { cache: 'no-store' }).then((res) => {
        if (res && res.ok) cache.put(req, res.clone()).then(() => trim(cache)).catch(() => {});
        return res;
      }).catch(() => null);
      const hit = await cache.match(req, { ignoreSearch: true });
      if (hit) return hit;
      const res = await network;
      if (res) return res;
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
