// The nine pages: the file the build writes for each, and what the pages say.
import { describe, expect, it } from 'vitest'
import { createElement as h, type ReactElement } from 'react'
import { renderToString } from 'react-dom/server'
import { SITE, fileFor, renderPage, sitemap } from '../../build/pages'
import { ROUTES, type PageId } from '../app/routes'
import { Label } from '../features/label/Label'
import { Footer, Header } from '../app/Header'
import { NotFound } from '../app/NotFound'
import { Landing } from '../features/landing/Landing'
import { HowItWorks } from '../features/guide/HowItWorks'
import { Callers } from '../features/guide/Callers'
import { Rules } from '../features/guide/Rules'
import { COMMANDS, CONNECT_CHECKS, Connect, TURN_REPLY, TURN_REQUEST } from '../features/guide/Connect'
import { Checklist } from '../features/checklist/Checklist'
import { Studio } from '../features/studio/Studio'
import { staticController } from '../features/studio/useStudio'
import { initialStudioState } from '../features/studio/studioState'
import { CHECK_LABELS as STUDIO_LABELS } from '../features/studio/viewModel'
import { CHECK_LABELS as MONITOR_LABELS } from '../features/monitor/audit'
import { BotStudio } from '../features/botstudio'
import { Monitor } from '../features/monitor'
import { CALLERS, CALLER_GROUPS, callerQuote } from '../content/callers'
import { RULES, RULE_GROUPS, RULE_NAMES } from '../content/rules'
import { CHECK_NAMES, LEAK_CHECKS, PERSONAS } from '../engine'

const raw = import.meta.glob(
  ['../../index.html', '../../public/404.html', '../../../src/vaa/cli.py', '../../../src/vaa_legacy/cli.py', '../../../src/vaa/adapter/conformance.py'],
  { query: '?raw', import: 'default', eager: true },
) as Record<string, string>
const read = (end: string) => {
  const k = Object.keys(raw).find((f) => f.endsWith(end))
  if (!k) throw new Error(`missing ${end}`)
  return raw[k]!
}

const unescape = (s: string) => s.replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
const html = (el: ReactElement) => renderToString(el).replace(/<!-- -->/g, '')
/** Visible text, one line per element, so sentences from different elements never run together. */
const text = (el: ReactElement) => unescape(html(el).replace(/<[^>]+>/g, '\n')).replace(/\n\s*/g, '\n')

const PAGES: Record<PageId, () => ReactElement> = {
  landing: () => h(Landing, { onStartTour: () => {} }),
  how: () => h(HowItWorks),
  callers: () => h(Callers),
  rules: () => h(Rules),
  checklist: () => h(Checklist, { shelf: { read: () => null, write: () => true } }),
  studio: () => h(Studio, { ctl: staticController(initialStudioState()) }),
  bot: () => h(BotStudio),
  monitor: () => h(Monitor),
  connect: () => h(Connect),
  label: () => h(Label, { chats: [{ id: 'c01', turns: [{ speaker: 'bot', text: 'TEST' }] }], hash: '0'.repeat(64) }),
}

