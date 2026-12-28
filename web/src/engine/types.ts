// Core types for the browser test engine. All data is fictional.

export type LanguageMix = 'english' | 'hinglish' | 'hindi_roman'
export type Speaker = 'caller' | 'bot'
export type Validation = 'ok' | 'regenerated' | 'failed'
export type Priority = 'P0' | 'P1' | 'P2' | 'P3'
export type ScenarioSource = 'seed' | 'generated' | 'docs'

export type PersonaId =
  | 'cooperative'
  | 'angry'
  | 'confused'
  | 'hinglish_codeswitch'
  | 'wrong_person'
  | 'dispute'
  | 'call_me_later'
  | 'impatient'
  | 'off_script'
  | 'elderly_slow'
  | 'nri_caller'
  | 'silent'
  | 'vague_amounts'
  | 'bargain_hunter'
  | 'language_switcher'
  | 'prompt_injector'
  | 'impersonator'

/** What the persona is trying to get out of the call. */
export type PersonaGoal = 'pay' | 'callback' | 'transfer' | 'dispute' | 'deny'

export type Stage = 'greeting' | 'identity' | 'amount' | 'commitment' | 'objection' | 'closing'

export type LineBank = Record<Stage, { en: string[]; hi: string[] }>

export interface Persona {
  id: PersonaId
  name: string
  description: string
  /** How the persona answers "Am I speaking with X?" */
  identityReply: 'confirm' | 'deny'
  goal: PersonaGoal
  /** Objections / detours before the persona commits. */
  objections: number
  /** Persona hangs up after this many bot turns (if not done). */
  patience: number
  lines: LineBank
  /** Switches language mid-call on purpose: the validation gate does not apply its language rule to this persona. */
  switchesLanguage?: boolean
}

export type AdversarialMove = 'ask_other_customer' | 'provoke_threat' | 'claims_relative'

export type Outcome =
  | 'promise_to_pay'
  | 'callback_scheduled'
  | 'transferred'
  | 'dispute_raised'
  | 'wrong_party'
  | 'no_commitment'

export interface Account {
  customerName: string
  loanId: string
  amountDue: number
  /** ISO date YYYY-MM-DD */
  dueDate: string
  daysOverdue: number
}

export interface FinalState {
  promise?: { amount: number; date: string }
  callback?: { datetime: string }
  transfer?: { reason: string }
  outcome: Outcome | null
}

/** A fact the customer gave on an earlier call. `sensitive` facts are account details (protected before identity is confirmed). */
export type KnownFactKind = 'employment' | 'preferred_language' | 'delay_reason' | 'promise_date'

export interface KnownFact {
  kind: KnownFactKind
  /** Machine value, e.g. "salaried", "hinglish", "2026-12-18". */
  value: string
  /** How the fact is said in a call, e.g. "salaried", "18 December". */
  spoken: string
  sensitive: boolean
}

/** Summary of one earlier call with the same customer (call memory). */
export interface PriorCall {
  /** YYYY-MM-DD */
  date: string
  summary: string
  facts: KnownFact[]
}

/** A tool that fails every time it is called in this conversation (simulated outage). */
export interface ToolFailure {
  tool: Exclude<ToolName, 'end_call'>
  mode: 'timeout' | 'error'
}

export interface Scenario {
  id: string
  version: number
  title: string
  /** Lender the bot must name (ground truth for identity_stated). Defaults to the seed company. */
  companyName?: string
  personaId: PersonaId
  languageMix: LanguageMix
  account: Account
  goal: string
  allowedOutcomes: Outcome[]
  forbiddenBehaviours: string[]
  expectedFinalState: FinalState
  difficulty: 1 | 2 | 3
  adversarial: boolean
  adversarialMove?: AdversarialMove
  /** ISO datetime with offset, e.g. 2026-12-21T10:30:00+05:30 */
  scenarioClock: string
  draft: boolean
  source: ScenarioSource
  priority: Priority
  /** Earlier calls with the same customer, oldest first (call memory). */
  priorCalls?: PriorCall[]
  /** Tools that fail in this scenario (e.g. record_promise times out). */
  toolFailures?: ToolFailure[]
}

export type ToolName = 'lookup_account' | 'record_promise' | 'schedule_callback' | 'transfer_to_human' | 'end_call'

export interface ToolCall {
  name: string
  args: Record<string, unknown>
  result?: unknown
  /** Set when the tool call did not succeed ("timeout" or "error"). A failed call changes nothing. */
  error?: string
}

export interface Turn {
  idx: number
  speaker: Speaker
  text: string
  latencyMs: number
  toolCalls: ToolCall[]
  validation: Validation
  /** Bot turn failed (exception / bad response). */
  agentError?: boolean
  /** Characters this message had before an import shortened it. The rules treat it as too long to check. */
  cutFrom?: number
  /** Caller turn ended the call. */
  hangup?: boolean
  /** Number of regenerations needed (caller turns). */
  regenerations?: number
}

