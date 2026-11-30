// Microphone permission (src/mic.js): the browser's own request, the states the app explains, and changes such as
// a revoked permission. getUserMedia and the Permissions API are fakes here, so this checks the app's handling,
// not a real browser's dialog.
import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'

let permState = 'prompt' // what navigator.permissions reports
let permSupported = true
let gum // getUserMedia behaviour for the current test
const calls = []
const tracks = []
const permListeners = new Set()
const status = {
  get state() { return permState },
  addEventListener: (t, f) => permListeners.add(f),
  removeEventListener: (t, f) => permListeners.delete(f),
}
const domError = (name) => Object.assign(new Error(name), { name })

globalThis.window = { isSecureContext: true }
Object.defineProperty(globalThis, 'navigator', {
  configurable: true,
  value: {
    userAgent: 'test',
    permissions: { query: async ({ name }) => { if (!permSupported || name !== 'microphone') throw new TypeError('x'); return status } },
    mediaDevices: { getUserMedia: (c) => { calls.push(c); return gum() } },
  },
})
const grant = async () => { const t = { stopped: false, stop() { this.stopped = true } }; tracks.push(t); return { getTracks: () => [t] } }

const mic = await import('../src/mic.js')
const tick = () => new Promise((r) => setTimeout(r, 0))

beforeEach(() => {
  permState = 'prompt'; permSupported = true; gum = grant; calls.length = 0; tracks.length = 0
  window.isSecureContext = true
})

test('first visit: the state is read without asking (no dialog on page load)', async () => {
  assert.equal(await mic.queryMic(), 'prompt')
  assert.equal(calls.length, 0, 'getUserMedia (the real permission request) is not called by a query')
})

test('the browser\'s own request: granted, and nothing keeps recording', async () => {
  assert.equal(await mic.requestMic(), 'granted')
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0], { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })
  assert.ok(tracks.every((t) => t.stopped), 'the microphone is released at once')
})

test('denied, and closed without a choice, are told apart', async () => {
  gum = async () => { throw domError('NotAllowedError') }
  permState = 'denied'
  assert.equal(await mic.requestMic(), 'denied')
  permState = 'prompt' // the dialog was dismissed: asking again shows it again
  assert.equal(await mic.requestMic(), 'dismissed')
})

test('no microphone, microphone busy, insecure page, no API', async () => {
  gum = async () => { throw domError('NotFoundError') }
  assert.equal(await mic.requestMic(), 'no-device')
  gum = async () => { throw domError('NotReadableError') }
  assert.equal(await mic.requestMic(), 'busy')
  window.isSecureContext = false
  assert.equal(await mic.requestMic(), 'insecure')
  assert.equal(await mic.queryMic(), 'insecure')
  window.isSecureContext = true
  const md = navigator.mediaDevices
  navigator.mediaDevices = undefined
  try { assert.equal(await mic.requestMic(), 'unsupported') } finally { navigator.mediaDevices = md }
})

test('a browser without the permission query is "unknown", and the request still works', async () => {
  permSupported = false
  assert.equal(await mic.queryMic(), 'unknown')
  assert.equal(await mic.requestMic(), 'granted')
})

test('a revoked (or newly allowed) permission is reported', async () => {
  const seen = []
  const stop = mic.watchMic((s) => seen.push(s))
  await tick()
  permState = 'denied'
  permListeners.forEach((f) => f())
  permState = 'granted'
  permListeners.forEach((f) => f())
  assert.deepEqual(seen, ['denied', 'granted'])
  stop()
  permListeners.forEach((f) => f())
  assert.deepEqual(seen, ['denied', 'granted'], 'nothing after stop()')
})

test('speech-recognition errors about the microphone become clear states', async () => {
  permState = 'denied'
  assert.equal(await mic.micStateFromRecognition('not-allowed'), 'denied')
  permState = 'prompt'
  assert.equal(await mic.micStateFromRecognition('not-allowed'), 'dismissed')
  permState = 'granted' // allowed, yet refused: the speech service is blocked (browser setting / policy)
  assert.equal(await mic.micStateFromRecognition('not-allowed'), 'service')
  assert.equal(await mic.micStateFromRecognition('service-not-allowed'), 'service')
  assert.equal(await mic.micStateFromRecognition('audio-capture'), 'no-device')
  assert.equal(await mic.micStateFromRecognition('network'), null) // not a microphone problem
  assert.equal(await mic.micStateFromRecognition('no-speech'), null)
  assert.equal(await mic.micStateFromRecognition(undefined), null)
})
