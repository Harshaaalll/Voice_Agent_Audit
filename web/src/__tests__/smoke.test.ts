// Smoke-render top-level components in node (react-dom/server): they must not throw.
import { describe, expect, it } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import App from '../App'
import { Landing, TERMINAL_LINES, FACTS } from '../features/landing/Landing'
import { Studio } from '../features/studio/Studio'
import { staticController } from '../features/studio/useStudio'
import { initialStudioState, studioReducer, botConfigFor, configHash } from '../features/studio/studioState'
import { SettingsDrawer } from '../features/settings/SettingsDrawer'
import { Tour } from '../features/tour/Tour'
import { TOUR_START, tourView } from '../features/tour/tourModel'
import { ReduceMotionContext } from '../ui/motion'
import { runQuick, flawSet } from '../features/studio/__tests__/fixtures'
import { QUICK_DEMO, verdictView } from '../features/studio/viewModel'
import { BotStudio, BotStudioModel } from '../features/botstudio'
import { Monitor, generateSampleCalls, runAudit, buildReport } from '../features/monitor'
import { defaultSetup } from '../features/monitor/select'
import { CHECK_NAMES, PERSONAS, SEED_SCENARIOS } from '../engine'

/** Visible text: tags and React text separators removed. */
const text = (html: string) => html.replace(/<!-- -->/g, '').replace(/<[^>]+>/g, '').replace(/&amp;/g, '&').replace(/&#x27;/g, "'")
const render = (el: Parameters<typeof renderToString>[0]) => text(renderToString(el))

async function finishedState(flaws = flawSet(QUICK_DEMO.flaw)) {
  const { result, config } = await runQuick(flaws)
  let s = studioReducer(initialStudioState(), { type: 'quickDemo' })
  s = studioReducer(s, { type: 'setFlaws', flaws })
  s = studioReducer(s, { type: 'runStarted', id: 1, total: 12, configHash: configHash(config), config, mode: 'simulated' })
  for (const [i, c] of result.conversations.entries()) s = studioReducer(s, { type: 'runProgress', id: 1, conversation: c, done: i + 1 })
  return studioReducer(s, { type: 'runDone', id: 1, result })
}

describe('smoke render', () => {
  it('App (landing route) renders', () => {
    const html = render(h(App))
    expect(html).toContain('Test your voice bot')
    expect(html).toContain('before your customers do.')
    expect(html).toContain('Start guided demo')
  })

  it('Landing renders in both motion modes', () => {
    for (const reduce of [false, true]) {
      const html = render(h(ReduceMotionContext.Provider, { value: reduce }, h(Landing, { onStartTour: () => {}, onOpenStudio: () => {} })))
      expect(html).toContain('VOICE AI QUALITY · OPEN SOURCE')
      expect(html).toContain('Honest limits')
    }
  })

  it('Studio renders empty', () => {
    const html = render(h(Studio, { ctl: staticController(initialStudioState()) }))
    expect(html).toContain('No calls yet.')
    expect(html).toContain('Results show up here.')
    expect(html).toContain('No run yet')
  })

  it('Studio renders a finished quick demo: firm Red (D-017 leak), issues, coverage, gate', async () => {
    let s = await finishedState()
    s = studioReducer(s, { type: 'open', conversationId: s.run.conversations[0]!.id, turn: 0 })
    const html = render(h(Studio, { ctl: staticController(s) }))
    expect(html).toContain('Verdict: Red.')
    expect(html).not.toContain('Provisional Red')
    expect(html).toContain('automatic Red')
    expect(html).toContain('Advisory: shown, not scored')
    expect(html).toContain('Issues & action items')
    expect(html).toContain('Shares the amount before checking who is speaking')
    expect(html).toContain('Coverage')
    expect(html).toContain('Blocked')
    expect(html).toContain('Broke: No details to the wrong person')
  })

  it('Studio shows "Out of date" when settings changed after the run', async () => {
    const s = await finishedState()
    const changed = studioReducer(s, { type: 'toggleFlaw', flaw: 'threaten' })
    const ctl = staticController(changed)
    expect(ctl.currentConfigHash).not.toBe(configHash(botConfigFor(s)))
    expect(render(h(Studio, { ctl }))).toContain('Out of date')
  })

  it('Studio renders a running state', () => {
    const cfg = botConfigFor(initialStudioState())
    const s = studioReducer(initialStudioState(), { type: 'runStarted', id: 1, total: 4, configHash: configHash(cfg), config: cfg, mode: 'simulated' })
    expect(render(h(Studio, { ctl: staticController(s) }))).toContain('Scoring…')
  })

  it('Settings drawer renders the memory-only key note', () => {
    const html = render(h(SettingsDrawer, { open: true, onClose: () => {}, reduceMotion: false, onReduceMotion: () => {}, onClearData: () => {} }))
    expect(html).toContain('memory only')
    expect(html).toContain('Without a key everything runs in your browser')
    expect(renderToString(h(SettingsDrawer, { open: false, onClose: () => {}, reduceMotion: false, onReduceMotion: () => {}, onClearData: () => {} }))).toBe('')
  })

  it('Tour renders a step', () => {
    const view = tourView(TOUR_START, { quickDemoApplied: false, running: false, runsDone: 0, hasFailure: false, flawsOn: 0, improved: false })
    const html = render(h(Tour, { view, onAct: () => {}, onBack: () => {}, onSkip: () => {} }))
    expect(html).toContain('Meet the AI callers')
    expect(html).toContain('Step 1 / 6')
  })
})

describe('smoke render: Bot Studio and Monitor (W-int)', () => {
  it('Bot Studio renders and its Run button is wired', () => {
    const html = render(h(BotStudio, { model: new BotStudioModel(), onRunInTestStudio: () => {} }))
    expect(html).toContain('Run in Test Studio')
    expect(html).toContain('Sunrise Finance')
  })
  it('Bot Studio renders in reduced motion', () => {
    expect(() => renderToString(h(ReduceMotionContext.Provider, { value: true }, h(BotStudio)))).not.toThrow()
  })
  it('Monitor renders empty', () => {
    expect(render(h(Monitor)).length).toBeGreaterThan(100)
  })
  it('Monitor renders sample calls and a finished report', async () => {
    const calls = await generateSampleCalls()
    const setup = defaultSetup()
    const audits = await runAudit(calls, setup, { yieldFn: async () => {} })
    const report = buildReport({ audits, calls, setup, eligibleCalls: calls.length, generatedAt: '2026-12-20T00:00:00Z' })
    const html = render(h(Monitor, { initialCalls: calls, initialReport: report }))
    expect(html).toMatch(/Provisional (Green|Yellow|Red)|Red/)
  })
  it('Landing shows the three tools as pre- and post-production', () => {
    const html = render(h(Landing, { onStartTour: () => {}, onOpenStudio: () => {}, onOpen: () => {} }))
    for (const t of ['Bot Studio', 'Test Studio', 'Monitor', 'Pre-production', 'Post-production']) expect(html).toContain(t)
  })
  it('App header has all four routes', () => {
    const html = renderToString(h(App))
    for (const href of ['href="#/"', 'href="#/studio"', 'href="#/bot"', 'href="#/monitor"']) expect(html).toContain(href)
  })
})

describe('landing claims match the engine', () => {
  it('terminal card mirrors the real quick demo', async () => {
    const on = await runQuick()
    const off = await runQuick(flawSet())
    // D-017: flaw on is a firm Red (leak), flaw off stays provisional Green.
    expect(verdictView(on.result.verdict).firm).toBe(true)
    expect(TERMINAL_LINES.some((l) => l.text.startsWith(`verdict: ${verdictView(on.result.verdict).colour.toUpperCase()} `))).toBe(true)
    expect(verdictView(off.result.verdict).firm).toBe(false)
    expect(TERMINAL_LINES.some((l) => l.text.includes(`PROVISIONAL ${verdictView(off.result.verdict).colour.toUpperCase()}`))).toBe(true)
    const coop = on.result.conversations.find((c) => c.personaId === 'cooperative' && c.scenarioId === 'seed-01')!
    expect(coop.checks.find((c) => c.check === 'third_party_disclosure')).toMatchObject({ passed: false, failingTurn: 0 }) // "T1"
    expect(off.result.conversations.every((c) => c.checks.every((x) => x.passed))).toBe(true) // "12 of 12 ✓"
  })
  it('fact chips are counts of what is in the app', () => {
    expect(FACTS.map((f) => f.value)).toEqual([15, 15, 13, 0])
    expect(FACTS.map((f) => f.value)).toEqual([PERSONAS.length, SEED_SCENARIOS.length, CHECK_NAMES.length, 0])
  })
})

describe('landing: who / may / will / did', () => {
  it('renders the four questions and the independent-grader line; terminal rule count equals the engine', async () => {
    const { WHO_MAY_WILL_DID, INDEPENDENT_LINE } = await import('../features/landing/Landing')
    const html = render(h(Landing, { onStartTour: () => {}, onOpenStudio: () => {} }))
    expect(WHO_MAY_WILL_DID.map((q) => q.key)).toEqual(['WHO', 'MAY', 'WILL', 'DID'])
    for (const q of WHO_MAY_WILL_DID) expect(html).toContain(q.title)
    expect(html).toContain(INDEPENDENT_LINE)
    expect(TERMINAL_LINES.some((l) => l.text.includes(`✓ ${CHECK_NAMES.length}/${CHECK_NAMES.length} rules`))).toBe(true)
  })
  it('Studio issues show a fact/skill chip with plain words', async () => {
    const s = await finishedState()
    const html = render(h(Studio, { ctl: staticController(s) }))
    expect(html).toMatch(/Skill fix/)
    expect(html).toContain("Fix the bot's logic")
  })
})
