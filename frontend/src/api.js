// Thin fetch wrapper. All calls go to /api (nginx proxy in Docker, Vite proxy in dev).
export async function api(path, body, method) {
  const res = await fetch('/api' + path, body === undefined ? (method ? { method } : {}) : {
    method: method || 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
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

export const getJSON = async (path, body, method) => (await api(path, body, method)).json()
