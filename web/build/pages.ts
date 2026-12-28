// One HTML file per page, made from index.html at build time (used by vite.config.ts). Pure string code.
import { ROUTES, type PageRoute } from '../src/app/routes.ts'

export const SITE = 'https://voice-agent-audit-y1g9.vercel.app'

const urlOf = (r: PageRoute) => SITE + r.path

const escapeHtml = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

/** What changes from page to page. Each pattern has the text before and after the value as groups 1 and 2. */
const TAGS: { name: string; pattern: RegExp; value: (r: PageRoute) => string }[] = [
  { name: 'title', pattern: /(<title>)[^<]*(<\/title>)/g, value: (r) => r.title },
  { name: 'canonical', pattern: /(<link rel="canonical" href=")[^"]*(")/g, value: urlOf },
  { name: 'description', pattern: /(<meta name="description" content=")[^"]*(")/g, value: (r) => r.description },
  { name: 'og:title', pattern: /(<meta property="og:title" content=")[^"]*(")/g, value: (r) => r.title },
  { name: 'og:description', pattern: /(<meta property="og:description" content=")[^"]*(")/g, value: (r) => r.description },
  { name: 'og:url', pattern: /(<meta property="og:url" content=")[^"]*(")/g, value: urlOf },
  { name: 'twitter:title', pattern: /(<meta name="twitter:title" content=")[^"]*(")/g, value: (r) => r.title },
  { name: 'twitter:description', pattern: /(<meta name="twitter:description" content=")[^"]*(")/g, value: (r) => r.description },
]

/** index.html with this page's own tags. Throws (and so fails the build) unless every tag is there exactly once. */
export function renderPage(html: string, route: PageRoute): string {
  let out = html
  for (const t of TAGS) {
    let n = 0
    out = out.replace(t.pattern, (_, before: string, after: string) => {
      n++
      return before + escapeHtml(t.value(route)) + after
    })
    if (n !== 1) throw new Error(`${route.path}: expected exactly one ${t.name} tag in index.html, found ${n}`)
  }
  if (route.hidden) {
    const robots = '<meta name="robots" content="noindex" />'
    if (out.split('</title>').length !== 2) throw new Error(`${route.path}: no place for the noindex tag in index.html`)
    out = out.replace('</title>', () => `</title>\n    ${robots}`)
  }
  return out
}

/** Where a page's file goes: "index.html", "rules/index.html". */
export function fileFor(route: PageRoute): string {
  return route.path === '/' ? 'index.html' : `${route.path.slice(1)}/index.html`
}

export function sitemap(): string {
  const locs = [...ROUTES.map(urlOf), `${SITE}/privacy.html`]
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...locs.map((l) => `  <url><loc>${l}</loc></url>`),
    '</urlset>',
    '',
  ].join('\n')
}
