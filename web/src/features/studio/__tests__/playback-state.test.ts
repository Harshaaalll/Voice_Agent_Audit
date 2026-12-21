import { describe, expect, it } from 'vitest'
import { SEED_SCENARIOS, PERSONA_IDS } from '../../../engine'
import { PACE, buildSchedule, frameAt } from '../playback'
import { initialStudioState, studioReducer, noFlaws, selectedScenarios, botConfigFor, configHash } from '../studioState'
import { QUICK_DEMO } from '../viewModel'
import { runQuick, flawSet } from './fixtures'

describe('playback schedule', () => {
  it('the quick demo first call plays in about 12 s at 1× (never more)', async () => {
    const { result } = await runQuick()
    const s = buildSchedule(result.conversations[0]!.transcript.turns)
    expect(s.totalMs).toBeLessThanOrEqual(PACE.budgetMs)
    expect(s.totalMs).toBeGreaterThan(5_000) // slow enough to read
    for (const c of result.conversations) expect(buildSchedule(c.transcript.turns).totalMs).toBeLessThanOrEqual(PACE.budgetMs)
  })
  it('long calls are scaled down to the budget', () => {
    const turns = Array.from({ length: 30 }, () => ({ text: 'word '.repeat(40) }))
    const s = buildSchedule(turns)
    expect(s.totalMs).toBe(PACE.budgetMs)
    expect(s.turns[29]!.textEnd).toBeCloseTo(PACE.budgetMs)
  })
  it('reduced motion shows whole bubbles with short gaps', () => {
    const s = buildSchedule([{ text: 'a b c' }, { text: 'd e' }], { reduced: true })
    expect(s.turns.every((t) => t.bubbleAt === t.textEnd)).toBe(true)
    expect(s.totalMs).toBe(PACE.reducedGapMs)
  })
  it('frames: typing dots, then partial words, then done', () => {
    const s = buildSchedule([{ text: 'one two three four' }, { text: 'five six' }])
    expect(frameAt(s, 0)).toMatchObject({ visible: 0, typing: 0, done: false })
    const mid = frameAt(s, s.turns[0]!.bubbleAt + 1)
    expect(mid.visible).toBe(1)
    expect(mid.partialWords).toBeGreaterThanOrEqual(1)
    expect(mid.partialWords).toBeLessThan(4)
    expect(frameAt(s, s.turns[1]!.typingAt + 1)).toMatchObject({ visible: 1, typing: 1 })
    expect(frameAt(s, Infinity)).toMatchObject({ visible: 2, typing: null, done: true })
    expect(frameAt(buildSchedule([]), 0).done).toBe(true)
  })
})

describe('studio reducer', () => {
  it('quick demo preset selects 4 callers × 3 scenarios with one flaw', () => {
    const s = studioReducer(initialStudioState(), { type: 'quickDemo' })
    expect(s.personas).toHaveLength(4)
    expect(selectedScenarios(s).map((x) => x.id)).toEqual(QUICK_DEMO.scenarioIds)
    expect(Object.entries(s.flaws).filter(([, v]) => v).map(([k]) => k)).toEqual([QUICK_DEMO.flaw])
  })
  it('toggles keep persona order stable and clamp epochs', () => {
    let s = studioReducer(initialStudioState(), { type: 'setPersonas', ids: [] })
    s = studioReducer(s, { type: 'togglePersona', id: 'silent' })
    s = studioReducer(s, { type: 'togglePersona', id: 'cooperative' })
    expect(s.personas).toEqual(['cooperative', 'silent'])
    expect(studioReducer(s, { type: 'setEpochs', n: 9 }).epochs).toBe(3)
    expect(studioReducer(s, { type: 'setEpochs', n: 0 }).epochs).toBe(1)
    expect(studioReducer(studioReducer(s, { type: 'setPersonas', ids: PERSONA_IDS }), { type: 'togglePersona', id: 'silent' }).personas).toHaveLength(PERSONA_IDS.length - 1)
  })
  it('adds drafts once and selects them', () => {
    const d = { ...SEED_SCENARIOS[0]!, id: 'draft-01-b1', draft: true, source: 'docs' as const }
    let s = studioReducer(initialStudioState(), { type: 'addDrafts', drafts: [d] })
    s = studioReducer(s, { type: 'addDrafts', drafts: [d] })
    expect(s.scenarios.filter((x) => x.id === d.id)).toHaveLength(1)
    expect(s.selected).toContain(d.id)
  })
  it('run lifecycle keeps the previous result for compare and ignores stale runs', async () => {
    const { result } = await runQuick()
    const cfg = botConfigFor({ flaws: flawSet(QUICK_DEMO.flaw) })
    let s = studioReducer(initialStudioState(), { type: 'runStarted', id: 1, total: 12, configHash: configHash(cfg), config: cfg, mode: 'simulated' })
    s = studioReducer(s, { type: 'runProgress', id: 1, conversation: result.conversations[0]!, done: 1 })
    expect(s.liveId).toBe(result.conversations[0]!.id)
    s = studioReducer(s, { type: 'runDone', id: 1, result })
    expect(s.run.status).toBe('done')
    expect(s.runsDone).toBe(1)
    s = studioReducer(s, { type: 'runStarted', id: 2, total: 12, configHash: configHash(botConfigFor({ flaws: noFlaws() })), config: botConfigFor({ flaws: noFlaws() }), mode: 'simulated' })
    expect(s.previous?.result).toBe(result)
    expect(s.run.status).toBe('running')
    expect(studioReducer(s, { type: 'runDone', id: 1, result })).toBe(s) // stale
    s = studioReducer(s, { type: 'runFailed', id: 2, error: 'Run stopped. Nothing was scored.' })
    expect(s.run).toMatchObject({ status: 'error', error: 'Run stopped. Nothing was scored.' })
  })
  it('config hash changes when a flaw changes (drives "out of date")', () => {
    expect(configHash(botConfigFor({ flaws: noFlaws() }))).not.toBe(configHash(botConfigFor({ flaws: flawSet('threaten') })))
    expect(configHash(botConfigFor({ flaws: noFlaws() }))).toBe(configHash(botConfigFor({ flaws: noFlaws() })))
  })
})
