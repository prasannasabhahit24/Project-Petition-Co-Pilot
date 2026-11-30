// Voice layer: browser speech recognition (Chrome / Edge) and browser text-to-speech.
// Recognition is done by the browser's own speech service. Browsers cannot tell which language is spoken: the
// recogniser transcribes in the one language it is set to (rec.lang), and other speech comes back as confident
// wrong-language text. So each utterance is also recorded here, in memory only, for the server's local language
// check, and can be transcribed again in the right language (startCapture / transcribeAudio). Nothing is saved.

const SR = typeof window !== 'undefined' ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null
export const speechSupported = !!SR
export const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window

// Chrome reports confidence 0 when it has no score for a language: treat that as "unknown", not "bad".
const normConf = (c) => (typeof c === 'number' && c > 0 ? c : null)

let active = null // the one-shot recognition in progress, so it can be cancelled
let pending = null // a one-shot listen still waiting for the microphone recording to start

// End of speech for a one-shot answer. Chrome's own single-phrase mode (continuous = false) ends at the first
// short pause, which cut addresses and longer answers in half ("No. 12, 3rd Cross … [pause] … Hebbal"). So the
// recogniser runs continuously and the answer ends after END_SILENCE_MS without any new result. Chrome itself
// takes ~0.5-1 s of quiet to finalise a phrase, so the pause a citizen can make is about 2 s.
export const END_SILENCE_MS = 1500
const END_SILENCE_INTERIM_MS = 2500 // a phrase is still being finalised: wait longer before ending
const MAX_ANSWER_MS = 45000 // hard cap for one answer (it ends earlier at the first real pause)
const READY_FALLBACK_MS = 3000 // a browser without onaudiostart: treat the microphone as ready after this

// Echo guard: the speakers keep playing for a moment after speechSynthesis reports the end, and the microphone
// would hear that tail (the app transcribing its own voice). Listening starts only after this much quiet.
const ECHO_TAIL_MS = 400
let speechEndedAt = 0
const echoWait = () => Math.max(0, speechEndedAt + ECHO_TAIL_MS - Date.now())
const ttsBusy = () => ttsSupported && window.speechSynthesis.speaking

export function stopListening() {
  if (active) active.finish({ error: 'aborted' })
  if (pending) pending.cancel()
}

/** Listen for one answer. Resolves {text, confidence, lang, audio} or {error, lang, audio}. Never rejects.
 *  capture: also record the answer (audio = Blob | null) for the language check.
 *  onStart: called once the microphone is really capturing (say "Listening" only then, or first words are lost).
 *  timeoutMs: give up when nothing at all is heard for this long. */
export async function listenOnce(lang, { onInterim, onStart, timeoutMs = 12000, maxMs = MAX_ANSWER_MS, capture = false } = {}) {
  let cancel
  const cancelled = new Promise((r) => { cancel = () => r('cancelled') })
  const me = { cancel }
  pending = me
  const wait = echoWait()
  const starting = (wait ? new Promise((r) => setTimeout(r, wait)) : Promise.resolve())
    .then(() => (capture ? startCapture(maxMs + 5000) : null))
  const cap = await Promise.race([starting, cancelled])
  if (pending === me) pending = null
  if (cap === 'cancelled') { // "Type instead", "Skip" or "Read aloud" was pressed while the recording was starting
    starting.then((h) => h && h.stop())
    return { error: 'aborted', lang, audio: null }
  }
  const r = await listenOnceRaw(lang, { onInterim, onStart, timeoutMs, maxMs })
  const audio = cap ? await cap.stop() : null
  if (cap && r.error === 'audio-capture') { // this device cannot record and recognise at the same time
    captureOff = true
    return { ...(await listenOnceRaw(lang, { onInterim, onStart, timeoutMs, maxMs })), lang, audio: null }
  }
  return { ...r, lang, audio }
}