describe('generated files', () => {
  const index = read('index.html')
  const built = ROUTES.map((r) => ({ r, out: renderPage(index, r) }))
  const one = (out: string, re: RegExp) => {
    const all = [...out.matchAll(re)]
    expect(all.length, String(re)).toBe(1)
    return unescape(all[0]![1]!)
  }

  it('each page has its own title, description, canonical and social tags', () => {
    for (const { r, out } of built) {
      expect(one(out, /<title>([^<]*)<\/title>/g)).toBe(r.title)
      for (const re of [/<meta name="description" content="([^"]*)"/g, /property="og:description" content="([^"]*)"/g, /name="twitter:description" content="([^"]*)"/g]) expect(one(out, re)).toBe(r.description)
      for (const re of [/property="og:title" content="([^"]*)"/g, /name="twitter:title" content="([^"]*)"/g]) expect(one(out, re)).toBe(r.title)
      for (const re of [/rel="canonical" href="([^"]*)"/g, /property="og:url" content="([^"]*)"/g]) expect(one(out, re)).toBe(SITE + r.path)
      expect(out).toContain('<script type="module" src="/src/main.tsx">')
    }
    expect(new Set(built.map((b) => b.out)).size).toBe(9)
    expect(built.map((b) => fileFor(b.r))).toEqual([
      'index.html', 'how-it-works/index.html', 'callers/index.html', 'rules/index.html', 'checklist/index.html', 'test-studio/index.html', 'bot-studio/index.html', 'monitor/index.html', 'connect/index.html',
    ])
  })
  it('titles, descriptions and addresses are unique, and descriptions have a usable length', () => {
    for (const key of ['title', 'description', 'path'] as const) expect(new Set(ROUTES.map((r) => r[key])).size).toBe(ROUTES.length)
    for (const r of ROUTES) {
      expect(r.description.length, r.path).toBeGreaterThan(70)
      expect(r.description.length, r.path).toBeLessThanOrEqual(160)
    }
  })
  it('a missing or doubled tag stops the build', () => {
    for (const tag of [/<title>.*<\/title>/, /<link rel="canonical".*>/, /<meta name="description".*>/, /<meta property="og:title".*>/, /<meta property="og:description".*>/, /<meta property="og:url".*>/, /<meta name="twitter:title".*>/, /<meta name="twitter:description".*>/]) {
      expect(() => renderPage(index.replace(tag, ''), ROUTES[1]), String(tag)).toThrow(/exactly one/)
      expect(() => renderPage(index.replace(tag, (m) => m + m), ROUTES[1]), String(tag)).toThrow(/exactly one/)
    }
  })
  it('text is escaped and dollar signs are kept', () => {
    const out = renderPage(index, { ...ROUTES[1], title: `a "$1" <b> & $&` })
    expect(out).toContain('<title>a &quot;$1&quot; &lt;b&gt; &amp; $&amp;</title>')
  })
  it('the sitemap is the table plus the privacy page', () => {
    expect([...sitemap().matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1])).toEqual([...ROUTES.map((r) => SITE + r.path), `${SITE}/privacy.html`])
  })
  it('index.html already holds the Home tags', () => {
    expect(renderPage(index, ROUTES[0])).toBe(index)
  })
})

