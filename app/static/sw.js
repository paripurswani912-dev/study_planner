const CACHE_NAME = "study-planner-shell-v2";
const SHELL_ASSETS = [
  "/static/css/tokens.css",
  "/static/css/app.css",
  "/static/js/auth.js",
  "/static/js/app.js",
  "/static/js/offline_sync.js",
  "/static/js/dashboard.js",
  "/static/js/tasks.js",
  "/static/js/planner.js",
  "/static/js/calendar.js",
  "/static/js/timer.js",
  "/static/js/history.js",
  "/static/js/revisions.js",
  "/static/js/resources.js",
  "/static/js/analytics.js",
  "/static/js/workspace.js",
  "/static/vendor/chartjs/chart.umd.min.js",
  "/static/vendor/fullcalendar/index.global.min.js",
  "/static/img/icon.svg",
  "/static/img/icon-192.png",
  "/static/img/icon-512.png",
  "/manifest.json"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) {
    return;
  }
  // Never cache authenticated API payloads in the Service Worker cache.
  if (url.pathname.startsWith("/api/")) {
    return;
  }
  if (url.pathname.startsWith("/static/") || url.pathname === "/manifest.json") {
    event.respondWith(
      caches.match(event.request).then((cached) => cached || fetch(event.request))
    );
    return;
  }
  // Network-first with offline cache fallback for HTML shell routes.
  if (event.request.mode === "navigate") {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
          return resp;
        })
        .catch(() => caches.match(event.request))
    );
  }
});
