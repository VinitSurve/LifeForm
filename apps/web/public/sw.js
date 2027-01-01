// LIFEFORM Safe PWA Service Worker
// SECURITY RULE: Cache ONLY public application shell & static icons.
// NEVER cache /api/, health records, medical PDFs, or auth tokens.

const SHELL_CACHE = "lifeform-shell-v1";
const SHELL_ASSETS = ["/", "/index.html", "/manifest.webmanifest", "/icons/lifeform-icon.svg"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL_ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== SHELL_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET") return;
  // Never intercept API, auth providers, or S3 encrypted backup requests
  if (
    url.pathname.startsWith("/api/") ||
    url.hostname.includes("supabase.co") ||
    url.hostname.includes("amazoncognito.com") ||
    url.hostname.includes("amazonaws.com")
  ) {
    return;
  }

  if (url.origin === self.location.origin && (SHELL_ASSETS.includes(url.pathname) || url.pathname.startsWith("/assets/"))) {
    event.respondWith(
      caches.match(event.request).then(
        (cached) =>
          cached ||
          fetch(event.request).then((resp) => {
            if (resp.ok) {
              const copy = resp.clone();
              caches.open(SHELL_CACHE).then((cache) => cache.put(event.request, copy));
            }
            return resp;
          })
      )
    );
  }
});
