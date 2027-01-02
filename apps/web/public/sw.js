// LIFEFORM Safe PWA Service Worker
// SECURITY RULE: Cache ONLY public application shell & static icons.
// NEVER cache /api/, health records, medical PDFs, or AWS Cognito / S3 requests.

const SHELL_CACHE = "lifeform-shell-v3";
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
  // Never intercept API, Cognito auth, or AWS S3 encrypted backup requests
  const host = url.hostname.toLowerCase();
  if (
    url.pathname.startsWith("/api/") ||
    host === "amazoncognito.com" ||
    host.endsWith(".amazoncognito.com") ||
    host === "amazonaws.com" ||
    host.endsWith(".amazonaws.com")
  ) {
    return;
  }

  // Cache public shell, Vite bundles, and public generic CC BY 4.0 /anatomy/ atlas assets only.
  // Never cache /api/, personal health records, PDFs, or auth responses.
  const isSafeStatic =
    SHELL_ASSETS.includes(url.pathname) ||
    url.pathname.startsWith("/assets/") ||
    url.pathname.startsWith("/anatomy/");
  if (url.origin === self.location.origin && isSafeStatic) {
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
