import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api, getJSON } from './api'
import * as speech from './speech'
import { FieldCard, Stepper } from './components.jsx'

const today = () => new Date().toISOString().slice(0, 10)
const DRAFT_KEY = 'petition-copilot-draft'
const defaultSetup = {
  docType: 'name_mismatch', spoken: 'kn', docLang: 'kn',
  office: 'tahsildar', officeOther: '', place: '', consent: false,
}

export default function App() {
  const [cfg, setCfg] = useState(null)
  const [fatal, setFatal] = useState('')
  const [stage, setStage] = useState('setup') // setup | capture | readback | review
  const [setup, setSetup] = useState(defaultSetup)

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

  // read-back / review
  const [readback, setReadback] = useState(null)
  const [rbStatus, setRbStatus] = useState('')
  const [docFields, setDocFields] = useState({})
  const [docNotes, setDocNotes] = useState({})
  const [date, setDate] = useState(today())
  const [preview, setPreview] = useState('')
  const [reviewed, setReviewed] = useState(false)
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
      try { localStorage.setItem(DRAFT_KEY, JSON.stringify({ setup, fields, story })) } catch { /* private mode */ }
    }
  }, [stage, fields, story, setup])

  const spec = cfg && cfg.doc_types[setup.docType]
  const speechLang = cfg ? cfg.speech_lang[setup.spoken] : 'en-IN'
  const msg = (key) => (cfg ? cfg.messages[key][setup.spoken] : '')
  const required = spec ? spec.fields.filter((f) => f.required).map((f) => f.key) : []
  const missingNow = required.filter((k) => !(fields[k] && fields[k].value))
  const base = () => ({ doc_type: setup.docType, language: setup.spoken })

  const setF = (next) => { fieldsRef.current = next; setFields(next) }
  const noteVoice = (r) => {
    if (r && r.spoken === false && r.reason !== 'aborted') {
      setVoiceNote(`No ${cfg.langs[setup.spoken]} voice is available in this browser, so prompts are shown as text only.`)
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

  // ------------------------------------------------------------------ extraction + dialogue
  const callExtract = (utterance, mode, focus, stt, sampleId) => getJSON('/extract', {
    ...base(), utterance, mode, focus_field: focus || null, fields: fieldsRef.current,
    stt_confidence: stt ?? null, sample_id: sampleId || null,
    asked_keys: askedRef.current, followups_done: followRef.current,
  })

  async function processStory(text, stt, sampleId) {
    if (!text.trim()) return
    cancelRun()
    setBusy('Reading what the citizen said…')
    setNotice('')
    try {
      const res = await callExtract(text, 'story', null, stt, sampleId)
      setF(res.fields)
      if (res.notice) setNotice(res.notice)
      setBusy('')
      await runDialogue(res)
    } catch (e) { aiError(e) } finally { setBusy('') }
  }

  async function askOne(q, token) {
    setHeard('')
    setRepeatMsg('')
    setQStatus('speaking')
    noteVoice(await speech.speak(q.text, speechLang))
    let lastText = ''
    if (speech.speechSupported) {
      for (let attempt = 0; attempt < 2; attempt++) {
        if (token !== runRef.current) return null
        setQStatus('listening')
        const r = await speech.listenOnce(speechLang, { onInterim: setHeard })
        if (token !== runRef.current) return null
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
          await speech.speak(msg('repeat'), speechLang)
        }
      }
    }
    setQStatus('typing')
    setRepeatMsg(speech.speechSupported ? msg('repeat') : '')
    return new Promise((resolve) => setTypeBox({ value: lastText, resolve }))
  }

  async function runDialogue(first) {
    const token = ++runRef.current
    let r = first
    while (token === runRef.current) {
      const q = r.next_question
      if (!q) break
      askedRef.current = [...askedRef.current, q.key]
      followRef.current += 1
      setFollowups(followRef.current)
      setQuestion(q)
      const ans = await askOne(q, token)
      if (token !== runRef.current) return
      setTypeBox(null)
      setBusy('Updating the fields…')
      try {
        r = ans
          ? await callExtract(ans.text, 'answer', q.key, ans.conf)
          : await getJSON('/refresh', { ...base(), fields: fieldsRef.current, asked_keys: askedRef.current, followups_done: followRef.current })
        setF(r.fields)
      } finally { setBusy('') }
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
    cancelRun()
    setNotice('')
    noteVoice(await speech.speak(msg('start_prompt'), speechLang))
    const c = speech.createContinuous(speechLang, {
      onText: (t, conf) => {
        setStory((s) => (s + ' ' + t).trim())
        if (conf != null) storyConf.current = storyConf.current == null ? conf : Math.min(storyConf.current, conf)
      },
      onInterim: setInterim,
      onError: (e) => {
        setMicOn(false)
        setNotice(e === 'not-allowed' ? 'The microphone is blocked. Allow it in the browser address bar.' : `Speech recognition stopped (${e}). You can type instead.`)
      },
      onEnd: () => { setMicOn(false); setInterim('') },
    })
    contRef.current = c
    setMicOn(true)
    c.start()
  }

  async function stopMicAndProcess() {
    if (contRef.current) contRef.current.stop()
    setMicOn(false)
    setInterim('')
    await new Promise((r) => setTimeout(r, 700)) // let the last final result arrive
    await processStory(storyRef.current, storyConf.current)
  }

  async function useSample() {
    const sid = `${setup.docType}:${setup.spoken}`
    const text = cfg.samples[sid]
    setStory(text)
    await processStory(text, null, sid)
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
      noteVoice(await speech.speak(rb.text, speechLang))
      if (token !== runRef.current) return
      if (!speech.speechSupported) { setRbStatus(''); return }
      await listenForConfirmation(token, 0)
    } catch (e) { setNotice(e.message); setRbStatus('') }
  }

  async function listenForConfirmation(token, tries) {
    setRbStatus('listening')
    setHeard('')
    const r = await speech.listenOnce(speechLang, { onInterim: setHeard })
    if (token !== runRef.current) return
    if (!r.text) {
      if (tries < 1 && r.error !== 'not-allowed') {
        setRepeatMsg(msg('repeat'))
        setRbStatus('speaking')
        await speech.speak(msg('repeat'), speechLang)
        return listenForConfirmation(token, tries + 1)
      }
      setRbStatus('')
      return
    }
    const verdict = speech.classify(r.text, cfg.yes_words[setup.spoken], cfg.no_words[setup.spoken])
    if (verdict === 'yes') return confirmAll()
    if (verdict === 'no') {
      setRbStatus('speaking')
      await speech.speak(msg('what_change'), speechLang)
      return listenForCorrection(token)
    }
    return applyCorrection(r.text, r.confidence)
  }

  async function listenForCorrection(token) {
    if (token !== runRef.current) return
    setRbStatus('listening')
    const r = await speech.listenOnce(speechLang, { onInterim: setHeard })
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

  async function confirmAll() {
    cancelRun()
    const f = {}
    for (const [k, v] of Object.entries(fieldsRef.current)) f[k] = v.value ? { ...v, status: 'CONFIRMED' } : v
    setF(f)
    setBusy('Preparing the document wording…')
    try {
      const fin = await getJSON('/finalize', { doc_type: setup.docType, spoken_language: setup.spoken, doc_language: setup.docLang, fields: f })
      setDocFields(fin.doc_fields)
      setDocNotes(fin.notes || {})
      setReviewed(false)
      setPdf(null)
      setStage('review')
      speech.speak(msg('thanks'), speechLang) // fire and forget
    } catch (e) { setNotice(e.message) } finally { setBusy('') }
  }

  // ------------------------------------------------------------------ review + PDF
  const docPayload = (approved) => ({
    doc_type: setup.docType, doc_language: setup.docLang, office: setup.office, office_other: setup.officeOther,
    place: setup.place, date, doc_fields: docFields,
    statuses: Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v.status])),
    citizen_confirmed: true, writer_approved: approved,
  })

  useEffect(() => {
    if (stage !== 'review') return undefined
    const t = setTimeout(() => {
      getJSON('/preview', docPayload(false)).then((r) => setPreview(r.html)).catch(() => {})
    }, 350)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage, docFields, date, setup.place, setup.office, setup.officeOther, setup.docLang])

  async function generatePdf() {
    setBusy('Creating the PDF…')
    setNotice('')
    try {
      const res = await api('/pdf', docPayload(true))
      const blob = await res.blob()
      if (pdf) URL.revokeObjectURL(pdf.url)
      setPdf({ url: URL.createObjectURL(blob), id: res.headers.get('X-Document-Id') || 'document' })
    } catch (e) { setNotice(e.message) } finally { setBusy('') }
  }

  // ------------------------------------------------------------------ navigation
  function newCase() {
    cancelRun()
    if (contRef.current) contRef.current.stop()
    try { localStorage.removeItem(DRAFT_KEY) } catch { /* ignore */ }
    if (pdf) URL.revokeObjectURL(pdf.url)
    setFields({}); fieldsRef.current = {}
    setStory(''); storyConf.current = null; setInterim(''); setMicOn(false)
    askedRef.current = []; followRef.current = 0; setFollowups(0)
    setQuestion(null); setReadback(null); setDocFields({}); setDocNotes({}); setPreview(''); setPdf(null)
    setReviewed(false); setNotice(''); setVoiceNote(''); setDraft(null)
    setStage('setup')
  }

  function resumeDraft() {
    setSetup(draft.setup); setF(draft.fields); setStory(draft.story || ''); setDraft(null); setStage('capture')
  }

  // ------------------------------------------------------------------ render
  if (fatal) return <div className="center"><div className="card"><h2>Cannot reach the server</h2><p>{fatal}</p><p className="hint">Is the backend container running? Try <code>docker compose up</code>.</p></div></div>
  if (!cfg) return <div className="center">Loading…</div>

  const demo = cfg.mode === 'demo'
  const fieldList = spec.fields

  return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="logo" aria-hidden>🎙</span><div><b>Petition Co-Pilot</b><small>Voice-first drafting for petition writers</small></div></div>
        <Stepper stage={stage} />
        <span className={`mode ${demo ? 'demo' : 'live'}`} title={demo ? 'No OPENAI_API_KEY set' : 'OpenAI extraction active'}>
          {demo ? 'Demo mode · sample data' : `Live AI · ${cfg.model}`}
        </span>
      </header>
      {busy && <div className="busy" role="status"><span className="spin" />{busy}</div>}

      <main>
        {demo && stage !== 'setup' && (
          <div className="banner info">Demo mode: no <code>OPENAI_API_KEY</code> is set. Use a sample story or answer the questions one by one. Set a key for full free-speech extraction and translation.</div>
        )}
        {!speech.speechSupported && <div className="banner warn">Voice input needs Chrome or Edge. You can still type, paste text, or use the sample stories.</div>}
        {voiceNote && <div className="banner warn">{voiceNote}</div>}
        {notice && <div className="banner warn" role="alert">{notice}</div>}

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
            <p className="lead">The citizen explains the problem in their own language. The app drafts the document, asks for anything missing, reads it back, and prepares a print-ready PDF for the petition writer to approve.</p>

            <h3>1. What does the citizen need?</h3>
            <div className="doccards">
              {Object.entries(cfg.doc_types).map(([k, d]) => (
                <button key={k} className={`doccard ${setup.docType === k ? 'sel' : ''}`} onClick={() => setSetup({ ...setup, docType: k })} aria-pressed={setup.docType === k} data-testid={`doc-${k}`}>
                  <b>{d.title.en}</b>
                  <span lang={setup.spoken}>{d.title[setup.spoken]}</span>
                  <small>{d.summary.en}</small>
                </button>
              ))}
            </div>

            <div className="two">
              <div>
                <h3>2. Citizen speaks in</h3>
                <div className="chips">
                  {Object.entries(cfg.langs).map(([l, name]) => (
                    <button key={l} className={`chip ${setup.spoken === l ? 'sel' : ''}`} onClick={() => setSetup({ ...setup, spoken: l })} data-testid={`spoken-${l}`}>{name}</button>
                  ))}
                </div>
                <p className="hint">Kannada, Hindi and English can be mixed while speaking.</p>
              </div>
              <div>
                <h3>3. Document is written in</h3>
                <div className="chips">
                  {Object.entries(cfg.langs).map(([l, name]) => (
                    <button key={l} className={`chip ${setup.docLang === l ? 'sel' : ''}`} onClick={() => setSetup({ ...setup, docLang: l })} data-testid={`doclang-${l}`}>{name}</button>
                  ))}
                </div>
                <p className="hint">Names and descriptions are converted into this language.</p>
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
              <span lang={setup.spoken}>{cfg.messages.consent[setup.spoken]}</span>
            </label>
            <button className="btn primary big" disabled={!setup.consent} onClick={() => { setStage('capture'); setNotice('') }} data-testid="start">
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
                      <span className="tag" lang={setup.spoken}>{cfg.langs[setup.spoken]}</span>
                    </div>
                    <textarea className="story" lang={setup.spoken} rows={6} value={story} data-testid="story"
                      placeholder={micOn ? 'Listening… speak now' : 'Press the microphone and speak, or type / paste here. You can fix any word before the fields are filled.'}
                      onChange={(e) => setStory(e.target.value)} />
                    {interim && <div className="interim" lang={setup.spoken}>{interim}…</div>}
                    <div className="row">
                      <button className={`mic ${micOn ? 'on' : ''}`} onClick={micOn ? stopMicAndProcess : startMic} aria-pressed={micOn} data-testid="mic">
                        <span aria-hidden>{micOn ? '■' : '🎙'}</span>
                        <span>{micOn ? 'Stop and fill fields' : 'Speak'}</span>
                      </button>
                      <button className="btn" disabled={!story.trim() || !!busy} onClick={() => processStory(story, storyConf.current)} data-testid="fill">Fill fields from text</button>
                      <button className="btn ghost" onClick={useSample} disabled={!!busy} data-testid="sample">Try a sample story</button>
                    </div>
                  </div>

                  {question && (
                    <div className="card ask" data-testid="question">
                      <div className="chead">
                        <h2>Question {followups} of up to {cfg.rules.max_followups}</h2>
                        <span className={`pill ${qStatus}`}>{qStatus === 'speaking' ? '🔊 Asking' : qStatus === 'listening' ? '🎙 Listening' : qStatus === 'typing' ? '⌨ Type the answer' : ''}</span>
                      </div>
                      <div className="bigq" lang={setup.spoken}>{question.text}</div>
                      {repeatMsg && <div className="repeat" lang={setup.spoken}>{repeatMsg}</div>}
                      {qStatus === 'listening' && heard && <div className="interim" lang={setup.spoken}>{heard}…</div>}
                      {typeBox ? (
                        <div className="typebox">
                          <input type="text" lang={setup.spoken} autoFocus value={typeBox.value} data-testid="answer-input"
                            placeholder="Type the answer (or fix what was heard)"
                            onChange={(e) => setTypeBox({ ...typeBox, value: e.target.value })}
                            onKeyDown={(e) => { if (e.key === 'Enter' && typeBox.value.trim()) typeBox.resolve({ text: typeBox.value.trim(), conf: null }) }} />
                          <button className="btn primary" disabled={!typeBox.value.trim()} onClick={() => typeBox.resolve({ text: typeBox.value.trim(), conf: null })} data-testid="answer-use">Use this answer</button>
                          <button className="btn ghost" onClick={() => typeBox.resolve(null)}>Skip</button>
                        </div>
                      ) : (
                        <div className="row">
                          <button className="btn small ghost" onClick={() => { speech.stopListening(); setTypeBox({ value: '', resolve: () => {} }); }} data-testid="type-instead">Type instead</button>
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
                  <p className="say" lang={setup.spoken}>{msg('intro_readback')}</p>
                  <ul className="rblines" lang={setup.spoken}>
                    {readback.lines.map((ln) => (
                      <li key={ln.key}><span className="k">{ln.label}</span><span className="v">{ln.spoken}</span></li>
                    ))}
                  </ul>
                  <p className="say big" lang={setup.spoken}>{msg('is_correct')}</p>
                  {rbStatus === 'listening' && heard && <div className="interim" lang={setup.spoken}>{heard}…</div>}
                  {repeatMsg && rbStatus !== 'listening' && <div className="repeat" lang={setup.spoken}>{repeatMsg}</div>}
                  <div className="row">
                    <button className="btn primary big" disabled={missingNow.length > 0 || !!busy} onClick={confirmAll} data-testid="yes">✓ Yes, this is correct</button>
                    <button className="btn" onClick={() => { cancelRun(); const t = runRef.current; setHeard(''); listenForCorrection(t) }} data-testid="change">Something is wrong</button>
                    <button className="btn ghost" onClick={() => goReadback()} data-testid="reread">Read again</button>
                  </div>
                  {missingNow.length > 0 && <p className="msg err">Some required details are still empty. Fill them in the cards, then read again.</p>}
                  <p className="hint">The citizen can say “yes” / “no”, or say what to change, for example “change the address to…”.</p>
                </div>
              )}

              {stage === 'review' && (
                <div className="card" data-testid="review">
                  <div className="chead"><h2>Petition writer review</h2><span className="tag">{cfg.langs[setup.docLang]}</span></div>
                  <p className="hint">Check the wording. Every field can be edited. The citizen has confirmed the read-back; nothing prints until you approve.</p>
                  {docNotes._ && docNotes._.map((n, i) => <div className="msg note" key={i}>{n}</div>)}
                  {fieldList.filter((f) => f.required || docFields[f.key]).map((f) => (
                    <div className="rfield" key={f.key}>
                      <label>{f.label.en}</label>
                      {f.type === 'longtext' || f.type === 'address'
                        ? <textarea rows={2} lang={setup.docLang} value={docFields[f.key] || ''} data-testid={`doc-${f.key}`} onChange={(e) => setDocFields({ ...docFields, [f.key]: e.target.value })} />
                        : <input type="text" lang={setup.docLang} value={docFields[f.key] || ''} data-testid={`doc-${f.key}`} onChange={(e) => setDocFields({ ...docFields, [f.key]: e.target.value })} />}
                      {(docNotes[f.key] || []).map((n, i) => <div className="msg note" key={i}>{n}</div>)}
                    </div>
                  ))}
                  <div className="two">
                    <div className="rfield"><label>Place</label><input type="text" lang={setup.docLang} value={setup.place} onChange={(e) => setSetup({ ...setup, place: e.target.value })} /></div>
                    <div className="rfield"><label>Date</label><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></div>
                  </div>
                  <label className="consent">
                    <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} data-testid="approve" />
                    <span>I am the petition writer. I have reviewed this document and approve it for printing.</span>
                  </label>
                  <div className="row">
                    <button className="btn primary big" disabled={!reviewed || !!busy} onClick={generatePdf} data-testid="make-pdf">Generate PDF</button>
                    {pdf && <>
                      <a className="btn" href={pdf.url} download={`${pdf.id}.pdf`} data-testid="download">Download PDF</a>
                      <button className="btn" onClick={() => window.open(pdf.url, '_blank')} data-testid="print">Open to print</button>
                    </>}
                  </div>
                  {pdf && <p className="msg ok">Ready: document ID {pdf.id}. It is printed in the footer of the PDF.</p>}
                </div>
              )}
            </section>

            <section className="right">
              {stage !== 'review' ? (
                <div className="card">
                  <div className="chead">
                    <h2>Document fields</h2>
                    <small className="hint">{required.length - missingNow.length}/{required.length} required filled</small>
                  </div>
                  <div className="flist">
                    {fieldList.map((f) => (
                      <FieldCard key={f.key} spec={f} f={fields[f.key]} onChange={(v) => editField(f.key, v)} onBlur={refreshFields} />
                    ))}
                  </div>
                  {stage === 'capture' && (
                    <div className="row">
                      <button className="btn primary" disabled={missingNow.length > 0 || !!busy} onClick={() => goReadback()} data-testid="to-readback">Continue to read-back</button>
                      {missingNow.length > 0 && Object.keys(fields).length > 0 && !question && (
                        <button className="btn" onClick={askRemaining} data-testid="ask-remaining">Ask the remaining questions</button>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <div className="card previewcard">
                  <div className="chead"><h2>Document preview</h2><small className="hint">{cfg.doc_types[setup.docType].title.en}</small></div>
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
