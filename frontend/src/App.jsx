import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api, getJSON } from './api'
import * as speech from './speech'
import { FieldCard, Stepper } from './components.jsx'

const today = () => new Date().toISOString().slice(0, 10)
const DRAFT_KEY = 'petition-copilot-draft'
// 'auto' = detect from what the citizen says. The writer can still pick a fixed value.
const defaultSetup = {
  docType: 'auto', spoken: 'auto', docLang: 'auto',
  office: 'tahsildar', officeOther: '', place: '', consent: false,
}
const LANG_KEYS = ['en', 'hi', 'kn']

// Browser speech recognition cannot detect the language by itself, so in auto mode it starts in the device's
// language when that is one of ours; the text is then detected and the recogniser follows the citizen.
function guessLang() {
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
  const pendingStoryRef = useRef(null) // story waiting for the document type to be chosen

  // case data
  const [fields, setFields] = useState({})
  const fieldsRef = useRef({})
  const [story, setStory] = useState('')
  const storyRef = useRef('')
  const storyConf = useRef(null)
  const [interim, setInterim] = useState('')
  const [micOn, setMicOn] = useState(false)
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

  fieldsRef.current = fields
  storyRef.current = story

  // ------------------------------------------------------------------ boot
  useEffect(() => {
    getJSON('/config').then(setCfg).catch((e) => setFatal(e.message))
    try {
      const d = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null')
      if (d && d.fields && Object.keys(d.fields).length) setDraft(d)
    } catch { /* no draft */ }
  }, [])

  // keep a local draft so a refresh or a dropped connection does not lose the case
  useEffect(() => {
    if (stage === 'capture' && Object.keys(fields).length) {
      try {
        localStorage.setItem(DRAFT_KEY, JSON.stringify({ setup, fields, story, cur, docLangFollows: docLangFollowsRef.current }))
      } catch { /* private mode */ }
    }
  }, [stage, fields, story, setup, cur])

  const autoLang = setup.spoken === 'auto'
  const spec = cfg && cur.docType ? cfg.doc_types[cur.docType] : null
  const sl = () => (cfg ? cfg.speech_lang[curRef.current.lang] : 'en-IN')
  const msg = (key) => (cfg ? cfg.messages[key][curRef.current.lang] : '')
  const required = spec ? spec.fields.filter((f) => f.required).map((f) => f.key) : []
  const missingNow = required.filter((k) => !(fields[k] && fields[k].value))
  const base = () => ({ doc_type: curRef.current.docType, language: curRef.current.lang })

  const setF = (next) => { fieldsRef.current = next; setFields(next) }
  const noteVoice = (r) => {
    if (r && r.spoken === false && r.reason !== 'aborted' && !interruptRef.current) {
      setVoiceNote(`No ${cfg.langs[curRef.current.lang]} voice is available in this browser, so prompts are shown as text only.`)
    }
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
    if (!l || l === curRef.current.lang) return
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
    setQStatus('speaking')
    noteVoice(await speech.speak(cfg.messages.doc_lang_switch[l], cfg.speech_lang[l]))
    if (token !== runRef.current) return
    setQStatus('listening')
    const r = await speech.listenOnce(cfg.speech_lang[l], { onInterim: setHeard })
    if (token !== runRef.current || !r.text) return
    const verdict = speech.classify(r.text, Object.values(cfg.yes_words).flat(), Object.values(cfg.no_words).flat())
    if (verdict) answerLangConfirm(verdict === 'yes')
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
      auto_language: autoLang,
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
    if (!text.trim()) return
    cancelRun()
    processedRef.current = text
    setBusy('Understanding what the citizen said…')
    setNotice('')
    try {
      const det = await getJSON('/detect', { text })
      if (autoLang && det.language) switchLang(det.language, true)
      if (det.doc_language_requested) { // "please write it in Hindi"
        setCur({ docLang: det.doc_language_requested })
        docLangFollowsRef.current = false
      }
      if (!curRef.current.docType && det.doc_type) setCur({ docType: det.doc_type })
      if (!curRef.current.docType) {
        setBusy('')
        pendingStoryRef.current = { text, stt, isSample }
        await askDocType()
        return
      }
      setBusy('Reading what the citizen said…')
      const sid = `${curRef.current.docType}:${curRef.current.lang}`
      const res = await callExtract(text, 'story', null, stt, isSample && cfg.samples[sid] === text ? sid : null)
      setF(res.fields)
      if (res.notice) setNotice(res.notice)
      setBusy('')
      await runDialogue(res)
    } catch (e) { aiError(e) } finally { setBusy('') }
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
    setQStatus('speaking')
    noteVoice(await speech.speak([q.ack, q.text].filter(Boolean).join(' '), sl()))
    let lastText = ''
    if (speech.speechSupported && !interruptRef.current) {
      for (let attempt = 0; attempt < 2; attempt++) {
        if (token !== runRef.current) return null
        setQStatus('listening')
        const r = await speech.listenOnce(sl(), { onInterim: setHeard })
        if (token !== runRef.current) return null
        if (interruptRef.current) break
        if (r.error === 'not-allowed' || r.error === 'service-not-allowed') {
          setNotice('The microphone is blocked. Allow it in the browser address bar, or type the answer.')
          break
        }
        // Rule: below the confidence floor we never guess. Ask again, then fall back to typing.
        if (r.text && (r.confidence == null || r.confidence >= cfg.rules.stt_min_confidence)) {
          return { text: r.text, conf: r.confidence }
        }
        if (r.text) lastText = r.text
        if (attempt === 0) {
          setRepeatMsg(msg('repeat'))
          setQStatus('speaking')
          await speech.speak(msg('repeat'), sl())
        }
      }
    }
    if (token !== runRef.current) return null
    if (interruptRef.current === 'external') return external // answered from the text box / main microphone
    if (interruptRef.current === 'skip') return { skip: true }
    setQStatus('typing')
    setRepeatMsg(speech.speechSupported && !interruptRef.current ? msg('repeat') : '')
    return new Promise((resolve) => setTypeBox({ value: lastText, resolve }))
  }

  /** Voice-first fallback: the type box is showing, but the citizen can still answer by voice. */
  async function listenAgain() {
    const tb = typeBox
    if (!tb) return
    setRepeatMsg('')
    setHeard('')
    setQStatus('listening')
    const r = await speech.listenOnce(sl(), { onInterim: setHeard })
    if (r.text && (r.confidence == null || r.confidence >= cfg.rules.stt_min_confidence)) {
      tb.resolve({ text: r.text, conf: r.confidence })
      return
    }
    setQStatus('typing')
    setRepeatMsg(msg('repeat'))
    if (r.text) setTypeBox({ ...tb, value: r.text }) // unsure: show what was heard so it can be fixed
  }

  /** "Type instead" / "Skip" pressed while the question is being asked or listened to. */
  function interrupt(kind) {
    if (typeBox) { if (kind === 'skip') typeBox.resolve({ skip: true }); return }
    if (interruptRef.current === 'external' && answerRef.current) { // the card is waiting on the main microphone
      if (contRef.current) contRef.current.stop()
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
      if (langConfirmRef.current) { // the citizen switched language: settle the document language by voice first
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
  async function startMic() {
    if (!speech.speechSupported) { setNotice('Voice input needs Chrome or Edge. You can type or paste the citizen\'s words instead.'); return }
    setNotice('')
    micConfRef.current = null
    if (answerRef.current && !answerRef.current.choice) {
      // a question is waiting: keep it, pause the card's own listening; what is said now is its answer
      interruptRef.current = 'external'
      speech.cancelSpeech()
      speech.stopListening()
      setQStatus('')
    } else {
      cancelRun()
      noteVoice(await speech.speak(msg('start_prompt'), sl()))
    }
    const c = speech.createContinuous(sl(), {
      onText: (t, conf) => {
        setStory((s) => (s + ' ' + t).trim())
        if (conf != null) storyConf.current = storyConf.current == null ? conf : Math.min(storyConf.current, conf)
        if (conf != null) micConfRef.current = micConfRef.current == null ? conf : Math.min(micConfRef.current, conf)
      },
      onInterim: setInterim,
      onError: (e) => {
        setMicOn(false)
        setNotice(e === 'not-allowed' ? 'The microphone is blocked. Allow it in the browser address bar.' : `Speech recognition stopped (${e}). You can type instead.`)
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
    const text = storyRef.current
    const done = processedRef.current
    if (answerRef.current && !answerRef.current.choice) {
      const fresh = done && text.startsWith(done) ? text.slice(done.length) : (done ? '' : text)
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
      setReadback(rb)
      setRbStatus('speaking')
      noteVoice(await speech.speak(rb.text, sl()))
      if (token !== runRef.current) return
      if (!speech.speechSupported) { setRbStatus(''); return }
      await listenForConfirmation(token, 0)
    } catch (e) { setNotice(e.message); setRbStatus('') }
  }

  async function listenForConfirmation(token, tries) {
    setRbStatus('listening')
    setHeard('')
    const r = await speech.listenOnce(sl(), { onInterim: setHeard })
    if (token !== runRef.current) return
    if (!r.text) {
      if (tries < 1 && r.error !== 'not-allowed') {
        setRepeatMsg(msg('repeat'))
        setRbStatus('speaking')
        await speech.speak(msg('repeat'), sl())
        return listenForConfirmation(token, tries + 1)
      }
      setRbStatus('')
      return
    }
    // accept yes / no in any of the languages: people often answer "haan" or "ok" whatever they spoke before
    const verdict = speech.classify(r.text, Object.values(cfg.yes_words).flat(), Object.values(cfg.no_words).flat())
    if (verdict === 'yes') return confirmAll()
    if (verdict === 'no') {
      setRbStatus('speaking')
      await speech.speak(msg('what_change'), sl())
      return listenForCorrection(token)
    }
    return applyCorrection(r.text, r.confidence)
  }

  async function listenForCorrection(token) {
    if (token !== runRef.current) return
    setRbStatus('listening')
    const r = await speech.listenOnce(sl(), { onInterim: setHeard })
    if (token !== runRef.current) return
    if (!r.text) { setRbStatus(''); return }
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
    cancelRun()
    const f = confirmedFields()
    setF(f)
    setBusy('Preparing the document wording…')
    try {
      await finalizeInto(curRef.current.docLang, f)
      setReviewed(false)
      setPdf(null)
      setStage('review')
      speech.speak(msg('thanks'), sl()) // fire and forget
    } catch (e) { setNotice(e.message) } finally { setBusy('') }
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
  function startCase() {
    const lang = setup.spoken === 'auto' ? guessLang() : setup.spoken
    docLangFollowsRef.current = setup.docLang === 'auto'
    setCur({ lang, docType: setup.docType === 'auto' ? null : setup.docType, docLang: setup.docLang === 'auto' ? lang : setup.docLang })
    setLangDetected(false)
    langDetectedRef.current = false
    langConfirmRef.current = null
    setLangConfirm(null)
    setStage('capture')
    setNotice('')
    if (speech.speechSupported) startMic() // voice-first: the citizen just starts talking
  }

  function newCase() {
    cancelRun()
    if (contRef.current) contRef.current.stop()
    try { localStorage.removeItem(DRAFT_KEY) } catch { /* ignore */ }
    if (pdf) URL.revokeObjectURL(pdf.url)
    setFields({}); fieldsRef.current = {}
    setStory(''); processedRef.current = ''; storyConf.current = null; setInterim(''); setMicOn(false)
    askedRef.current = []; followRef.current = 0; setFollowups(0)
    setQuestion(null); setReadback(null); setDocFields({}); setDocNotes({}); setPreview(''); setPdf(null)
    setReviewed(false); setNotice(''); setVoiceNote(''); setDraft(null)
    setLangDetected(false); langDetectedRef.current = false; setLangConfirm(null); langConfirmRef.current = null; pendingStoryRef.current = null
    setLangIssues({}); setAllowMixed(false)
    setStage('setup')
  }

  function resumeDraft() {
    const s = { ...defaultSetup, ...draft.setup }
    setSetup(s)
    const lang = s.spoken === 'auto' ? guessLang() : s.spoken
    setCur(draft.cur || { lang, docType: s.docType === 'auto' ? null : s.docType, docLang: s.docLang === 'auto' ? lang : s.docLang })
    docLangFollowsRef.current = draft.docLangFollows ?? s.docLang === 'auto'
    setF(draft.fields); setStory(draft.story || ''); processedRef.current = draft.story || ''; setDraft(null); setStage('capture')
  }

  // ------------------------------------------------------------------ render
  if (fatal) return <div className="center"><div className="card"><h2>Cannot reach the server</h2><p>{fatal}</p><p className="hint">Is the backend container running? Try <code>docker compose up</code>.</p></div></div>
  if (!cfg) return <div className="center">Loading…</div>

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
      </header>
      {busy && <div className="busy" role="status"><span className="spin" />{busy}</div>}

      <main>
        {demo && stage !== 'setup' && (
          <div className="banner info">Local mode: everything runs on this computer, with no API key. Language and document type are detected, the details the co-pilot recognises are filled in, and the rest is asked as questions. Values it cannot translate into the document language are marked for the writer to rewrite. (An OpenAI key is optional and only adds free-form extraction and translation.)</div>
        )}
        {!speech.speechSupported && <div className="banner warn">Voice input needs Chrome or Edge. You can still type, paste text, or use the sample stories.</div>}
        {voiceNote && <div className="banner warn">{voiceNote}</div>}
        {notice && <div className="banner warn" role="alert">{notice}</div>}
        {langConfirm && (
          <div className="banner info langconfirm" data-testid="lang-confirm">
            <span lang={langConfirm}>{cfg.messages.doc_lang_switch[langConfirm]}</span>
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
            <button className="btn primary big" disabled={!setup.consent} onClick={startCase} data-testid="start">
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
                      <span className="tag" lang={L} data-testid="lang-tag">{cfg.langs[L]}{autoLang ? (langDetected ? ' · detected' : ' · auto') : ''}</span>
                    </div>
                    <textarea className="story" lang={L} rows={6} value={story} data-testid="story"
                      placeholder={micOn ? 'Listening… speak now' : 'Press the microphone and speak, or type / paste here. You can fix any word before the fields are filled.'}
                      onChange={(e) => setStory(e.target.value)} />
                    {interim && <div className="interim" lang={L}>{interim}…</div>}
                    <div className="row">
                      <button className={`mic ${micOn ? 'on' : ''}`} onClick={micOn ? stopMicAndProcess : startMic} aria-pressed={micOn} data-testid="mic">
                        <span aria-hidden>{micOn ? '■' : '🎙'}</span>
                        <span>{micOn ? 'Stop and fill fields' : 'Speak'}</span>
                      </button>
                      <button className="btn" disabled={!story.trim() || !!busy} onClick={fillFromText} data-testid="fill">Fill fields from text</button>
                      {cur.docType
                        ? <button className="btn ghost" onClick={() => useSample()} disabled={!!busy} data-testid="sample">Try a sample story</button>
                        : Object.entries(cfg.doc_types).map(([k, d]) => (
                          <button key={k} className="btn ghost small" onClick={() => useSample(k)} disabled={!!busy} data-testid={`sample-${k}`}>Sample: {d.title.en}</button>
                        ))}
                    </div>
                    {autoLang && speech.speechSupported && (
                      <div className="reclang">
                        <span className="hint">Microphone listens in</span>
                        <div className="chips">
                          {LANG_KEYS.map((l) => (
                            <button key={l} type="button" disabled={micOn} className={`chip small ${L === l ? 'sel' : ''}`} onClick={() => switchLang(l, !question)} data-testid={`reclang-${l}`}>{cfg.langs[l]}</button>
                          ))}
                        </div>
                        <span className="hint">Browsers cannot hear the language by themselves: typed text is detected automatically, and the microphone follows once the language is known.</span>
                      </div>
                    )}
                  </div>

                  {question && (
                    <div className="card ask" data-testid="question">
                      <div className="chead">
                        <h2>{question.choice ? 'Which document?' : `Question ${followups} of up to ${cfg.rules.max_followups}`}</h2>
                        <span className={`pill ${qStatus}`}>{qStatus === 'speaking' ? '🔊 Asking' : qStatus === 'listening' ? '🎙 Listening' : qStatus === 'typing' ? '⌨ Type the answer' : ''}</span>
                      </div>
                      {question.ack && <div className="ack" lang={L} data-testid="ack">{question.ack}</div>}
                      <div className="bigq" lang={L}>{question.text}</div>
                      {question.choice && (
                        <div className="row">
                          {Object.entries(cfg.doc_types).map(([k, d]) => (
                            <button key={k} className="btn" lang={L} onClick={() => pickDocType(k)} data-testid={`choose-${k}`}>{d.title[L]}</button>
                          ))}
                        </div>
                      )}
                      {repeatMsg && <div className="repeat" lang={L}>{repeatMsg}</div>}
                      {qStatus === 'listening' && heard && <div className="interim" lang={L}>{heard}…</div>}
                      {!question.choice && <div className="hint" lang={L}>{msg('skip_hint')}</div>}
                      {typeBox ? (
                        <div className="typebox">
                          <input type="text" lang={L} autoFocus value={typeBox.value} data-testid="answer-input"
                            placeholder="Type the answer (or fix what was heard)"
                            onChange={(e) => setTypeBox({ ...typeBox, value: e.target.value })}
                            onKeyDown={(e) => { if (e.key === 'Enter' && typeBox.value.trim()) typeBox.resolve({ text: typeBox.value.trim(), conf: null }) }} />
                          <button className="btn primary" disabled={!typeBox.value.trim()} onClick={() => typeBox.resolve({ text: typeBox.value.trim(), conf: null })} data-testid="answer-use">Use this answer</button>
                          <button className="btn" onClick={listenAgain} disabled={qStatus === 'listening'} data-testid="answer-listen">🎙 Listen again</button>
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
                    <span className={`pill ${rbStatus}`}>{rbStatus === 'speaking' ? '🔊 Reading' : rbStatus === 'listening' ? '🎙 Listening for yes / no' : ''}</span>
                  </div>
                  <p className="say" lang={L}>{msg('intro_readback')}</p>
                  <ul className="rblines" lang={L}>
                    {readback.lines.map((ln) => (
                      <li key={ln.key}><span className="k">{ln.label}</span><span className="v">{ln.spoken}</span></li>
                    ))}
                  </ul>
                  <p className="say big" lang={L}>{msg('is_correct')}</p>
                  {rbStatus === 'listening' && heard && <div className="interim" lang={L}>{heard}…</div>}
                  {repeatMsg && rbStatus !== 'listening' && <div className="repeat" lang={L}>{repeatMsg}</div>}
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
