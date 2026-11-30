// Voice layer tests (src/speech.js), run with Node's built-in test runner: `npm test`. No extra dependencies.
// The browser speech APIs are replaced by small fakes, so these run anywhere (CI included). They check the
// behaviour the app relies on, not the browser's own recognition (that needs a real browser and a real voice).
import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'

// ---------------------------------------------------------------- fake browser
const log = []
class FakeRecognition {
  constructor() { this.lang = ''; FakeRecognition.last = this }
  start() { log.push(`start:${this.lang}${this.continuous ? ':cont' : ''}`) }
  stop() { setTimeout(() => this.onend && this.onend(), 1) }
  // test helpers: the browser "hears" something, or fails
  hear(text, confidence = 0.9) {
    this.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: text, confidence }], { isFinal: true })] })
    setTimeout(() => this.onend && this.onend(), 1)
  }
  say(text, confidence = 0.9, isFinal = true) { // a phrase; the session goes on (continuous mode)
    this.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: text, confidence }], { isFinal })] })
  }
  audioStart() { this.onaudiostart && this.onaudiostart() }
  fail(error) { this.onerror({ error }); setTimeout(() => this.onend && this.onend(), 1) }
}
class FakeRecorder { // MediaRecorder: records "something" while running
  constructor() { this.state = 'inactive'; this.mimeType = 'audio/webm' }
  start() { this.state = 'recording' }
  stop() {
    this.state = 'inactive'
    for (let i = 0; i < FakeRecorder.slices; i++) this.ondataavailable({ data: new Blob(['x']) })
    this.onstop && this.onstop()
  }
}
FakeRecorder.slices = 1
FakeRecorder.isTypeSupported = () => true
const spoken = []
let micAnswer = () => new Promise(() => {}) // getUserMedia: by default a permission prompt nobody answers
let micAsked = null // the constraints of the last getUserMedia call
const tracks = [] // microphone tracks handed out (to check they are released)
const grant = () => { // permission given: one microphone track
  const t = { stopped: false, stop() { this.stopped = true } }
  tracks.push(t)
  return Promise.resolve({ getTracks: () => [t] })
}
globalThis.window = {
  SpeechRecognition: FakeRecognition,
  speechSynthesis: {
    getVoices: () => [{ lang: 'en-IN' }, { lang: 'hi-IN' }],
    speak: (u) => { spoken.push(u); setTimeout(() => u.onend && u.onend(), 1) },
    cancel: () => {},
  },
  MediaRecorder: FakeRecorder,
}
Object.defineProperty(globalThis, 'navigator', {
  value: { userAgent: 'test', mediaDevices: { getUserMedia: (c) => { micAsked = c; return micAnswer() } } }, configurable: true,
})
globalThis.SpeechSynthesisUtterance = class { constructor(text) { this.text = text } }

const speech = await import('../src/speech.js')
const tick = (ms = 5) => new Promise((r) => setTimeout(r, ms))

beforeEach(() => { log.length = 0; spoken.length = 0; tracks.length = 0; FakeRecorder.slices = 1; micAnswer = () => new Promise(() => {}) })

// ---------------------------------------------------------------- recognition
test('listenOnce recognises in the language it is given (no English default)', async () => {
  const p = speech.listenOnce('kn-IN')
  await tick()
  assert.deepEqual(log, ['start:kn-IN:cont']) // continuous: Chrome's single-phrase mode ends at the first pause
  FakeRecognition.last.hear('ನನ್ನ ಹೆಸರು ರವಿ', 0.93)
  assert.deepEqual(await p, { text: 'ನನ್ನ ಹೆಸರು ರವಿ', confidence: 0.93, lang: 'kn-IN', audio: null })
})

test('a recording that never starts does not leave the co-pilot stuck in "Listening"', async () => {
  // the microphone recording waits on a permission prompt nobody answers: listening must still begin
  const p = speech.listenOnce('hi-IN', { capture: true })
  await tick(4300) // CAPTURE_WAIT_MS (4 s) and a little more
  assert.deepEqual(log, ['start:hi-IN:cont'])
  FakeRecognition.last.hear('मेरा नाम रवि है')
  const r = await p
  assert.equal(r.text, 'मेरा नाम रवि है')
  assert.equal(r.audio, null) // recognised without the recording (only the language check is skipped)
})

test('"Type instead" while the recording is starting stops listening at once', async () => {
  const p = speech.listenOnce('en-IN', { capture: true })
  await tick(50)
  const t0 = Date.now()
  speech.stopListening()
  const r = await p
  assert.equal(r.error, 'aborted')
  assert.ok(Date.now() - t0 < 500, 'cancelled immediately, not after the capture timeout')
  assert.deepEqual(log, []) // the recogniser never started
})

