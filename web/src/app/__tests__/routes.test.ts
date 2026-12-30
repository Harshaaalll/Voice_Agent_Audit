// The URL resolver: over 1,000 distinct, seeded addresses. Every case is built from a page we picked first, so the
// expected answer is known before the resolver runs and never comes from it.
import { describe, expect, it } from 'vitest'
import { ROUTES, matchPath, resolveUrl, titleFor, withoutTour, type Resolved, type Route } from '../routes'
import { createRng, pick } from '../../engine'

/** Typed by hand on purpose: the test must not read its answers from the table it checks. */
const PAGES: [route: Route, path: string][] = [
  ['landing', '/'],
  ['how', '/how-it-works'],
  ['callers', '/callers'],
  ['rules', '/rules'],
  ['checklist', '/checklist'],
  ['studio', '/test-studio'],
  ['bot', '/bot-studio'],
  ['monitor', '/monitor'],
  ['connect', '/connect'],
]
const PATHS = PAGES.map(([, p]) => p)
const DEEP = PAGES.filter(([r]) => r !== 'landing')

interface Case {
  family: string
  url: [pathname: string, search: string, hash: string]
  route: Route
  tour?: boolean
}

const rng = createRng(20261228)
const int = (n: number) => Math.floor(rng() * n)
const LETTERS = 'abcdefghijklmnopqrstuvwxyz'
const word = (n = 3 + int(8)) => Array.from({ length: n }, () => LETTERS[int(26)]!).join('')
/** Percent-encode some of the characters after the first slash (at least one). */
const encodeSome = (path: string) => {
  const must = 1 + int(path.length - 1)
  return [...path]
    .map((c, i) => {
      if (i !== must && (i === 0 || rng() < 0.7)) return c
      const hex = c.charCodeAt(0).toString(16)
      return `%${rng() < 0.5 ? hex.toUpperCase() : hex}`
    })
    .join('')
}
const flipCase = (path: string) => {
  const at = 1 + int(path.length - 1)
  return [...path].map((c, i) => (i === at || rng() < 0.3 ? c.toUpperCase() : c)).join('')
}
/** A harmless query. Its names and values can never spell "tour=1". */
const query = () => '?' + Array.from({ length: 1 + int(3) }, () => `${pick(rng, ['utm_source', 'ref', 'x', 'q', 'tours', 'tourist'])}=${word()}${int(99)}`).join('&')

function build(): Case[] {
  const out: Case[] = []
  const add = (family: string, n: number, make: () => Omit<Case, 'family'>) => {
    const seen = new Set<string>()
    for (let tries = 0; seen.size < n && tries < n * 200; tries++) {
      const c = make()
      const key = JSON.stringify(c.url)
      if (seen.has(key)) continue
      seen.add(key)
      out.push({ family, ...c })
    }
  }
  const page = () => pick(rng, PAGES)
  const deep = () => pick(rng, DEEP)
  const u = (p: string, s = '', h = ''): Case['url'] => [p, s, h]

  for (const [route, p] of PAGES) out.push({ family: 'valid path', url: u(p), route })
  for (const [route, p] of DEEP) out.push({ family: 'trailing slash or index.html', url: u(`${p}/`), route })
  for (const [route, p] of PAGES) out.push({ family: 'trailing slash or index.html', url: u(`${p === '/' ? '' : p}/index.html`), route })
  for (const [, p] of DEEP)
    for (const bad of [`/${p}`, `${p}//`, `/${p}/`, `${p}/index.html/`, `${p}/index`, `${p}.html`, `${p}/index.htm`])
      out.push({ family: 'wrong slashes or suffix', url: u(bad), route: 'notfound' })
  add('wrong case', 120, () => ({ url: u(flipCase(deep()[1])), route: 'notfound' }))
  add('percent-encoded', 150, () => {
    const [route, p] = deep()
    return { url: u(encodeSome(p)), route }
  })
  add('query kept out of it', 150, () => {
    const [route, p] = page()
    return { url: u(p, query()), route }
  })
  add('unknown path', 120, () => ({ url: u(pick(rng, [`/${word()}-${int(999)}`, `${deep()[1]}/${word()}`, `/${word()}${deep()[1]}`, `${deep()[1]}${word()}`])), route: 'notfound' }))

  // old links
  const OLD: [Route, string][] = [
    ['landing', '#/'],
    ['studio', '#/studio'],
    ['bot', '#/bot'],
    ['monitor', '#/monitor'],
    ['how', '#how'],
    ['studio', '#/studio/'],
    ['bot', '#/bot/'],
    ['monitor', '#/monitor/'],
  ]
  for (const [route, h] of OLD) out.push({ family: 'old hash link', url: u('/', '', h), route })
  add('old hash link', 100, () => {
    const [route, h] = pick(rng, OLD)
    return rng() < 0.5 || h === '#how' ? { url: u('/', query(), h), route } : { url: u('/', '', h + query()), route }
  })
  add('unknown hash route', 80, () => ({ url: u('/', pick(rng, ['', query(), '?tour=1']), `#/${pick(rng, [word() + int(99), `studio/${word()}`, 'STUDIO', 'how', 'rules', 'Bot', 'constructor', '__proto__', 'toString'])}${pick(rng, ['', '?tour=1', query()])}`), route: 'notfound' }))
  for (const h of ['#main', '#', '#limits-title', '#main?x=1']) out.push({ family: 'in-page anchor', url: u('/', '', h), route: 'landing' })
  add('in-page anchor', 60, () => ({ url: u('/', pick(rng, ['', query()]), `#x${word()}`), route: 'landing' }))
  add('hash away from home', 100, () => {
    const [route, p] = deep()
    return { url: u(p, pick(rng, ['', query()]), pick(rng, ['#/studio', '#/bot', '#/monitor', '#/', '#how', '#main', '#/studio?tour=1', `#/${word()}`])), route }
  })

  // the guided tour runs in the Test Studio, whatever page asked for it
  for (const s of ['?tour=1', '?tour=1&x=2', '?x=2&tour=1', '?a=b&tour=1&c=d']) {
    for (const p of PATHS) out.push({ family: 'tour', url: u(p, s), route: 'studio', tour: true })
    for (const h of ['#/', '#/studio', '#/bot', '#/monitor', '#how', '#main']) out.push({ family: 'tour', url: u('/', s, h), route: 'studio', tour: true })
  }
  for (const h of ['#/', '#/studio', '#/studio/', '#/bot', '#/monitor'])
    for (const q of ['?tour=1', '?x=2&tour=1', '?tour=1&x=2']) out.push({ family: 'tour', url: u('/', '', h + q), route: 'studio', tour: true })
  for (const s of ['?tour=0', '?tour=11', '?tour=', '?tour', '?TOUR=1', '?detour=1', '?tour=1x', '?x=tour=1', '?tour%3D1'])
    for (const [route, p] of PAGES) out.push({ family: 'not quite the tour', url: u(p, s), route })

  // hostile
  const HOSTILE = [
    '//evil.com', '//evil.com/rules', '///', '//', '/\\evil.com', '\\\\evil.com', '/..', '/../', '/../../etc/passwd', '/rules/..', '/rules/../monitor', '/./rules', '/rules/.',
    '/%00', '/rules%00', '/%', '/%2', '/%zz', '/rules%', '/%E0%A4%A', '/%c0%ae%c0%ae/', '/%2frules', '/rules%2f', '/rules%2Findex.html', '/%5crules', '/%2e%2e', '/%2e%2e/rules', '/%252e%252e',
    '/%2572ules', 'javascript:alert(1)', '/javascript:alert(1)', 'https://evil.com/rules', 'rules', '', ' ', '/ rules', '/rules ', '/rules%20', '/rules;x=1', '/<script>', '/"><img src=x>', '/__proto__', '/constructor',
    '/rules\n', '/rules\t', '/rules\0', '/rules#x', '/rules?x', '/\u202erules', '/rulеs', '/ｒules', '/💥', '/' + 'a'.repeat(100_000), '/'.repeat(5000), '/' + '%41'.repeat(5000), '/assets', '/assets/', '/index.htm', '/404', '/privacy',
  ]
  for (const p of HOSTILE) out.push({ family: 'hostile', url: u(p), route: 'notfound' })
  add('hostile', 150, () => ({
    url: u(`${deep()[1]}${pick(rng, ['%00', '%', '%2f..', '%5c', '/..%2f', '%0a', '//evil.com', '/../', '\\', '%ff', ';'])}${word()}`),
    route: 'notfound',
  }))
  return out
}