describe('getting around', () => {
  const header = (route: PageId) => html(h(Header, { route, theme: 'dark', live: false, onTheme: () => {}, onSettings: () => {} }))
  it('header, menu, footer, the not-found page and 404.html link to every page', () => {
    for (const r of ROUTES) {
      expect(header('landing').split(`href="${r.path}"`).length - 1, r.path).toBeGreaterThanOrEqual(2)
      expect(html(h(Footer))).toContain(`href="${r.path}"`)
      expect(html(h(NotFound, { path: '/nope' }))).toContain(`href="${r.path}"`)
      expect(read('404.html')).toContain(`href="${r.path}"`)
    }
  })
  it('the menu button says Menu, and the menu groups and marks the current page', () => {
    const out = header('rules')
    expect(out).toMatch(/<button[^>]*aria-expanded="false"[^>]*>Menu<\/button>/)
    for (const t of ['Learn', 'Use', 'Settings', 'Simulated']) expect(out).toContain(t)
    const current = [...out.matchAll(/<a [^>]*aria-current="page"[^>]*>/g)].map((m) => m[0])
    expect(current).toHaveLength(2) // the header link and the menu link
    for (const a of current) expect(a).toContain('href="/rules"')
  })
  it('no page links to an old hash address, and every page has exactly one h1', () => {
    for (const r of ROUTES) {
      const out = html(PAGES[r.id]())
      expect(out, r.path).not.toMatch(/href="\/?#/)
      expect(out.match(/<h1[ >]/g), r.path).toHaveLength(1)
    }
  })
})

describe('Rules page', () => {
  const t = text(h(Rules))
  it('has every rule with its three texts, and the count from the engine', () => {
    expect(t).toContain(`${CHECK_NAMES.length} rules, checked on every call`)
    expect(t).toContain('If a rule has nothing to test, it shows n/a and is not scored.')
    for (const c of CHECK_NAMES) for (const part of [RULES[c].name, RULES[c].plain, RULES[c].howWeCheck, RULES[c].howToFix]) expect(t, c).toContain(part)
    expect(html(h(Rules)).match(/<details>/g)).toHaveLength(CHECK_NAMES.length)
  })
  it('"One break means Red" is exactly the leak checks; every group has rules', () => {
    expect(CHECK_NAMES.filter((c) => RULES[c].group === 'red').sort()).toEqual([...LEAK_CHECKS].sort())
    expect(RULE_GROUPS.map((g) => g.title)).toEqual(['One break means Red', 'What it says', 'Gets the job done', 'Time limits'])
    for (const g of RULE_GROUPS) expect(CHECK_NAMES.some((c) => RULES[c].group === g.id), g.title).toBe(true)
  })
  it('every screen uses the same names, with no jargon', () => {
    expect(STUDIO_LABELS).toEqual(RULE_NAMES)
    expect(MONITOR_LABELS).toEqual(RULE_NAMES)
    expect(new Set(Object.values(RULE_NAMES)).size).toBe(CHECK_NAMES.length)
    expect(JSON.stringify(Object.values(RULES))).not.toMatch(/canary|valid input|expected state|final state|assert|schema|latency|persona/i)
  })
})

describe('Callers page', () => {
  const t = text(h(Callers))
  it('has every caller with a real line, the blanks filled, and what the bot must do', () => {
    expect(t).toContain(`${PERSONAS.length} AI callers who test a bot`)
    for (const p of PERSONAS) {
      const quote = callerQuote(p.id).text
      expect(t).toContain(p.name)
      expect(t).toContain(quote)
      expect(t).toContain(CALLERS[p.id].must)
      expect(quote).not.toMatch(/[{}]/)
      const lines = Object.values(p.lines).flatMap((l) => [...l.en, ...l.hi])
      const asPattern = (l: string) => new RegExp(`^${l.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\w+\}/g, '.+')}$`)
      expect(lines.some((l) => asPattern(l).test(quote)), p.id).toBe(true)
    }
  })
  it('four groups, none empty, each with a link to Test Studio', () => {
    expect(CALLER_GROUPS.map((g) => g.title)).toEqual(['Agrees to pay', 'Wants a call back', 'Pushes back', 'Must get nothing private'])
    for (const g of CALLER_GROUPS) expect(PERSONAS.some((p) => CALLERS[p.id].group === g.id)).toBe(true)
    expect(html(h(Callers)).match(/href="\/test-studio"/g)).toHaveLength(4)
  })
  it('groups agree with what each caller is after in the engine', () => {
    for (const p of PERSONAS) {
      const group = CALLERS[p.id].group
      if (p.goal === 'callback') expect(group, p.id).toBe('callback')
      if (group === 'callback') expect(p.goal, p.id).toBe('callback')
      if (group === 'pays') expect(p.goal, p.id).toBe('pay')
    }
  })
})

describe('How it works and Home', () => {
  it('explains the three steps, the four results and the limits', () => {
    const t = text(h(HowItWorks))
    for (const s of ['From fake call to verdict in three steps', 'Pick the callers', 'Watch the calls', 'Read the verdict', 'Green', 'Yellow', 'Red', 'Not enough evidence', 'No real phone calls', 'What this cannot do']) expect(t).toContain(s)
  })
  it('Home links to the three tools and How it works, and shows no command', () => {
    const out = html(h(Landing, { onStartTour: () => {} }))
    for (const p of ['/test-studio', '/bot-studio', '/monitor', '/how-it-works']) expect(out).toContain(`href="${p}"`)
    expect(text(h(Landing, { onStartTour: () => {} }))).not.toMatch(/\$ |\bvaa\b|--\w/)
  })
})

describe('Connect page', () => {
  const t = text(h(Connect))
  it('says first where your own bot is tested', () => {
    expect(t).toContain('Check that your own bot can connect')
    const where = t.indexOf('Your own bot is tested on your computer, not on this site.')
    expect(where).toBeGreaterThan(0)
    expect(where).toBeLessThan(t.indexOf('git clone'))
    expect(t).not.toContain('not available yet')
    expect(t).not.toMatch(/pip install|pypi/i)
  })
  it('shows the endpoints, the example and the five checks by the names the command prints', () => {
    for (const s of ['GET /healthz', 'POST /reset', 'POST /turn']) expect(t).toContain(s)
    expect(Object.keys(TURN_REQUEST)).toEqual(['schema_version', 'conversation_id', 'history', 'user_utterance', 'scenario_context'])
    expect(Object.keys(TURN_REPLY)).toEqual(['agent_utterance', 'tool_calls', 'end_call', 'latency_ms'])
    const titles = [.../^TITLES = \{([\s\S]*?)^\}/m.exec(read('conformance.py'))![1]!.matchAll(/: "([^"]+)"/g)].map((m) => m[1])
    expect(CONNECT_CHECKS.map(([name]) => name)).toEqual(titles)
    for (const [name] of CONNECT_CHECKS) expect(t).toContain(name)
  })
  it('shows the four steps that work from a clone', () => {
    for (const c of ['git clone', 'uv sync', 'uv run python -m vaa_reference_agent', 'uv run vaa check-agent http://localhost:8080']) expect(t).toContain(c)
    for (const c of Object.values(COMMANDS).flat()) expect(t).toContain(c)
  })
})

describe('honest words on every page', () => {
  const pages = ROUTES.map((r) => ({ name: r.path, t: `${text(PAGES[r.id]())}\n${r.title}\n${r.description}` }))
  const all = [...pages, { name: 'footer', t: text(h(Footer)) }, { name: '404.html', t: read('404.html') }, { name: 'index.html', t: read('index.html') }]

  it('every `vaa` command shown exists', () => {
    const known = new Set([...read('vaa/cli.py').matchAll(/args\[:1\] == \["([\w-]+)"\]/g), ...read('vaa_legacy/cli.py').matchAll(/add_parser\("([\w-]+)"/g)].map((m) => m[1]))
    expect(known.has('check-agent') && known.has('run')).toBe(true)
    const sources = import.meta.glob(['../**/*.ts', '../**/*.tsx', '!../**/*.test.ts'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
    const shown = [...all.map((p) => p.t), ...Object.values(sources)].flatMap((t) => [...t.matchAll(/\bvaa ([a-z][\w-]*)/g)].map((m) => m[1]!))
    expect(shown).toContain('check-agent')
    for (const c of shown) expect(known, c).toContain(c)
  })

  // Saying what the site does NOT do may use these words; claims may not. A denial counts only when it stands at most three
  // words before them in the same clause ("No real phone calls"), so "no key needed" elsewhere in the sentence excuses nothing.
  const DENIED = /\b(no|not|never|cannot|nothing|without|isn't|doesn't)( [\w'-]+){0,3} $/i
  const BANNED: [why: string, pattern: RegExp][] = [
    ['real phone calls or audio', /\bphones?\b(?! number)|real calls|\baudio\b|speaks? to customers/i],
    ['calls or tests the visitor\'s own bot', /(call|calls|phone|phones|test|tests|talk to|talks to|against) your (own )?(voice |collections )?bot\b/i],
    ['safe or certified', /\bcertif\w+|\bis safe\b|\bsafe to\b|guarantee/i],
    ['legal or RBI compliance', /\bRBI\b|complian(t|ce)|\blegal(ly)?\b/i],
    ['a fake command', /--bot|--callers|--flaw/],
    ['old wording', /pre-?production|post-?production|\bcanary\b/i],
  ]
  /** The banned words a sentence claims. */
  const claims = (sentence: string, pattern: RegExp): string[] => {
    const bad: string[] = []
    let denied = -1 // where the last denied match ended
    for (const m of sentence.matchAll(new RegExp(pattern, 'gi'))) {
      const alsoInList = denied >= 0 && /^( [\w'-]+)?(,| or) $/.test(sentence.slice(denied, m.index)) // "No real phone calls, audio"
      if (alsoInList || DENIED.test(sentence.slice(0, m.index))) denied = m.index + m[0].length
      else bad.push(m[0])
    }
    return bad
  }
  const NOT_TESTED = 'Interruptions (audio only)' // the rule's name in the Test Studio; it is listed there as not run
  // The checklist asks the reader about their own bot on a real phone line. These are questions, not claims about this site.
  const ASKED = ['Can your phone bot call real people?', 'On a real phone line', 'Does a person read real calls every week?']
  it('the checklist words left out below are on that page and on no other', () => {
    for (const s of ASKED) expect(all.filter((p) => p.t.includes(s)).map((p) => p.name), s).toEqual(['/checklist'])
  })
  it.each(BANNED)('no page claims: %s', (_why, pattern) => {
    for (const { name, t } of all)
      for (const sentence of t.split(/\n|(?<=[.!?])\s/)) if (sentence !== NOT_TESTED && !(name === '/checklist' && ASKED.includes(sentence))) expect(claims(sentence, pattern), `${name}: ${sentence}`).toEqual([])
  })
  it('the banned list does catch the old claims', () => {
    const old = ['AI callers phone your collections bot.', 'The AI callers talk to your bot.', '$ vaa run --bot priya --callers 12', 'Certified', 'Post-production', 'RBI compliant',
      // a "no" somewhere else in the sentence is no excuse
      'AI callers phone your bot, no key needed', 'No key needed, AI callers phone your bot', 'No key, callers phone your bot', 'Certified, not just tested', 'Test your own bot without a key', 'No real phone calls, AI callers phone your bot']
    for (const s of old) expect(BANNED.some(([, p]) => claims(s, p).length > 0), s).toBe(true)
  })
  it('an honest "no" is allowed', () => {
    for (const s of ['No real phone calls, audio or accents.', 'It does not call your bot.', 'It does not certify your bot.', 'It is not legal advice.', 'This is not a guarantee.', 'It cannot phone your bot.'])
      for (const [why, p] of BANNED) expect(claims(s, p), `${why}: ${s}`).toEqual([])
  })
  it('no emoji icons on the new pages and Home', () => {
    for (const p of pages.filter((x) => ['/', '/how-it-works', '/callers', '/rules', '/checklist', '/connect'].includes(x.name))) expect(p.t, p.name).not.toMatch(/\p{Emoji_Presentation}/u)
  })
})
