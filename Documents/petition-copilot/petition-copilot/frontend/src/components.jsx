import React from 'react'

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