function listenOnceRaw(lang, { onInterim, onStart, timeoutMs, maxMs }) {
  return new Promise((resolve) => {
    if (!SR) return resolve({ error: 'unsupported' })
    stopListening()
    const rec = new SR()
    rec.lang = lang
    rec.interimResults = true
    rec.continuous = true // the end of the answer is decided below, not at Chrome's first pause
    rec.maxAlternatives = 1
    let done = false
    let ending = false
    let text = ''
    let conf = null
    let interim = ''
    let ready = false
    let endTimer = null
    let safety = null
    const markReady = () => {
      if (ready) return
      ready = true
      clearTimeout(readyFallback)
      if (onStart) onStart()
    }
    const finish = (r) => {
      if (done) return
      done = true
      clearTimeout(noSpeech); clearTimeout(endTimer); clearTimeout(capTimer); clearTimeout(safety); clearTimeout(readyFallback)
      if (active && active.rec === rec) active = null
      try { rec.stop() } catch { /* already stopped */ }
      resolve(r)
    }
    const result = () => (text ? { text, confidence: conf } : { error: 'no-speech' })
    // Stop and let the browser deliver the final result of what is still being finalised, then resolve.
    const endGracefully = () => {
      if (ending || done) return
      ending = true
      try { rec.stop() } catch { finish(result()); return }
      safety = setTimeout(() => finish(result()), 1500)
    }
    const noSpeech = setTimeout(() => finish(result()), timeoutMs) // nothing heard at all
    const capTimer = setTimeout(endGracefully, maxMs)
    const readyFallback = setTimeout(markReady, READY_FALLBACK_MS)
    rec.onaudiostart = markReady
    rec.onspeechstart = markReady
    rec.onresult = (e) => {
      markReady()
      clearTimeout(noSpeech)
      interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) {
          const t = r[0].transcript.trim()
          if (t) text = (text + ' ' + t).trim()
          const c = normConf(r[0].confidence)
          if (c != null) conf = conf == null ? c : Math.min(conf, c) // the weakest phrase decides
        } else interim += r[0].transcript
      }
      if (onInterim) onInterim((text + ' ' + interim).trim())
      if (!ending) {
        clearTimeout(endTimer)
        endTimer = setTimeout(endGracefully, interim.trim() ? END_SILENCE_INTERIM_MS : END_SILENCE_MS)
      }
    }
    rec.onerror = (e) => {
      if (e.error === 'no-speech' && text) return // quiet after the answer: onend resolves with the text
      finish(text ? { text, confidence: conf } : { error: e.error || 'error' })
    }
    rec.onend = () => finish(result())
    active = { rec, finish }
    try { rec.start() } catch { finish({ error: 'error' }) }
  })
}

/** Continuous listening for the citizen's story. Restarts itself when the browser ends a session.
 *  Voice-first: once something has been said, `silenceMs` of quiet calls onSilence (the citizen has finished),
 *  so nobody has to press "stop". onStart: the microphone is really capturing (first time only). */
