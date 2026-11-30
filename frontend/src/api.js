// Thin fetch wrapper. By default calls go to /api on the same site (nginx proxy in Docker, Vite proxy in dev).
// A separately hosted backend (Vercel frontend + Render backend) is set at build time with VITE_API_BASE, e.g.
// https://petition-copilot-api.onrender.com/api
// timeoutMs (optional): give up after this long with err.code = 'TIMEOUT' (a stalled server must not leave the
// co-pilot waiting for ever, e.g. in "Checking the language").
const ENV = (typeof import.meta !== 'undefined' && import.meta.env) || {}
export const API_BASE = String(ENV.VITE_API_BASE || '/api').replace(/\/+$/, '')

// Session isolation: this browser's saved petitions belong to a random secret made here once (32 bytes from the
// browser's cryptographic generator) and sent with every request. The server keeps only its hash and shows each
// session its own petitions only. It is a bearer secret, not a login: anyone using this same browser profile is the
// same session. Kept in localStorage; when that is unavailable (some private windows) it lasts for this page only.
export const SESSION_KEY = 'petition-copilot-session'
export const SESSION_HEADER = 'X-Petition-Session'
const SESSION_RE = /^[A-Za-z0-9_-]{43,128}$/
let memorySession = null

export function newSessionSecret(cryptoImpl = globalThis.crypto) {
  const bytes = new Uint8Array(32)
  cryptoImpl.getRandomValues(bytes)
  let bin = ''
  for (const b of bytes) bin += String.fromCharCode(b)
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '') // base64url: 43 characters
}

export function sessionSecret(storage = globalThis.localStorage) {
  try {
    const s = storage && storage.getItem(SESSION_KEY)
    if (s && SESSION_RE.test(s)) return s
  } catch { /* storage blocked: the page-only session below */ }
  const s = newSessionSecret()
  try {
    if (!storage) throw new Error('no storage')
    storage.setItem(SESSION_KEY, s)
    return s
  } catch {
    memorySession = memorySession || s // private mode: one session for this page
    return memorySession
  }
}

export async function api(path, body, method, { timeoutMs } = {}) {
  const ctl = timeoutMs && typeof AbortController !== 'undefined' ? new AbortController() : null
  const timer = ctl ? setTimeout(() => ctl.abort(), timeoutMs) : null
  const headers = { [SESSION_HEADER]: sessionSecret() }
  const opts = body === undefined ? (method ? { method, headers } : { headers }) : {
    method: method || 'POST',
    headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
  if (ctl) opts.signal = ctl.signal
  let res
  try {
    res = await fetch(API_BASE + path, opts)
  } catch (e) {
    if (ctl && ctl.signal.aborted) {
      const err = new Error('The server did not answer in time')
      err.code = 'TIMEOUT'
      throw err
    }
    // no connection / server down: say so clearly (the browser's own text is just "Failed to fetch")
    const err = new Error('Cannot reach the Petition Co-Pilot server. Check the internet connection and try again. Nothing entered is lost.')
    err.code = 'NETWORK'
    err.cause = e
    throw err
  } finally {
    if (timer) clearTimeout(timer)
  }
  if (!res.ok) {
    let detail = null
    try { detail = (await res.json()).detail } catch { /* not json */ }
    // a 5xx without the backend's own error body comes from the proxy: the backend is down or restarting
    const down = !detail && res.status >= 500
    const err = new Error((detail && detail.message) || (down
      ? 'The Petition Co-Pilot server is not available right now. Try again in a moment. Nothing entered is lost.'
      : `Request failed (${res.status})`))
    err.code = (detail && detail.code) || (down ? 'SERVER_UNAVAILABLE' : undefined)
    err.detail = detail
    throw err
  }
  return res
}

export const getJSON = async (path, body, method, opts) => (await api(path, body, method, opts)).json()
