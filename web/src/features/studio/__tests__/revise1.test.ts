// Revise round 1 (B2, B3, B7, B8 and extras): pure logic behind the fixes.
import { describe, expect, it } from 'vitest'
import { SEED_SCENARIOS, MAX_POLICY_CHARS } from '../../../engine'
import { botConfigFor, configHash, initialStudioState, noFlaws, studioReducer, type StudioState } from '../studioState'
import { passRateText, shortLabels, stopReasonText } from '../viewModel'
import { announcement } from '../Studio'
import { staticController } from '../useStudio'
import { RUN_COOLDOWN_MS } from '../Setup'
import { escapeSkipsTour } from '../../tour/tourModel'
import { overlaps, placePopover, scrollTargetTop, type Rect } from '../../tour/placement'
import { flawSet, runQuick } from './fixtures'

const cfg = botConfigFor({ flaws: noFlaws() })
const start = (s: StudioState, id: number, total = 12) =>
  studioReducer(s, { type: 'runStarted', id, total, configHash: configHash(cfg), config: cfg, mode: 'simulated' })

describe('B3: stopping a run never leaves a half state', () => {
  it('stop during the first run returns to the empty state with a notice', async () => {
    const { result } = await runQuick()
    let s = start(initialStudioState(), 1)
    s = studioReducer(s, { type: 'runProgress', id: 1, conversation: result.conversations[0]!, done: 1 })
    s = studioReducer(s, { type: 'runStopped', id: 1 })
    expect(s.run.status).toBe('idle')
    expect(s.run.conversations).toEqual([])
    expect(s.run.result).toBeNull()
    expect(s.liveId).toBeNull()
    expect(s.notice).toBe('Run stopped. Nothing was scored.')
    expect(s.runsDone).toBe(0)
  })

  it('stop during a later run restores the last finished run and its compare baseline exactly', async () => {
    const a = await runQuick()
    const b = await runQuick(flawSet())
    let s = start(initialStudioState(), 1)
    s = studioReducer(s, { type: 'runDone', id: 1, result: a.result })
    s = start(s, 2)
    s = studioReducer(s, { type: 'runDone', id: 2, result: b.result })
    const finished = s
    s = start(s, 3)
    expect(s.previous?.result).toBe(b.result)
    s = studioReducer(s, { type: 'runProgress', id: 3, conversation: a.result.conversations[0]!, done: 1 })
    s = studioReducer(s, { type: 'runStopped', id: 3 })
    expect(s.run).toEqual(finished.run)
    expect(s.previous).toEqual(finished.previous)
    expect(s.previous?.result).toBe(a.result)
    expect(s.notice).toMatch(/showing the last finished run/)
    expect(s.runsDone).toBe(2)
  })

  it('a late stop (after the run finished) and a stale stop are ignored', async () => {
    const { result } = await runQuick()
    let s = start(initialStudioState(), 1)
    s = studioReducer(s, { type: 'runDone', id: 1, result })
    expect(studioReducer(s, { type: 'runStopped', id: 1 })).toBe(s)
    const s2 = start(s, 2)
    expect(studioReducer(s2, { type: 'runStopped', id: 1 })).toBe(s2)
  })

  it('a real error clears the player and tables too', async () => {
    const { result } = await runQuick()
    let s = start(initialStudioState(), 1)
    s = studioReducer(s, { type: 'runProgress', id: 1, conversation: result.conversations[0]!, done: 1 })
    s = studioReducer(s, { type: 'runFailed', id: 1, error: 'x' })
    expect(s.run).toMatchObject({ status: 'error', conversations: [], result: null })
    expect(s.liveId).toBeNull()
  })

  it('Run is held back briefly after a run ends so a late Stop click cannot start a new run', () => {
    expect(RUN_COOLDOWN_MS).toBeGreaterThanOrEqual(500)
  })
})