export function createContinuous(lang, { onText, onInterim, onError, onEnd, onSilence, onStart, silenceMs = 3000, capture = false }) {
  if (!SR) return null
  let rec = null
  let wanted = false
  let heard = false
  let quiet = null
  let ready = false
  let readyFallback = null
  let startedAt = 0
  let quickEnds = 0 // sessions that ended at once with nothing heard (another tab / app holds recognition)
  let cap = null // Promise of the recording handle (capture), so audio() can hand the recording over
  const markReady = () => {
    if (ready) return
    ready = true
    clearTimeout(readyFallback)
    if (onStart) onStart()
  }
  const releaseCapture = () => {
    if (!cap) return
    const c = cap
    cap = null
    c.then((h) => h && h.stop())
  }
  const armSilence = () => {
    clearTimeout(quiet)
    if (heard && onSilence) quiet = setTimeout(() => { if (wanted) onSilence() }, silenceMs)
  }
  const begin = () => {
    if (!wanted) return
    cap = capture ? startCapture(STORY_MAX_MS, Infinity) : null // never blocks: wait for the permission prompt
    rec = new SR()
    rec.lang = lang
    rec.continuous = true
    rec.interimResults = true
    rec.onaudiostart = markReady
    rec.onspeechstart = markReady
    rec.onresult = (e) => {
      markReady()
      quickEnds = 0
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) {
          const t = r[0].transcript.trim()
          if (t) { heard = true; onText(t, normConf(r[0].confidence)) }
        } else interim += r[0].transcript
      }
      onInterim(interim)
      armSilence() // any sound (interim or final) restarts the quiet timer
    }
    rec.onerror = (e) => {
      if (e.error === 'no-speech' || e.error === 'aborted') return
      if (e.error === 'audio-capture' && cap) { // cannot record and recognise together here: recognise only
        captureOff = true
        releaseCapture()
        return // onend restarts the recogniser
      }
      wanted = false
      clearTimeout(quiet)
      releaseCapture() // release the microphone recording
      onError(e.error || 'error')
    }
    rec.onend = () => {
      if (wanted) {
        // a session that ends immediately, again and again, is a loop (recognition taken by another tab): stop
        quickEnds = Date.now() - startedAt < 1000 ? quickEnds + 1 : 0
        if (quickEnds >= 5) {
          wanted = false
          clearTimeout(quiet)
          releaseCapture()
          onError('busy')
          return
        }
        startedAt = Date.now()
        try { rec.start() } catch { wanted = false; releaseCapture(); onEnd() }
      } else onEnd()
    }
    startedAt = Date.now()
    readyFallback = setTimeout(markReady, READY_FALLBACK_MS)
    try { rec.start() } catch { wanted = false; releaseCapture(); onError('error') }
  }
  const start = () => {
    stopListening()
    wanted = true
    heard = false
    ready = false
    const wait = echoWait()
    if (wait) setTimeout(begin, wait) // the app's own voice is still fading out of the speakers
    else begin()
  }
  const stop = () => {
    wanted = false
    clearTimeout(quiet)
    clearTimeout(readyFallback)
    try { rec && rec.stop() } catch { /* ignore */ }
  }
  /** Stop and throw the recording away (the microphone is released at once, not when the recording limit ends). */
  const cancel = () => {
    stop()
    releaseCapture()
  }
  /** The recording of this session (Blob | null). Call after stop(). */
  const audio = async () => {
    const c = cap
    cap = null
    const h = c ? await c : null
    return h ? h.stop() : null
  }
  return { start, stop, cancel, audio, lang }
}

// ---------------------------------------------------------------- recording (for the language check)
const MR = typeof window !== 'undefined' ? window.MediaRecorder : null
export const captureSupported = !!(MR && typeof navigator !== 'undefined' && navigator.mediaDevices
  && navigator.mediaDevices.getUserMedia)
const CAPTURE_WAIT_MS = 4000
const STORY_MAX_MS = 180000 // the story recording (used to transcribe it again after a language switch)
const SLICE_MS = 1000 // the recording arrives in 1 s pieces...
const HEAD_SLICES = 35 // ...and only the first ~35 s are uploaded for the language check (the server uses 30 s)
// Same processing the browser's own recogniser uses: echo cancellation (the app's read-aloud voice), noise
// suppression and automatic gain (a quiet or distant speaker), one channel (speech; half the data of stereo).
export const MIC_CONSTRAINTS = { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 }
let captureOff = false // set when this device cannot record and recognise at the same time

/** Record the microphone in memory, at most maxMs. Resolves { stop(): Promise<Blob|null> } or null.
 *  The Blob carries .head (the first ~35 s, a valid recording prefix: what the language check needs) and
 *  .truncated (the maxMs limit was reached: the end of the speech is not in it).
 *  waitMs: how long to wait for the recording to start (a one-shot listen waits for it before listening). */
