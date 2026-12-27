/* WHEREABOUTS service worker — offline app shell only.
 *
 * Privacy contract: API responses carry the user's scenes and detections,
 * so /api requests are NEVER cached. They go to the network; offline they
 * fail honestly with a structured error the UI already understands.
 * Only the static shell (HTML, JS/CSS bundles, icons, manifest) is cached.
 */
const VERSION = 'whereabouts-shell-v4-atlas';
const SHELL_CACHE = `${VERSION}-shell`;
const ASSET_CACHE = `${VERSION}-assets`;

const PRECACHE = [
  '/',
  '/index.html',
  '/manifest.webmanifest',
  '/favicon.svg',
  '/logo.svg',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/icon-maskable-512.png',
  '/icons/apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith('whereabouts-') && !key.startsWith(VERSION))
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

function offlineApiResponse() {
  return new Response(
    JSON.stringify({
      error: {
        code: 'offline',
        message: 'WHEREABOUTS is offline. Your memories live on this computer — reconnect to the local app to reach them.',
      },
    }),
    { status: 503, headers: { 'Content-Type': 'application/json' } },
  );
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // API: network-only, never cached (user data).
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(fetch(request).catch(() => offlineApiResponse()));
    return;
  }

  // Navigations: network-first so a fresh deploy wins; cached shell offline.
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(SHELL_CACHE).then((cache) => cache.put('/index.html', copy));
          return response;
        })
        .catch(() => caches.match('/index.html', { ignoreSearch: true })),
    );
    return;
  }

  // Static assets (hashed bundles, icons, manifest): stale-while-revalidate.
  event.respondWith(
    caches.match(request, { ignoreSearch: true }).then((cached) => {
      const network = fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(ASSET_CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => cached);
      return cached || network;
    }),
  );
});
