// Petition Co-Pilot service worker: makes the app installable and its shell (HTML, JS, CSS, icons) load fast.
//
// What it caches: only the static app files listed at build time (vite.config.js fills SHELL and VERSION).
// What it never touches: anything under /api/ (petitions, transcripts, voice recordings, PDFs, saved history),
// any non-GET request and any other site. Those always go straight to the network, so nothing personal is ever
// stored here, and the app never pretends to work offline: without the server it shows that it cannot reach it.
//
// Updates: pages are loaded network-first, so an online launch always gets the newest version (the frontend
// never runs stale against a newer backend). The cached copy is used only when the network is unreachable.

const VERSION = 'dev' // replaced at build
const SHELL = [] // replaced at build: '/', the manifest, icons and the hashed /assets/ files
const CACHE = `petition-shell-${VERSION}`
const PREFIX = 'petition-shell-'

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith(PREFIX) && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

const isApi = (url) => url.pathname === '/api' || url.pathname.startsWith('/api/')

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return // POST (extract, voice check, PDF, saving): network only, never cached
  const url = new URL(req.url)
  if (url.origin !== self.location.origin || isApi(url)) return // API and other sites: untouched by this worker

  if (req.mode === 'navigate') { // the app page: newest from the network, the cached shell only when offline
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok && res.type === 'basic') {
            const copy = res.clone()
            caches.open(CACHE).then((c) => c.put('/', copy)) // the SPA page (no personal data in it)
          }
          return res
        })
        .catch(() => caches.match('/').then((r) => r || new Response(
          '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
          + '<title>Petition Co-Pilot</title><body style="font-family:sans-serif;padding:24px">'
          + '<h2>Petition Co-Pilot cannot be reached</h2><p>Check the internet connection and try again.</p>',
          { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } },
        ))),
    )
    return
  }

  if (SHELL.includes(url.pathname) || url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/')) {
    // hashed build files never change: cache first
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok && res.type === 'basic') {
          const copy = res.clone()
          caches.open(CACHE).then((c) => c.put(req, copy))
        }
        return res
      })),
    )
  }
})