export async function startCapture(maxMs = 30000, waitMs = CAPTURE_WAIT_MS) {
  if (!captureSupported || captureOff) return null
  // Never wait for the recording for long: a permission prompt left open (or a busy device) must not keep the
  // co-pilot stuck in "Listening". Without the recording, speech is still recognised; only the language check
  // of that utterance is skipped.
  let got
  try {
    got = navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS })
  } catch { return null } // insecure origin (no https) or an old browser: recognition still works
  const stream = await (waitMs === Infinity ? got
    : Promise.race([got, new Promise((r) => setTimeout(() => r(null), waitMs))])).catch(() => null)
  if (!stream) {
    Promise.resolve(got).then((st) => st && st.getTracks().forEach((t) => t.stop())).catch(() => {}) // arrived late: release it
    return null
  }
  const release = () => stream.getTracks().forEach((t) => t.stop())
  const mime = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4']
    .find((m) => MR.isTypeSupported && MR.isTypeSupported(m))
  let rec
  try {
    rec = new MR(stream, mime ? { mimeType: mime, audioBitsPerSecond: 32000 } : undefined)
  } catch { release(); return null }
  const parts = []
  let truncated = false
  rec.ondataavailable = (e) => { if (e.data && e.data.size) parts.push(e.data) }
  try { rec.start(SLICE_MS) } catch { release(); return null }
  const limit = setTimeout(() => { if (rec.state === 'recording') { truncated = true; rec.stop() } }, maxMs)
  let done = null
  const stop = () => done || (done = new Promise((resolve) => {
    clearTimeout(limit)
    const finish = () => {
      release()
      if (!parts.length) return resolve(null)
      const type = rec.mimeType || mime || 'audio/webm'
      const blob = new Blob(parts, { type })
      blob.head = parts.length > HEAD_SLICES ? new Blob(parts.slice(0, HEAD_SLICES), { type }) : blob
      blob.truncated = truncated
      resolve(blob)
    }
    if (rec.state === 'inactive') finish()
    else {
      rec.onstop = finish
      try { rec.stop() } catch { finish() }
    }
  }))
  return { stop }
}

/** Base64 of a Blob, for sending it in a JSON body. */
export function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader()
    fr.onload = () => resolve(String(fr.result).split(',')[1] || '')
    fr.onerror = () => reject(fr.error)
    fr.readAsDataURL(blob)
  })
}

// Chrome / Edge 135+ can recognise a given audio track (start(track)) instead of the live microphone.
const chromium = typeof navigator !== 'undefined' ? navigator.userAgent.match(/Chrom(?:e|ium)\/(\d+)/) : null
export const reTranscribeSupported = !!(SR && chromium && Number(chromium[1]) >= 135
  && typeof window !== 'undefined' && window.AudioContext)

/** Transcribe a recording again, in `lang` (after the language check found another language). The recording is
 *  played silently into the recogniser, in real time. Resolves {text, confidence} or {error}. */
export async function transcribeAudio(blob, lang, { onInterim } = {}) {
  if (!blob || !reTranscribeSupported) return { error: 'unsupported' }
  let ctx = null
  try {
    ctx = new window.AudioContext()
    const buf = await ctx.decodeAudioData(await blob.arrayBuffer())
    const dest = ctx.createMediaStreamDestination()
    const src = ctx.createBufferSource()
    src.buffer = buf
    src.connect(dest) // not to the speakers
    const track = dest.stream.getAudioTracks()[0]
    return await new Promise((resolve) => {
      stopListening()
      const rec = new SR()
      rec.lang = lang
      rec.continuous = true
      rec.interimResults = true
      let text = ''
      let conf = null
      let done = false
      const result = () => (text ? { text, confidence: conf } : { error: 'no-speech' })
      const finish = (r) => {
        if (done) return
        done = true
        clearTimeout(timer)
        if (active && active.rec === rec) active = null
        try { src.stop() } catch { /* ended */ }
        try { rec.stop() } catch { /* stopped */ }
        resolve(r)
      }
      const timer = setTimeout(() => finish(result()), buf.duration * 1000 + 8000)
      rec.onresult = (e) => {
        let interim = ''
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const r = e.results[i]
          if (r.isFinal) {
            text = (text + ' ' + r[0].transcript).trim()
            const c = normConf(r[0].confidence)
            if (c != null) conf = conf == null ? c : Math.min(conf, c)
          } else interim += r[0].transcript
        }
        if (onInterim) onInterim((text + ' ' + interim).trim())
      }
      rec.onerror = (e) => finish(text ? result() : { error: e.error || 'error' })
      rec.onend = () => finish(result())
      src.onended = () => setTimeout(() => { try { rec.stop() } catch { /* stopped */ } }, 1200)
      active = { rec, finish }
      rec.start(track)
      src.start()
    })
  } catch {
    return { error: 'unsupported' }
  } finally {
    if (ctx) ctx.close().catch(() => {})
  }
}

