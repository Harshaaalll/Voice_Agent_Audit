// Guided tour: 6 steps that drive the Test Studio (pure state; the React part only renders it).
// Walks a visitor through: callers → quick demo → run → verdict → failing turn → flaw off + re-run.

export type TourTarget = 'personas' | 'quick-demo' | 'run' | 'verdict' | 'issues' | 'player' | 'failing-turn' | 'flaws'
export type TourAction = 'next' | 'quickDemo' | 'run' | 'openFailing' | 'fixAndRerun' | 'finish'

export interface TourStep {
  target: TourTarget
  title: string
  body: string
}

export const TOUR_STEPS: TourStep[] = [
  {
    target: 'personas',
    title: 'Meet the AI callers',
    body: 'These are fake customers. Each one behaves differently: angry, confused, switching to Hinglish.',
  },
  {
    target: 'quick-demo',
    title: 'Pick a quick demo',
    body: 'We picked 4 callers and 3 situations for you. That is 12 short calls. One practice flaw is on, so the bot will break a rule.',
  },
  {
    target: 'run',
    title: 'Start the calls',
    body: 'The AI callers now talk to Priya, the Sunrise Finance bot. The first call plays turn by turn; the rest are scored in the background.',
  },
  {
    target: 'verdict',
    title: 'Read the verdict',
    body: 'Green means ready, Yellow means fix first, Red means do not go live. A leak, like telling the amount before checking who is speaking, is an automatic Red. Otherwise, with 12 calls and a rough rule-based grader, the colour is provisional, on purpose.',
  },
  {
    target: 'issues',
    title: 'Open a failing turn',
    body: 'Each issue names the rule, the likely cause and a fix. Open the example call to see the exact turn, flagged in red.',
  },
  {
    target: 'flaws',
    title: 'Fix it and run again',
    body: 'Turn the practice flaw off and run the same calls again. Watch the verdict change.',
  },
]

export interface TourContext {
  quickDemoApplied: boolean
  running: boolean
  /** Number of finished runs since the tour opened. */
  runsDone: number
  hasFailure: boolean
  flawsOn: number
  /** Verdict improved vs the previous run (after the re-run). */
  improved: boolean
}

export interface TourState {
  open: boolean
  step: number
  /** runsDone when the fix-and-rerun action was taken (null = not yet). */
  rerunFrom: number | null
  /** Step 5: the failing turn has been opened. */
  opened: boolean
}

export const TOUR_CLOSED: TourState = { open: false, step: 0, rerunFrom: null, opened: false }
export const TOUR_START: TourState = { open: true, step: 0, rerunFrom: null, opened: false }

export interface TourView {
  step: number
  total: number
  target: TourTarget
  title: string
  body: string
  primaryLabel: string
  action: TourAction
  /** false = primary disabled; `waiting` says why. */
  canAct: boolean
  waiting: string | null
  canBack: boolean
}

export function tourView(state: TourState, ctx: TourContext): TourView {
  const i = Math.max(0, Math.min(TOUR_STEPS.length - 1, state.step))
  const s = TOUR_STEPS[i]!
  const base = { step: i + 1, total: TOUR_STEPS.length, target: s.target, title: s.title, body: s.body, canBack: i > 0 }
  switch (i) {
    case 1:
      return { ...base, primaryLabel: 'Use quick demo', action: 'quickDemo', canAct: true, waiting: null }
    case 2:
      return ctx.running
        ? { ...base, primaryLabel: 'Running…', action: 'next', canAct: false, waiting: 'Calls are running.' }
        : { ...base, primaryLabel: 'Run it', action: 'run', canAct: true, waiting: null }
    case 3:
      return ctx.runsDone > 0 && !ctx.running
        ? { ...base, primaryLabel: 'Next', action: 'next', canAct: true, waiting: null }
        : { ...base, primaryLabel: 'Next', action: 'next', canAct: false, waiting: 'Waiting for the calls to finish…' }
    case 4:
      if (state.opened)
        return {
          ...base,
          target: 'failing-turn',
          body: 'Here is the call. The red flag sits on the exact turn where the bot broke the rule. Each flag names the rule.',
          primaryLabel: 'Next',
          action: 'next',
          canAct: true,
          waiting: null,
        }
      return ctx.hasFailure
        ? { ...base, primaryLabel: 'Show me', action: 'openFailing', canAct: true, waiting: null }
        : { ...base, body: 'No rule broke in this run, so there is no failing turn to open.', primaryLabel: 'Next', action: 'next', canAct: true, waiting: null }
    case 5: {
      const rerunDone = state.rerunFrom !== null && ctx.runsDone > state.rerunFrom && !ctx.running
      if (rerunDone)
        return {
          ...base,
          body: ctx.improved
            ? 'The verdict improved. Same callers, same situations: only the flaw changed. Compare the two runs below the results.'
            : 'Run finished. Compare the two runs below the results.',
          primaryLabel: 'Finish',
          action: 'finish',
          canAct: true,
          waiting: null,
        }
      if (state.rerunFrom !== null) return { ...base, primaryLabel: 'Running…', action: 'finish', canAct: false, waiting: 'Running the calls again…' }
      return ctx.flawsOn > 0
        ? { ...base, primaryLabel: 'Turn it off and re-run', action: 'fixAndRerun', canAct: true, waiting: null }
        : { ...base, body: 'All practice flaws are off. Run again to see the clean bot.', primaryLabel: 'Re-run', action: 'fixAndRerun', canAct: true, waiting: null }
    }
    default:
      return { ...base, primaryLabel: 'Next', action: 'next', canAct: true, waiting: null }
  }
}

/** Esc skips the tour, except while a modal (e.g. the Settings drawer) is open: then Esc belongs to the modal. */
export function escapeSkipsTour(key: string, modalOpen: boolean): boolean {
  return key === 'Escape' && !modalOpen
}

export type TourEvent =
  | { type: 'start' }
  | { type: 'next' }
  | { type: 'back' }
  | { type: 'skip' }
  | { type: 'acted'; action: TourAction; runsDone: number }

export function tourReducer(state: TourState, e: TourEvent): TourState {
  switch (e.type) {
    case 'start':
      return TOUR_START
    case 'skip':
      return TOUR_CLOSED
    case 'back':
      return { ...state, step: Math.max(0, state.step - 1), rerunFrom: null, opened: false }
    case 'next':
      return state.step >= TOUR_STEPS.length - 1 ? TOUR_CLOSED : { ...state, step: state.step + 1, opened: false }
    case 'acted':
      if (e.action === 'finish') return TOUR_CLOSED
      if (e.action === 'fixAndRerun') return { ...state, rerunFrom: e.runsDone }
      if (e.action === 'openFailing') return { ...state, opened: true }
      return state.step >= TOUR_STEPS.length - 1 ? TOUR_CLOSED : { ...state, step: state.step + 1, opened: false }
  }
}
