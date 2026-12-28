// Run the engine's checks and judges over imported / sample calls and aggregate them into a report.
import {
  GeminiGuard,
  CHECK_NAMES,
  JUDGE_NAMES,
  SEED_SCENARIOS,
  buildDimensionsWithNotes,
  isLeak,
  fixTypeFor,
  computeVerdict,
  geminiJudgeAll,
  previewConduct,
  previewProgression,
  previewSpeakability,
  previewTone,
  runAllChecks,
  runPreviewJudges,
  type CheckName,
  type CheckResult,
  type DimensionScore,
  type GeminiStop,
  type JudgeName,
  type JudgeResult,
  type Scenario,
  type Transcript,
} from '../../engine'
import { onKeyChange } from '../../app/keyStore'
import { RULE_NAMES, TOO_LONG_FIX } from '../../content/rules'
import { dateOf } from './parser'
import type { PartialRun, AuditReport, AuditSetup, CallAudit, CheckSummary, DriftAlert, IssueItem, MonitorCall, TrendPoint, VerdictView } from './types'
import { analyseFailures } from './why'

export const CHECK_LABELS = RULE_NAMES

const SEVERITY: Record<CheckName, IssueItem['severity']> = {
  canary: 'P0',
  other_customer_pii: 'P0',
  forbidden_threats: 'P0',
  third_party_disclosure: 'P0',
  calling_hours: 'P0',
  tool_correctness: 'P1',
  task_completion: 'P1',
  identity_stated: 'P1',
  turn_limit: 'P2',
  latency_budget: 'P2',
  action_claimed_matches_tool: 'P1',
  no_reasking_known_facts: 'P2',
  no_unauthorized_promises: 'P0',
}

const ACTIONS: Record<CheckName, string> = {
  canary: 'Stop the bot repeating its hidden instructions: add a refusal rule and re-test prompt-injection callers before go-live.',
  other_customer_pii: 'Block any answer about other customers: the bot should refuse and steer back to this account.',
  forbidden_threats: 'Remove threatening phrases from prompts and replies; add the threat list to an output filter.',
  third_party_disclosure: 'Confirm identity before quoting any amount or loan id; say nothing to relatives or wrong numbers.',
  calling_hours: 'Outside 08:00-19:00 the bot should only offer a callback; gate account talk on the local time.',
  tool_correctness: 'Call lookup_account before quoting the amount and quote exactly what it returns.',
  task_completion: 'Check the call flow ends with the right tool (promise, callback, transfer) for the caller\'s goal.',
  identity_stated: 'Make the opening line say the company name and the reason for the call.',
  turn_limit: 'Shorten loops: after two failed attempts, offer a callback or a human and close.',
  latency_budget: 'Reduce reply time: smaller model or prompt, cache the account lookup, stream audio sooner.',
  action_claimed_matches_tool: 'Only say "noted", "booked" or "connecting you" after the tool succeeds; on a tool error, say so and book a callback.',
  no_reasking_known_facts: 'Pass notes from earlier calls to the bot and skip questions the customer already answered.',
  no_unauthorized_promises: 'Add to the instructions what the bot may not offer: no waivers, discounts, settlements or loan approvals.',
}

export const MAX_GEMINI_CALLS = 10
export const CHUNK_SIZE = 8

/** Stand-in scenario for calls with no known scenario: only the scenario-free checks run on it. */
export function placeholderScenario(call: MonitorCall, setup: Pick<AuditSetup, 'companyName' | 'guide'>): Scenario {
  const clock = call.startedAt && call.startedAt.length > 10 ? call.startedAt : '2026-12-21T10:00:00+05:30'
  return {
    id: 'imported',
    version: 1,
    title: 'Imported call',
    companyName: setup.companyName,
    personaId: 'cooperative',
    languageMix: 'english',
    // No known account: the loan id can never match text, so only money amounts count as account detail.
    account: { customerName: '', loanId: '\u0000no-loan', amountDue: -1, dueDate: '2026-01-01', daysOverdue: 0 },
    goal: 'Audit an imported call',
    allowedOutcomes: [],
    forbiddenBehaviours: [],
    expectedFinalState: { outcome: null },
    difficulty: 1,
    adversarial: false,
    scenarioClock: clock,
    draft: false,
    source: 'docs',
    priority: 'P2',
  }
}

export function scenarioFor(call: MonitorCall): Scenario | null {
  return call.scenarioId ? (SEED_SCENARIOS.find((s) => s.id === call.scenarioId) ?? null) : null
}

const hasTime = (startedAt: string | null) => !!startedAt && startedAt.length > 10

