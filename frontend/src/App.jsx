import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api, getJSON, setAccessCode } from './api'
import * as speech from './speech'
import { FieldCard, InstallButton, MicPanel, Stepper } from './components.jsx'
import { micStateFromRecognition, micSupport, queryMic, requestMic, watchMic } from './mic'
import { isStandalone, platform } from './install'

const today = () => new Date().toISOString().slice(0, 10)
const DRAFT_KEY = 'petition-copilot-draft'
// 'auto' = detect from what the citizen says. The writer can still pick a fixed value.
const defaultSetup = {
  docType: 'auto', spoken: 'auto', docLang: 'auto',
  office: 'tahsildar', officeOther: '', place: '', consent: false,
}
const LANG_KEYS = ['en', 'hi', 'kn']
const newPetitionId = () => (window.crypto && crypto.randomUUID ? crypto.randomUUID().replace(/-/g, '')
  : Date.now().toString(36) + Math.random().toString(36).slice(2))
const STATUS_LABEL = { draft: 'Draft', confirmed: 'Confirmed by citizen', approved: 'Approved, PDF made' }

const LAST_LANG_KEY = 'petition-copilot-last-lang'
// The voice language check runs on the server's CPU (~0.5-1.5 s). Past this the recogniser's text is used as is.
const VOICE_CHECK_TIMEOUT_MS = 15000

// Browser speech recognition cannot detect the language by itself: it transcribes in the one language it is set to.
// So it needs a starting language, which is only a guess (shown as "detecting", never as a choice): the language
// last heard on this device, else the browser's language list. Every utterance is also checked by the server's
// local voice language check (/api/voice/language), and the recogniser follows the citizen.
function guessLang() {
  try {
    const last = localStorage.getItem(LAST_LANG_KEY)
    if (LANG_KEYS.includes(last)) return last
  } catch { /* private mode */ }
  const prefs = (typeof navigator !== 'undefined' && (navigator.languages || [navigator.language])) || []
  for (const p of prefs) {
    const short = (p || '').slice(0, 2).toLowerCase()
    if (LANG_KEYS.includes(short)) return short
  }
  return 'en'
}

