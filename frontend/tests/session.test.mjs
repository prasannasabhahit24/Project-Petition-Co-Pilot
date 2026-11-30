// Session isolation (src/api.js): every request carries this browser's own random session secret, so the server
// can show each browser only its own saved petitions. Two browsers never share one.
import { test } from 'node:test'
import assert from 'node:assert/strict'

const mkStorage = () => {
  const m = new Map()
  return { m, getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }
}
const browserA = mkStorage()
globalThis.localStorage = browserA
const { api, sessionSecret, newSessionSecret, SESSION_KEY, SESSION_HEADER } = await import('../src/api.js')

const capture = () => {
  const seen = []
  globalThis.fetch = async (url, opts) => { seen.push({ url, opts }); return { ok: true, status: 200, json: async () => [] } }
  return seen
}

test('the secret is 256 random bits in base64url (43 characters), never a guessable device id', () => {
  const s = newSessionSecret()
  assert.match(s, /^[A-Za-z0-9_-]{43}$/)
  assert.notEqual(s, newSessionSecret())
})

test('every request, petitions included, carries the same session secret of this browser', async () => {
  const seen = capture()
  await api('/petitions')
  await api('/petitions/abc', { status: 'draft', data: {} }, 'PUT')
  await api('/petitions/abc', undefined, 'DELETE')
  const sent = seen.map((r) => r.opts.headers[SESSION_HEADER])
  assert.equal(new Set(sent).size, 1)
  assert.equal(sent[0], browserA.getItem(SESSION_KEY)) // kept, so a reload keeps the same history
  assert.equal(seen[1].opts.headers['Content-Type'], 'application/json')
})

test('two browsers (separate storage) get different sessions', () => {
  const a = sessionSecret(mkStorage())
  const b = sessionSecret(mkStorage())
  assert.match(a, /^[A-Za-z0-9_-]{43}$/)
  assert.notEqual(a, b)
})

test('a broken or guessable stored value is replaced, not sent', () => {
  const st = mkStorage()
  st.setItem(SESSION_KEY, 'device-123')
  const s = sessionSecret(st)
  assert.notEqual(s, 'device-123')
  assert.equal(st.getItem(SESSION_KEY), s)
})

test('storage blocked (private window): still a session, kept for this page', () => {
  const blocked = { getItem: () => { throw new Error('blocked') }, setItem: () => { throw new Error('blocked') } }
  const s = sessionSecret(blocked)
  assert.match(s, /^[A-Za-z0-9_-]{43}$/)
  assert.equal(sessionSecret(blocked), s)
})