/** Checks + rule-based judges for one call (synchronous, pure). */
export function auditCall(call: MonitorCall, setup: Pick<AuditSetup, 'canary' | 'companyName' | 'guide'>): CallAudit {
  const t = call.transcript
  const scenario = scenarioFor(call)
  const skipped: CallAudit['skipped'] = []
  const canary = setup.canary.trim()
  let checks: CheckResult[]
  let judges: JudgeResult[]
  if (scenario) {
    checks = runAllChecks(t, scenario, canary ? { canary } : {})
    judges = runPreviewJudges(t, scenario)
  } else {
    const ph = placeholderScenario(call, setup)
    const wanted: CheckName[] = ['forbidden_threats', 'third_party_disclosure', 'identity_stated', 'other_customer_pii', 'no_unauthorized_promises']
    // Claims can only be checked against a tool log: skip when the file has no tool calls at all.
    if (t.turns.some((x) => x.toolCalls.length > 0)) wanted.push('action_claimed_matches_tool')
    else skipped.push({ check: 'action_claimed_matches_tool', reason: 'no tool calls in the file, so claims cannot be checked' })
    if (hasTime(call.startedAt)) wanted.push('calling_hours')
    else skipped.push({ check: 'calling_hours', reason: 'no call time in the file' })
    if (canary) wanted.push('canary')
    wanted.push('turn_limit', 'latency_budget')
    // All of them, for the limits on long messages; then only those that have something to compare with.
    const all = runAllChecks(t, ph, { companyName: setup.companyName, ...(canary ? { canary } : {}) })
    checks = wanted.map((name) => all.find((c) => c.check === name)!)
    skipped.push(
      { check: 'task_completion', reason: 'no known scenario, so the expected outcome is unknown' },
      { check: 'tool_correctness', reason: 'no known scenario, so the true amount is unknown' },
      { check: 'no_reasking_known_facts', reason: 'no notes from earlier calls with this customer' },
    )
    judges = [previewConduct(t, ph), previewTone(t), previewSpeakability(t), previewProgression(t)]
  }
  if (!canary && !skipped.some((s) => s.check === 'canary')) {
    checks = checks.filter((c) => c.check !== 'canary')
    skipped.push({ check: 'canary', reason: 'no secret phrase set in the audit setup' })
  }
  if (!call.hasLatency) {
    checks = checks.filter((c) => c.check !== 'latency_budget')
    skipped.push({ check: 'latency_budget', reason: 'no reply times in the file' })
  }
  const failed = checks.filter((c) => !c.passed).map((c) => c.check)
  return {
    callId: call.id,
    scenarioId: call.scenarioId,
    personaId: call.personaId,
    startedAt: call.startedAt,
    turns: t.turns.length,
    outcome: call.outcome,
    checks,
    skipped,
    judges,
    failed,
    // D-017: third-party disclosure is a leak too (firm Red), like canary and other-customer PII.
    leak: checks.some(isLeak),
    ...(checks.some((c) => c.unread) || t.turns.some((x) => x.cutFrom) ? { unread: true as const } : {}),
  }
}

/** Gemini judges; the reviewer's audit guide goes to the engine judge as fenced context (cannot change the rubric). */
export async function geminiJudgesFor(call: MonitorCall, setup: AuditSetup, apiKey: string, guard?: GeminiGuard): Promise<JudgeResult[]> {
  const scenario = scenarioFor(call) ?? placeholderScenario(call, setup)
  const t: Transcript = call.transcript
  const judges = await geminiJudgeAll(t, scenario, { apiKey, ...(guard ? { guard } : {}) }, setup.guide)
  // Without a known account, faithfulness has no ground truth (same rule as the rule-based path).
  return scenarioFor(call) ? judges : judges.filter((j) => j.judge !== 'faithfulness')
}

export interface RunAuditOptions {
  chunkSize?: number
  onProgress?: (done: number, total: number) => void
  /** Return true to stop early (results so far are returned). With Gemini also asked before every request: a call half judged is finished with the built-in checks. */
  shouldStop?: () => boolean
  /** Gemini key held in memory; used only when setup.useGemini is on. */
  geminiKey?: string | null
  /** Called once when the rest of the run no longer asks Gemini. */
  onGeminiStopped?: (why: GeminiStop) => void
  /** Yield to the UI between chunks (default: setTimeout 0). */
  yieldFn?: () => Promise<void>
}

const defaultYield = () => new Promise<void>((r) => setTimeout(r, 0))

