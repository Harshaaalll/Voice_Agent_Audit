import { defineConfig } from 'vitest/config'
import type { Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// The repo has no @types/node (kept dependency-free), so the two fs calls below are typed by hand.
type Fs = { existsSync(p: string): boolean; readFileSync(p: string): Uint8Array }
const loadFs = (): Promise<Fs> => import('node:' + 'fs') as Promise<Fs>

/**
 * `vite preview` only: answer unknown paths with dist/404.html and status 404, the way Vercel serves a static
 * Vite build (no SPA rewrite). The app itself uses hash routes, so it never needs a server-side fallback.
 */
function preview404(): Plugin {
  return {
    name: 'vaa-preview-404',
    configurePreviewServer(server) {
      const dist = `${server.config.root}/${server.config.build.outDir}`.replace(/\\/g, '/')
      return () => {
        server.middlewares.use((rawReq, res, next) => {
          const req = rawReq as unknown as { url?: string; method?: string }
          if (req.method !== 'GET' && req.method !== 'HEAD') return next()
          const url = (req.url ?? '/').split('?')[0]!
          void loadFs().then((fs) => {
            const page = `${dist}/404.html`
            if (!fs.existsSync(page)) return next()
            if (url.endsWith('.html') && !url.includes('..') && fs.existsSync(dist + decodeURIComponent(url))) return next()
            res.statusCode = 404
            res.setHeader('Content-Type', 'text/html; charset=utf-8')
            res.end(req.method === 'HEAD' ? undefined : fs.readFileSync(page))
          }, next)
        })
      }
    },
  }
}

export default defineConfig({
  plugins: [react(), preview404()],
  // No SPA fallback: unknown paths are real 404s (as on Vercel). The app is one page with hash routing.
  appType: 'mpa',
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
})