test('the story microphone still gets its recording when the permission prompt takes longer than 4 s', async () => {
  // first visit: the citizen needs a few seconds to click "Allow". The story must still be language-checked.
  micAnswer = () => new Promise((r) => setTimeout(() => r({ getTracks: () => [{ stop() {} }] }), 4500))
  try {
    const c = speech.createContinuous('en-IN', { capture: true, onText: () => {}, onInterim: () => {}, onError: () => {}, onEnd: () => {} })
    c.start()
    assert.deepEqual(log, ['start:en-IN:cont']) // recognition starts at once, without waiting for the recording
    await tick(4700)
    c.stop()
    const audio = await c.audio()
    assert.ok(audio, 'the recording arrived after 4.5 s and is kept for the language check')
  } finally { micAnswer = () => new Promise(() => {}) }
})

test('recognition errors are reported, never thrown', async () => {
  const p = speech.listenOnce('en-IN')
  await tick()
  FakeRecognition.last.fail('network')
  assert.equal((await p).error, 'network')
})

test('continuous listening keeps what was heard and restarts after the browser ends a session', async () => {
  const heard = []
  const c = speech.createContinuous('kn-IN', { onText: (t) => heard.push(t), onInterim: () => {}, onError: () => {}, onEnd: () => {} })
  c.start()
  const first = FakeRecognition.last
  first.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: 'ಬೀದಿ ದೀಪ', confidence: 0.9 }], { isFinal: true })] })
  first.onend() // the browser ends sessions by itself: it must start again, in the same language
  assert.deepEqual(log, ['start:kn-IN:cont', 'start:kn-IN:cont'])
  assert.deepEqual(heard, ['ಬೀದಿ ದೀಪ'])
  c.stop()
})

test('a fatal error in continuous listening is reported once, with what was heard kept by the caller', async () => {
  const errors = []
  const heard = []
  const c = speech.createContinuous('en-IN', { onText: (t) => heard.push(t), onInterim: () => {}, onError: (e) => errors.push(e), onEnd: () => {} })
  c.start()
  const rec = FakeRecognition.last
  rec.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: 'my name is Ravi', confidence: 0.9 }], { isFinal: true })] })
  rec.onerror({ error: 'not-allowed' })
  rec.onend()
  assert.deepEqual(errors, ['not-allowed'])
  assert.deepEqual(heard, ['my name is Ravi'])
  assert.equal(log.length, 1) // not restarted after a fatal error
})

// ---------------------------------------------------------------- text to speech (only on request)
test('nothing is spoken unless speak() is called', async () => {
  await import('../src/speech.js') // importing the voice layer must not speak
  assert.equal(spoken.length, 0)
})

test('speak() reports a missing voice instead of failing', async () => {
  assert.deepEqual(await speech.speak('ನಮಸ್ಕಾರ', 'kn-IN'), { spoken: false, reason: 'no-voice' })
  assert.deepEqual(await speech.speak('Hello. How are you?', 'en-IN'), { spoken: true })
  assert.deepEqual(spoken.map((u) => u.text), ['Hello.', 'How are you?']) // sentence by sentence
})

test('stopping speech is "aborted", not an error', async () => {
  const saved = window.speechSynthesis.speak
  window.speechSynthesis.speak = (u) => setTimeout(() => u.onerror({ error: 'interrupted' }), 1)
  try {
    assert.deepEqual(await speech.speak('Hello', 'en-IN'), { spoken: false, reason: 'aborted' })
  } finally { window.speechSynthesis.speak = saved }
})

// ---------------------------------------------------------------- short spoken answers
test('yes / no in English, Hindi and Kannada', () => {
  const yes = ['yes', 'correct', 'haan', 'हाँ', 'ಹೌದು']
  const no = ['no', 'not correct', 'nahin', 'नहीं', 'ಇಲ್ಲ']
  assert.equal(speech.classify('Yes', yes, no), 'yes')
  assert.equal(speech.classify('हाँ', yes, no), 'yes')
  assert.equal(speech.classify('ಹೌದು.', yes, no), 'yes')
  assert.equal(speech.classify('not correct', yes, no), 'no') // "no" wins over "correct"
  assert.equal(speech.classify('ಇಲ್ಲ', yes, no), 'no')
  assert.equal(speech.classify('change the address to Hebbal please', yes, no), null) // a correction, not yes/no
})