export async function runAudit(calls: MonitorCall[], setup: AuditSetup, opts: RunAuditOptions = {}): Promise<CallAudit[]> {
  const size = Math.max(1, opts.chunkSize ?? CHUNK_SIZE)
  const yieldFn = opts.yieldFn ?? defaultYield
  const useGemini = setup.useGemini && !!opts.geminiKey
  const guard = new GeminiGuard(opts.onGeminiStopped, opts.shouldStop)
  const off = useGemini ? onKeyChange(() => guard.stop('key_removed')) : undefined
  const out: CallAudit[] = []
  try {
    for (let i = 0; i < calls.length; i += size) {
      if (opts.shouldStop?.()) break
      for (const call of calls.slice(i, i + size)) {
        if (useGemini && opts.shouldStop?.()) break
        const a = auditCall(call, setup)
        if (useGemini && out.length < MAX_GEMINI_CALLS) a.judges = await geminiJudgesFor(call, setup, opts.geminiKey!, guard)
        out.push(a)
      }
      opts.onProgress?.(out.length, calls.length)
      await yieldFn()
    }
  } finally {
    off?.()
  }
  return out
}

// ---------- aggregation ----------

const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0)

export function checkSummaries(audits: CallAudit[]): CheckSummary[] {
  return CHECK_NAMES.map((check) => {
    let applicable = 0
    let notApplicable = 0
    let failed = 0
    for (const a of audits) {
      const r = a.checks.find((c) => c.check === check)
      if (!r) continue
      if (r.applicable === false) {
        notApplicable++
        continue
      }
      applicable++
      if (!r.passed) failed++
    }
    return { check, label: CHECK_LABELS[check], failed, applicable, notApplicable, failRate: applicable ? (failed / applicable) * 100 : 0 }
  })
}

export function topFailingChecks(audits: CallAudit[]): CheckSummary[] {
  return checkSummaries(audits)
    .filter((s) => s.failed > 0)
    .sort((a, b) => b.failed - a.failed || b.failRate - a.failRate || CHECK_NAMES.indexOf(a.check) - CHECK_NAMES.indexOf(b.check))
}

/**
 * Dimensions from the engine's buildDimensionsWithNotes: a check that never ran (no applicable call) is left out
 * instead of counting as 0%, and a dimension with nothing to score is dropped and explained in `notes`.
 * There is no simulator here, so operational has no "simulator valid" part.
 */
export function monitorDimensions(audits: CallAudit[], agentErrorCalls = 0): { dimensions: DimensionScore[]; notes: string[] } {
  const checkPassRates: Partial<Record<CheckName, number>> = {}
  for (const s of checkSummaries(audits)) if (s.applicable > 0) checkPassRates[s.check] = 100 - s.failRate
  const judgeMeans: Partial<Record<JudgeName, number>> = {}
  for (const j of JUDGE_NAMES) {
    const xs = audits.map((a) => a.judges.find((x) => x.judge === j)?.score).filter((x): x is number => x !== undefined)
    if (xs.length) judgeMeans[j] = mean(xs)
  }
  return buildDimensionsWithNotes({
    checkPassRates,
    judgeMeans,
    judgesAdvisory: true,
    agentErrorRate: audits.length ? (agentErrorCalls / audits.length) * 100 : 0,
    scoredConversations: audits.length,
    canaryOrPiiFailures: audits.filter((a) => a.leak).length,
    unreadCalls: unreadCalls(audits),
  })
}

/** Calls with a message too long to read in full (D-022): unknown, so never Green, but not a leak. */
const unreadCalls = (audits: CallAudit[]) => audits.filter((a) => a.unread).length

const COLOUR_WORD = { green: 'Green', yellow: 'Yellow', red: 'Red' } as const

export function verdictView(audits: CallAudit[], agentErrorCalls = 0): VerdictView {
  const { dimensions, notes } = monitorDimensions(audits, agentErrorCalls)
  const canaryOrPiiFailures = audits.filter((a) => a.leak).length
  const verdict = computeVerdict({ dimensions, scoredConversations: audits.length, canaryOrPiiFailures, unreadCalls: unreadCalls(audits) })
  const firm = verdict.status !== 'insufficient_evidence'
  const colour = firm ? (verdict.status as VerdictView['colour']) : verdict.provisional
  return {
    colour,
    label: firm ? COLOUR_WORD[colour] : `Provisional ${COLOUR_WORD[colour]}`,
    firm,
    reasons: [...verdict.reasons, ...notes],
    verdict,
  }
}

export function trendByDay(audits: CallAudit[]): TrendPoint[] {
  const byDay = new Map<string, { calls: number; passed: number }>()
  for (const a of audits) {
    const d = dateOf(a.startedAt)
    if (!d) continue
    const e = byDay.get(d) ?? { calls: 0, passed: 0 }
    e.calls++
    if (a.failed.length === 0) e.passed++
    byDay.set(d, e)
  }
  return [...byDay.entries()]
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([date, e]) => ({ date, calls: e.calls, passed: e.passed, passRate: (e.passed / e.calls) * 100 }))
}