// ---------------------------------------------------------------- text to speech
function voices() {
  return new Promise((resolve) => {
    const v = window.speechSynthesis.getVoices()
    if (v.length) return resolve(v)
    const t = setTimeout(() => resolve(window.speechSynthesis.getVoices()), 800)
    window.speechSynthesis.onvoiceschanged = () => { clearTimeout(t); resolve(window.speechSynthesis.getVoices()) }
  })
}

function chunks(text) {
  // Chrome cuts long utterances short, so speak sentence by sentence.
  return text.split(/(?<=[.?!।])\s+/).map((s) => s.trim()).filter(Boolean)
}

export function cancelSpeech() {
  if (!ttsSupported) return
  if (ttsBusy()) speechEndedAt = Date.now() // the voice stops now: listening waits for its tail (echo guard)
  window.speechSynthesis.cancel()
}

/** Speak text. Resolves {spoken:boolean, reason?}. Never rejects; if no voice exists for the language the text is simply shown. */
export async function speak(text, lang) {
  if (!ttsSupported) return { spoken: false, reason: 'unsupported' }
  const all = await voices()
  const short = lang.slice(0, 2).toLowerCase()
  const voice = all.find((v) => v.lang.replace('_', '-').toLowerCase() === lang.toLowerCase())
    || all.find((v) => v.lang.toLowerCase().startsWith(short))
  if (!voice) return { spoken: false, reason: 'no-voice' }
  window.speechSynthesis.cancel()
  for (const part of chunks(text)) {
    const ok = await new Promise((resolve) => {
      const u = new SpeechSynthesisUtterance(part)
      u.lang = voice.lang
      u.voice = voice
      u.rate = 0.92
      const t = setTimeout(() => resolve(false), 4000 + part.length * 120)
      u.onend = () => { clearTimeout(t); resolve(true) }
      // cancelled (Stop pressed, or a new page / question): not an error, and no "no voice" note
      u.onerror = (e) => { clearTimeout(t); resolve(e && (e.error === 'interrupted' || e.error === 'canceled') ? 'aborted' : false) }
      window.speechSynthesis.speak(u)
    })
    speechEndedAt = Date.now() // echo guard: the microphone waits for the speakers to go quiet
    if (ok === 'aborted') return { spoken: false, reason: 'aborted' }
    if (!ok) return { spoken: false, reason: 'error' }
  }
  return { spoken: true }
}

/** 'yes' | 'no' | null for a short spoken reply, using the configured word lists. */
export function classify(text, yesWords = [], noWords = []) {
  const t = text.toLowerCase().replace(/[.,!?।]/g, ' ').replace(/\s+/g, ' ').trim()
  if (!t || t.split(' ').length > 4) return null
  const words = t.split(' ')
  const has = (list) => list.some((w) => {
    const lw = w.toLowerCase()
    return lw.includes(' ') ? t.includes(lw) : words.includes(lw)
  })
  if (has(noWords)) return 'no' // check "no" first so "not correct" is not read as "correct"
  if (has(yesWords)) return 'yes'
  return null
}
