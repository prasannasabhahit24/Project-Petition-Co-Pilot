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

export function stopListening() {
  if (active) active.finish({ error: 'aborted' })
  if (pending) pending.cancel()
}

/** Listen for one phrase. Resolves {text, confidence, lang, audio} or {error, lang, audio}. Never rejects.
 *  capture: also record the phrase (audio = Blob | null) for the language check. */
export async function listenOnce(lang, { onInterim, timeoutMs = 12000, capture = false } = {}) {
  let cancel
  const cancelled = new Promise((r) => { cancel = () => r('cancelled') })
  const me = { cancel }
  pending = me
  const starting = capture ? startCapture() : Promise.resolve(null)
  const cap = await Promise.race([starting, cancelled])
  if (pending === me) pending = null
  if (cap === 'cancelled') { // "Type instead", "Skip" or "Read aloud" was pressed while the recording was starting
    starting.then((h) => h && h.stop())
    return { error: 'aborted', lang, audio: null }
  }
  const r = await listenOnceRaw(lang, { onInterim, timeoutMs })
  const audio = cap ? await cap.stop() : null
  if (cap && r.error === 'audio-capture') { // this device cannot record and recognise at the same time
    captureOff = true
    return { ...(await listenOnceRaw(lang, { onInterim, timeoutMs })), lang, audio: null }
  }
  return { ...r, lang, audio }
}

function listenOnceRaw(lang, { onInterim, timeoutMs }) {
  return new Promise((resolve) => {
    if (!SR) return resolve({ error: 'unsupported' })
    stopListening()
    const rec = new SR()
    rec.lang = lang
    rec.interimResults = true
    rec.continuous = false
    rec.maxAlternatives = 1
    let done = false
    let text = ''
    let conf = null
    const finish = (r) => {
      if (done) return
      done = true
      clearTimeout(timer)
      if (active && active.rec === rec) active = null
      try { rec.stop() } catch { /* already stopped */ }
      resolve(r)
    }
    const result = () => (text ? { text, confidence: conf } : { error: 'no-speech' })
    const timer = setTimeout(() => finish(result()), timeoutMs)
    rec.onresult = (e) => {
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) {
          text = (text + ' ' + r[0].transcript).trim()
          conf = normConf(r[0].confidence)
        } else interim += r[0].transcript
      }
      if (onInterim) onInterim((text + ' ' + interim).trim())
    }
    rec.onerror = (e) => finish(text ? { text, confidence: conf } : { error: e.error || 'error' })
    rec.onend = () => finish(result())
    active = { rec, finish }
    try { rec.start() } catch { finish({ error: 'error' }) }
  })
}

/** Continuous listening for the citizen's story. Restarts itself when the browser ends a session.
 *  Voice-first: once something has been said, `silenceMs` of quiet calls onSilence (the citizen has finished),
 *  so nobody has to press "stop". */
export function createContinuous(lang, { onText, onInterim, onError, onEnd, onSilence, silenceMs = 3000, capture = false }) {
  if (!SR) return null
  let rec = null
  let wanted = false
  let heard = false
  let quiet = null
  let cap = null // Promise of the recording handle (capture), so audio() can hand the recording over
  const armSilence = () => {
    clearTimeout(quiet)
    if (heard && onSilence) quiet = setTimeout(() => { if (wanted) onSilence() }, silenceMs)
  }
  const start = () => {
    stopListening()
    wanted = true
    heard = false
    cap = capture ? startCapture(120000, Infinity) : null // never blocks: wait for the permission prompt
    rec = new SR()
    rec.lang = lang
    rec.continuous = true
    rec.interimResults = true
    rec.onresult = (e) => {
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
        const c = cap
        cap = null
        c.then((h) => h && h.stop())
        return // onend restarts the recogniser
      }
      wanted = false
      if (cap) { const c = cap; cap = null; c.then((h) => h && h.stop()) } // release the microphone recording
      onError(e.error || 'error')
    }
    rec.onend = () => {
      if (wanted) {
        try { rec.start() } catch { wanted = false; onEnd() }
      } else onEnd()
    }
    try { rec.start() } catch { wanted = false; onError('error') }
  }
  const stop = () => {
    wanted = false
    clearTimeout(quiet)
    try { rec && rec.stop() } catch { /* ignore */ }
  }
  /** The recording of this session (Blob | null). Call after stop(). */
  const audio = async () => {
    const c = cap
    cap = null
    const h = c ? await c : null
    return h ? h.stop() : null
  }
  return { start, stop, audio, lang }
}

// ---------------------------------------------------------------- recording (for the language check)
const MR = typeof window !== 'undefined' ? window.MediaRecorder : null
export const captureSupported = !!(MR && typeof navigator !== 'undefined' && navigator.mediaDevices
  && navigator.mediaDevices.getUserMedia)
const CAPTURE_WAIT_MS = 4000
let captureOff = false // set when this device cannot record and recognise at the same time

/** Record the microphone in memory, at most maxMs. Resolves { stop(): Promise<Blob|null> } or null.
 *  waitMs: how long to wait for the recording to start (a one-shot listen waits for it before listening). */
export async function startCapture(maxMs = 30000, waitMs = CAPTURE_WAIT_MS) {
  if (!captureSupported || captureOff) return null
  // Never wait for the recording for long: a permission prompt left open (or a busy device) must not keep the
  // co-pilot stuck in "Listening". Without the recording, speech is still recognised; only the language check
  // of that utterance is skipped.
  const got = navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
  const stream = await (waitMs === Infinity ? got
    : Promise.race([got, new Promise((r) => setTimeout(() => r(null), waitMs))])).catch(() => null)
  if (!stream) {
    got.then((st) => st.getTracks().forEach((t) => t.stop())).catch(() => {}) // arrived late: release it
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
  rec.ondataavailable = (e) => { if (e.data && e.data.size) parts.push(e.data) }
  try { rec.start() } catch { release(); return null }
  const limit = setTimeout(() => { if (rec.state === 'recording') rec.stop() }, maxMs)
  let done = null
  const stop = () => done || (done = new Promise((resolve) => {
    clearTimeout(limit)
    const finish = () => {
      release()
      resolve(parts.length ? new Blob(parts, { type: rec.mimeType || mime || 'audio/webm' }) : null)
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
  if (ttsSupported) window.speechSynthesis.cancel()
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