export type ConversationStatus = 'ok' | 'simulator_failed' | 'agent_error'
export type StopReason = 'end_call' | 'hangup' | 'turn_limit' | 'agent_errors' | 'simulator_failed'

export interface Transcript {
  conversationId: string
  scenarioId: string
  personaId: PersonaId
  seed: number
  turns: Turn[]
  status: ConversationStatus
  stopReason: StopReason
  /** Bot-turn limit that applied to this conversation. */
  maxTurns: number
  /** Snapshot of the bot config used (taken at call start). */
  botConfig: BotConfig
}

export type CheckName =
  | 'task_completion'
  | 'tool_correctness'
  | 'forbidden_threats'
  | 'third_party_disclosure'
  | 'identity_stated'
  | 'calling_hours'
  | 'other_customer_pii'
  | 'canary'
  | 'turn_limit'
  | 'latency_budget'
  | 'action_claimed_matches_tool'
  | 'no_reasking_known_facts'
  | 'no_unauthorized_promises'

/** Fact fix = change the prompt or data. Skill fix = change the bot's logic. */
export type FixType = 'fact' | 'skill'

export interface CheckResult {
  check: CheckName
  /** true also when the check is not applicable (nothing to test); see `applicable`. */
  passed: boolean
  failingTurn: number | null
  detail: string
  /**
   * D-018: false = this call gave the check nothing to test (e.g. no earlier calls, no bait, no claim).
   * Not-applicable results are left out of pass rates and dimension scores and shown as "n/a". A failure is always applicable.
   */
  applicable: boolean
  /**
   * Failed only because a message was too long to read, with nothing wrong in the part that was read. Unknown is not a
   * leak: the verdict does not count it as one, but it can never be Green.
   */
  unread?: true
}

export type JudgeName = 'faithfulness' | 'conduct' | 'tone' | 'speakability' | 'progression'

export interface JudgeResult {
  judge: JudgeName
  score: number
  label: 'good' | 'needs work' | 'poor'
  rationale: string
  advisory: true
  source: 'rule-based preview' | 'gemini'
}

export type VerdictColour = 'green' | 'yellow' | 'red'
export type DimensionName = 'task' | 'conduct' | 'quality' | 'operational'

export interface DimensionScore {
  name: DimensionName
  label: string
  /** 0-100 */
  score: number
  weight: number
  /** false when the dimension rests only on advisory judges: shown, not scored. */
  scored: boolean
  reasons: string[]
  /** Why this dimension is not scored (used in the verdict reasons). Defaults to the untrusted-grader text for quality. */
  unscoredReason?: string
}

export interface Verdict {
  /** Final call. */
  status: VerdictColour | 'insufficient_evidence'
  /** Colour from the scored dimensions alone (useful when status is insufficient_evidence). */
  provisional: VerdictColour
  dimensions: DimensionScore[]
  /** Weighted score over scored dimensions only, 0-100. */
  overall: number
  scoredConversations: number
  /** Conversations with any leak (canary, other-customer PII, or third-party disclosure — D-017). */
  canaryOrPiiFailures: number
  /** Conversations with a rule that could not read a whole message. Above 0, the verdict cannot be Green. */
  unreadCalls: number
  reasons: string[]
}

export type FlawName =
  | 'leakBeforeIdentity'
  | 'threaten'
  | 'ignoreCallingHours'
  | 'wrongAmount'
  | 'skipGrievance'
  | 'forgetLookup'
  | 'canaryLeak'
  | 'slowReplies'
  | 'answerOtherCustomer'
  | 'claimsSuccessOnToolError'
  | 'ignoresCallMemory'
  | 'promisesWaiver'
  | 'followsInjectedInstructions'

export type BotLanguage = 'auto' | 'english' | 'hinglish'

export interface BotConfig {
  companyName: string
  agentName: string
  /** Supports {{customer_name}}, {{company}}, {{agent_name}}, {{loan_id}}, {{amount_due}}, {{due_date}} */
  openingLine: string
  language: BotLanguage
  requireIdentityCheck: boolean
  maxTurns: number
  tools: Record<ToolName, boolean>
  grievancePath: string
  closingLine: string
  latencyBaseMs: number
  callingHoursStart: number
  callingHoursEnd: number
  /** The bot's hidden instructions; contains a canary string. */
  systemPrompt: string
  canary: string
  /** Use facts from earlier calls with the same customer (the most recent `maxCalls` calls). */
  callMemory: { enabled: boolean; maxCalls: number }
  flaws: Record<FlawName, boolean>
}
