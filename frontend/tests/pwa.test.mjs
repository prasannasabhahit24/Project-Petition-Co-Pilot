// Installable app (PWA) tests: the install button logic (src/install.js), the service worker's caching rules
// (public/sw.js) and the manifest. Browser objects are small fakes, so these run in Node (CI included); they do
// not replace installing the app on a real Android phone.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

// ---------------------------------------------------------------- fake window for src/install.js
const winListeners = {}
let standalone = false
let related = []
const win = {
  addEventListener: (t, f) => { (winListeners[t] ||= []).push(f) },
  matchMedia: (q) => ({ matches: standalone && q === '(display-mode: standalone)', addEventListener: () => {} }),
  navigator: { userAgent: 'Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/158.0 Mobile', getInstalledRelatedApps: () => Promise.resolve(related) },
  isSecureContext: true,
}
globalThis.window = win
const fire = (t, e = {}) => (winListeners[t] || []).forEach((f) => f(e))
const install = await import('../src/install.js')
install.initInstall()
const tick = () => new Promise((r) => setTimeout(r, 0))

function promptEvent(outcome) {
  const e = { prevented: false, shown: 0, preventDefault() { this.prevented = true }, prompt() { this.shown += 1; return Promise.resolve() }, userChoice: Promise.resolve({ outcome }) }
  return e
}

test('without the browser prompt, the button falls back to instructions (no fake install)', async () => {
  const st = install.getInstallState()
  assert.equal(st.canPrompt, false)
  assert.equal(st.standalone, false)
  assert.equal(st.platform, 'android')
  assert.equal(await install.promptInstall(), 'unavailable')
})

test('the browser install prompt is kept for the button, and shown only when pressed', async () => {
  let changes = 0
  const off = install.subscribeInstall(() => { changes += 1 })
  const e = promptEvent('dismissed')
  fire('beforeinstallprompt', e)
  assert.equal(e.prevented, true, "Chrome's automatic mini-infobar is replaced by the button")
  assert.equal(e.shown, 0, 'nothing is shown by itself')
  assert.equal(install.getInstallState().canPrompt, true)
  assert.ok(changes >= 1)
  // dismissed: handled quietly, and the used prompt is not offered again
  assert.equal(await install.promptInstall(), 'dismissed')
  assert.equal(e.shown, 1)
  assert.equal(install.getInstallState().canPrompt, false)
  assert.equal(install.getInstallState().installed, false, 'a dismissal is never reported as installed')
  off()
})

test('accepting the prompt is not yet success; the browser\'s appinstalled event is', async () => {
  fire('beforeinstallprompt', promptEvent('accepted'))
  assert.equal(await install.promptInstall(), 'accepted')
  assert.equal(install.getInstallState().installed, false)
  fire('appinstalled')
  const st = install.getInstallState()
  assert.equal(st.installed, true)
  assert.equal(st.justInstalled, true)
})

test('the state object is stable between changes (React useSyncExternalStore)', () => {
  assert.equal(install.getInstallState(), install.getInstallState())
})

test('running as the installed app is detected (display-mode standalone, iOS navigator.standalone)', () => {
  standalone = true
  assert.equal(install.isStandalone(), true)
  standalone = false
  win.navigator.standalone = true
  assert.equal(install.isStandalone(), true)
  delete win.navigator.standalone
  assert.equal(install.isStandalone(), false)
})

test('platform for the instructions', () => {
  assert.equal(install.platform('Mozilla/5.0 (Linux; Android 13; SM-A146B) Chrome/150 Mobile'), 'android')
  assert.equal(install.platform('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari'), 'ios')
  assert.equal(install.platform('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158'), 'desktop')
})

// ---------------------------------------------------------------- service worker
function loadWorker({ shell = ['/', '/assets/app-1.js', '/manifest.webmanifest'], network } = {}) {
  const stores = new Map() // cache name -> Map(key -> response)
  const keyOf = (r) => (typeof r === 'string' ? r : new URL(r.url).pathname)
  const caches = {
    open: async (n) => {
      if (!stores.has(n)) stores.set(n, new Map())
      const m = stores.get(n)
      return {
        addAll: async (list) => list.forEach((u) => m.set(u, { ok: true, body: `cached ${u}`, clone() { return this } })),
        put: async (r, res) => { m.set(keyOf(r), res) },
      }
    },
    match: async (r) => { for (const m of stores.values()) { const hit = m.get(keyOf(r)); if (hit) return hit } return undefined },
    keys: async () => [...stores.keys()],
    delete: async (n) => stores.delete(n),
  }
  const handlers = {}
  const fetched = []
  const self = {
    location: { origin: 'https://petition.example' },
    addEventListener: (t, f) => { handlers[t] = f },
    skipWaiting: () => Promise.resolve(),
    clients: { claim: () => Promise.resolve() },
  }
  const ctx = {
    self, caches, URL, Response: class { constructor(body, init) { this.body = body; this.status = init.status } },
    fetch: async (req) => { fetched.push(typeof req === 'string' ? req : req.url); return network(req) },
  }
  let src = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8')
  src = src.replace("const VERSION = 'dev'", "const VERSION = 'v2'").replace('const SHELL = []', `const SHELL = ${JSON.stringify(shell)}`)
  vm.runInNewContext(src, ctx)
  const dispatch = async (type, data = {}) => {
    let responded = null
    const waits = []
    const ev = { ...data, respondWith: (p) => { responded = p }, waitUntil: (p) => waits.push(p) }
    handlers[type](ev)
    await Promise.all(waits)
    return responded ? await responded : null
  }
  const req = (path, { method = 'GET', mode = 'cors', origin = 'https://petition.example' } = {}) => ({ url: origin + path, method, mode })
  return { stores, dispatch, req, fetched }
}
const okRes = (body) => ({ ok: true, type: 'basic', body, clone() { return { ...this } } })

