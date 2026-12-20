import { describe, expect, it } from 'vitest'
import { TOUR_CLOSED, TOUR_START, TOUR_STEPS, tourReducer, tourView, type TourContext, type TourState } from '../tourModel'

const ctx = (o: Partial<TourContext> = {}): TourContext => ({
  quickDemoApplied: false,
  running: false,
  runsDone: 0,
  hasFailure: false,
  flawsOn: 0,
  improved: false,
  ...o,
})
const at = (step: number, o: Partial<TourState> = {}): TourState => ({ ...TOUR_START, step, ...o })

describe('guided tour', () => {
  it('has 6 steps in the order: callers, quick demo, run, verdict, failing turn, fix + re-run', () => {
    expect(TOUR_STEPS).toHaveLength(6)
    expect(TOUR_STEPS.map((s) => s.target)).toEqual(['personas', 'quick-demo', 'run', 'verdict', 'issues', 'flaws'])
  })
  it('step views drive the app', () => {
    expect(tourView(at(0), ctx())).toMatchObject({ step: 1, total: 6, action: 'next', canBack: false })
    expect(tourView(at(1), ctx())).toMatchObject({ action: 'quickDemo', primaryLabel: 'Use quick demo' })
    expect(tourView(at(2), ctx())).toMatchObject({ action: 'run', primaryLabel: 'Run it', canAct: true })
    expect(tourView(at(2), ctx({ running: true }))).toMatchObject({ canAct: false })
  })
  it('verdict step waits for the run to finish', () => {
    expect(tourView(at(3), ctx({ running: true }))).toMatchObject({ canAct: false, waiting: 'Waiting for the calls to finish…' })
    expect(tourView(at(3), ctx({ runsDone: 1 }))).toMatchObject({ canAct: true, waiting: null })
  })
  it('failing-turn step opens the turn, then spotlights the player', () => {
    expect(tourView(at(4), ctx({ runsDone: 1, hasFailure: true }))).toMatchObject({ action: 'openFailing', target: 'issues' })
    const s = tourReducer(at(4), { type: 'acted', action: 'openFailing', runsDone: 1 })
    expect(s).toMatchObject({ step: 4, opened: true })
    expect(tourView(s, ctx({ runsDone: 1, hasFailure: true }))).toMatchObject({ action: 'next', target: 'failing-turn' })
    expect(tourView(at(4), ctx({ runsDone: 1, hasFailure: false })).action).toBe('next')
  })
  it('fix step: turn flaw off and re-run, wait, then finish with improved verdict', () => {
    expect(tourView(at(5), ctx({ runsDone: 1, flawsOn: 1 }))).toMatchObject({ action: 'fixAndRerun', primaryLabel: 'Turn it off and re-run' })
    const s = tourReducer(at(5), { type: 'acted', action: 'fixAndRerun', runsDone: 1 })
    expect(s.rerunFrom).toBe(1)
    expect(tourView(s, ctx({ runsDone: 1, running: true }))).toMatchObject({ canAct: false })
    const done = tourView(s, ctx({ runsDone: 2, improved: true }))
    expect(done).toMatchObject({ action: 'finish', primaryLabel: 'Finish', canAct: true })
    expect(done.body).toMatch(/improved/)
    expect(tourReducer(s, { type: 'acted', action: 'finish', runsDone: 2 })).toEqual(TOUR_CLOSED)
  })
  it('next / back / skip / start', () => {
    let s = tourReducer(TOUR_CLOSED, { type: 'start' })
    expect(s).toEqual(TOUR_START)
    s = tourReducer(s, { type: 'next' })
    expect(s.step).toBe(1)
    s = tourReducer(s, { type: 'acted', action: 'quickDemo', runsDone: 0 })
    expect(s.step).toBe(2)
    s = tourReducer(s, { type: 'back' })
    expect(s.step).toBe(1)
    expect(tourReducer(at(0), { type: 'back' }).step).toBe(0)
    expect(tourReducer(s, { type: 'skip' }).open).toBe(false)
    expect(tourReducer(at(5), { type: 'next' }).open).toBe(false)
  })
})

describe('tour step 5 spotlights the whole first issue card', () => {
  it('the popover goes clear of a tall card (no overlap with its body)', async () => {
    const { placePopover, overlaps } = await import('../placement')
    for (const [vw, vh] of [[360, 740], [1300, 760], [800, 1000]] as const) {
      const card = { top: 80, left: 16, width: vw - 32, height: 360 }
      const p = placePopover(card, vw, vh, 340, 220)
      if (p.side !== 'docked') expect(overlaps({ top: p.top, left: p.left, width: Math.min(340, vw - 24), height: 220 }, card)).toBe(false)
    }
  })
})