// ---------------------------------------------------------------- end of speech (VAD), start, echo, recording
const echoClear = () => tick(450) // the tests above used speak(): listening waits ~400 ms after it (echo guard)
test('a pause inside an answer does not end it (an address said in two parts)', async () => {
  await echoClear()
  const p = speech.listenOnce('en-IN')
  await tick()
  const rec = FakeRecognition.last
  rec.say('number 12 3rd cross', 0.92)
  await tick(1000) // a 1 s pause to think: Chrome's single-phrase mode ended the answer here
  rec.say('Hebbal Bengaluru', 0.81)
  const t0 = Date.now()
  const r = await p
  assert.equal(r.text, 'number 12 3rd cross Hebbal Bengaluru')
  assert.equal(r.confidence, 0.81) // the weakest phrase decides, not the last one
  assert.ok(Date.now() - t0 >= speech.END_SILENCE_MS - 50, 'ends only after a real pause')
})

test('a long answer is not cut off while the citizen is still speaking', async () => {
  // before: a fixed 12 s timer ended the answer mid-sentence. Here the "no speech" limit is 1 s and the answer lasts 3 s.
  const p = speech.listenOnce('kn-IN', { timeoutMs: 1000 })
  await tick()
  const rec = FakeRecognition.last
  const words = ['ನಮ್ಮ', 'ಊರಿನ', 'ಮುಖ್ಯ', 'ರಸ್ತೆಯಲ್ಲಿ', 'ಬೀದಿ', 'ದೀಪ']
  for (const w of words) { rec.say(w, 0.9, false); await tick(500) } // interim results while speaking
  rec.say(words.join(' '), 0.9)
  assert.equal((await p).text, words.join(' '))
})

test('silence after speaking ends the answer; a still-unfinished phrase is waited for', async () => {
  const p = speech.listenOnce('hi-IN')
  await tick()
  const rec = FakeRecognition.last
  rec.say('हाँ', 0.0, false) // interim only: Chrome has not finalised it yet
  await tick(speech.END_SILENCE_MS + 200)
  rec.say('हाँ', 0.88) // finalised a moment later: still part of the answer
  assert.equal((await p).text, 'हाँ')
})

test('"Listening" is reported only when the microphone really captures (first words are not lost)', async () => {
  let started = 0
  const p = speech.listenOnce('en-IN', { onStart: () => { started += 1 } })
  await tick()
  assert.equal(started, 0, 'rec.start() alone does not mean the microphone is capturing')
  FakeRecognition.last.audioStart()
  FakeRecognition.last.audioStart()
  assert.equal(started, 1)
  FakeRecognition.last.hear('yes')
  await p
})

test('listening waits for the read-aloud voice to fade out (it does not hear itself)', async () => {
  await speech.speak('Is this correct?', 'en-IN')
  const p = speech.listenOnce('en-IN')
  await tick(50)
  assert.deepEqual(log, [], 'not started while the speakers are still playing')
  await tick(450)
  assert.deepEqual(log, ['start:en-IN:cont'])
  FakeRecognition.last.hear('yes')
  await p
})

test('the recording asks for echo cancellation, noise suppression and auto gain, mono', async () => {
  micAnswer = grant
  const h = await speech.startCapture(1000)
  assert.deepEqual(micAsked, { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })
  await h.stop()
  assert.ok(tracks.every((t) => t.stopped), 'microphone released after the recording')
})

test('only the first ~35 s of a long recording are uploaded; a cut-off recording is marked', async () => {
  micAnswer = grant
  FakeRecorder.slices = 50 // 50 one-second pieces
  const h = await speech.startCapture(60000)
  const blob = await h.stop()
  assert.equal(blob.size, 50)
  assert.equal(blob.head.size, 35)
  assert.equal(blob.truncated, false)
  FakeRecorder.slices = 1
  const h2 = await speech.startCapture(30) // the recording limit is reached
  await tick(60)
  const b2 = await h2.stop()
  assert.equal(b2.truncated, true)
})

test('cancelling the story microphone releases the microphone at once', async () => {
  micAnswer = grant
  await echoClear() // the echo test just above spoke
  const c = speech.createContinuous('en-IN', { capture: true, onText: () => {}, onInterim: () => {}, onError: () => {}, onEnd: () => {} })
  c.start()
  await tick(20)
  assert.equal(tracks.length, 1)
  assert.equal(tracks[0].stopped, false)
  c.cancel() // "Type instead", "New case": before, the recording ran on (microphone on) for up to 2 minutes
  await tick(20)
  assert.equal(tracks[0].stopped, true)
})

test('a recogniser that keeps ending at once is reported, not restarted forever', async () => {
  const errors = []
  const c = speech.createContinuous('en-IN', { onText: () => {}, onInterim: () => {}, onError: (e) => errors.push(e), onEnd: () => {} })
  c.start()
  for (let i = 0; i < 8 && !errors.length; i++) {
    const rec = FakeRecognition.last
    rec.onerror({ error: 'aborted' }) // another tab took speech recognition
    rec.onend()
  }
  assert.deepEqual(errors, ['busy'])
  assert.ok(log.length <= 6)
})