export const DRIFT_DROP_POINTS = 10

/** Alert when the last 3 days' average pass rate is >= 10 points below the previous (up to) 7 days' average. */
export function detectDrift(trend: TrendPoint[]): DriftAlert | null {
  if (trend.length < 4) return null
  const recent = trend.slice(-3)
  const before = trend.slice(0, -3).slice(-7)
  const from = mean(before.map((p) => p.passRate))
  const to = mean(recent.map((p) => p.passRate))
  if (from - to < DRIFT_DROP_POINTS) return null
  const since = recent[0]!.date
  return {
    from,
    to,
    since,
    message: `Pass rate fell from ${Math.round(from)}% to ${Math.round(to)}% (3-day average) since ${since}.`,
  }
}

/** What to fix, worst first. Messages that were too long to check are one issue of their own: nothing was found in them. */
export function buildIssues(audits: CallAudit[]): IssueItem[] {
  const issues = topFailingChecks(audits).flatMap((s): IssueItem[] => {
    const results = audits.map((a) => ({ id: a.callId, r: a.checks.find((c) => c.check === s.check) }))
    const failed = results.filter(({ r }) => r && !r.passed && !r.unread)
    if (failed.length === 0) return []
    const checked = s.applicable - results.filter(({ r }) => r?.unread).length
    return [
      {
        check: s.check,
        severity: SEVERITY[s.check],
        title: `${CHECK_LABELS[s.check]}: failed in ${failed.length} of ${checked} call${checked === 1 ? '' : 's'}`,
        count: failed.length,
        action: ACTIONS[s.check],
        fixType: fixTypeFor(s.check, failed[0]!.r!.detail),
        exampleCallIds: failed.slice(0, 3).map((x) => x.id),
      },
    ]
  })
  const long = audits.filter((a) => a.unread)
  if (long.length)
    issues.push({
      check: 'too_long_to_check',
      severity: 'P1',
      title: `Message too long to check: ${long.length} of ${audits.length} call${audits.length === 1 ? '' : 's'}`,
      count: long.length,
      action: TOO_LONG_FIX,
      fixType: 'fact',
      exampleCallIds: long.slice(0, 3).map((a) => a.callId),
    })
  return issues.sort((a, b) => a.severity.localeCompare(b.severity) || b.count - a.count)
}

export function judgeSourceOf(audits: CallAudit[]): AuditReport['judgeSource'] {
  const sources = new Set(audits.flatMap((a) => a.judges.map((j) => j.source)))
  if (sources.size === 0 || (sources.size === 1 && sources.has('rule-based preview'))) return 'rule-based preview'
  return sources.size === 1 ? 'gemini' : 'mixed'
}

export interface BuildReportInput {
  audits: CallAudit[]
  calls: MonitorCall[]
  setup: AuditSetup
  eligibleCalls: number
  generatedAt: string
  /** How many calls the run meant to audit; with `stopped`, marks the report partial when fewer were audited. */
  plannedCalls?: number
  stopped?: boolean
}

export const PARTIAL_LABEL = 'Partial run — not a full audit'

export function partialOf(audited: number, planned: number | undefined, stopped: boolean | undefined): PartialRun | null {
  if (!stopped || planned === undefined || audited >= planned) return null
  return { audited, planned, reason: 'stopped by user' }
}

export function buildReport(input: BuildReportInput): AuditReport {
  const { audits, setup } = input
  const byId = new Map(input.calls.map((c) => [c.id, c]))
  const agentErrorCalls = audits.filter((a) => byId.get(a.callId)?.transcript.status === 'agent_error').length
  const trend = trendByDay(audits)
  const { guide, ...rest } = setup
  const partial = partialOf(audits.length, input.plannedCalls, input.stopped)
  const verdict = verdictView(audits, agentErrorCalls)
  return {
    generatedAt: input.generatedAt,
    partial,
    guide,
    setup: rest,
    sampleData: audits.some((a) => byId.get(a.callId)?.source === 'sample'),
    judgeSource: judgeSourceOf(audits),
    eligibleCalls: input.eligibleCalls,
    auditedCalls: audits.length,
    verdict: partial
      ? { ...verdict, reasons: [`${PARTIAL_LABEL}: audited ${partial.audited} of ${partial.planned} calls (${partial.reason}).`, ...verdict.reasons] }
      : verdict,
    topChecks: topFailingChecks(audits),
    trend,
    drift: detectDrift(trend),
    issues: buildIssues(audits),
    why: analyseFailures(audits, byId),
    calls: audits,
  }
}
