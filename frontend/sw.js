const CACHE = 'skillswap-v1';
const ASSETS = ['/', '/index.html', '/manifest.json'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS)).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys =>
    Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))
  ));
  self.clients.claim();
});

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  if (e.request.url.includes('/api/')) return; // Never cache API calls
  e.respondWith(
    fetch(e.request).catch(() => caches.match(e.request))
  );
});

self.addEventListener('push', e => {
  const data = e.data?.json() || { title: 'SkillSwap', body: 'You have a new notification!' };
  e.waitUntil(self.registration.showNotification(data.title, {
    body: data.body,
    icon: 'https://placehold.co/192x192/5856d6/ffffff?text=SS',
    badge: 'https://placehold.co/192x192/5856d6/ffffff?text=SS',
    tag: 'skillswap'
  }));
});
