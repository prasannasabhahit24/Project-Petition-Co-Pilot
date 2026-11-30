import React, { useEffect, useState, useSyncExternalStore } from 'react'
import { getInstallState, isStandalone, platform, promptInstall, subscribeInstall } from './install'

export function StatusBadge({ f }) {
  if (!f || !f.value) return <span className="badge missing">Missing</span>
  if (f.issues && f.issues.length) return <span className="badge check">! Check</span>
  if (f.status === 'CONFIRMED') return <span className="badge ok">✓ Confirmed</span>
  if (f.low_confidence) return <span className="badge check">! Unsure</span>
  return <span className="badge warn">● To confirm</span>
}

function cardClass(f) {
  if (!f || !f.value) return 'is-missing'
  if (f.issues && f.issues.length) return 'is-check'
  if (f.status === 'CONFIRMED') return 'is-ok'
  return f.low_confidence ? 'is-check' : 'is-warn'
}

/** One extracted field. Colour + icon + word, never colour alone. */
export function FieldCard({ spec, f, onChange, onBlur, readOnly }) {
  const val = (f && f.value) || ''
  const long = spec.type === 'longtext' || spec.type === 'address'
  const common = {
    value: val,
    disabled: readOnly,
    onChange: (e) => onChange && onChange(e.target.value),
    onBlur: () => onBlur && onBlur(),
    'data-testid': `field-${spec.key}`,
  }
  return (
    <div className={`fcard ${cardClass(f)}`}>
      <div className="fhead">
        <label>{spec.label.en}{spec.required && <i title="required"> *</i>}</label>
        <StatusBadge f={f} />
      </div>
      {spec.type === 'choice' ? (
        <select {...common}>
          <option value="">Not stated</option>
          {(spec.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : long ? (
        <textarea rows={2} {...common} placeholder="Not stated yet" />
      ) : (
        <input type="text" {...common} placeholder="Not stated yet" />
      )}
      {f && f.source_quote && val && <div className="hint">Heard: “{f.source_quote}”</div>}
      {f && f.locked && <div className="hint">Edited by the petition writer</div>}
      {f && (f.issues || []).map((m, i) => <div className="msg err" key={'i' + i}>{m}</div>)}
      {f && (f.notes || []).map((m, i) => <div className="msg note" key={'n' + i}>{m}</div>)}
    </div>
  )
}

export function Stepper({ stage }) {
  const steps = [['setup', 'Setup'], ['capture', 'Speak'], ['readback', 'Confirm'], ['review', 'Review & print']]
  const idx = steps.findIndex((s) => s[0] === stage)
  return (
    <ol className="stepper" aria-label="Progress">
      {steps.map(([k, label], i) => (
        <li key={k} className={i < idx ? 'done' : i === idx ? 'now' : ''}>
          <span className="dot">{i < idx ? '✓' : i + 1}</span>
          <span className="lbl">{label}</span>
        </li>
      ))}
    </ol>
  )
}

const INSTALL_STEPS = {
  android: <>In Chrome, tap the <b>⋮</b> menu (top right), then <b>Install app</b> or <b>Add to Home screen</b>, and confirm.</>,
  ios: <>In Safari, tap <b>Share</b>, then <b>Add to Home Screen</b>.</>,
  desktop: <>In Chrome or Edge, use the install icon at the right end of the address bar, or the browser menu (<b>⋮</b> / <b>…</b>) → <b>Install Petition Co-Pilot</b> (in Chrome under <b>Cast, save and share</b>).</>,
}

/** "Install app": the browser's own install prompt where it offers one, otherwise short instructions.
 *  Hidden inside the installed app. Success is shown only when the browser confirms the installation. */
export function InstallButton() {
  const st = useSyncExternalStore(subscribeInstall, getInstallState, getInstallState)
  const [help, setHelp] = useState(false)
  const [pending, setPending] = useState(false) // accepted in the prompt, waiting for the browser to confirm
  useEffect(() => {
    if (!pending) return undefined
    const t = setTimeout(() => setPending(false), 30000) // never confirmed: offer the button again
    return () => clearTimeout(t)
  }, [pending])
  if (st.standalone) return null
  if (st.justInstalled) {
    return <span className="pill install-ok" role="status" data-testid="install-done">✓ Installed · open it from the home screen</span>
  }
  if (st.installed) {
    return <span className="pill install-ok" title="Open Petition Co-Pilot from the home screen or app drawer" data-testid="install-installed">✓ App installed</span>
  }
  if (pending) return <span className="pill" role="status" data-testid="install-pending">Installing…</span>
  const click = async () => {
    if (!st.canPrompt) { setHelp((h) => !h); return }
    const r = await promptInstall()
    if (r === 'accepted') setPending(true)
    else if (r === 'unavailable') setHelp(true) // dismissed: nothing to say, the button simply stays
  }
  return (
    <span className="install">
      <button type="button" className="btn small install-btn" onClick={click} aria-expanded={st.canPrompt ? undefined : help} data-testid="install-app">
        <span aria-hidden>⬇</span> Install app
      </button>
      {help && (
        <div className="install-help card" role="dialog" aria-label="How to install Petition Co-Pilot" data-testid="install-help">
          <div className="chead"><h2>Install Petition Co-Pilot</h2>
            <button type="button" className="btn small ghost" onClick={() => setHelp(false)} aria-label="Close">✕</button></div>
          {!st.secure ? (
            <p>Installing needs a secure address (<code>https://</code>). This page was opened over plain http, so the browser does not offer it. The website still works here as usual.</p>
          ) : (
            <>
              <p>{INSTALL_STEPS[st.platform]}</p>
              <p className="hint">If it is already installed, open Petition Co-Pilot from the home screen or app list. Some browsers cannot install apps; the website works the same in the browser.</p>
            </>
          )}
        </div>
      )}
    </span>
  )
}

/** How to allow the microphone again, for the browser in use. */
function micSettingsSteps() {
  const p = platform()
  if (p === 'android' && isStandalone()) {
    return <>Long-press the Petition Co-Pilot icon → <b>App info</b> → <b>Permissions</b> → <b>Microphone</b> → <b>Allow</b>. If it is not listed there: Chrome → <b>⋮</b> → <b>Settings</b> → <b>Site settings</b> → <b>Microphone</b> → allow this site. Then come back and press <b>Try again</b>.</>
  }
  if (p === 'android') {
    return <>In Chrome, tap <b>⋮</b> → <b>Settings</b> → <b>Site settings</b> → <b>Microphone</b>, and allow this site. Also check that Chrome itself may use the microphone (Android <b>Settings</b> → <b>Apps</b> → <b>Chrome</b> → <b>Permissions</b> → <b>Microphone</b>). Then press <b>Try again</b>.</>
  }
  if (p === 'ios') return <>Open <b>Settings</b> → <b>Safari</b> → <b>Microphone</b> and allow it, then press <b>Try again</b>.</>
  return <>Click the site icon at the left of the address bar (or the crossed-out microphone at its right) → <b>Microphone</b> → <b>Allow</b>, then press <b>Try again</b>. On Windows, also check <b>Settings</b> → <b>Privacy &amp; security</b> → <b>Microphone</b>.</>
}

/** Microphone permission: what is needed, the browser's own request, and what to do when it is not available.
 *  Typing always remains possible; nothing is recorded by this panel. */
export function MicPanel({ state, busy, onRequest, inCase }) {
  if (state === 'granted' || state === 'checking') {
    return inCase ? null : <p className="hint mic-ok" data-testid="mic-ok">{state === 'granted' ? '✓ Microphone allowed. Listening starts only when you press Start, and stops by itself.' : ''}</p>
  }
  const retry = (label) => (
    <button type="button" className="btn primary" onClick={onRequest} disabled={busy} data-testid="mic-request">{label}</button>
  )
  let title
  let body
  let action = retry('🎙 Try again')
  if ((state === 'prompt' || state === 'unknown') && inCase) {
    title = 'Microphone not enabled for this visit'
    body = <>To use voice in this petition, press the button and choose <b>Allow</b> in the browser’s request. Browsers can forget the permission between visits (for example after “Allow this time”). Nothing is recorded until you press <b>Start speaking</b>.</>
    action = retry('🎙 Enable microphone')
  } else if (state === 'prompt' || state === 'unknown') {
    title = 'Microphone needed for voice input'
    body = <>The citizen speaks and Petition Co-Pilot writes it down, so the browser needs permission to use the microphone. Press the button and choose <b>Allow</b> in the browser’s request. Nothing is recorded now: listening starts only when you press Start.</>
    action = retry('🎙 Enable microphone')
  } else if (state === 'dismissed') {
    title = 'Microphone not allowed yet'
    body = <>The browser’s request was closed without a choice. Press <b>Try again</b> and choose <b>Allow</b>.</>
  } else if (state === 'denied') {
    title = 'The microphone is blocked for this site'
    body = micSettingsSteps()
  } else if (state === 'no-device') {
    title = 'No microphone found'
    body = <>Connect a microphone, or switch it on in the system settings, then press <b>Try again</b>.</>
  } else if (state === 'busy') {
    title = 'The microphone is in use by another app'
    body = <>Close the other app using it (a call, a recorder or another tab), then press <b>Try again</b>.</>
  } else if (state === 'service') {
    title = 'Speech recognition is not allowed here'
    body = <>The microphone may be allowed, but this browser blocks its speech service for this site (a browser setting or policy). Use Chrome or Edge with default settings, then press <b>Try again</b>.</>
  } else if (state === 'insecure') {
    title = 'The microphone needs a secure address'
    body = <>Browsers allow the microphone only on <code>https://</code> (or on this computer as <code>localhost</code>). Open Petition Co-Pilot from its https address.</>
    action = null
  } else { // unsupported
    title = 'This browser cannot use the microphone'
    body = <>Use Chrome or Edge for voice input.</>
    action = null
  }
  return (
    <div className={`banner ${state === 'prompt' || state === 'unknown' ? 'info' : 'warn'} mic-panel`} role={state === 'prompt' || state === 'unknown' ? 'region' : 'alert'} aria-label="Microphone" data-testid={`mic-${state}`}>
      <div className="mic-text"><b>{title}</b><div>{body}</div>{state !== 'prompt' && state !== 'unknown' && <div className="hint">You can type instead; nothing entered is lost.</div>}</div>
      {action}
    </div>
  )
}
