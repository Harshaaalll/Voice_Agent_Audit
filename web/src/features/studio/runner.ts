// Runs the suite without freezing the page: yields to the browser after every conversation.
import {
  GeminiGuard,
  geminiJudgeAll,
  getPersona,
  runPreviewJudges,
  runSuite,
  type BotConfig,
  type ConversationResult,
  type GeminiStop,
  type JudgeRunner,
  type PersonaId,
  type Scenario,
  type SuiteResult,
} from '../../engine'
import { onKeyChange } from '../../app/keyStore'

export const DEMO_SEED = 42

export class RunCancelled extends Error {
  constructor() {
    super('Run stopped.')
  }
}

const yieldToBrowser = () => new Promise<void>((r) => setTimeout(r, 0))

export interface RunHandle {
  promise: Promise<SuiteResult>
  cancel: () => void
}

export function startRun(opts: {
  personas: PersonaId[]
  scenarios: Scenario[]
  epochs: number
  config: BotConfig
  /** Visitor's Gemini key, memory only. When given, judges are live (still advisory). */
  apiKey?: string | null
  onConversation?: (c: ConversationResult, done: number, total: number) => void
  /** Called once when the rest of the run no longer asks Gemini. */
  onGeminiStopped?: (why: GeminiStop) => void
}): RunHandle {
  let cancelled = false
  const key = opts.apiKey?.trim() || null
  const guard = new GeminiGuard(opts.onGeminiStopped)
  const off = key ? onKeyChange(() => guard.stop('key_removed')) : undefined
  const judges: JudgeRunner = async (t, s) => {
    await yieldToBrowser()
    if (cancelled) throw new RunCancelled()
    return key ? geminiJudgeAll(t, s, { apiKey: key, guard }) : runPreviewJudges(t, s)
  }
  const promise = runSuite({
    scenarios: opts.scenarios,
    personas: opts.personas.map((p) => getPersona(p)),
    epochs: opts.epochs,
    seed: DEMO_SEED,
    botConfig: opts.config,
    expectedCompany: opts.config.companyName,
    judges,
    ...(opts.onConversation ? { onConversation: opts.onConversation } : {}),
  }).finally(off)
  return {
    promise,
    cancel: () => {
      cancelled = true
    },
  }
}
