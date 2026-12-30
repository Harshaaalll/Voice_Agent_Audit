// Tester's checks for the site's pages, written from the spec (R3-R5, C1-C7), not from the builder's code.
import { describe, expect, it } from 'vitest'
import { resolveUrl } from '../routes'
import { clickTarget } from '../navigation'
import { CALLERS, callerQuote } from '../../content/callers'
import { RULES } from '../../content/rules'
import { CHECK_THRESHOLDS, PERSONAS, SEED_SCENARIOS, defaultBotConfig, runSuite } from '../../engine'

// ---------- an independent resolver: split into segments, look the page up by name ----------
const NAMES = ['how-it-works', 'callers', 'rules', 'checklist', 'test-studio', 'bot-studio', 'monitor', 'connect']
const LEGACY = new Map([['', '/'], ['studio', '/test-studio'], ['bot', '/bot-studio'], ['monitor', '/monitor']])

function decodeStrict(s: string): string | null {
  // UTF-8 percent decoding by hand, so a shared decodeURIComponent mistake cannot hide
  const bytes: number[] = []
  for (let i = 0; i < s.length; i++) {
    if (s[i] !== '%') { bytes.push(...new TextEncoder().encode(s[i]!)); continue }
    const hex = s.slice(i + 1, i + 3)
    if (!/^[0-9a-f]{2}$/i.test(hex)) return null
    bytes.push(parseInt(hex, 16))
    i += 2
  }
  try {
    return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(new Uint8Array(bytes))
  } catch {
    return null
  }
}

function oracle(pathname: string, search: string, hash: string): { path: string | null; tour: boolean } {
  const none = { path: null, tour: false }
  const segs = pathname.split('/').map(decodeStrict)
  if (segs.some((s) => s === null || s.includes('/') || s.includes('\\')) || segs[0] !== '' || segs.length < 2) return none
  const rest = segs.slice(1) as string[]
  if (rest[rest.length - 1] === '' || (rest[rest.length - 1] === 'index.html' && rest.length <= 2)) rest.pop()
  if (rest.length > 1 || (rest.length === 1 && !NAMES.includes(rest[0]!))) return none
  let path = rest.length ? `/${rest[0]}` : '/'
  const asks = (q: string) => q.split('&').includes('tour=1')
  let tour = asks(search.slice(1))
  if (path === '/') {
    const cut = hash.indexOf('?')
    const h = cut < 0 ? hash : hash.slice(0, cut)
    if (h.startsWith('#/')) {
      const name = h.slice(2).replace(/\/$/, '')
      if (!LEGACY.has(name)) return none
      path = LEGACY.get(name)!
    } else if (h === '#how') path = '/how-it-works'
    if (cut >= 0 && asks(hash.slice(cut + 1).split('?')[0]!)) tour = true
  }
  return { path: tour ? '/test-studio' : path, tour }
}

/** mulberry32, own seed */
function rand(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const SEG = [...NAMES, ...NAMES, '', '.', '..', 'index.html', 'Rules', 'rules ', 'test_studio', 'studio', '%72ules', 'mon%69tor', 'callers%2F', '%2e%2e', '%', '%E0%A4', '%00', 'evil.com', 'connect\\', '%5Cconnect', '%EF%BB%BFrules', 'bot%2Dstudio', 'constructor', 'नियम']
const QS = ['', '', '?', '?tour=1', '?a=1&tour=1', '?tour=1&tour=1', '?tour=2', '?tour=1#', '?next=//evil.com', '?next=https://evil.com&tour=1', '?tour=10', '?=tour=1', '?tour=1;x', '?a=%&b=%zz']
const HASH = ['', '', '#', '#/', '#how', '#main', '#/studio', '#/bot', '#/monitor', '#/studio/', '#/studio//', '#//studio', '#/studio/x', '#/Studio', '#studio', '#how/', '#HOW', '#/how', '#/rules', '#/%73tudio', '#//evil.com', '#/hasOwnProperty', '#/monitor?tour=1', '#/?tour=1', '#how?tour=1', '#/bot?x=1&tour=1', '#/nope?tour=1', '#/studio?tour=11']

const CASES = (() => {
  const r = rand(0x51a7e)
  const any = <T,>(xs: readonly T[]) => xs[Math.floor(r() * xs.length)]!
  const seen = new Map<string, [string, string, string]>()
  while (seen.size < 2000) {
    const depth = any([0, 0, 1, 1, 1, 1, 2, 2, 3])
    const path = '/' + Array.from({ length: depth }, () => any(SEG)).join('/')
    const c: [string, string, string] = [path, any(QS), any(HASH)]
    seen.set(JSON.stringify(c), c)
  }
  return [...seen.values()]
})()

describe('resolver against an independent oracle', () => {
  it('2,000 distinct combined addresses agree', () => {
    const wrong = CASES.map((c) => ({ c, want: oracle(...c), got: resolveUrl(...c) })).filter(({ want, got }) => got.path !== want.path || got.tour !== want.tour)
    expect(wrong.slice(0, 10)).toEqual([])
    // the mix is not lopsided: every page and the not-found answer are all well represented
    const by = new Map<string | null, number>()
    for (const c of CASES) by.set(oracle(...c).path, (by.get(oracle(...c).path) ?? 0) + 1)
    expect(by.size).toBe(10)
    for (const [p, n] of by) expect(n, String(p)).toBeGreaterThanOrEqual(20)
  })
  it('a click never yields an address outside the table, whatever the href', () => {
    const plain = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, defaultPrevented: false }
    const allowed = new Set([...NAMES.map((n) => `/${n}`), '/'])
    for (const [p, s, h] of CASES) for (const base of ['https://site.test', 'https://evil.com', 'https://site.test:8443', 'blob:https://site.test']) {
      const to = clickTarget(plain, { href: base + p + s + h, target: '', download: false }, 'https://site.test')
      if (!to) continue
      expect(base).toBe('https://site.test')
      expect(allowed.has(to.path!)).toBe(true)
    }
  })
})

describe('content is true', () => {
  it('the rule texts carry the engine limits', () => {
    const { callingHoursStart: a, callingHoursEnd: b, latencyMs, latencyToolMs } = CHECK_THRESHOLDS
    const hh = (n: number) => `${String(n).padStart(2, '0')}:00`
    expect(RULES.calling_hours.plain).toContain(`${hh(a)} to ${hh(b)}`)
    expect(RULES.latency_budget.plain).toMatch(new RegExp(`\\b${latencyMs / 1000} seconds, or ${latencyToolMs / 1000} seconds\\b`))
  })

  it('every quote on the Callers page is a line that caller says in some simulated call', async () => {
    const run = await runSuite({ scenarios: SEED_SCENARIOS, personas: PERSONAS, botConfig: defaultBotConfig(), seed: 7, epochs: 2, judges: async () => [] })
    const never = PERSONAS.filter((p) => {
      const [stage, lang, i] = CALLERS[p.id].line
      const re = new RegExp(`^${p.lines[stage][lang][i]!.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\w+\}/g, '.+')}$`)
      return !run.conversations.some((c) => c.personaId === p.id && c.transcript.turns.some((t) => t.speaker === 'caller' && re.test(t.text)))
    })
    expect(never.map((p) => `${p.id}: ${callerQuote(p.id).text}`)).toEqual([])
  }, 30_000)
})
