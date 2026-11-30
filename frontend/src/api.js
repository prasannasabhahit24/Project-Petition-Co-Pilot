// Thin fetch wrapper. All calls go to /api (nginx proxy in Docker, Vite proxy in dev).
// timeoutMs (optional): give up after this long with err.code = 'TIMEOUT' (a stalled server must not leave the
// co-pilot waiting for ever, e.g. in "Checking the language").
export async function api(path, body, method, { timeoutMs } = {}) {
  const ctl = timeoutMs && typeof AbortController !== 'undefined' ? new AbortController() : null
  const timer = ctl ? setTimeout(() => ctl.abort(), timeoutMs) : null
  const opts = body === undefined ? (method ? { method } : {}) : {
    method: method || 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
  if (ctl) opts.signal = ctl.signal
  let res
  try {
    res = await fetch('/api' + path, opts)
  } catch (e) {
    if (ctl && ctl.signal.aborted) {
      const err = new Error('The server did not answer in time')
      err.code = 'TIMEOUT'
      throw err
    }
    throw e
  } finally {
    if (timer) clearTimeout(timer)
  }
  if (!res.ok) {
    let detail = null
    try { detail = (await res.json()).detail } catch { /* not json */ }
    const err = new Error((detail && detail.message) || `Request failed (${res.status})`)
    err.code = detail && detail.code
    err.detail = detail
    throw err
  }
  return res
}

export const getJSON = async (path, body, method, opts) => (await api(path, body, method, opts)).json()