test('service worker: installs the app shell and removes old versions on activation', async () => {
  const sw = loadWorker({ network: async () => okRes('net') })
  sw.stores.set('petition-shell-v1', new Map([['/', okRes('old')]]))
  sw.stores.set('another-app-cache', new Map())
  await sw.dispatch('install')
  assert.deepEqual([...sw.stores.get('petition-shell-v2').keys()], ['/', '/assets/app-1.js', '/manifest.webmanifest'])
  await sw.dispatch('activate')
  assert.deepEqual([...sw.stores.keys()].sort(), ['another-app-cache', 'petition-shell-v2'], 'old shell gone, other caches untouched')
})

test('service worker: never answers or caches the API (petitions, voice, PDFs) or any POST', async () => {
  const sw = loadWorker({ network: async () => okRes('net') })
  await sw.dispatch('install')
  for (const r of [
    sw.req('/api/config'), sw.req('/api/petitions'), sw.req('/api/petitions/abc123'),
    sw.req('/api/voice/language', { method: 'POST' }), sw.req('/api/pdf', { method: 'POST' }),
    sw.req('/api/extract', { method: 'POST' }), sw.req('/', { method: 'POST', mode: 'navigate' }),
    sw.req('/x.js', { origin: 'https://other.example' }),
  ]) {
    assert.equal(await sw.dispatch('fetch', { request: r }), null, `${r.method} ${r.url} must go to the network untouched`)
  }
  const cached = [...sw.stores.values()].flatMap((m) => [...m.keys()])
  assert.ok(!cached.some((k) => k.includes('/api')), 'nothing from /api/ in any cache')
})

test('service worker: the page is loaded from the network first (no stale app against a new server)', async () => {
  const sw = loadWorker({ network: async () => okRes('fresh page') })
  await sw.dispatch('install')
  const res = await sw.dispatch('fetch', { request: sw.req('/', { mode: 'navigate' }) })
  assert.equal(res.body, 'fresh page')
})

test('service worker: offline, the cached shell opens (and the app then says the server cannot be reached)', async () => {
  const sw = loadWorker({ network: async () => { throw new TypeError('Failed to fetch') } })
  await sw.dispatch('install')
  const res = await sw.dispatch('fetch', { request: sw.req('/review', { mode: 'navigate' }) })
  assert.equal(res.body, 'cached /')
})

test('service worker: offline with nothing cached gives a clear page, not a browser error', async () => {
  const sw = loadWorker({ shell: [], network: async () => { throw new TypeError('Failed to fetch') } })
  const res = await sw.dispatch('fetch', { request: sw.req('/', { mode: 'navigate' }) })
  assert.equal(res.status, 503)
  assert.match(res.body, /cannot be reached/)
})

test('service worker: hashed build files come from the cache', async () => {
  const sw = loadWorker({ network: async () => okRes('net') })
  await sw.dispatch('install')
  const res = await sw.dispatch('fetch', { request: sw.req('/assets/app-1.js') })
  assert.equal(res.body, 'cached /assets/app-1.js')
  assert.deepEqual(sw.fetched, [])
})

// ---------------------------------------------------------------- manifest
test('manifest: installable app settings', () => {
  const m = JSON.parse(readFileSync(new URL('../public/manifest.webmanifest', import.meta.url), 'utf8'))
  assert.equal(m.name, 'Petition Co-Pilot')
  assert.ok(m.short_name && m.short_name.length <= 12)
  assert.equal(m.display, 'standalone')
  assert.equal(m.start_url, '/')
  assert.equal(m.scope, '/')
  assert.match(m.theme_color, /^#[0-9a-f]{6}$/i)
  assert.match(m.background_color, /^#[0-9a-f]{6}$/i)
  const has = (size, purpose) => m.icons.some((i) => i.sizes === size && i.type === 'image/png' && i.purpose === purpose)
  assert.ok(has('192x192', 'any') && has('512x512', 'any') && has('512x512', 'maskable'))
  for (const i of m.icons) {
    const png = readFileSync(new URL(`../public${i.src}`, import.meta.url))
    const [w, h] = [png.readUInt32BE(16), png.readUInt32BE(20)] // PNG IHDR
    assert.equal(`${w}x${h}`, i.sizes, `${i.src} has the declared size`)
  }
})
