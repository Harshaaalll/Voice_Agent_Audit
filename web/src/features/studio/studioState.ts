// Test Studio state as a pure reducer (tested in node). Side effects (running the suite) live in useStudio.
import {
  ALL_FLAWS,
  PERSONA_IDS,
  SEED_SCENARIOS,
  defaultBotConfig,
  stableHash,
  deepClone,
  type BotConfig,
  type ConversationResult,
  type FlawName,
  type GeminiStop,
  type PersonaId,
  type Scenario,
  type SuiteResult,
} from '../../engine'
import { QUICK_DEMO } from './studioBasics'

export interface RunState {
  status: 'idle' | 'running' | 'done' | 'error'
  id: number
  done: number
  total: number
  conversations: ConversationResult[]
  result: SuiteResult | null
  configHash: string | null
  /** Bot config used by this run (for issue attribution). */
  config: BotConfig | null
  mode: 'simulated' | 'live'
  /** Why this run stopped asking Gemini; null = it did not. */
  geminiStopped: GeminiStop | null
  error: string | null
}

export interface StudioState {
  personas: PersonaId[]
  scenarios: Scenario[]
  selected: string[]
  epochs: number
  flaws: Record<FlawName, boolean>
  run: RunState
  /** Last finished run before the current one (for compare). */
  previous: { result: SuiteResult; configHash: string } | null
  runsDone: number
  open: { conversationId: string; turn: number | null; nonce: number } | null
  /** Conversation that plays live (animated) in this run. */
  liveId: string | null
  /** What was on screen before the current run started; restored if the run is stopped. */
  beforeRun: { run: RunState; previous: StudioState['previous']; liveId: string | null } | null
  /** One-line message about the last run (e.g. it was stopped). */
  notice: string | null
  /** Bot config sent from Bot Studio ("Run in Test Studio"); null = the built-in preset bot. */
  external: ExternalConfig | null
}

export interface ExternalConfig {
  config: BotConfig
  /** e.g. "v2", or "v2 + unsaved changes", or "unsaved changes". */
  label: string
}

/** Label for a config coming from Bot Studio. */
export function externalLabel(meta: { version: string | null; dirty: boolean } | undefined): string {
  if (!meta) return 'current settings'
  if (!meta.version) return 'unsaved settings'
  return meta.dirty ? `${meta.version} + unsaved changes` : meta.version
}

export const noFlaws = (): Record<FlawName, boolean> => Object.fromEntries(ALL_FLAWS.map((f) => [f, false])) as Record<FlawName, boolean>

const IDLE_RUN: RunState = { status: 'idle', id: 0, done: 0, total: 0, conversations: [], result: null, configHash: null, config: null, mode: 'simulated', geminiStopped: null, error: null }

export function initialStudioState(): StudioState {
  return {
    personas: ['cooperative', 'angry'],
    scenarios: SEED_SCENARIOS,
    selected: ['seed-01', 'seed-02'],
    epochs: 1,
    flaws: noFlaws(),
    run: IDLE_RUN,
    previous: null,
    runsDone: 0,
    open: null,
    liveId: null,
    beforeRun: null,
    notice: null,
    external: null,
  }
}

/** The config a run uses: Bot Studio's config when one was sent (with Test Studio's flaw toggles on top), else the preset bot. */
export function botConfigFor(s: Pick<StudioState, 'flaws'> & { external?: ExternalConfig | null }): BotConfig {
  if (s.external) return { ...deepClone(s.external.config), flaws: { ...s.flaws } }
  return defaultBotConfig({ flaws: { ...s.flaws } })
}

export function configHash(c: BotConfig): string {
  return stableHash(c)
}

export function selectedScenarios(s: StudioState): Scenario[] {
  return s.scenarios.filter((x) => s.selected.includes(x.id))
}

export type StudioAction =
  | { type: 'togglePersona'; id: PersonaId }
  | { type: 'setPersonas'; ids: PersonaId[] }
  | { type: 'toggleScenario'; id: string }
  | { type: 'setSelected'; ids: string[] }
  | { type: 'setEpochs'; n: number }
  | { type: 'toggleFlaw'; flaw: FlawName }
  | { type: 'setFlaws'; flaws: Record<FlawName, boolean> }
  | { type: 'quickDemo' }
  | { type: 'addDrafts'; drafts: Scenario[] }
  | { type: 'runStarted'; id: number; total: number; configHash: string; config: BotConfig; mode: 'simulated' | 'live' }
  | { type: 'runProgress'; id: number; conversation: ConversationResult; done: number }
  | { type: 'geminiStopped'; id: number; why: GeminiStop }
  | { type: 'runDone'; id: number; result: SuiteResult }
  | { type: 'runFailed'; id: number; error: string }
  | { type: 'runStopped'; id: number }
  | { type: 'useExternal'; config: BotConfig; label: string }
  | { type: 'clearExternal' }
  | { type: 'open'; conversationId: string; turn: number | null }

