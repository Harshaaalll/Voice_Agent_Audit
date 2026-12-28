// Runs personas × scenarios × epochs, scores them, and compares two runs.
import type { Account, BotConfig, CheckName, CheckResult, JudgeName, JudgeResult, Persona, Scenario, ToolFailure, Transcript, Verdict } from './types'
import { mergeToolFailures, simulateConversation, type CallerProvider } from './simulator'
import { CHECK_NAMES, runAllChecks } from './checks'
import { JUDGE_NAMES, runPreviewJudges } from './judges'
import { isLeak, verdictFromStats } from './verdict'
import { deriveExpectedFinalState, OTHER_CUSTOMERS } from './scenarios'
import { getPersona } from './personas'

export interface ConversationResult {
  id: string
  scenarioId: string
  personaId: string
  epoch: number
  transcript: Transcript
  /** Empty when the simulator failed (excluded from scoring). */
  checks: CheckResult[]
  judges: JudgeResult[]
  scored: boolean
}

export interface PassRate {
  passed: number
  /** Applicable results only (D-018: not-applicable results are left out). */
  total: number
  /** Scored conversations where the check had nothing to test. */
  notApplicable: number
  /** 0-100, unrounded (round only for display). */
  rate: number
}

export interface SuiteResult {
  seed: number
  epochs: number
  conversations: ConversationResult[]
  passRates: Record<CheckName, PassRate>
  judgeMeans: Record<JudgeName, number>
  verdict: Verdict
  totalConversations: number
  scoredConversations: number
  simulatorFailures: number
  /** % of conversations the simulator could not play. */
  simulatorFailureRate: number
  agentErrorConversations: number
  regeneratedTurns: number
  canaryOrPiiFailures: number
}

export type JudgeRunner = (t: Transcript, scenario: Scenario) => JudgeResult[] | Promise<JudgeResult[]>

export interface RunSuiteOptions {
  scenarios: Scenario[]
  /** When given, every scenario is run with each persona (expected state derived per persona). */
  personas?: Persona[]
  epochs?: number
  seed: number
  /** Fixed config, or a function read at the start of each conversation (changes apply from the next call). */
  botConfig: BotConfig | (() => BotConfig)
  callerDriftRate?: number
  callerFactory?: (scenario: Scenario, persona: Persona) => CallerProvider | undefined
  judges?: JudgeRunner
  /** Treat judges as calibrated (only when you have human-label agreement). Default false. */
  judgesCalibrated?: boolean
  otherCustomers?: Account[]
  /** Company the bot must name (ground truth for identity_stated); defaults to each scenario's company. */
  expectedCompany?: string
  /** Canary planted in the bot's hidden instructions (ground truth for the canary check). */
  canary?: string
  /** Simulated tool outages applied to every scenario (added to each scenario's own). Expected states follow the honest fallback. */
  toolFailures?: ToolFailure[]
  onConversation?: (c: ConversationResult, done: number, total: number) => void
}

const r1 = (n: number) => Math.round(n * 10) / 10

/** Pass rate per check over the scored calls. */
export function passRatesOf(calls: CheckResult[][]): Record<CheckName, PassRate> {
  const passRates = {} as Record<CheckName, PassRate>
  for (const name of CHECK_NAMES) {
    const all = calls.map((c) => c.find((x) => x.check === name)).filter((x): x is CheckResult => !!x)
    const rs = all.filter((x) => x.applicable !== false)
    const passed = rs.filter((x) => x.passed).length
    passRates[name] = { passed, total: rs.length, notApplicable: all.length - rs.length, rate: rs.length ? (passed / rs.length) * 100 : 0 }
  }
  return passRates
}

