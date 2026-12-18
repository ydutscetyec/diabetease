/* DiabetEASE service worker.
 *
 * The point is the barangay hall with one bar of signal, not an app-store
 * checkbox. The whole shell is 572 KB, so it is precached outright.
 *
 * NETWORK-FIRST, everywhere, deliberately. The usual advice for a static site
 * is cache-first, and it is wrong here: this page decides whether someone is
 * told to go to an emergency department, and a cache-first worker can pin a
 * months-old copy of that logic on a phone with no way for anyone to notice.
 * Network-first with a short timeout costs a few hundred milliseconds on a
 * good connection and keeps the device current; the cache is the fallback for
 * when there is no connection at all, which is exactly what it is for.
 *
 * The cache is also refreshed from every successful fetch, so a stale entry
 * heals itself the next time that file is requested online. That matters more
 * than CACHE_VERSION, which only controls eviction.
 *
 * /api/ is never touched. An assessment, a facility lookup and a chat reply
 * all go to the server or fail honestly; a cached clinical answer presented as
 * a live one is the failure this file exists to avoid.
 */
const CACHE_VERSION = "diabetease-shell-v1";
const NETWORK_TIMEOUT_MS = 3500;

const SHELL = [
  "/",
  "/index.html",
  "/assets/app.js",
  "/assets/styles.css",
  "/assets/charts.js",
  "/manifest.webmanifest",
  "/favicon.ico",
  "/assets/favicon.svg",
  "/assets/icon-192.png",
  "/assets/icon-512.png",
  "/assets/apple-touch-icon.png",
  "/assets/candie.png",
  "/assets/candie-avatar.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_VERSION)
      // addAll rejects the whole install if any one entry 404s, which would
      // leave no worker at all. Each is added on its own so a renamed asset
      // costs that asset offline, not the feature.
      .then((cache) => Promise.all(
        SHELL.map((url) => cache.add(url).catch(() => null))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(
        names.filter((n) => n !== CACHE_VERSION).map((n) => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

function fromNetwork(request) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("timeout")), NETWORK_TIMEOUT_MS);
    fetch(request).then((response) => {
      clearTimeout(timer);
      if (response && response.ok && response.type === "basic") {
        const copy = response.clone();
        caches.open(CACHE_VERSION).then((cache) => cache.put(request, copy));
      }
      resolve(response);
    }, (err) => { clearTimeout(timer); reject(err); });
  });
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // Never the API: see the header comment.
  if (url.pathname.startsWith("/api/")) return;

  event.respondWith(
    fromNetwork(request).catch(() =>
      caches.match(request).then((hit) =>
        hit
        || (request.mode === "navigate" ? caches.match("/index.html") : undefined)
        || new Response("", { status: 504, statusText: "Offline" })))
  );
});