export function studioReducer(s: StudioState, a: StudioAction): StudioState {
  switch (a.type) {
    case 'togglePersona':
      return { ...s, personas: s.personas.includes(a.id) ? s.personas.filter((x) => x !== a.id) : PERSONA_IDS.filter((x) => x === a.id || s.personas.includes(x)) }
    case 'setPersonas':
      return { ...s, personas: PERSONA_IDS.filter((x) => a.ids.includes(x)) }
    case 'toggleScenario':
      return { ...s, selected: s.selected.includes(a.id) ? s.selected.filter((x) => x !== a.id) : [...s.selected, a.id] }
    case 'setSelected':
      return { ...s, selected: s.scenarios.filter((x) => a.ids.includes(x.id)).map((x) => x.id) }
    case 'setEpochs':
      return { ...s, epochs: Math.max(1, Math.min(3, Math.round(a.n))) }
    case 'toggleFlaw':
      return { ...s, flaws: { ...s.flaws, [a.flaw]: !s.flaws[a.flaw] } }
    case 'setFlaws':
      return { ...s, flaws: { ...a.flaws } }
    case 'quickDemo':
      // The quick demo is a preset: it always uses the built-in bot.
      return {
        ...s,
        external: null,
        personas: PERSONA_IDS.filter((x) => QUICK_DEMO.personas.includes(x)),
        selected: [...QUICK_DEMO.scenarioIds],
        epochs: QUICK_DEMO.epochs,
        flaws: { ...noFlaws(), [QUICK_DEMO.flaw]: true },
      }
    case 'addDrafts': {
      const fresh = a.drafts.filter((d) => !s.scenarios.some((x) => x.id === d.id))
      return { ...s, scenarios: [...s.scenarios, ...fresh], selected: [...s.selected, ...fresh.map((d) => d.id)] }
    }
    case 'runStarted':
      return {
        ...s,
        previous: s.run.result && s.run.configHash ? { result: s.run.result, configHash: s.run.configHash } : s.previous,
        run: { ...IDLE_RUN, status: 'running', id: a.id, total: a.total, configHash: a.configHash, config: a.config, mode: a.mode },
        open: null,
        liveId: null,
        beforeRun: { run: s.run.status === 'running' ? IDLE_RUN : s.run, previous: s.previous, liveId: s.liveId },
        notice: null,
      }
    case 'runProgress':
      if (a.id !== s.run.id) return s
      return {
        ...s,
        run: { ...s.run, done: a.done, conversations: [...s.run.conversations, a.conversation] },
        liveId: s.liveId ?? a.conversation.id,
      }
    case 'geminiStopped':
      if (a.id !== s.run.id) return s
      return { ...s, run: { ...s.run, geminiStopped: a.why } }
    case 'runDone':
      if (a.id !== s.run.id) return s
      return {
        ...s,
        run: { ...s.run, status: 'done', result: a.result, conversations: a.result.conversations, done: a.result.totalConversations },
        runsDone: s.runsDone + 1,
        beforeRun: null,
      }
    case 'runFailed':
      // Nothing half-finished stays on screen: the player and tables are cleared with the run.
      if (a.id !== s.run.id) return s
      return { ...s, run: { ...s.run, status: 'error', error: a.error, conversations: [], result: null, done: 0 }, open: null, liveId: null, beforeRun: null }
    case 'runStopped': {
      // Stopped runs are discarded: the last finished run (if any) comes back exactly as it was.
      if (a.id !== s.run.id || s.run.status !== 'running') return s
      const b = s.beforeRun
      return {
        ...s,
        run: b ? b.run : IDLE_RUN,
        previous: b ? b.previous : s.previous,
        liveId: b ? b.liveId : null,
        open: null,
        beforeRun: null,
        notice: b && b.run.result ? 'Run stopped. Nothing from it was scored; showing the last finished run.' : 'Run stopped. Nothing was scored.',
      }
    }
    case 'useExternal':
      // Bot Studio's flaws become the starting toggles; editing them here does not change Bot Studio.
      return { ...s, external: { config: deepClone(a.config), label: a.label }, flaws: { ...noFlaws(), ...a.config.flaws } }
    case 'clearExternal':
      return { ...s, external: null, flaws: noFlaws() }
    case 'open':
      return { ...s, open: { conversationId: a.conversationId, turn: a.turn, nonce: (s.open?.nonce ?? 0) + 1 } }
  }
}
