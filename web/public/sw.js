const BUILD = [
  /* BUILD */
]
const SHELL = `shell-${BUILD.join()}`
const DATA = "data"
const PICTURES = "pictures"
const MAX_PICTURES = 20000

self.addEventListener("install", (e) => {
  self.skipWaiting()
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(["/", ...BUILD])))
})

self.addEventListener("activate", (e) => {
  const keep = [SHELL, DATA, PICTURES]
  e.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(names.filter((n) => !keep.includes(n)).map((n) => caches.delete(n))),
      )
      .then(() => self.clients.claim()),
  )
})

async function freshFirst(request, cacheName, key = request) {
  const cache = await caches.open(cacheName)
  try {
    const res = await fetch(request)
    // A proxy in front answers like this when the server itself is not running.
    if (res.status >= 502 && res.status <= 504) throw new Error("The server is not running")
    if (res.ok) await cache.put(key, res.clone())
    return res
  } catch (error) {
    const old = await cache.match(key)
    if (old) return old
    throw error
  }
}

async function storedFirst(request, cacheName) {
  const cache = await caches.open(cacheName)
  const old = await cache.match(request)
  if (old) return old
  const res = await fetch(request)
  if (res.ok) {
    await cache.put(request, res.clone())
    if (cacheName === PICTURES && Math.random() < 0.02) {
      const keys = await cache.keys()
      await Promise.all(
        keys.slice(0, Math.max(0, keys.length - MAX_PICTURES)).map((k) => cache.delete(k)),
      )
    }
  }
  return res
}

self.addEventListener("fetch", (e) => {
  const { request } = e
  const url = new URL(request.url)
  if (request.method !== "GET" || url.origin !== location.origin) return
  if (request.mode === "navigate") e.respondWith(freshFirst(request, SHELL, "/"))
  else if (url.pathname === "/api/library") e.respondWith(freshFirst(request, DATA))
  else if (url.pathname.startsWith("/media/pictures/"))
    e.respondWith(storedFirst(request, PICTURES))
  else if (url.pathname.startsWith("/assets/")) e.respondWith(storedFirst(request, SHELL))
})