const CASES = build()
const at = (c: Case) => resolveUrl(...c.url)

describe('URL resolver, seeded cases', () => {
  it('there are at least 1,000 and all are distinct', () => {
    expect(new Set(CASES.map((c) => JSON.stringify(c.url))).size).toBe(CASES.length)
    expect(CASES.length).toBeGreaterThanOrEqual(1000)
  })

  const families = [...new Set(CASES.map((c) => c.family))]
  it.each(families)('%s', (family) => {
    const wrong = CASES.filter((c) => c.family === family)
      .map((c) => ({ url: c.url.map((s) => s.slice(0, 60)), want: { route: c.route, tour: !!c.tour }, got: at(c) }))
      .filter(({ want, got }) => got.route !== want.route || got.tour !== want.tour)
    expect(wrong).toEqual([])
  })

  it('only ever answers with a path from the table, or not found', () => {
    for (const c of CASES) {
      const r = at(c)
      if (r.route === 'notfound') expect(r).toEqual({ route: 'notfound', path: null, tour: false, replace: false })
      else expect(PAGES).toContainEqual([r.route, r.path])
    }
  })

  it('is idempotent: the address it gives back leads to the same page and needs no further change', () => {
    for (const c of CASES) {
      const r: Resolved = at(c)
      if (!r.path) continue
      expect(resolveUrl(r.path, r.tour ? '?tour=1' : '')).toEqual({ ...r, replace: false })
    }
  })

  it('old addresses are replaced, current ones are left alone', () => {
    expect(resolveUrl('/', '', '#/studio').replace).toBe(true)
    expect(resolveUrl('/', '', '#/').replace).toBe(true)
    expect(resolveUrl('/', '?tour=1').replace).toBe(true)
    for (const p of PATHS) expect(resolveUrl(p, '?x=1', '#main').replace, p).toBe(false)
    expect(resolveUrl('/rules', '', '#/studio').replace).toBe(false)
  })
})

describe('the page table', () => {
  it('holds exactly the nine pages, each with its own words', () => {
    expect(ROUTES.map((r) => [r.id, r.path])).toEqual(PAGES)
    for (const key of ['path', 'id', 'label', 'short', 'title', 'description'] as const) expect(new Set(ROUTES.map((r) => r[key])).size, key).toBe(9)
    for (const r of ROUTES) expect(titleFor(r.id)).toBe(r.title)
  })
  it('matchPath is the same mapping the build and preview server use', () => {
    for (const [route, p] of PAGES) expect(matchPath(p)).toBe(route)
    expect(matchPath('/privacy.html')).toBeNull()
  })
  it('withoutTour removes only tour=1', () => {
    expect(withoutTour('?tour=1')).toBe('')
    expect(withoutTour('?a=1&tour=1&b=2')).toBe('?a=1&b=2')
    expect(withoutTour('?detour=1')).toBe('?detour=1')
    expect(withoutTour('')).toBe('')
  })
})