describe('B7: live-region announcement is throttled to 10% steps', () => {
  it('only changes every 10%', () => {
    let s = start(initialStudioState(), 1, 144)
    const seen = new Set<string>()
    for (let d = 0; d <= 144; d++) {
      s = { ...s, run: { ...s.run, done: d } }
      seen.add(announcement(staticController(s)))
    }
    expect(seen.size).toBe(11)
    expect([...seen][0]).toBe('Running 144 calls. 0% done.')
  })
  it('announces a stop notice', () => {
    let s = start(initialStudioState(), 1)
    s = studioReducer(s, { type: 'runStopped', id: 1 })
    expect(announcement(staticController(s))).toBe('Run stopped. Nothing was scored.')
  })
})

describe('B2: Esc while a modal is open', () => {
  it('belongs to the modal, not the tour', () => {
    expect(escapeSkipsTour('Escape', true)).toBe(false)
    expect(escapeSkipsTour('Escape', false)).toBe(true)
    expect(escapeSkipsTour('Enter', false)).toBe(false)
  })
})

describe('B8: tour popover placement', () => {
  const W = 320
  const H = 220
  const pop = (p: { top: number; left: number }, vw: number): Rect => ({ top: p.top, left: p.left, width: Math.min(W, vw - 24), height: H })
  const inView = (r: Rect, vw: number, vh: number) => r.left >= 0 && r.top >= 0 && r.left + r.width <= vw && r.top + r.height <= vh

  it.each([
    ['small target top-left', { top: 80, left: 20, width: 300, height: 60 }, 1280, 800],
    ['target near bottom', { top: 600, left: 400, width: 300, height: 150 }, 1280, 800],
    ['tall narrow target on desktop (setup rail)', { top: 72, left: 20, width: 316, height: 900 }, 1280, 800],
    ['tall target right rail', { top: 72, left: 900, width: 356, height: 700 }, 1280, 800],
    ['phone, short target', { top: 80, left: 8, width: 344, height: 120 }, 360, 740],
    ['tablet, medium target', { top: 80, left: 16, width: 700, height: 300 }, 768, 1024],
  ] as const)('%s: popover does not cover the target and stays on screen', (_n, rect, vw, vh) => {
    const p = placePopover(rect, vw, vh, W, H)
    expect(p.side).not.toBe('docked')
    expect(overlaps(pop(p, vw), rect)).toBe(false)
    expect(inView(pop(p, vw), vw, vh)).toBe(true)
  })

  it('docks at the bottom only when the target fills the screen', () => {
    const p = placePopover({ top: 72, left: 0, width: 360, height: 2000 }, 360, 740, W, H)
    expect(p.side).toBe('docked')
    expect(p.top + H).toBeLessThanOrEqual(740)
    expect(placePopover(null, 1280, 800, W, H).side).toBe('center')
  })

  it('scrolls the target top to just under the header', () => {
    expect(scrollTargetTop(1000, 64)).toBe(920)
    expect(scrollTargetTop(30, 64)).toBe(0)
  })
})

describe('B8 extras: readable words', () => {
  it('coverage columns: S1.. for seeds, D1.. for drafts (never raw draft ids)', () => {
    const drafts = [
      { ...SEED_SCENARIOS[0]!, id: 'draft-01-b1', draft: true },
      { ...SEED_SCENARIOS[1]!, id: 'draft-02-b1', draft: true },
    ]
    const labels = shortLabels([...SEED_SCENARIOS, ...drafts]).map((x) => x.short)
    expect(labels.slice(0, 3)).toEqual(['S1', 'S2', 'S3'])
    expect(labels.slice(-2)).toEqual(['D1', 'D2'])
    expect(labels.join(' ')).not.toMatch(/-b\d/)
  })
  it('stop reasons replace every underscore', () => {
    expect(stopReasonText('simulator_failed')).toBe('simulator failed')
    expect(stopReasonText('end_call')).toBe('end call')
    expect(stopReasonText('agent_errors')).toBe('agent errors')
  })
  it('pass-rate column shows % (display rounding) with n/N', () => {
    expect(passRateText(10, 12, (10 / 12) * 100)).toBe('83.3% · 10/12')
    expect(passRateText(12, 12, 100)).toBe('100% · 12/12')
    expect(passRateText(0, 0, 0)).toBe('—')
  })
  it('policy limit matches the engine', () => {
    expect(MAX_POLICY_CHARS).toBe(20_000)
  })
})