export default function App() {
  const [cfg, setCfg] = useState(null)
  const [fatal, setFatal] = useState('')
  const [needAccess, setNeedAccess] = useState(null) // the server needs its access code: '' | 'wrong'
  const [accessInput, setAccessInput] = useState('')
  /** First request: the app's configuration. A server with an access code answers ACCESS_REQUIRED until it is given. */
  function loadConfig(entered) {
    getJSON('/config').then((c) => { setNeedAccess(null); setFatal(''); setCfg(c) }).catch((e) => {
      if (e.code === 'ACCESS_REQUIRED') { setAccessCode(''); setNeedAccess(entered ? 'wrong' : '') } else setFatal(e.message)
    })
  }
  const [stage, setStage] = useState('setup') // setup | capture | readback | review
  const [setup, setSetup] = useState(defaultSetup)

  // what is in effect right now (async voice loops read the ref, render reads the state)
  const curRef = useRef({ lang: 'en', docType: null, docLang: 'en' })
  const [cur, setCurState] = useState(curRef.current)
  const setCur = (patch) => { curRef.current = { ...curRef.current, ...patch }; setCurState(curRef.current) }
  const docLangFollowsRef = useRef(true) // document language follows the spoken language until someone picks one
  const [langDetected, setLangDetected] = useState(false)
  const langDetectedRef = useRef(false) // after the first detection, the document language never changes by itself
  const [langConfirm, setLangConfirm] = useState(null) // language the citizen switched to, pending doc-language choice
  const langConfirmRef = useRef(null) // same, for the voice loop
  const langVoiceAskedRef = useRef(null) // the switch whose document-language question was already asked by voice
  const pendingStoryRef = useRef(null) // story waiting for the document type to be chosen
  const confirmingRef = useRef(false) // the read-back is being confirmed: a second "yes" is ignored
  const storyBusyRef = useRef(false) // the story is being read now: a second submission is ignored

  // case data
  const [fields, setFields] = useState({})
  const fieldsRef = useRef({})
  const [story, setStory] = useState('')
  const storyRef = useRef('')
  const storyConf = useRef(null)
  const [interim, setInterim] = useState('')
  const [micOn, setMicOn] = useState(false)
  const [micReady, setMicReady] = useState(false) // the story microphone is really capturing (not just switched on)
  const contRef = useRef(null)

  // dialogue
  const askedRef = useRef([])
  const followRef = useRef(0)
  const [followups, setFollowups] = useState(0)
  const [question, setQuestion] = useState(null)
  const [qStatus, setQStatus] = useState('') // speaking | listening | typing
  const [heard, setHeard] = useState('')
  const [repeatMsg, setRepeatMsg] = useState('')
  const [typeBox, setTypeBox] = useState(null) // { value, resolve }
  const runRef = useRef(0) // cancels running voice loops
  const interruptRef = useRef(null) // 'type' | 'skip' | 'external': pressed while a question is being asked / listened to
  // The question waiting for an answer right now: { key, choice, resolve }. An answer can arrive from the question
  // card (voice / type box) or from the main text box and microphone; all of them resolve this same question.
  const answerRef = useRef(null)
  const processedRef = useRef('') // the part of the text box already used (story + answers given there)
  const micConfRef = useRef(null) // lowest speech confidence since the main microphone was switched on
  const [langNote, setLangNote] = useState('') // what the voice language check decided last (shown under the mic)
  const micRetryRef = useRef(0) // automatic re-listens of the main microphone after an unclear language

  // read-back / review
  const [readback, setReadback] = useState(null)
  const [rbStatus, setRbStatus] = useState('')
  const [docFields, setDocFields] = useState({})
  const [docNotes, setDocNotes] = useState({})
  const [date, setDate] = useState(today())
  const [preview, setPreview] = useState('')
  const [reviewed, setReviewed] = useState(false)
  const [langIssues, setLangIssues] = useState({}) // values not in the document language (from the backend check)
  const [allowMixed, setAllowMixed] = useState(false) // writer keeps them as written (e.g. an official name)
  const [pdf, setPdf] = useState(null)

  // status
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState('')
  const [voiceNote, setVoiceNote] = useState('')
  const [draft, setDraft] = useState(null)
  // Text-to-speech runs only when someone presses a "Read aloud" button; nothing is ever spoken by itself.
  const ttsRef = useRef(null) // Promise of the read-aloud in progress
  const [ttsOn, setTtsOn] = useState(false)
  // saved petitions (local SQLite on the server): the case is saved as it changes, and listed on the setup screen
  const petitionIdRef = useRef(null)
  const loadedRef = useRef(null) // the saved data just opened: not saved again (and its status kept) until it changes
  const [saveState, setSaveState] = useState('') // '' | saving | saved | error
  const [history, setHistory] = useState(null) // list of saved petitions (setup screen)
  const [confirmDelete, setConfirmDelete] = useState(null) // id waiting for a second click on "Delete"
  // microphone permission (see mic.js): 'checking' until the browser has said what it knows
  const [micPerm, setMicPermState] = useState('checking')
  const micPermRef = useRef('checking')
  const setMicPerm = (st) => { micPermRef.current = st; setMicPermState(st) }
  const [micAsking, setMicAsking] = useState(false) // the browser's permission request is open
  const [appUpdated, setAppUpdated] = useState(false) // a newer version of the app is ready (used after a reload)
  const [backNote, setBackNote] = useState(false) // installed app: the Android back gesture was pressed once in a case

  fieldsRef.current = fields
  storyRef.current = story

  // ------------------------------------------------------------------ boot
  useEffect(() => {
    loadConfig()
    try {
      const d = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null')
      if (d && ((d.fields && Object.keys(d.fields).length) || (d.story || '').trim())) setDraft(d)
    } catch { /* no draft */ }
  }, [])

  // Microphone permission. Read without asking (no dialog on page load), followed when it changes in the browser's
  // settings, and read again whenever the app comes back to the foreground (Android: back from the system settings,
  // or an installed app launched again, whose permission is not assumed to match the browser tab's).
  const onMicRevokedRef = useRef(null)
  onMicRevokedRef.current = () => { // permission taken away while in use: stop cleanly, never stuck "Listening"
    if (contRef.current) { contRef.current.cancel(); contRef.current = null; setMicOn(false); setInterim('') }
    speech.stopListening()
  }
  useEffect(() => {
    const merge = (q) => {
      const cur = micPermRef.current
      // a device / service problem found when using it stays until a retry; "denied" always wins
      if (q !== 'denied' && ['no-device', 'busy', 'service'].includes(cur)) return
      if (q === 'prompt' && cur === 'dismissed') return
      setMicPerm(q)
      if (q === 'denied') onMicRevokedRef.current()
    }
    queryMic().then(merge)
    const stop = watchMic(merge)
    const onVisible = () => { if (document.visibilityState === 'visible') queryMic().then(merge) }
    document.addEventListener('visibilitychange', onVisible)
    return () => { stop(); document.removeEventListener('visibilitychange', onVisible) }
  }, [])

  /** The browser's own microphone request (from a button press). Returns the new state. */
  async function askForMic() {
    setMicAsking(true)
    const st = await requestMic()
    setMicPerm(st)
    setMicAsking(false)
    return st
  }

  /** Every way into a case (Start, Resume draft, a saved petition) checks the microphone the same way: from
   *  that button press, the browser's own request when it is not known to be allowed on THIS visit. Returning
   *  users are not assumed to be allowed: browsers can forget a permission ("Allow this time", site data cleared,
   *  settings changed, an installed app). Returns the state; the case opens whatever it is (typing always works). */
  async function ensureMicForCase() {
    if (!speech.speechSupported) return 'unsupported'
    if (micPermRef.current === 'granted') return 'granted'
    if (micSupport() !== 'ok') { setMicPerm(micSupport()); return micSupport() }
    return askForMic()
  }

  /** A recognition error about the microphone: show the microphone panel (with Try again) instead of a notice.
   *  True if it was such an error. */
  async function noteMicError(e) {
    const st = await micStateFromRecognition(e)
    if (!st) return false
    setMicPerm(st)
    setNotice('')
    return true
  }

  /** "Try again" / "Enable microphone" in the panel during a case: ask, and on success carry on listening. */
  async function retryMic() {
    const before = micPermRef.current
    const st = await askForMic()
    if (st !== 'granted') return
    if (['prompt', 'unknown', 'checking'].includes(before)) return // just enabled: listening starts when asked
    if (stage === 'capture') startMic()
    else if (stage === 'readback') goReadback()
  }

  // a newer app version was installed by the service worker while this page was open
  useEffect(() => {
    const on = () => setAppUpdated(true)
    window.addEventListener('petition-app-updated', on)
    return () => window.removeEventListener('petition-app-updated', on)
  }, [])

  // Installed app (no browser back button): the Android back gesture would close the app in the middle of a
  // petition. Inside a case the first back press only says how to leave; a second one leaves as usual.
  const inCase = stage !== 'setup'
  useEffect(() => {
    if (!inCase || !isStandalone()) return undefined
    window.history.pushState({ petitionCase: true }, '')
    const onPop = () => setBackNote(true) // the extra entry is used up: the next back press leaves the app
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [inCase])
  useEffect(() => {
    if (!backNote) return undefined
    const t = setTimeout(() => setBackNote(false), 6000)
    return () => clearTimeout(t)
  }, [backNote])

  // Android: when the app goes to the background (home button, a call, the screen turns off) Chrome stops speech
  // recognition and the microphone. Stop cleanly instead of failing or restarting there: what was heard stays in
  // the text box, a waiting question offers typing / "Listen again", and the read-back keeps its buttons.
  const onHiddenRef = useRef(null)
  onHiddenRef.current = () => {
    speech.cancelSpeech()
    if (contRef.current) { contRef.current.cancel(); contRef.current = null; setMicOn(false); setInterim('') }
    if (answerRef.current && !typeBox) interrupt('type')
    else if (stage === 'readback') cancelRun()
    speech.stopListening()
  }
  useEffect(() => {
    if (platform() !== 'android') return undefined
    const on = () => { if (document.visibilityState === 'hidden' && onHiddenRef.current) onHiddenRef.current() }
    document.addEventListener('visibilitychange', on)
    return () => document.removeEventListener('visibilitychange', on)
  }, [])

  // keep a local draft so a refresh or a dropped connection does not lose the case
  useEffect(() => {
    if (stage === 'capture' && (Object.keys(fields).length || story.trim())) { // also a transcript not yet used
      try {
        localStorage.setItem(DRAFT_KEY, JSON.stringify({ setup, fields, story, cur, docLangFollows: docLangFollowsRef.current, petitionId: petitionIdRef.current }))
      } catch { /* private mode */ }
    }
  }, [stage, fields, story, setup, cur])

  // save the case on the server (history), a moment after each change. Best effort: the local draft stays too.
  useEffect(() => {
    if (!cfg || !cfg.history || stage === 'setup' || !(Object.keys(fields).length || story.trim())) return undefined
    if (!petitionIdRef.current) petitionIdRef.current = newPetitionId()
    const id = petitionIdRef.current
    const status = stage === 'review' ? (pdf ? 'approved' : 'confirmed') : 'draft'
    const data = { setup, cur, fields, story, docLangFollows: docLangFollowsRef.current, stage: stage === 'review' ? 'review' : 'capture', docFields, docNotes, date }
    if (loadedRef.current && loadedRef.current === JSON.stringify(data)) return undefined // opened, unchanged
    loadedRef.current = null
    const t = setTimeout(() => {
      setSaveState('saving')
      getJSON(`/petitions/${id}`, { status, data }, 'PUT').then(() => setSaveState('saved')).catch(() => setSaveState('error'))
    }, 1000)
    return () => clearTimeout(t)
  }, [cfg, stage, fields, story, setup, cur, docFields, docNotes, date, pdf])

  // the history list, whenever the setup screen is shown
  const loadHistory = useCallback(() => {
    getJSON('/petitions').then(setHistory).catch(() => setHistory(null))
  }, [])
  useEffect(() => { if (cfg && cfg.history && stage === 'setup') loadHistory() }, [cfg, stage, loadHistory])

  const autoLang = setup.spoken === 'auto'
  // The selector is a preference, not a lock: a confidently detected other language is still followed.
  const preferredLang = () => (setup.spoken === 'auto' ? null : setup.spoken)
  const voiceCheck = () => !!(cfg && cfg.voice && cfg.voice.available) && speech.captureSupported
  const spec = cfg && cur.docType ? cfg.doc_types[cur.docType] : null
  const sl = () => (cfg ? cfg.speech_lang[curRef.current.lang] : 'en-IN')
  const msg = (key) => (cfg ? cfg.messages[key][curRef.current.lang] : '')
  const required = spec ? spec.fields.filter((f) => f.required).map((f) => f.key) : []
  const missingNow = required.filter((k) => !(fields[k] && fields[k].value))
  const base = () => ({ doc_type: curRef.current.docType, language: curRef.current.lang })

  const setF = (next) => { fieldsRef.current = next; setFields(next) }
  const noteVoice = (r) => {
    if (r && r.spoken === false && r.reason !== 'aborted' && !interruptRef.current) {
      setVoiceNote(`Read aloud: this device has no ${cfg.langs[curRef.current.lang]} text-to-speech voice, so it cannot speak ${cfg.langs[curRef.current.lang]}. The text stays on screen. Speech input (the microphone) is not affected.`)
    }
  }

  /** "Read aloud" button: speak text in the conversation language; pressed again, stop. The microphone of a
   *  waiting question pauses meanwhile (so it does not hear the app's own voice) and listens again afterwards. */
  async function readAloud(text) {
    if (ttsRef.current) { speech.cancelSpeech(); return }
    if (!text) return
    const p = speech.speak(text, sl())
    ttsRef.current = p
    setTtsOn(true)
    speech.stopListening()
    noteVoice(await p)
    if (ttsRef.current === p) { ttsRef.current = null; setTtsOn(false) }
  }

  /** listenOnce in the conversation language; if it was paused by "Read aloud", wait and listen again. */
  async function hear(token, opts, external = true) {
    for (;;) {
      const r = await speech.listenOnce(sl(), opts)
      const paused = r.error === 'aborted' && ttsRef.current && !(external && interruptRef.current)
      if (!paused) return r
      await ttsRef.current
      if (token != null && token !== runRef.current) return r
    }
  }

  /** onStart for a listen: show "Listening" once the microphone captures (unless that run was cancelled meanwhile). */
  const readyFor = (token, set) => () => { if (token == null || token === runRef.current) set('listening') }

  /** What to tell the writer when the browser's speech recognition fails. What was heard is always kept. */
  const micErrorText = (e) => {
    if (e === 'not-allowed' || e === 'service-not-allowed') return 'The microphone is blocked. Allow it in the browser address bar (or the system privacy settings), or type instead. Nothing already entered is lost.'
    if (e === 'network') return 'Speech recognition needs an internet connection: Chrome and Edge send the audio to their own online speech service. What was heard so far is kept. Type instead, or press the microphone again when online.'
    if (e === 'audio-capture') return 'No microphone was found, or another app is using it. What was heard so far is kept. Connect a microphone or type instead.'
    if (e === 'busy') return 'The microphone keeps stopping: another tab or app may be using speech recognition. Close it, then press the microphone again, or type instead. What was heard so far is kept.'
    if (e === 'language-not-supported') return 'This browser cannot recognise speech in this language. Pick another language under the text box, or type instead.'
    return `Speech recognition stopped (${e}). What was heard so far is kept. Press the microphone again, or type instead.`
  }

  const cancelRun = useCallback(() => {
    runRef.current += 1
    speech.cancelSpeech()
    speech.stopListening()
    setTypeBox((tb) => { if (tb) tb.resolve(null); return null })
    setQStatus('')
    setRbStatus('')
  }, [])

  const aiError = (e) => {
    if (e.code === 'LLM_UNAVAILABLE') {
      setNotice('The AI service is not reachable right now. You can type the details into the cards on the right and continue; nothing is lost.')
    } else setNotice(e.message)
  }

  // ------------------------------------------------------------------ language
  /** Continue in language l. silent = at the start (no need to ask about the document language). */
  function switchLang(l, silent) {
    if (!l) return
    try { localStorage.setItem(LAST_LANG_KEY, l) } catch { /* private mode */ }
    if (l === curRef.current.lang) { // the starting guess was right: it is now known, not assumed
      langDetectedRef.current = true
      setLangDetected(true)
      return
    }
    const first = !langDetectedRef.current
    setCur({ lang: l })
    setLangDetected(true)
    langDetectedRef.current = true
    if (curRef.current.docLang === l || !docLangFollowsRef.current) return
    if (silent && first) setCur({ docLang: l })
    else { langConfirmRef.current = l; setLangConfirm(l) } // switched mid-conversation: ask about the document language
  }

  function answerLangConfirm(useNew) {
    const l = langConfirmRef.current
    if (useNew && l) setCur({ docLang: l })
    docLangFollowsRef.current = false // decided: stop following
    langConfirmRef.current = null
    setLangConfirm(null)
  }

  /** Voice-first: ask "should the document also be in <language>?" aloud and take a spoken yes / no.
   *  If the answer is unclear, the on-screen buttons stay for the writer and the conversation goes on. */
  async function askLangByVoice(token) {
    const l = langConfirmRef.current
    if (!l || !speech.speechSupported) return
    setQStatus('starting') // the question is shown in the banner (read aloud only on request)
    const r = await hear(token, { onInterim: setHeard, onStart: readyFor(token, setQStatus) }, false)
    if (token !== runRef.current || !r.text) return
    const verdict = speech.classify(r.text, Object.values(cfg.yes_words).flat(), Object.values(cfg.no_words).flat())
    if (verdict) answerLangConfirm(verdict === 'yes')
  }

  /** The question q, in the current conversation language (after the citizen switched language). */
  function inCurrentLang(q) {
    const l = curRef.current.lang
    if (q.key === '_doc_type') return { ...q, text: msg('which_doc'), ack: null }
    const text = cfg.questions && cfg.questions[q.key] && cfg.questions[q.key][l]
    const f = spec0() && spec0().fields.find((x) => x.key === q.key)
    return text ? { ...q, text, label: f ? f.label[l] : q.label, ack: null } : q
  }
  const spec0 = () => (cfg && curRef.current.docType ? cfg.doc_types[curRef.current.docType] : null)
  /** "name" | "phone" | ... for a field key of the current document, else null (the story, read-back replies). */
  const fieldTypeOf = (key) => {
    const f = key && spec0() && spec0().fields.find((x) => x.key === key)
    return f ? f.type : null
  }

  /** Which language was this microphone utterance in? r = {text, confidence, lang, audio} from the recogniser.
   *  Returns the utterance to use: r itself, or r transcribed again in the detected language (the conversation
   *  then continues in it), or {repeat: messageKey} when it must be said again. Never passes on wrong-language
   *  text: the browser returns Kannada heard by an English recogniser as confident English words.
   *  fieldKey: the field this utterance answers. A name or a phone number is the same in every language: it never
   *  switches the conversation language and is never asked again because it "does not sound English". */
  async function checkSpokenLang(r, token, fieldKey) {
    if (!voiceCheck() || !(r.audio || (r.text || '').trim())) return r
    // the recogniser reports its BCP-47 tag ("kn-IN"); the API speaks the app's language keys ("kn")
    const recLang = Object.keys(cfg.speech_lang).find((k) => cfg.speech_lang[k] === r.lang) || String(r.lang).slice(0, 2)
    let v
    try {
      v = await getJSON('/voice/language', {
        // only the start of a long recording is sent: the server judges the first 30 s of speech
        audio_b64: r.audio ? await speech.blobToBase64(r.audio.head || r.audio) : '', recognizer_language: recLang, transcript: r.text || '',
        stt_confidence: r.confidence ?? null, preferred_language: preferredLang(), field_type: fieldTypeOf(fieldKey),
      }, undefined, { timeoutMs: VOICE_CHECK_TIMEOUT_MS })
    } catch { return r } // the check is best effort (also on a timeout): without it the recogniser's text is used as before
    if (token != null && token !== runRef.current) return null
    if (v.action === 'keep') {
      if (v.available && v.language) setLangNote(`Voice: ${cfg.langs[v.language]}`)
      const neutral = ['name', 'phone', 'number'].includes(fieldTypeOf(fieldKey)) // says nothing about the language
      if (v.available && v.language === recLang && !neutral) switchLang(recLang, true) // heard in the voice: no longer a guess
      return r
    }
    if (v.action === 'unclear') {
      setLangNote(v.reason === 'nothing_heard' ? '' : 'Voice: language not clear')
      return { repeat: v.reason === 'nothing_heard' ? 'repeat' : 'lang_unclear' }
    }
    // another supported language was spoken: follow the citizen, and transcribe the same recording again in it
    switchLang(v.language, true)
    setLangNote(v.reason === 'audio' && v.confidence
      ? `Voice: ${cfg.langs[v.language]} detected (${Math.round(v.confidence * 100)}%), continuing in ${cfg.langs[v.language]}`
      : `${cfg.langs[v.language]} recognised from the words, continuing in ${cfg.langs[v.language]}`)
    setHeard('')
    // a recording that hit its length limit misses the end of what was said: transcribing it again would drop
    // those words silently, so the citizen is asked to say it again (the recogniser is now in the right language)
    if (r.audio && r.audio.truncated) return { repeat: 'lang_switched_repeat' }
    const again = await speech.transcribeAudio(r.audio, cfg.speech_lang[v.language], { onInterim: setHeard })
    if (token != null && token !== runRef.current) return null
    if (!again.text) return { repeat: 'lang_switched_repeat' } // this browser cannot re-transcribe: ask once more
    // the new transcript must hold up too (same audio result, no second upload)
    try {
      const v2 = await getJSON('/voice/language', {
        audio_result: v.audio_result || null, recognizer_language: v.language, transcript: again.text,
        stt_confidence: again.confidence ?? null, preferred_language: preferredLang(),
      }, undefined, { timeoutMs: VOICE_CHECK_TIMEOUT_MS })
      if (v2.action !== 'keep') return { repeat: 'lang_unclear' }
    } catch { /* keep the re-transcription */ }
    if (token != null && token !== runRef.current) return null
    return { text: again.text, confidence: again.confidence, lang: cfg.speech_lang[v.language], audio: null, switched: true }
  }

  // ------------------------------------------------------------------ extraction + dialogue
  /** Backend fields, except any card the writer edited while the request was in flight: that edit is kept. */
  const mergeFields = (sent, got) => {
    const now = fieldsRef.current
    const out = { ...got }
    for (const k of Object.keys(got)) if (now[k] !== sent[k] && now[k]) out[k] = now[k]
    return out
  }

  const callExtract = async (utterance, mode, focus, stt, sampleId, asked) => {
    const sent = fieldsRef.current
    const res = await getJSON('/extract', {
      ...base(), utterance, mode, focus_field: focus || null, fields: sent,
      stt_confidence: stt ?? null, sample_id: sampleId || null,
      asked_keys: asked || askedRef.current, followups_done: followRef.current,
      auto_language: true, // follow a switch even when a language was selected (it is a preference)
    })
    res.fields = mergeFields(sent, res.fields)
    if (res.language_switched) switchLang(res.language, false)
    return res
  }

  /** Answer the pending question with text that came from outside the question card. False if none is pending. */
  function answerPending(text, conf) {
    const a = answerRef.current
    if (!a || a.choice || !text.trim()) return false
    interruptRef.current = 'external' // the card stops speaking / listening and waits for this answer
    speech.cancelSpeech()
    speech.stopListening()
    a.resolve({ text: text.trim(), conf: conf ?? null })
    return true
  }

  /** Type-box answer for a question that is waiting on the main microphone (null = run cancelled: ignore). */
  const answerViaCard = (a) => { if (a && answerRef.current) answerRef.current.resolve(a) }

  /** "Fill fields from text": while a question is pending, what was added to the box is the answer to it. */
  function fillFromText() {
    const text = storyRef.current
    const done = processedRef.current
    if (answerRef.current && !answerRef.current.choice) {
      const fresh = done && text.startsWith(done) ? text.slice(done.length) : (done ? '' : text)
      if (fresh.trim()) {
        processedRef.current = text
        answerPending(fresh, null)
        return
      }
      if (text.trim() === done.trim()) {
        setNotice('Add the answer to the text (or type it under the question), then press "Fill fields from text".')
        return
      }
    }
    processStory(text, storyConf.current) // no question pending, or the story itself was rewritten
  }

  async function processStory(text, stt, isSample) {
    if (!text.trim() || storyBusyRef.current) return // already being read (button and microphone pause together)
    storyBusyRef.current = true
    cancelRun()
    processedRef.current = text
    setRepeatMsg('') // a "please say it again" from before is answered
    setBusy('Understanding what the citizen said…')
    setNotice('')
    try {
      const det = await getJSON('/detect', { text })
      // typed / transcribed text: follow its language; with a selected language only when clearly another one
      if (det.language && (autoLang || det.language_confidence >= 0.85)) switchLang(det.language, true)
      if (det.doc_language_requested) { // "please write it in Hindi"
        setCur({ docLang: det.doc_language_requested })
        docLangFollowsRef.current = false
      }
      if (!curRef.current.docType && det.doc_type) setCur({ docType: det.doc_type })
      if (!curRef.current.docType) {
        setBusy('')
        pendingStoryRef.current = { text, stt, isSample }
        storyBusyRef.current = false
        await askDocType()
        return
      }
      setBusy('Reading what the citizen said…')
      const sid = `${curRef.current.docType}:${curRef.current.lang}`
      const res = await callExtract(text, 'story', null, stt, isSample && cfg.samples[sid] === text ? sid : null)
      setF(res.fields)
      if (res.notice) setNotice(res.notice)
      setBusy('')
      storyBusyRef.current = false
      await runDialogue(res)
    } catch (e) { aiError(e) } finally { setBusy(''); storyBusyRef.current = false }
  }

  async function askDocType() {
    const token = ++runRef.current
    const q = { key: '_doc_type', text: msg('which_doc'), label: 'Document', choice: true }
    setQuestion(q)
    const ans = await askOne(q, token)
    if (token !== runRef.current) return
    setTypeBox(null)
    if (ans && !ans.skip) {
      try {
        const det = await getJSON('/detect', { text: ans.text, mode: 'doc_choice' })
        if (det.doc_type) return pickDocType(det.doc_type)
      } catch { /* fall through */ }
    }
    setQuestion(null)
    setQStatus('')
    setNotice('Choose the document type on the right to continue.')
  }

  function pickDocType(k) {
    cancelRun()
    setQuestion(null)
    setNotice('')
    setCur({ docType: k })
    const p = pendingStoryRef.current
    pendingStoryRef.current = null
    if (p) processStory(p.text, p.stt, p.isSample)
  }

  /** Ask q and wait for the answer, whichever way it comes (question card, text box or main microphone). */
  async function askOne(q, token) {
    let resolveExternal
    const external = new Promise((res) => { resolveExternal = res })
    const pending = { key: q.key, choice: !!q.choice, resolve: (a) => resolveExternal(a) }
    answerRef.current = pending
    try {
      return await Promise.race([askByVoice(q, token, external), external])
    } finally {
      if (answerRef.current === pending) answerRef.current = null
    }
  }

  async function askByVoice(q, token, external) {
    setHeard('')
    setRepeatMsg('')
    interruptRef.current = null
    // The question is shown as text, not spoken ("Read aloud" speaks it on request). The microphone listens.
    let lastText = ''
    if (speech.speechSupported && !interruptRef.current) {
      for (let attempt = 0; attempt < 2; attempt++) {
        if (token !== runRef.current) return null
        setQStatus('starting') // "Listening" only once the microphone really captures (first words are not lost)
        let r = await hear(token, { onInterim: setHeard, onStart: readyFor(token, setQStatus), capture: voiceCheck() })
        if (token !== runRef.current) return null
        if (interruptRef.current) break
        if (['not-allowed', 'service-not-allowed', 'network', 'audio-capture', 'language-not-supported'].includes(r.error)) {
          // listening again would fail the same way: type the answer instead (microphone problems: with Try again)
          if (!(await noteMicError(r.error))) setNotice(micErrorText(r.error))
          break
        }
        let again = 'repeat'
        if ((r.audio && r.error === 'no-speech') || r.text) { // which language was it? (the browser cannot tell)
          const before = curRef.current.lang
          setQStatus('checking')
          const c = await checkSpokenLang(r, token, q.key)
          if (token !== runRef.current || !c) return null
          if (interruptRef.current) break
          if (curRef.current.lang !== before) { q = inCurrentLang(q); setQuestion(q) } // ask on in the new language
          if (c.repeat) { again = c.repeat; r = { error: 'language' } } else r = c
        }
        // Rule: below the confidence floor we never guess. Ask again, then fall back to typing.
        if (r.text && (r.confidence == null || r.confidence >= cfg.rules.stt_min_confidence)) {
          return { text: r.text, conf: r.confidence }
        }
        if (r.text) lastText = r.text
        if (attempt === 0 || again !== 'repeat') setRepeatMsg(msg(again)) // shown, not spoken
      }
    }
    if (token !== runRef.current) return null
    if (interruptRef.current === 'external') return external // answered from the text box / main microphone
    if (interruptRef.current === 'skip') return { skip: true }
    setQStatus('typing')
    setRepeatMsg((m) => (speech.speechSupported && !interruptRef.current ? (m || msg('repeat')) : ''))
    return new Promise((resolve) => setTypeBox({ value: lastText, resolve }))
  }

  /** Voice-first fallback: the type box is showing, but the citizen can still answer by voice. */
  async function listenAgain() {
    const tb = typeBox
    if (!tb) return
    setRepeatMsg('')
    setHeard('')
    setQStatus('starting')
    let r = await hear(null, { onInterim: setHeard, onStart: readyFor(null, setQStatus), capture: voiceCheck() }, false)
    if (await noteMicError(r.error)) { setQStatus('typing'); return }
    let again = 'repeat'
    if ((r.audio && r.error === 'no-speech') || r.text) {
      setQStatus('checking')
      const c = await checkSpokenLang(r, null, question && question.key)
      if (c && c.repeat) { again = c.repeat; r = {} } else if (c) r = c
      setQuestion((q) => (q ? inCurrentLang(q) : q))
    }
    if (r.text && (r.confidence == null || r.confidence >= cfg.rules.stt_min_confidence)) {
      tb.resolve({ text: r.text, conf: r.confidence })
      return
    }
    setQStatus('typing')
    setRepeatMsg(msg(again))
    if (r.text) setTypeBox({ ...tb, value: r.text }) // unsure: show what was heard so it can be fixed
  }

  /** "Type instead" / "Skip" pressed while the question is being asked or listened to. */
  function interrupt(kind) {
    if (typeBox) { if (kind === 'skip') typeBox.resolve({ skip: true }); return }
    if (interruptRef.current === 'external' && answerRef.current) { // the card is waiting on the main microphone
      if (contRef.current) { contRef.current.cancel(); contRef.current = null } // also releases the recording
      setMicOn(false)
      setInterim('')
      if (kind === 'skip') answerRef.current.resolve({ skip: true })
      else { setQStatus('typing'); setTypeBox({ value: '', resolve: answerViaCard }) }
      return
    }
    interruptRef.current = kind
    speech.cancelSpeech()
    speech.stopListening()
  }

  async function runDialogue(first) {
    const token = ++runRef.current
    let r = first
    const tries = {} // per field: an unclear answer is asked once more, never a third time
    while (token === runRef.current) {
      const q = r.next_question
      if (!q) break
      if (langConfirmRef.current && langVoiceAskedRef.current !== langConfirmRef.current) {
        // the citizen switched language: ask once (by voice) whether the document should switch too. The card shows
        // this question while it listens, so an answer is never taken for the field question. If there is no
        // clear yes / no, the banner buttons stay for the writer and the questions go on; it is not asked again.
        langVoiceAskedRef.current = langConfirmRef.current
        setQuestion({ key: '_doc_lang', text: cfg.messages.doc_lang_switch[langConfirmRef.current], label: 'Document language', choice: true })
        await askLangByVoice(token)
        if (token !== runRef.current) return
      }
      tries[q.key] = (tries[q.key] || 0) + 1
      followRef.current += 1
      setFollowups(followRef.current)
      setQuestion(q)
      const ans = await askOne(q, token)
      if (token !== runRef.current) return
      setTypeBox(null)
      setBusy('Updating the fields…')
      try {
        // A field counts as "asked" (not asked again) once it was skipped or had its second try. Until then an
        // answer that did not fill it brings the same question back as a clarification.
        const done = (ans && ans.skip) || tries[q.key] >= 2
        const asked = done ? [...askedRef.current, q.key] : askedRef.current
        if (ans && ans.skip) r = await callExtract('skip', 'answer', q.key, null, null, asked) // never written into the field
        else if (ans) r = await callExtract(ans.text, 'answer', q.key, ans.conf, null, asked)
        else r = await getJSON('/refresh', { ...base(), fields: fieldsRef.current, asked_keys: asked, followups_done: followRef.current })
        const filled = r.fields[q.key] && r.fields[q.key].value && !(r.fields[q.key].issues || []).length
        askedRef.current = done || filled ? [...new Set([...asked, q.key])] : asked
        setF(r.fields)
      } catch (e) { aiError(e); return } finally { setBusy('') }
    }
    if (token !== runRef.current) return
    setQuestion(null)
    setQStatus('')
    setRepeatMsg('')
    if (r.missing_required.length === 0) await goReadback()
    else {
      setNotice(r.question_reason === 'limit'
        ? `${r.missing_required.length} required field(s) are still empty after ${cfg.rules.max_followups} questions. Type them into the cards, or ask the remaining questions.`
        : `${r.missing_required.length} required field(s) are still empty. Type them into the cards on the right.`)
    }
  }

  async function askRemaining() {
    cancelRun()
    followRef.current = 0
    askedRef.current = []
    setFollowups(0)
    setNotice('')
    try {
      const res = await getJSON('/refresh', { ...base(), fields: fieldsRef.current, asked_keys: [], followups_done: 0 })
      setF(res.fields)
      await runDialogue(res)
    } catch (e) { aiError(e) }
  }

  async function refreshFields() {
    if (!curRef.current.docType) return
    try {
      const res = await getJSON('/refresh', { ...base(), fields: fieldsRef.current, asked_keys: askedRef.current, followups_done: followRef.current })
      setF(res.fields)
    } catch { /* validation is best effort */ }
  }

  function editField(key, value) {
    const old = fieldsRef.current[key] || {}
    setF({
      ...fieldsRef.current,
      [key]: { ...old, value, locked: true, issues: [], notes: [], low_confidence: false, source_quote: old.source_quote, status: value ? 'UNCONFIRMED' : 'MISSING' },
    })
  }

  // ------------------------------------------------------------------ story microphone
  async function startMic(again) {
    if (!speech.speechSupported) { setNotice('Voice input needs Chrome or Edge. You can type or paste the citizen\'s words instead.'); return }
    if (micPermRef.current !== 'granted') { // not known to be allowed: the browser's own request first
      if (micSupport() !== 'ok') { setMicPerm(micSupport()); return }
      if ((await askForMic()) !== 'granted') return // the panel explains what to do; typing still works
    }
    setNotice('')
    micConfRef.current = null
    if (again !== true) micRetryRef.current = 0
    if (again === true) { /* re-listening after an unclear language: keep the pending question as it is */ }
    else if (answerRef.current && !answerRef.current.choice) {
      // a question is waiting: keep it, pause the card's own listening; what is said now is its answer
      interruptRef.current = 'external'
      speech.cancelSpeech()
      speech.stopListening()
      setQStatus('')
    } else cancelRun() // nothing is spoken: the microphone just starts listening
    if (contRef.current) contRef.current.cancel() // never two microphone sessions (and recordings) at once
    setMicReady(false)
    const c = speech.createContinuous(sl(), {
      capture: voiceCheck(),
      onStart: () => { if (contRef.current === c) setMicReady(true) },
      onText: (t, conf) => {
        setStory((s) => (s + ' ' + t).trim())
        if (conf != null) storyConf.current = storyConf.current == null ? conf : Math.min(storyConf.current, conf)
        if (conf != null) micConfRef.current = micConfRef.current == null ? conf : Math.min(micConfRef.current, conf)
      },
      onInterim: setInterim,
      onError: async (e) => {
        if (contRef.current === c) contRef.current = null
        setMicOn(false)
        if (!(await noteMicError(e))) setNotice(micErrorText(e))
      },
      onEnd: () => { setMicOn(false); setInterim('') },
      onSilence: () => stopMicAndProcess(), // the citizen paused after speaking: they are done
    })
    contRef.current = c
    setMicOn(true)
    c.start()
  }

  async function stopMicAndProcess() {
    const c = contRef.current
    if (!c) return // already stopped (silence and the button can both end it)
    contRef.current = null
    c.stop()
    setMicOn(false)
    setInterim('')
    await new Promise((r) => setTimeout(r, 700)) // let the last final result arrive
    let text = storyRef.current
    const done = processedRef.current
    const freshOf = (t) => (done && t.startsWith(done) ? t.slice(done.length) : (done ? '' : t))
    const audio = await c.audio()
    if (voiceCheck() && (audio || freshOf(text).trim())) { // which language was it? Never use wrong-language text
      const fresh = freshOf(text)
      setBusy('Checking the language…')
      const pendingKey = answerRef.current && !answerRef.current.choice ? answerRef.current.key : null // answering a question
      const res = await checkSpokenLang({ text: fresh.trim(), confidence: micConfRef.current, lang: c.lang, audio }, null, pendingKey)
      setBusy('')
      if (res && (res.repeat || res.switched)) {
        const keep = done ? done.trimEnd() : ''
        if (res.switched) { // the same words, transcribed again in the language that was spoken
          text = (keep + ' ' + res.text).trim()
          micConfRef.current = res.confidence
          storyConf.current = res.confidence
        } else text = keep
        setStory(text)
        storyRef.current = text
        setQuestion((q) => (q ? inCurrentLang(q) : q))
        // speech in an unclear language (not plain silence, which is handled below): say so, and listen once more
        if (res.repeat && res.repeat !== 'repeat') {
          setRepeatMsg(msg(res.repeat)) // shown, not spoken
          if (micRetryRef.current < 1) { micRetryRef.current += 1; startMic(true); return }
          micRetryRef.current = 0
          setNotice(msg(res.repeat))
          return
        }
      }
    }
    micRetryRef.current = 0
    // already sent while the microphone was finishing ("Fill fields from text" pressed): never twice
    if (processedRef.current !== done && text.trim() === processedRef.current.trim()) return
    if (answerRef.current && !answerRef.current.choice) {
      const fresh = freshOf(text)
      if (fresh.trim()) {
        processedRef.current = text
        answerPending(fresh, micConfRef.current)
      } else {
        // nothing was heard: ask the same question again through the card
        setTypeBox(null)
        setRepeatMsg(msg('repeat'))
        setQStatus('typing')
        setTypeBox({ value: '', resolve: answerViaCard })
      }
      return
    }
    await processStory(text, storyConf.current)
  }

  async function useSample(doc) {
    const d = doc || curRef.current.docType || 'govt_application'
    const text = cfg.samples[`${d}:${curRef.current.lang}`]
    setStory(text)
    await processStory(text, null, true)
  }

  // ------------------------------------------------------------------ read-back and confirmation
  async function goReadback(only) {
    cancelRun()
    const token = runRef.current
    setStage('readback')
    setNotice('')
    try {
      const rb = await getJSON('/readback', { ...base(), fields: fieldsRef.current, only_keys: only || null })
      setRepeatMsg('')
      setReadback(rb) // shown on screen; "Read aloud" speaks it on request
      if (token !== runRef.current) return
      if (!speech.speechSupported) { setRbStatus(''); return }
      await listenForConfirmation(token, 0)
    } catch (e) { setNotice(e.message); setRbStatus('') }
  }

  /** Listen during read-back; the reply is language-checked unless it is a plain yes / no. */
  async function listenChecked(token) {
    const r = await hear(token, { onInterim: setHeard, onStart: readyFor(token, setRbStatus), capture: voiceCheck() }, false)
    if (token !== runRef.current || !r.text) return r
    const verdict = r.text && speech.classify(r.text, Object.values(cfg.yes_words).flat(), Object.values(cfg.no_words).flat())
    if (verdict) return r // "yes" / "haan" / "ಹೌದು" are recognised in any language
    const c = await checkSpokenLang(r, token)
    if (!c || c.repeat) return { error: 'language' }
    return c
  }

  async function listenForConfirmation(token, tries) {
    setRbStatus('starting')
    setHeard('')
    const r = await listenChecked(token)
    if (token !== runRef.current) return
    if (!r.text) {
      if (await noteMicError(r.error)) { setRbStatus(''); return } // the panel offers Try again; the buttons stay
      if (tries < 1 && r.error !== 'not-allowed') {
        setRepeatMsg(msg(r.error === 'language' ? 'lang_unclear' : 'repeat')) // shown, not spoken
        return listenForConfirmation(token, tries + 1)
      }
      setRbStatus('')
      return
    }
    // accept yes / no in any of the languages: people often answer "haan" or "ok" whatever they spoke before
    const verdict = speech.classify(r.text, Object.values(cfg.yes_words).flat(), Object.values(cfg.no_words).flat())
    if (verdict === 'yes') {
      const sp = spec0()
      const missing = sp ? sp.fields.filter((f) => f.required && !(fieldsRef.current[f.key] && fieldsRef.current[f.key].value)) : []
      if (missing.length) { // a card was emptied during the read-back: never confirm an incomplete petition
        setRbStatus('')
        setNotice('Some required details are still empty. Fill them in the cards, then read again.')
        return
      }
      return confirmAll()
    }
    if (verdict === 'no') {
      setRepeatMsg(msg('what_change')) // shown, not spoken
      return listenForCorrection(token)
    }
    return applyCorrection(r.text, r.confidence)
  }

  async function listenForCorrection(token) {
    if (token !== runRef.current) return
    setRbStatus('starting')
    const r = await listenChecked(token)
    if (token !== runRef.current) return
    if (!r.text) { setRbStatus(''); if (r.error === 'language') setRepeatMsg(msg('lang_unclear')); return }
    return applyCorrection(r.text, r.confidence)
  }

  async function applyCorrection(text, conf) {
    setRbStatus('')
    setBusy('Updating the fields…')
    try {
      const res = await callExtract(text, 'correction', null, conf)
      setF(res.fields)
      if (!res.updated_keys.length) {
        setNotice('I could not tell which detail to change. Say it again, or edit the card on the right.')
        return
      }
      setBusy('')
      await goReadback(res.updated_keys)
    } catch (e) { aiError(e) } finally { setBusy('') }
  }

  /** Translate every value (fields, place, office) into the document language; the backend checks the result. */
  async function finalizeInto(docLang, f) {
    const c = curRef.current
    const fin = await getJSON('/finalize', {
      doc_type: c.docType, spoken_language: c.lang, doc_language: docLang, fields: f,
      place: setup.place, office: setup.office, office_other: setup.officeOther,
    })
    if (fin.doc_fields && Object.keys(fin.doc_fields).length > 0) setDocFields(fin.doc_fields)
    setSetup((s) => ({ ...s, place: fin.place ?? s.place, officeOther: fin.office_other ?? s.officeOther }))
    setDocNotes(fin.notes || {})
    setLangIssues(fin.language_issues || {})
    setAllowMixed(false)
    return fin
  }

  const confirmedFields = () => {
    const f = {}
    for (const [k, v] of Object.entries(fieldsRef.current)) f[k] = v.value ? { ...v, status: 'CONFIRMED' } : v
    return f
  }

  async function confirmAll() {
    if (confirmingRef.current) return
    confirmingRef.current = true
    cancelRun()
    const f = confirmedFields()
    setF(f)
    setBusy('Preparing the document wording…')
    try {
      await finalizeInto(curRef.current.docLang, f)
      setReviewed(false)
      setPdf(null)
      setStage('review')
    } catch (e) { setNotice(e.message) } finally { setBusy(''); confirmingRef.current = false }
  }

  async function changeDocLang(l) {
    if (l === curRef.current.docLang) return
    setCur({ docLang: l })
    docLangFollowsRef.current = false
    setBusy('Translating the document…')
    try {
      await finalizeInto(l, confirmedFields())
    } catch { /* preview re-renders anyway */ } finally { setBusy('') }
  }

  // ------------------------------------------------------------------ review + PDF
  const docPayload = (approved) => ({
    doc_type: cur.docType, doc_language: cur.docLang, office: setup.office, office_other: setup.officeOther,
    place: setup.place, date, doc_fields: docFields,
    statuses: Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v.status])),
    citizen_confirmed: true, writer_approved: approved, allow_mixed_language: allowMixed,
  })

  useEffect(() => {
    if (stage !== 'review') return undefined
    const t = setTimeout(() => {
      getJSON('/preview', docPayload(false)).then((r) => { setPreview(r.html); setLangIssues(r.language_issues || {}) }).catch(() => {})
    }, 350)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage, docFields, date, setup.place, setup.office, setup.officeOther, cur.docLang, cur.docType])

  async function generatePdf() {
    setBusy('Creating the PDF…')
    setNotice('')
    try {
      const res = await api('/pdf', docPayload(true))
      const blob = await res.blob()
      if (pdf) URL.revokeObjectURL(pdf.url)
      setPdf({ url: URL.createObjectURL(blob), id: res.headers.get('X-Document-Id') || 'document' })
    } catch (e) {
      if (e.code === 'PDF_ENGINE_UNAVAILABLE') { // approved, but no PDF engine here: print the same A4 HTML instead
        setPdf({ url: null, id: (e.detail && e.detail.doc_id) || 'document', browserPrint: true })
      }
      setNotice(e.message)
    } finally { setBusy('') }
  }

  /** Print the approved document from the browser ("Save as PDF"), for computers without the PDF engine. */
  async function printFromBrowser() {
    try {
      const r = await getJSON('/preview', docPayload(true))
      const frame = document.createElement('iframe')
      frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0'
      frame.srcdoc = r.html
      frame.onload = () => { frame.contentWindow.focus(); frame.contentWindow.print(); setTimeout(() => frame.remove(), 60000) }
      document.body.appendChild(frame)
    } catch (e) { setNotice(e.message) }
  }

  // ------------------------------------------------------------------ navigation
  async function startCase() {
    // The Start press is the user action browsers require for the permission request: ask now if it is not
    // known to be allowed. Whatever the answer, the case opens (typing always works) and nothing listens unasked.
    const mic = await ensureMicForCase()
    const lang = setup.spoken === 'auto' ? guessLang() : setup.spoken
    docLangFollowsRef.current = setup.docLang === 'auto'
    setCur({ lang, docType: setup.docType === 'auto' ? null : setup.docType, docLang: setup.docLang === 'auto' ? lang : setup.docLang })
    setLangDetected(false)
    langDetectedRef.current = false
    langConfirmRef.current = null
    setLangConfirm(null)
    setStage('capture')
    setNotice('')
    if (speech.speechSupported && mic === 'granted') startMic() // voice-first: the citizen just starts talking
  }

  function newCase() {
    cancelRun()
    petitionIdRef.current = null; loadedRef.current = null; setSaveState('')
    if (contRef.current) { contRef.current.cancel(); contRef.current = null } // microphone and recording off at once
    try { localStorage.removeItem(DRAFT_KEY) } catch { /* ignore */ }
    if (pdf) URL.revokeObjectURL(pdf.url)
    setFields({}); fieldsRef.current = {}
    setStory(''); processedRef.current = ''; storyConf.current = null; setInterim(''); setMicOn(false)
    askedRef.current = []; followRef.current = 0; setFollowups(0)
    setQuestion(null); setReadback(null); setDocFields({}); setDocNotes({}); setPreview(''); setPdf(null)
    setReviewed(false); setNotice(''); setVoiceNote(''); setDraft(null)
    setLangDetected(false); langDetectedRef.current = false; setLangConfirm(null); langConfirmRef.current = null; pendingStoryRef.current = null
    langVoiceAskedRef.current = null
    setLangIssues({}); setAllowMixed(false); setLangNote(''); micRetryRef.current = 0
    setStage('setup')
  }

  async function resumeDraft() {
    await ensureMicForCase() // a returning user: the same microphone check as a new case (nothing starts listening)
    const s = { ...defaultSetup, ...draft.setup }
    setSetup(s)
    const lang = s.spoken === 'auto' ? guessLang() : s.spoken
    setCur(draft.cur || { lang, docType: s.docType === 'auto' ? null : s.docType, docLang: s.docLang === 'auto' ? lang : s.docLang })
    docLangFollowsRef.current = draft.docLangFollows ?? s.docLang === 'auto'
    langDetectedRef.current = !!draft.cur // the conversation language was already in use: not a guess any more
    setLangDetected(!!draft.cur)
    setF(draft.fields || {}); setStory(draft.story || ''); processedRef.current = draft.story || ''; setDraft(null); setStage('capture')
    petitionIdRef.current = draft.petitionId || null // keep saving into the same history entry
  }

  /** Open a saved petition from the history: back where it was left (the conversation, or the review). */
  async function openPetition(id) {
    let p
    try { p = await getJSON(`/petitions/${id}`) } catch (e) { setNotice(e.message); return }
    const d = p.data || {}
    newCase()
    const s = { ...defaultSetup, ...(d.setup || {}) }
    setSetup(s)
    const lang = (d.cur && d.cur.lang) || (s.spoken === 'auto' ? guessLang() : s.spoken)
    setCur(d.cur || { lang, docType: s.docType === 'auto' ? null : s.docType, docLang: s.docLang === 'auto' ? lang : s.docLang })
    docLangFollowsRef.current = d.docLangFollows ?? s.docLang === 'auto'
    langDetectedRef.current = !!d.cur
    setLangDetected(!!d.cur)
    setF(d.fields || {}); setStory(d.story || ''); processedRef.current = d.story || ''
    setDocFields(d.docFields || {}); setDocNotes(d.docNotes || {}); if (d.date) setDate(d.date)
    petitionIdRef.current = p.id
    loadedRef.current = JSON.stringify({ ...d, docFields: d.docFields || {}, docNotes: d.docNotes || {} })
    // a confirmed document reopens in the review (the writer approves it again before a new PDF)
    const toReview = d.stage === 'review' && d.docFields && Object.keys(d.docFields).length
    setStage(toReview ? 'review' : 'capture')
    if (!toReview) await ensureMicForCase() // back in the conversation: the microphone is checked for this visit
  }

  async function deletePetition(id) {
    if (confirmDelete !== id) { setConfirmDelete(id); return } // the first click only asks
    setConfirmDelete(null)
    try { await api(`/petitions/${id}`, undefined, 'DELETE') } catch (e) { setNotice(e.message) }
    loadHistory()
  }

  // ------------------------------------------------------------------ render
  /** The only way the app speaks: an explicit "Read aloud" button (pressed again: stop). */
  const ttsSupportedBtn = (getText, testid) => (speech.ttsSupported ? (
    <button type="button" className="btn small ghost" onClick={() => readAloud(getText())} disabled={micOn && !ttsOn}
      title={micOn ? 'Stop the microphone first' : 'Read this aloud'} aria-pressed={ttsOn} data-testid={testid}>
      {ttsOn ? '■ Stop reading' : '🔊 Read aloud'}
    </button>
  ) : null)

  if (needAccess !== null) { // the server is protected by an access code: asked once, kept on this device
    const submit = (e) => { e.preventDefault(); if (accessInput.trim()) { setAccessCode(accessInput.trim()); loadConfig(true) } }
    return (
      <div className="center"><form className="card" onSubmit={submit} data-testid="access">
        <h2>Petition Co-Pilot</h2>
        <p>Enter the access code you were given. It protects the saved petitions, which contain personal details.</p>
        <input type="password" autoComplete="current-password" value={accessInput} onChange={(e) => setAccessInput(e.target.value)}
          aria-label="Access code" data-testid="access-code" />
        {needAccess === 'wrong' && <p className="msg err" role="alert">That access code is not right.</p>}
        <div className="row"><button className="btn primary" disabled={!accessInput.trim()} data-testid="access-submit">Continue</button></div>
      </form></div>
    )
  }
  if (fatal) {
    const local = ['localhost', '127.0.0.1'].includes(window.location.hostname)
    return (
      <div className="center"><div className="card" data-testid="fatal"><h2>Cannot reach the Petition Co-Pilot server</h2>
        <p>{typeof navigator !== 'undefined' && navigator.onLine === false
          ? 'This device is offline. Petition Co-Pilot needs a connection to its server to understand speech and prepare documents.'
          : fatal}</p>
        {local && <p className="hint">Is the backend container running? Try <code>docker compose up</code>.</p>}
        <button type="button" className="btn primary" onClick={() => window.location.reload()}>Try again</button>
      </div></div>
    )
  }
  if (!cfg) { // same as the page's own loading screen (index.html), so the app launch does not flicker
    return <div className="boot" role="status"><img src="/icons/icon-192.png" width="72" height="72" alt="" /><b>Petition Co-Pilot</b><span>Loading…</span></div>
  }

  const demo = cfg.mode === 'demo'
  const fieldList = spec ? spec.fields : []
  const L = cur.lang
  const consentLangs = setup.spoken === 'auto' ? LANG_KEYS : [setup.spoken]

  return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="logo" aria-hidden>🎙</span><div><b>Petition Co-Pilot</b><small>Voice-first drafting for petition writers</small></div></div>
        <Stepper stage={stage} />
        <span className={`mode ${demo ? 'demo' : 'live'}`} title={demo ? 'Runs fully on this computer: no API key or internet AI service needed' : 'Optional OpenAI extraction is active'}>
          {demo ? 'Local mode · no API key needed' : `Live AI · ${cfg.model}`}
        </span>
        <InstallButton />
      </header>
      {busy && <div className="busy" role="status"><span className="spin" />{busy}</div>}

      <main>
        {demo && stage !== 'setup' && (
          <div className="banner info">Local mode: everything runs on this computer, with no API key. Language and document type are detected, the details the co-pilot recognises are filled in, and the rest is asked as questions. Values it cannot translate into the document language are marked for the writer to rewrite. (An OpenAI key is optional and only adds free-form extraction and translation.)</div>
        )}
        {(stage === 'capture' || stage === 'readback') && speech.speechSupported && <MicPanel state={micPerm} busy={micAsking} onRequest={retryMic} inCase />}
        {appUpdated && (
          <div className="banner info" role="status" data-testid="app-updated">A new version of Petition Co-Pilot is ready. Reload to use it{stage === 'setup' ? '' : ' when this petition is finished'}.
            <button type="button" className="btn small" onClick={() => window.location.reload()}>Reload</button></div>
        )}
        {backNote && (
          <div className="banner warn" role="status" data-testid="back-note">Press back again to close the app. To start another petition use “← New case” at the bottom. What was entered is kept on this device.</div>
        )}
        {!speech.speechSupported && <div className="banner warn">Voice input needs Chrome or Edge. You can still type, paste text, or use the sample stories.</div>}
        {voiceNote && <div className="banner warn">{voiceNote}</div>}
        {notice && <div className="banner warn" role="alert">{notice}</div>}
        {langConfirm && (
          <div className="banner info langconfirm" data-testid="lang-confirm">
            <span lang={langConfirm}>{cfg.messages.doc_lang_switch[langConfirm]}</span>
            {ttsSupportedBtn(() => cfg.messages.doc_lang_switch[langConfirm], 'lang-confirm-speak')}
            <button className="btn small primary" onClick={() => answerLangConfirm(true)} data-testid="lang-confirm-yes">✓ {cfg.langs[langConfirm]}</button>
            <button className="btn small ghost" onClick={() => answerLangConfirm(false)} data-testid="lang-confirm-keep">Keep {cfg.langs[cur.docLang]}</button>
          </div>
        )}

        {/* ---------------------------------------------------------------- SETUP */}
        {stage === 'setup' && (
          <section className="setup">
            {draft && (
              <div className="banner info">
                A draft from earlier is saved on this device.
                <button className="btn small" onClick={resumeDraft}>Resume draft</button>
                <button className="btn small ghost" onClick={() => { try { localStorage.removeItem(DRAFT_KEY) } catch { /* ignore */ } setDraft(null) }}>Discard</button>
              </div>
            )}
            {cfg.history && history && history.length > 0 && (
              <div className="card history" data-testid="history">
                <div className="chead">
                  <h2>Saved petitions</h2>
                  <span className="hint" data-testid="history-where">{cfg.history_temporary
                    ? `Temporary: kept on the server only until it restarts (free hosting) · ${history.length}`
                    : `Saved on this computer · ${history.length}`}</span>
                </div>
                <ul className="hist">
                  {history.map((h) => (
                    <li key={h.id} data-testid="history-item">
                      <span className="hname" lang={h.language || undefined}>{h.title || '(no name yet)'}</span>
                      <span className="hint">{h.doc_type && cfg.doc_types[h.doc_type] ? cfg.doc_types[h.doc_type].title.en : 'Document not chosen'}
                        {h.language && cfg.langs[h.language] ? ` · ${cfg.langs[h.language]}` : ''} · {new Date(h.updated_at).toLocaleString()}</span>
                      <span className={`pill st-${h.status}`}>{STATUS_LABEL[h.status] || h.status}</span>
                      <button className="btn small" onClick={() => openPetition(h.id)} data-testid="history-open">Open</button>
                      <button className="btn small ghost" onClick={() => deletePetition(h.id)} onBlur={() => setConfirmDelete(null)} data-testid="history-delete">
                        {confirmDelete === h.id ? 'Click again to delete' : 'Delete'}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <h1>New document</h1>
            <p className="lead">The citizen explains the problem in their own language. The app detects the language and the document needed, asks only for what is missing, reads it back, and prepares a print-ready PDF for the petition writer to approve.</p>

            <h3>1. What does the citizen need?</h3>
            <div className="doccards">
              <button className={`doccard ${setup.docType === 'auto' ? 'sel' : ''}`} onClick={() => setSetup({ ...setup, docType: 'auto' })} aria-pressed={setup.docType === 'auto'} data-testid="doc-auto">
                <b>Decide from the story</b>
                <span>✨ Automatic</span>
                <small>The co-pilot picks the document from what the citizen says, and asks if it is unclear.</small>
              </button>
              {Object.entries(cfg.doc_types).map(([k, d]) => (
                <button key={k} className={`doccard ${setup.docType === k ? 'sel' : ''}`} onClick={() => setSetup({ ...setup, docType: k })} aria-pressed={setup.docType === k} data-testid={`doc-${k}`}>
                  <b>{d.title.en}</b>
                  <span>{setup.spoken === 'auto' ? `${d.title.hi} · ${d.title.kn}` : d.title[setup.spoken]}</span>
                  <small>{d.summary.en}</small>
                </button>
              ))}
            </div>

            <div className="two">
              <div>
                <h3>2. Citizen speaks in</h3>
                <div className="chips">
                  <button className={`chip ${setup.spoken === 'auto' ? 'sel' : ''}`} onClick={() => setSetup((s) => ({ ...s, spoken: 'auto' }))} data-testid="spoken-auto">Detect automatically</button>
                  {Object.entries(cfg.langs).map(([l, name]) => (
                    <button key={l} className={`chip ${setup.spoken === l ? 'sel' : ''}`} onClick={() => setSetup((s) => ({ ...s, spoken: l }))} data-testid={`spoken-${l}`}>{name}</button>
                  ))}
                </div>
                <p className="hint">Automatic: the co-pilot replies in the language the citizen speaks and follows them if they switch. Kannada, Hindi and English can be mixed.</p>
              </div>
              <div>
                <h3>3. Document is written in</h3>
                <div className="chips">
                  <button className={`chip ${setup.docLang === 'auto' ? 'sel' : ''}`} onClick={() => setSetup({ ...setup, docLang: 'auto' })} data-testid="doclang-auto">Same as the citizen</button>
                  {Object.entries(cfg.langs).map(([l, name]) => (
                    <button key={l} className={`chip ${setup.docLang === l ? 'sel' : ''}`} onClick={() => setSetup({ ...setup, docLang: l })} data-testid={`doclang-${l}`}>{name}</button>
                  ))}
                </div>
                <p className="hint">If the citizen asks for a language (“write it in Hindi”), that is used. Names and descriptions are converted into it.</p>
              </div>
            </div>

            <div className="two">
              <div>
                <h3>4. Addressed to</h3>
                <select value={setup.office} onChange={(e) => setSetup({ ...setup, office: e.target.value })} data-testid="office">
                  {Object.entries(cfg.offices).map(([k, o]) => <option key={k} value={k}>{o.en}</option>)}
                </select>
                {setup.office === 'other' && <input type="text" placeholder="Office or authority" value={setup.officeOther} onChange={(e) => setSetup({ ...setup, officeOther: e.target.value })} />}
              </div>
              <div>
                <h3>5. Place</h3>
                <input type="text" placeholder="e.g. Tumakuru" value={setup.place} onChange={(e) => setSetup({ ...setup, place: e.target.value })} data-testid="place" />
              </div>
            </div>

            <label className="consent">
              <input type="checkbox" checked={setup.consent} onChange={(e) => setSetup({ ...setup, consent: e.target.checked })} data-testid="consent" />
              <span>{consentLangs.map((l) => <span key={l} lang={l} className="consent-line">{cfg.messages.consent[l]}</span>)}</span>
            </label>
            {speech.speechSupported && <MicPanel state={micPerm} busy={micAsking} onRequest={askForMic} />}
            <button className="btn primary big" disabled={!setup.consent || micAsking} onClick={startCase} data-testid="start">
              Start
            </button>
          </section>
        )}

        {/* ---------------------------------------------------------------- CAPTURE / READBACK / REVIEW share a two-column layout */}
        {stage !== 'setup' && (
          <div className="grid">
            <section className="left">
              {stage === 'capture' && (
                <>
                  <div className="card">
                    <div className="chead">
                      <h2>What the citizen says</h2>
                      <span className="tag" lang={L} data-testid="lang-tag">{autoLang && !langDetected ? 'Language: detecting from the voice' : `${cfg.langs[L]}${langDetected ? ' · detected' : ' · selected'}`}</span>
                    </div>
                    <textarea className="story" lang={L} rows={6} value={story} data-testid="story"
                      placeholder={micOn ? (micReady ? 'Listening… speak now' : 'Starting the microphone… wait a moment') : 'Press the microphone and speak, or type / paste here. You can fix any word before the fields are filled.'}
                      onChange={(e) => setStory(e.target.value)} />
                    {interim && <div className="interim" lang={L}>{interim}…</div>}
                    {repeatMsg && !question && <div className="repeat" lang={L} data-testid="story-repeat">{repeatMsg}</div>}
                    {micOn && !interim && <div className="hint" data-testid="mic-status">{micReady ? '🎙 Listening: speak now. It stops by itself after a short pause, or press “Stop and fill fields”.' : '🎙 Starting the microphone… start speaking when it says “Listening”.'}</div>}
                    <div className="row">
                      <button className={`mic ${micOn ? 'on' : ''}`} onClick={micOn ? stopMicAndProcess : startMic} aria-pressed={micOn} data-testid="mic">
                        <span aria-hidden>{micOn ? '■' : '🎙'}</span>
                        <span>{micOn ? 'Stop and fill fields' : 'Start speaking'}</span>
                      </button>
                      <button className="btn" disabled={!story.trim() || !!busy} onClick={fillFromText} data-testid="fill">Fill fields from text</button>
                      {cur.docType
                        ? <button className="btn ghost" onClick={() => useSample()} disabled={!!busy} data-testid="sample">Try a sample story</button>
                        : Object.entries(cfg.doc_types).map(([k, d]) => (
                          <button key={k} className="btn ghost small" onClick={() => useSample(k)} disabled={!!busy} data-testid={`sample-${k}`}>Sample: {d.title.en}</button>
                        ))}
                    </div>
                    {speech.speechSupported && (
                      <div className="reclang">
                        <span className="hint">Microphone listens in</span>
                        <div className="chips">
                          {LANG_KEYS.map((l) => (
                            <button key={l} type="button" disabled={micOn} className={`chip small ${L === l && (langDetected || !autoLang) ? 'sel' : ''}`} onClick={() => switchLang(l, !question)} data-testid={`reclang-${l}`}>{cfg.langs[l]}</button>
                          ))}
                        </div>
                        <span className="hint" data-testid="voice-lang-hint">{voiceCheck()
                          ? 'Just speak: English, Hindi and Kannada are recognised from the voice, and the co-pilot switches by itself, also mid-conversation. These buttons are optional: press one only to set the language yourself.'
                          : 'Browsers cannot hear the language by themselves and the voice language check is not installed on this server: choose the language here. Typed text is detected automatically.'}</span>
                        {langNote && <span className="hint" data-testid="voice-lang-note">{langNote}</span>}
                      </div>
                    )}
                  </div>

                  {question && (
                    <div className="card ask" data-testid="question">
                      <div className="chead">
                        <h2>{question.key === '_doc_lang' ? 'Document language' : question.choice ? 'Which document?' : `Question ${followups} of up to ${cfg.rules.max_followups}`}</h2>
                        {ttsSupportedBtn(() => [question.ack, question.text].filter(Boolean).join(' '), 'question-speak')}
                        <span className={`pill ${qStatus}`}>{qStatus === 'speaking' ? '🔊 Asking' : qStatus === 'starting' ? '🎙 Starting the microphone…' : qStatus === 'listening' ? '🎙 Listening' : qStatus === 'checking' ? '🌐 Checking the language' : qStatus === 'typing' ? '⌨ Type the answer' : ''}</span>
                      </div>
                      {question.ack && <div className="ack" lang={L} data-testid="ack">{question.ack}</div>}
                      <div className="bigq" lang={L}>{question.text}</div>
                      {question.key === '_doc_type' && (
                        <div className="row">
                          {Object.entries(cfg.doc_types).map(([k, d]) => (
                            <button key={k} className="btn" lang={L} onClick={() => pickDocType(k)} data-testid={`choose-${k}`}>{d.title[L]}</button>
                          ))}
                        </div>
                      )}
                      {repeatMsg && <div className="repeat" lang={L}>{repeatMsg}</div>}
                      {(qStatus === 'listening' || qStatus === 'checking') && heard && <div className="interim" lang={L}>{heard}…</div>}
                      {!question.choice && <div className="hint" lang={L}>{msg('skip_hint')}</div>}
                      {typeBox ? (
                        <div className="typebox">
                          <input type="text" lang={L} autoFocus value={typeBox.value} data-testid="answer-input"
                            placeholder="Type the answer (or fix what was heard)"
                            onChange={(e) => setTypeBox({ ...typeBox, value: e.target.value })}
                            onKeyDown={(e) => { if (e.key === 'Enter' && typeBox.value.trim()) typeBox.resolve({ text: typeBox.value.trim(), conf: null }) }} />
                          <button className="btn primary" disabled={!typeBox.value.trim()} onClick={() => typeBox.resolve({ text: typeBox.value.trim(), conf: null })} data-testid="answer-use">Use this answer</button>
                          <button className="btn" onClick={listenAgain} disabled={qStatus === 'listening' || qStatus === 'starting'} data-testid="answer-listen">🎙 Listen again</button>
                          <button className="btn ghost" onClick={() => typeBox.resolve({ skip: true })} data-testid="answer-skip">Skip / not applicable</button>
                        </div>
                      ) : (
                        <div className="row">
                          <button className="btn small ghost" onClick={() => interrupt('type')} data-testid="type-instead">Type instead</button>
                          <button className="btn small ghost" onClick={() => interrupt('skip')} data-testid="skip">Skip / not applicable</button>
                        </div>
                      )}
                    </div>
                  )}
                </>
              )}

              {stage === 'readback' && readback && (
                <div className="card readback" data-testid="readback">
                  <div className="chead">
                    <h2>Read back to the citizen</h2>
                    {ttsSupportedBtn(() => readback.text, 'readback-speak')}
                    <span className={`pill ${rbStatus}`}>{rbStatus === 'speaking' ? '🔊 Reading' : rbStatus === 'starting' ? '🎙 Starting the microphone…' : rbStatus === 'listening' ? '🎙 Listening for yes / no' : ''}</span>
                  </div>
                  <p className="say" lang={L}>{msg('intro_readback')}</p>
                  <ul className="rblines" lang={L}>
                    {readback.lines.map((ln) => (
                      <li key={ln.key}><span className="k">{ln.label}</span><span className="v">{ln.spoken}</span></li>
                    ))}
                  </ul>
                  <p className="say big" lang={L}>{msg('is_correct')}</p>
                  {rbStatus === 'listening' && heard && <div className="interim" lang={L}>{heard}…</div>}
                  {repeatMsg && <div className="repeat" lang={L}>{repeatMsg}</div>}
                  <div className="row">
                    <button className="btn primary big" disabled={missingNow.length > 0 || !!busy} onClick={confirmAll} data-testid="yes">✓ Yes, this is correct</button>
                    <button className="btn" onClick={() => { cancelRun(); const t = runRef.current; setHeard(''); listenForCorrection(t) }} data-testid="change">Something is wrong</button>
                    <button className="btn ghost" onClick={() => goReadback()} data-testid="reread">Read again</button>
                  </div>
                  {missingNow.length > 0 && <p className="msg err">Some required details are still empty. Fill them in the cards, then read again.</p>}
                  <p className="hint">The citizen can say “yes” / “no”, or say what to change, for example “change the address to…”. Document language: {cfg.langs[cur.docLang]}.</p>
                </div>
              )}

              {stage === 'review' && (
                <div className="card" data-testid="review">
                  <div className="chead">
                    <h2>Petition writer review</h2>
                    <div className="review-lang-selector">
                      <span className="hint">Doc language:</span>
                      <div className="chips">
                        {Object.entries(cfg.langs).map(([l, name]) => (
                          <button
                            key={l}
                            type="button"
                            className={`chip small ${cur.docLang === l ? 'sel' : ''}`}
                            onClick={() => changeDocLang(l)}
                            data-testid={`review-doclang-${l}`}
                          >
                            {name}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                  <p className="hint">Check the wording. Every field can be edited. The citizen has confirmed the read-back; nothing prints until you approve.</p>
                  {docNotes._ && docNotes._.map((n, i) => <div className="msg note" key={i}>{n}</div>)}
                  {fieldList.filter((f) => f.required || docFields[f.key]).map((f) => (
                    <div className="rfield" key={f.key}>
                      <label>{f.label.en}</label>
                      {f.type === 'longtext' || f.type === 'address'
                        ? <textarea rows={2} lang={cur.docLang} value={docFields[f.key] || ''} data-testid={`doc-${f.key}`} onChange={(e) => setDocFields({ ...docFields, [f.key]: e.target.value })} />
                        : <input type="text" lang={cur.docLang} value={docFields[f.key] || ''} data-testid={`doc-${f.key}`} onChange={(e) => setDocFields({ ...docFields, [f.key]: e.target.value })} />}
                      {(docNotes[f.key] || []).map((n, i) => <div className="msg note" key={i}>{n}</div>)}
                      {langIssues[f.key] && <div className="msg err" data-testid={`lang-issue-${f.key}`}>{langIssues[f.key]}</div>}
                    </div>
                  ))}
                  <div className="two">
                    <div className="rfield"><label>Place</label><input type="text" lang={cur.docLang} value={setup.place} onChange={(e) => setSetup({ ...setup, place: e.target.value })} />
                      {langIssues._place && <div className="msg err" data-testid="lang-issue-place">{langIssues._place}</div>}</div>
                    <div className="rfield"><label>Date</label><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></div>
                  </div>
                  {langIssues._office && <div className="msg err">Office: {langIssues._office}</div>}
                  {Object.keys(langIssues).length > 0 && (
                    <div className="banner warn" data-testid="mixed-warning">
                      <b>{Object.keys(langIssues).length} value(s) are not in {cfg.langs[cur.docLang]}.</b> Rewrite them above.
                      {' '}If a value must stay as written (an official name or identifier), tick:
                      <label className="inline-check">
                        <input type="checkbox" checked={allowMixed} onChange={(e) => setAllowMixed(e.target.checked)} data-testid="allow-mixed" />
                        Keep these values as written
                      </label>
                    </div>
                  )}
                  <label className="consent">
                    <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} data-testid="approve" />
                    <span>I am the petition writer. I have reviewed this document and approve it for printing.</span>
                  </label>
                  <div className="row">
                    <button className="btn primary big" disabled={!reviewed || !!busy || (Object.keys(langIssues).length > 0 && !allowMixed)} onClick={generatePdf} data-testid="make-pdf">Generate PDF</button>
                    {pdf && !pdf.browserPrint && <>
                      <a className="btn" href={pdf.url} download={`${pdf.id}.pdf`} data-testid="download">Download PDF</a>
                      <button className="btn" onClick={() => window.open(pdf.url, '_blank')} data-testid="print">Open to print</button>
                    </>}
                    {pdf && pdf.browserPrint && (
                      <button className="btn" onClick={printFromBrowser} data-testid="browser-print">Print / Save as PDF from the browser</button>
                    )}
                  </div>
                  {pdf && <p className="msg ok">Ready: document ID {pdf.id}. It is printed in the footer of the {pdf.browserPrint ? 'document' : 'PDF'}.</p>}
                </div>
              )}
            </section>

            <section className="right">
              {stage !== 'review' ? (
                <div className="card">
                  <div className="chead">
                    <h2>Document fields</h2>
                    {spec && <small className="hint">{required.length - missingNow.length}/{required.length} required filled</small>}
                  </div>
                  {stage === 'capture' && (
                    <div className="doctype-row">
                      <span className="hint">Document</span>
                      <select value={cur.docType || ''} data-testid="doctype-select"
                        onChange={(e) => (e.target.value ? pickDocType(e.target.value) : setCur({ docType: null }))}>
                        <option value="">Not decided yet: detected from the story</option>
                        {Object.entries(cfg.doc_types).map(([k, d]) => <option key={k} value={k}>{d.title.en}</option>)}
                      </select>
                    </div>
                  )}
                  {spec ? (
                    <div className="flist">
                      {fieldList.map((f) => (
                        <FieldCard key={f.key} spec={f} f={fields[f.key]} onChange={(v) => editField(f.key, v)} onBlur={refreshFields} />
                      ))}
                    </div>
                  ) : (
                    <p className="hint">The fields appear once the document type is known. Let the citizen tell their story, or choose the document above.</p>
                  )}
                  {stage === 'capture' && spec && (
                    <div className="row">
                      <button className="btn primary" disabled={missingNow.length > 0 || !!busy} onClick={() => goReadback()} data-testid="to-readback">Continue to read-back</button>
                      {missingNow.length > 0 && !question && (
                        <button className="btn" onClick={askRemaining} data-testid="ask-remaining">Ask the remaining questions</button>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <div className="card previewcard">
                  <div className="chead"><h2>Document preview</h2><small className="hint">{spec && spec.title.en} · {cfg.langs[cur.docLang]}</small></div>
                  <iframe title="Document preview" className="preview" srcDoc={preview} sandbox="" data-testid="preview" />
                </div>
              )}
            </section>
          </div>
        )}
      </main>
      {stage !== 'setup' && (
        <footer className="bar">
          <button className="btn ghost" onClick={newCase} data-testid="new-case">← New case</button>
          <span className="hint">The app never stores audio. Speech is processed by the browser's speech service{demo ? '' : ' and the text by OpenAI'}.</span>
        </footer>
      )}
    </div>
  )
}
