import { defineConfig } from 'vitest/config'
import type { Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { pageHeaders } from './build/headers.ts'
import { fileFor, renderPage, sitemap } from './build/pages.ts'
import { labelChats, type ChatFiles } from './build/labelChats.ts'
import { ALL_ROUTES, matchPath, pageOf } from './src/app/routes.ts'

// The repo has no @types/node (kept dependency-free), so the few node calls below are typed by hand.
type Fs = { existsSync(p: string): boolean; readFileSync(p: string): Uint8Array; readFileSync(p: string, encoding: 'utf8'): string }
const loadFs = (): Promise<Fs> => import('node:' + 'fs') as Promise<Fs>
type Req = { url?: string; method?: string }

const pathOnly = (url = '/') => url.split('?')[0]!
const isRead = (req: Req) => req.method === 'GET' || req.method === 'HEAD'

/** A file path inside dist for a URL path, or null when it is malformed or tries to leave the folder. */
function filePath(url: string): string | null {
  try {
    const p = decodeURIComponent(url)
    return /\.\.|\\|\0/.test(p) || !/\.\w+$/.test(p) ? null : p
  } catch {
    return null
  }
}

/**
 * The site's pages are real files, one per entry in src/app/routes.ts, plus sitemap.xml. Static hosting (Vercel) then
 * serves each address, and answers unknown ones with 404.html and status 404; there is no rewrite to the app.
 * `vite dev` and `vite preview` follow the same mapping, and `vite preview` sends the headers of vercel.json.
 */
function pages(): Plugin {
  return {
    name: 'vaa-pages',
    transformIndexHtml: {
      order: 'pre',
      handler: (html, ctx) => renderPage(html, pageOf(matchPath(pathOnly(ctx.originalUrl)) ?? 'landing')),
    },
    generateBundle: {
      order: 'post',
      handler(_options, bundle) {
        const home = bundle['index.html']
        if (home?.type !== 'asset' || typeof home.source !== 'string') throw new Error('index.html is missing from the build')
        const html = home.source
        for (const r of ALL_ROUTES.slice(1)) this.emitFile({ type: 'asset', fileName: fileFor(r), source: renderPage(html, r) })
        this.emitFile({ type: 'asset', fileName: 'sitemap.xml', source: sitemap() })
      },
    },
    configureServer(server) {
      server.middlewares.use((rawReq, res, next) => {
        const req = rawReq as unknown as Req
        const path = pathOnly(req.url)
        if (isRead(req) && path === '/sitemap.xml') {
          res.setHeader('Content-Type', 'application/xml')
          return res.end(sitemap())
        }
        if (isRead(req) && matchPath(path)) req.url = '/index.html'
        next()
      })
    },
    async configurePreviewServer(server) {
      const dist = `${server.config.root}/${server.config.build.outDir}`.replace(/\\/g, '/')
      const headers = pageHeaders((await loadFs()).readFileSync(`${server.config.root}/vercel.json`, 'utf8'))
      server.middlewares.use((_req, res, next) => {
        for (const [name, value] of Object.entries(headers)) res.setHeader(name, value)
        next()
      })
      server.middlewares.use((rawReq, res, next) => {
        const req = rawReq as unknown as Req
        if (!isRead(req)) return next()
        const path = pathOnly(req.url)
        const page = matchPath(path)
        if (page) {
          req.url = `/${fileFor(pageOf(page))}`
          return next()
        }
        void loadFs().then((fs) => {
          const file = filePath(path)
          if (file && fs.existsSync(dist + file)) return next()
          res.statusCode = 404
          res.setHeader('Content-Type', 'text/html; charset=utf-8')
          res.end(req.method === 'HEAD' ? undefined : fs.readFileSync(`${dist}/404.html`))
        }, next)
      })
    },
  }
}

/** `chats` is only given by tests, to build with made-up chats. The real build has no switch for it. */
export const siteConfig = (chats?: ChatFiles) => defineConfig({
  plugins: [react(), pages(), labelChats(chats)],
  // Unknown paths are real 404s (as on Vercel): no fallback to index.html.
  appType: 'mpa',
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
})

export default siteConfig()
