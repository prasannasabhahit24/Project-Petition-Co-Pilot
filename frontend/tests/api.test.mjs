// API client errors (src/api.js): what the writer sees when the server or the connection is gone.
import { test } from 'node:test'
import assert from 'node:assert/strict'

const store = new Map() // localStorage
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) }
const { api, API_BASE, setAccessCode, getAccessCode } = await import('../src/api.js')
const reply = (status, body) => async () => ({ ok: status < 400, status, json: async () => { if (body === undefined) throw new Error('not json'); return body } })

test('no connection: a clear message, not "Failed to fetch"', async () => {
  globalThis.fetch = async () => { throw new TypeError('Failed to fetch') }
  await assert.rejects(api('/config'), (e) => e.code === 'NETWORK' && /Cannot reach/.test(e.message) && /Nothing entered is lost/.test(e.message))
})

test('backend down behind the proxy (nginx 502, dev proxy 500): server not available', async () => {
  for (const status of [500, 502, 503, 504]) {
    globalThis.fetch = reply(status) // the proxy's own error page: no JSON from the backend
    await assert.rejects(api('/extract', {}), (e) => e.code === 'SERVER_UNAVAILABLE' && /not available/.test(e.message))
  }
})

test('the backend\'s own errors keep their message and code', async () => {
  globalThis.fetch = reply(503, { detail: { code: 'LLM_UNAVAILABLE', message: 'AI down' } })
  await assert.rejects(api('/extract', {}), (e) => e.code === 'LLM_UNAVAILABLE' && e.message === 'AI down')
  globalThis.fetch = reply(422, { detail: { code: 'BAD_AUDIO', message: 'audio_b64 is not valid base64' } })
  await assert.rejects(api('/voice/language', {}), (e) => e.code === 'BAD_AUDIO')
})

test('a stalled server times out when a timeout is asked for', async () => {
  globalThis.fetch = (url, opts) => new Promise((_, rej) => opts.signal.addEventListener('abort', () => rej(new Error('aborted'))))
  await assert.rejects(api('/voice/language', {}, undefined, { timeoutMs: 30 }), (e) => e.code === 'TIMEOUT')
})

test('same-site /api by default (Docker, dev proxy); the backend URL comes from VITE_API_BASE at build time', async () => {
  assert.equal(API_BASE, '/api')
  let seen
  globalThis.fetch = async (url, opts) => { seen = { url, opts }; return { ok: true, status: 200, json: async () => ({}) } }
  await api('/config')
  assert.equal(seen.url, '/api/config')
})

test('the access code is sent with every request once entered, and never before', async () => {
  const seen = []
  globalThis.fetch = async (url, opts) => { seen.push(opts.headers || {}); return { ok: true, status: 200, json: async () => ({}) } }
  setAccessCode('')
  await api('/config')
  assert.equal(seen[0]['X-Access-Code'], undefined)
  setAccessCode('the-code')
  assert.equal(getAccessCode(), 'the-code')
  await api('/petitions')
  await api('/extract', { utterance: 'x' })
  assert.equal(seen[1]['X-Access-Code'], 'the-code')
  assert.equal(seen[2]['X-Access-Code'], 'the-code')
  assert.equal(seen[2]['Content-Type'], 'application/json')
  setAccessCode('')
})

test('a server asking for its access code is reported as ACCESS_REQUIRED (the app then asks for it)', async () => {
  globalThis.fetch = reply(401, { detail: { code: 'ACCESS_REQUIRED', message: 'This Petition Co-Pilot needs its access code.' } })
  await assert.rejects(api('/config'), (e) => e.code === 'ACCESS_REQUIRED')
})