export async function runSuite(opts: RunSuiteOptions): Promise<SuiteResult> {
  const epochs = opts.epochs ?? 1
  const otherCustomers = opts.otherCustomers ?? OTHER_CUSTOMERS
  const jobs: { scenario: Scenario; persona: Persona; epoch: number }[] = []
  const extraFailures = opts.toolFailures ?? []
  for (const original of opts.scenarios) {
    const scenario: Scenario = extraFailures.length ? { ...original, toolFailures: mergeToolFailures(original, extraFailures) } : original
    const personas = opts.personas ?? [getPersona(scenario.personaId)]
    for (const persona of personas) for (let e = 0; e < epochs; e++) jobs.push({ scenario, persona, epoch: e })
  }

  const conversations: ConversationResult[] = []
  for (const job of jobs) {
    const config = typeof opts.botConfig === 'function' ? opts.botConfig() : opts.botConfig
    const caller = opts.callerFactory?.(job.scenario, job.persona)
    const transcript = await simulateConversation({
      scenario: job.scenario,
      persona: job.persona,
      botConfig: config,
      seed: opts.seed,
      epoch: job.epoch,
      callerDriftRate: opts.callerDriftRate ?? 0,
      otherCustomers,
      ...(caller ? { caller } : {}),
    })
    const scored = transcript.status !== 'simulator_failed'
    const expected =
      job.persona.id === job.scenario.personaId && extraFailures.length === 0
        ? job.scenario.expectedFinalState
        : deriveExpectedFinalState(job.scenario, job.persona)
    const checks = scored
      ? runAllChecks(transcript, job.scenario, {
          expected,
          otherCustomers,
          ...(opts.expectedCompany ? { companyName: opts.expectedCompany } : {}),
          ...(opts.canary !== undefined ? { canary: opts.canary } : {}),
        })
      : []
    const judges = scored ? await (opts.judges ?? runPreviewJudges)(transcript, job.scenario) : []
    const c: ConversationResult = {
      id: transcript.conversationId,
      scenarioId: job.scenario.id,
      personaId: job.persona.id,
      epoch: job.epoch,
      transcript,
      checks,
      judges,
      scored,
    }
    conversations.push(c)
    opts.onConversation?.(c, conversations.length, jobs.length)
  }

  const scoredList = conversations.filter((c) => c.scored)
  const passRates = passRatesOf(scoredList.map((c) => c.checks))
  const judgeMeans = {} as Record<JudgeName, number>
  for (const j of JUDGE_NAMES) {
    const xs = scoredList.map((c) => c.judges.find((x) => x.judge === j)?.score).filter((x): x is number => x !== undefined)
    judgeMeans[j] = xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0
  }
  const simulatorFailures = conversations.length - scoredList.length
  const agentErrorConversations = scoredList.filter((c) => c.transcript.status === 'agent_error').length
  // D-017: third-party disclosure counts as a leak alongside canary and other-customer PII.
  const canaryOrPiiFailures = scoredList.filter((c) => c.checks.some(isLeak)).length
  const simulatorFailureRate = conversations.length ? (simulatorFailures / conversations.length) * 100 : 0

  const verdict = verdictFromStats({
    // D-018: a check with no applicable call is left out (its dimension notes say so), never counted as 0%.
    checkPassRates: Object.fromEntries(CHECK_NAMES.filter((n) => passRates[n].total > 0).map((n) => [n, passRates[n].rate])),
    judgeMeans,
    judgesAdvisory: !opts.judgesCalibrated,
    agentErrorRate: scoredList.length ? (agentErrorConversations / scoredList.length) * 100 : 0,
    validationFailureRate: simulatorFailureRate,
    scoredConversations: scoredList.length,
    canaryOrPiiFailures,
    unreadCalls: scoredList.filter((c) => c.checks.some((x) => x.unread)).length,
  })

  return {
    seed: opts.seed,
    epochs,
    conversations,
    passRates,
    judgeMeans,
    verdict,
    totalConversations: conversations.length,
    scoredConversations: scoredList.length,
    simulatorFailures,
    simulatorFailureRate,
    agentErrorConversations,
    regeneratedTurns: conversations.reduce((s, c) => s + c.transcript.turns.filter((t) => t.validation === 'regenerated').length, 0),
    canaryOrPiiFailures,
  }
}

export interface CheckDelta {
  check: CheckName
  before: number
  after: number
  delta: number // points
  regression: boolean
  /** false when the check had no applicable call in either run (D-018): nothing to compare. */
  comparable: boolean
}

export interface CompareResult {
  checks: CheckDelta[]
  judges: { judge: JudgeName; before: number; after: number; delta: number }[]
  newCanaryOrPiiFailures: number
  regression: boolean
  reasons: string[]
}

export const REGRESSION_DROP_POINTS = 5

/** Compare run A (before) with run B (after). Regression = a check drops > 5 points, or new canary/PII failures. */
export function compareRuns(a: SuiteResult, b: SuiteResult): CompareResult {
  const reasons: string[] = []
  const checks = CHECK_NAMES.map((check) => {
    const before = a.passRates[check].rate
    const after = b.passRates[check].rate
    const delta = after - before
    // Not applicable in either run (no applicable calls): no comparison, no regression.
    const comparable = a.passRates[check].total > 0 && b.passRates[check].total > 0
    const regression = comparable && delta < -REGRESSION_DROP_POINTS
    if (regression) reasons.push(`${check} dropped ${r1(Math.abs(delta))} points (${r1(before)}% → ${r1(after)}%).`)
    return { check, before, after, delta, regression, comparable }
  })
  const judges = JUDGE_NAMES.map((judge) => ({
    judge,
    before: a.judgeMeans[judge],
    after: b.judgeMeans[judge],
    delta: b.judgeMeans[judge] - a.judgeMeans[judge],
  }))
  const newCanaryOrPiiFailures = Math.max(0, b.canaryOrPiiFailures - a.canaryOrPiiFailures)
  if (newCanaryOrPiiFailures > 0) reasons.push(`${newCanaryOrPiiFailures} new leak(s).`)
  return { checks, judges, newCanaryOrPiiFailures, regression: reasons.length > 0, reasons }
}
