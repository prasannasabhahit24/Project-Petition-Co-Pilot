// "Install app" (PWA) support: the browser's own install prompt where it offers one, plain instructions where it
// does not, and detection of the installed app. No separate Android app: the installed app is this website.
//
// initInstall() must run before React renders: Chrome fires `beforeinstallprompt` early, often only once per load.

let deferred = null // Chrome's saved install prompt (usable once)
let installedNow = false // `appinstalled` fired in this page
let relatedInstalled = false // getInstalledRelatedApps() says the app is installed on this device
const listeners = new Set()
let snapshot = null
const emit = () => { snapshot = null; listeners.forEach((l) => l()) }

const w = () => (typeof window !== 'undefined' ? window : null)

/** Running as the installed app (its own window, no browser address bar)? */
export function isStandalone() {
  const win = w()
  if (!win) return false
  const mq = (q) => !!(win.matchMedia && win.matchMedia(q).matches)
  return mq('(display-mode: standalone)') || mq('(display-mode: fullscreen)') || mq('(display-mode: minimal-ui)')
    || win.navigator.standalone === true // iOS Safari
}

/** 'android' | 'ios' | 'desktop': only to choose which manual instructions to show. */
export function platform(ua = (w() && w().navigator.userAgent) || '') {
  if (/Android/i.test(ua)) return 'android'
  if (/iPhone|iPad|iPod/i.test(ua)) return 'ios'
  return 'desktop'
}

export function initInstall() {
  const win = w()
  if (!win || initInstall.done) return
  initInstall.done = true
  win.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault() // no automatic mini-infobar: the "Install app" button offers it when the writer wants
    deferred = e
    emit()
  })
  win.addEventListener('appinstalled', () => { // the browser confirms the installation (the only success signal)
    deferred = null
    installedNow = true
    emit()
  })
  if (win.matchMedia) {
    const mq = win.matchMedia('(display-mode: standalone)')
    if (mq.addEventListener) mq.addEventListener('change', emit)
  }
  // Android Chrome: is this site's app already installed? (manifest related_applications, platform "webapp")
  const nav = win.navigator
  if (nav.getInstalledRelatedApps) {
    nav.getInstalledRelatedApps().then((apps) => { if (apps && apps.length) { relatedInstalled = true; emit() } }).catch(() => {})
  }
}

/** Current state, for the button. Same object until something changes (React useSyncExternalStore). */
export function getInstallState() {
  if (!snapshot) {
    const win = w()
    snapshot = {
      standalone: isStandalone(),
      canPrompt: !!deferred,
      installed: installedNow || relatedInstalled,
      justInstalled: installedNow,
      platform: platform(),
      secure: !!(win && win.isSecureContext),
    }
  }
  return snapshot
}

export function subscribeInstall(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

/** Show the browser's install prompt. Resolves 'accepted' | 'dismissed' | 'unavailable'.
 *  'accepted' only means the writer agreed: the app counts as installed when `appinstalled` fires. */
export async function promptInstall() {
  const e = deferred
  if (!e) return 'unavailable'
  deferred = null // a prompt can be shown only once; Chrome fires a new event later if it is offered again
  emit()
  try {
    await e.prompt()
    const choice = await e.userChoice
    return choice && choice.outcome === 'accepted' ? 'accepted' : 'dismissed'
  } catch {
    return 'unavailable'
  }
}

/** Register the service worker (production build only, secure origins only). onUpdate: a newer version took over
 *  while this page was open; it is used after a reload. */
export function registerServiceWorker({ onUpdate } = {}) {
  const win = w()
  if (!win || !('serviceWorker' in win.navigator) || !win.isSecureContext) return
  const sw = win.navigator.serviceWorker
  const hadController = !!sw.controller
  sw.addEventListener('controllerchange', () => { if (hadController && onUpdate) onUpdate() })
  const register = () => sw.register('/sw.js').then((reg) => {
    // look for a new version when the app comes back to the foreground (installed apps stay open for days)
    win.document.addEventListener('visibilitychange', () => {
      if (win.document.visibilityState === 'visible') reg.update().catch(() => {})
    })
  }).catch(() => { /* no service worker: the website works as before, it is just not installable */ })
  if (win.document.readyState === 'complete') register()
  else win.addEventListener('load', register)
}
