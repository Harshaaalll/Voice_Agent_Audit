// Static production files: SEO tags, robots/sitemap, privacy page claims, 404 page.
import { describe, expect, it } from 'vitest'
import { sitemap } from '../../build/pages'

const files = import.meta.glob(['../../index.html', '../../public/*.{html,txt,xml,svg}'], { query: '?raw', import: 'default', eager: true }) as Record<
  string,
  string
>
const file = (name: string): string => {
  const k = Object.keys(files).find((f) => f.endsWith('/' + name))
  if (!k) throw new Error(`missing ${name}`)
  return files[k]!
}
const SITE = 'https://voice-agent-audit-y1g9.vercel.app'
const meta = (html: string, attr: 'name' | 'property', key: string) => new RegExp(`<meta ${attr}="${key}" content="([^"]+)"`).exec(html)?.[1]

describe('index.html SEO', () => {
  const html = file('index.html')
  it('has canonical, Open Graph and Twitter tags with absolute URLs', () => {
    expect(html).toContain(`<link rel="canonical" href="${SITE}/" />`)
    for (const k of ['og:title', 'og:description', 'og:type', 'og:url', 'og:image']) expect(meta(html, 'property', k), k).toBeTruthy()
    expect(meta(html, 'property', 'og:image')).toBe(`${SITE}/og-image.png`)
    expect(meta(html, 'property', 'og:url')).toBe(`${SITE}/`)
    expect(meta(html, 'name', 'twitter:card')).toBe('summary_large_image')
    expect(html).toContain('href="/favicon.svg"')
  })
  it('JSON-LD parses, says free, and has no ratings or reviews', () => {
    const m = /<script type="application\/ld\+json">([\s\S]*?)<\/script>/.exec(html)
    expect(m).toBeTruthy()
    const ld = JSON.parse(m![1]!) as Record<string, unknown>
    expect(ld['@type']).toBe('WebApplication')
    expect(ld.isAccessibleForFree).toBe(true)
    expect((ld.offers as { price: string }).price).toBe('0')
    expect(JSON.stringify(ld)).not.toMatch(/aggregateRating|review|ratingValue/i)
  })
})

describe('robots.txt and sitemap.xml', () => {
  it('robots allows all and points to the sitemap', () => {
    const r = file('robots.txt')
    expect(r).toMatch(/User-agent: \*\s+Allow: \//)
    expect(r).toContain(`Sitemap: ${SITE}/sitemap.xml`)
  })
  it('sitemap lists only real, crawlable pages (no hash routes)', () => {
    const locs = [...sitemap().matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1])
    const pages = ['/', '/how-it-works', '/callers', '/rules', '/checklist', '/test-studio', '/bot-studio', '/monitor', '/connect', '/privacy.html']
    expect(locs).toEqual(pages.map((p) => SITE + p))
    expect(locs.some((l) => l!.includes('#'))).toBe(false)
  })
})

describe('privacy.html matches the code', () => {
  const p = file('privacy.html')
  const sources = import.meta.glob(['../**/*.ts', '../**/*.tsx', '!../**/*.test.ts', '!../**/__tests__/**'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
  const all = Object.values(sources).join('\n')
  it('localStorage is used in one place only, with the three preferences the page lists', () => {
    const writers = Object.entries(sources).filter(([, s]) => /\.setItem\(|sessionStorage\.|indexedDB|caches\.open/.test(s)).map(([f]) => f)
    expect(writers.length).toBe(1)
    expect(writers[0]).toMatch(/\/app\/prefs\.ts$/)
    const keys = /const KEYS = \{([^}]+)\}/.exec(sources[Object.keys(sources).find((f) => f.endsWith('/app/prefs.ts'))!]!)![1]!
    expect(keys.match(/'vaa\.\w+'/g)).toEqual(["'vaa.theme'", "'vaa.tourDone'", "'vaa.reduceMotion'"])
    expect(p).toMatch(/three small preferences/)
    for (const what of ['theme', 'guided tour', 'reduce-motion']) expect(p).toContain(what)
  })
  it('names the other two things that are kept: the checklist answers and the labels', () => {
    const keepers = Object.entries(sources).filter(([f, s]) => /\bkeep\b[^\n]*from '.*\/app\/prefs'/.test(s) && !f.endsWith('/app/prefs.ts')).map(([f]) => f.split('/').slice(-2).join('/'))
    expect(keepers.sort()).toEqual(['checklist/store.ts', 'label/store.ts'])
    expect(p).toContain('Your answers on the Go-live checklist')
    expect(p).toContain('labelling made-up calls')
  })
  it('no cookies, no analytics, and the only network call is Google Gemini', () => {
    expect(all).not.toMatch(/document\.cookie|sendBeacon|XMLHttpRequest|gtag\(|google-analytics|plausible|posthog|sentry/i)
    // Every absolute URL in the app source. Only Google's Gemini API is ever called (gemini.ts is the only fetch);
    // github.com and the portfolio are plain links; localhost is only text, in the command on the Connect page.
    const hosts = new Set([...all.matchAll(/https?:\/\/([a-z0-9.-]+)/gi)].map((m) => m[1]!.toLowerCase()))
    expect(hosts.size).toBeGreaterThan(0)
    expect([...hosts].sort()).toEqual(['generativelanguage.googleapis.com', 'github.com', 'harshal-portfolio-umber.vercel.app', 'localhost'])
    const fetchers = Object.entries(sources).filter(([, src]) => /\bfetch\s*\(|fetchImpl\s*\?\?\s*globalThis\.fetch/.test(src)).map(([f]) => f)
    expect(fetchers.length).toBe(1)
    expect(fetchers[0]).toMatch(/\/engine\/gemini\.ts$/)
    expect(p).toMatch(/No cookies, no analytics/)
    expect(p).toMatch(/Google's Gemini/)
  })
  it('names all three cases where the key and data go to Gemini, including Monitor judges', () => {
    expect(p).toContain('three cases')
    expect(p).toContain('Testing the key')
    expect(p).toContain('Test Studio with a key')
    expect(p).toContain('Use my Gemini key for the judges')
    const monitor = Object.entries(sources).find(([f]) => f.endsWith('/monitor/audit.ts'))![1]
    const max = /MAX_GEMINI_CALLS = (\d+)/.exec(monitor)![1]
    expect(p).toContain(`up to ${max} of your imported call logs`)
    expect(p).not.toMatch(/do not paste real customer data/i)
  })
  it('states the terms: as is, MIT, not advice; contact via GitHub', () => {
    for (const s of ['as is', 'MIT licence', 'legal, compliance or financial advice', 'Vercel', '/issues']) expect(p).toContain(s)
  })
})

describe('404.html', () => {
  it('is a styled page that links home and is not indexed', () => {
    const h = file('404.html')
    expect(h).toContain('Page not found')
    expect(h).toContain('href="/"')
    expect(h).toContain('<meta name="robots" content="noindex" />')
  })
})
