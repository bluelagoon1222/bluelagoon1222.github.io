// SJ Market Desk service worker
// Strategy: network-first (always fresh data when online),
// fall back to the last saved copy when offline.
const CACHE = 'sj-desk-v4';
const MAX_ITEMS = 80;
const PRECACHE = [
  '/',
  '/index.html',
  '/install.html',
  '/offline.html',
  '/manifest.json',
  '/icons/icon-192-v3.png',
  '/icons/icon-512-v3.png'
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

  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const res = await fetch(req, { cache: 'no-store' });
      if (res && res.ok) {
        cache.put(req, res.clone()).then(() => trim(cache));
      }
      return res;
    } catch (err) {
      const hit = await cache.match(req, { ignoreSearch: req.mode === 'navigate' });
      if (hit) return hit;
      if (req.mode === 'navigate') {
        const off = await cache.match('/offline.html');
        if (off) return off;
      }
      return new Response('', { status: 504, statusText: 'Offline' });
    }
  })());
});
