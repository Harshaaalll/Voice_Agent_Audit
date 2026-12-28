// Monitor (after-launch analysis) types. All sample data is fictional.
import type { CheckName, CheckResult, FixType, JudgeResult, Outcome, Transcript, Verdict } from '../../engine'

export type CallSource = 'sample' | 'import'

/** One call ready to audit. `scenarioId` is set only when it matches a known scenario (then every check can run). */
export interface MonitorCall {
  id: string
  source: CallSource
  scenarioId: string | null
  /** Persona id as given in the file (may be unknown to the engine). */
  personaId: string | null
  /** ISO datetime, when the file gave one. Used for trend and date filters. */
  startedAt: string | null
  transcript: Transcript
  /** Outcome read from the end_call tool, else the file's `outcome` field, else null. */
  outcome: Outcome | null
  /** True when at least one turn carried a latency value (otherwise the latency check is skipped). */
  hasLatency: boolean
}

export interface ParseIssue {
  /** 1-based line number in the input, when known. */
  line?: number
  /** 0-based call index, when known. */
  call?: number
  message: string
}

export type ParseFormat = 'json' | 'jsonl' | 'text' | 'empty'

export interface ParseResult {
  calls: MonitorCall[]
  errors: ParseIssue[]
  format: ParseFormat
  /** True when input was cut at a size / count cap. */
  truncated: boolean
}

export interface AuditFilters {
  /** 'all', a scenario id, or 'none' (calls without a known scenario). */
  scenario: string
  /** 'all', an outcome, or 'none'. */
  outcome: string
  minTurns: number | null
  maxTurns: number | null
  /** YYYY-MM-DD inclusive; calls without a date are excluded when a bound is set. */
  dateFrom: string | null
  dateTo: string | null
}

export interface AuditSetup {
  guide: string
  filters: AuditFilters
  /** 1-100 */
  sampleRatePct: number
  maxCalls: number
  /** Seed for the deterministic sample. */
  sampleSeed: number
  /** Company the bot must name (ground truth for the identity check on imported calls). */
  companyName: string
  /** Canary marker planted in the bot's hidden instructions. Empty = canary check skipped. */
  canary: string
  /** Use the visitor's Gemini key for judges (only honoured when a key is held). */
  useGemini: boolean
}

export type CheckStatus = 'pass' | 'fail' | 'skipped'

export interface CallAudit {
  callId: string
  scenarioId: string | null
  personaId: string | null
  startedAt: string | null
  turns: number
  outcome: Outcome | null
  checks: CheckResult[]
  /** Checks that could not run on this call, with the reason. */
  skipped: { check: CheckName; reason: string }[]
  judges: JudgeResult[]
  failed: CheckName[]
  leak: boolean
  /** Some message was too long to check in full: unknown, so never Green, but not a leak (D-022). */
  unread?: true
}

export interface CheckSummary {
  check: CheckName
  label: string
  failed: number
  /** Calls where the check ran and had something to test. */
  applicable: number
  /** Calls where the check ran but had nothing to test (D-018: left out of the rates). */
  notApplicable: number
  /** 0-100 */
  failRate: number
}

export interface TrendPoint {
  date: string
  calls: number
  passed: number
  /** 0-100: % of calls with no failed check */
  passRate: number
}

export interface DriftAlert {
  from: number
  to: number
  since: string
  message: string
}

export interface IssueItem {
  /** "too_long_to_check": messages the checks could not read in full. That says nothing about what the bot did. */
  check: CheckName | 'too_long_to_check'
  severity: 'P0' | 'P1' | 'P2'
  title: string
  count: number
  action: string
  /** "fact" = fix the prompt or data; "skill" = fix the bot logic. */
  fixType: FixType
  exampleCallIds: string[]
}

export interface WhyFinding {
  kind: 'check' | 'stage' | 'scenario' | 'persona'
  name: string
  /** Plain-language sentence. */
  text: string
  failing: number
  total: number
}

export interface WhyAnalysis {
  failingCalls: number
  passingCalls: number
  findings: WhyFinding[]
  summary: string
}

export interface VerdictView {
  colour: 'green' | 'yellow' | 'red'
  /** "Provisional Yellow", or "Red" when firm. */
  label: string
  firm: boolean
  reasons: string[]
  verdict: Verdict
}

/** Set when the run was stopped before every selected call was audited. */
export interface PartialRun {
  audited: number
  planned: number
  reason: 'stopped by user'
}

export interface AuditReport {
  generatedAt: string
  /** Null for a full audit. A partial report is never a verdict on the whole selection. */
  partial: PartialRun | null
  guide: string
  setup: Omit<AuditSetup, 'guide'>
  sampleData: boolean
  judgeSource: 'rule-based preview' | 'gemini' | 'mixed'
  eligibleCalls: number
  auditedCalls: number
  verdict: VerdictView
  topChecks: CheckSummary[]
  trend: TrendPoint[]
  drift: DriftAlert | null
  issues: IssueItem[]
  why: WhyAnalysis
  calls: CallAudit[]
}
