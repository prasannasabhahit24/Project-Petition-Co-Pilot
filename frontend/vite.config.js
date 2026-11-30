import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

/** Fills public/sw.js (copied to dist/) with this build's app-shell file list and a version derived from it.
 *  Any change to the app changes the hashed file names, so the version changes and installed apps update. */
function serviceWorkerShell() {
  let outDir = 'dist'
  return {
    name: 'petition-sw-shell',
    apply: 'build',
    configResolved(c) { outDir = c.build.outDir },
    closeBundle() {
      const files = []
      const walk = (d) => readdirSync(d).forEach((n) => {
        const p = join(d, n)
        if (statSync(p).isDirectory()) walk(p)
        else files.push('/' + relative(outDir, p).split(sep).join('/'))
      })
      walk(outDir)
      // the app shell only: the page, its hashed JS / CSS, the manifest and the icons. Never the service worker itself.
      const shell = ['/', ...files.filter((f) => f.startsWith('/assets/') || f.startsWith('/icons/') || f === '/manifest.webmanifest').sort()]
      const hash = createHash('sha256')
      for (const f of ['/index.html', ...shell.slice(1)]) hash.update(f).update(readFileSync(join(outDir, f)))
      const version = hash.digest('hex').slice(0, 12)
      const swPath = join(outDir, 'sw.js')
      const sw = readFileSync(swPath, 'utf8')
      const out = sw.replace("const VERSION = 'dev'", `const VERSION = '${version}'`)
        .replace('const SHELL = []', `const SHELL = ${JSON.stringify(shell)}`)
      if (out === sw) throw new Error('sw.js placeholders not found')
      writeFileSync(swPath, out)
    },
  }
}

// Dev: `npm run dev` proxies /api to a locally running backend on :8000 (the service worker is not used in dev).
// Docker: nginx serves the build and proxies /api to the backend container (see nginx.conf).
export default defineConfig({
  plugins: [react(), serviceWorkerShell()],
  server: { port: 5173, proxy: { '/api': 'http://localhost:8000' } },
})
