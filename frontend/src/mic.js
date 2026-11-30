// Microphone permission: ask the browser itself (never a fake dialog), read the current state where the browser
// can tell, and turn failures into one of a few clear states the app can explain and retry.
//
// States: 'granted' | 'prompt' (not asked yet) | 'dismissed' (the request was closed without a choice) |
// 'denied' | 'no-device' | 'busy' (used by another app) | 'service' (speech recognition is blocked here) |
// 'insecure' (not https / localhost) | 'unsupported' | 'unknown' (the browser cannot say before asking).

import { MIC_CONSTRAINTS } from './speech.js'

const nav = () => (typeof navigator !== 'undefined' ? navigator : null)

/** Can this page use the microphone at all? 'ok' | 'insecure' | 'unsupported'. */
export function micSupport() {
  if (typeof window !== 'undefined' && window.isSecureContext === false) return 'insecure'
  const n = nav()
  return n && n.mediaDevices && n.mediaDevices.getUserMedia ? 'ok' : 'unsupported'
}

async function permissionStatus() {
  const n = nav()
  if (!n || !n.permissions || !n.permissions.query) return null
  try {
    return await n.permissions.query({ name: 'microphone' })
  } catch {
    return null // e.g. a browser that does not know the "microphone" permission name
  }
}

/** The state without asking the user: 'granted' | 'denied' | 'prompt' | 'unknown' (or 'insecure' / 'unsupported'). */
export async function queryMic() {
  const s = micSupport()
  if (s !== 'ok') return s
  const st = await permissionStatus()
  return st && ['granted', 'denied', 'prompt'].includes(st.state) ? st.state : 'unknown'
}

/** Call onChange(state) whenever the permission changes (allowed or revoked in the browser's settings, or the
 *  app is back from the system settings). Returns a function that stops watching. */
export function watchMic(onChange) {
  let st = null
  let stopped = false
  const handler = () => { if (!stopped && st) onChange(st.state) }
  permissionStatus().then((s) => {
    if (stopped || !s) return
    st = s
    if (s.addEventListener) s.addEventListener('change', handler)
    else s.onchange = handler
  })
  return () => {
    stopped = true
    if (st && st.removeEventListener) st.removeEventListener('change', handler)
    else if (st) st.onchange = null
  }
}

/** Ask for the microphone with the browser's own permission request (call it from a button press). Nothing is
 *  recorded: the microphone is released at once. Resolves the resulting state; never rejects. */
export async function requestMic() {
  const s = micSupport()
  if (s !== 'ok') return s
  try {
    const stream = await nav().mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS })
    stream.getTracks().forEach((t) => t.stop())
    return 'granted'
  } catch (e) {
    const name = e && e.name
    if (name === 'NotFoundError' || name === 'OverconstrainedError' || name === 'DevicesNotFoundError') return 'no-device'
    if (name === 'NotReadableError' || name === 'TrackStartError' || name === 'AbortError') return 'busy'
    if (name === 'SecurityError') return 'insecure'
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      // closed without a choice: the browser still says "prompt", and asking again shows the request again
      return (await queryMic()) === 'prompt' ? 'dismissed' : 'denied'
    }
    return 'unknown'
  }
}

/** A speech-recognition error that is about the microphone -> its state (else null: not a microphone problem). */
export async function micStateFromRecognition(error) {
  if (error === 'audio-capture') return 'no-device'
  if (error === 'service-not-allowed') return 'service'
  if (error === 'not-allowed') {
    const q = await queryMic()
    return q === 'granted' ? 'service' : q === 'prompt' ? 'dismissed' : 'denied'
  }
  return null
}
