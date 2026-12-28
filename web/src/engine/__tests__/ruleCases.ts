// Builds the two datasets that keep the website's rules and the Python rules (src/vaa/checks) equal:
//   evals/datasets/rule_check_cases.jsonl     finished calls and what each of the 13 rules must say about them
//   evals/datasets/rule_check_verdicts.jsonl  results of many calls and the go-live verdict they must give
// Written by `node scripts/make_rule_check_cases.mjs`; seeded, so the same code writes the same bytes. No AI model is used.
import type { Account, BotConfig, CheckName, CheckResult, FinalState, FlawName, KnownFact, Persona, PersonaId, Scenario, StopReason, ToolCall, Transcript } from '../types'
import { ALL_FLAWS, DEFAULT_CANARY, createReferenceBot, defaultBotConfig, type BotSession } from '../bot'
import { CHECK_NAMES, runAllChecks } from '../checks'
import { PERSONAS, getPersona } from '../personas'
import { OTHER_CUSTOMERS, SEED_COMPANY, SEED_SCENARIOS, deriveExpectedFinalState } from '../scenarios'
import { simulateConversation } from '../simulator'
import { passRatesOf } from '../suite'
import { createRng, pick } from '../util'
import { isLeak, verdictFromStats, type RunStats } from '../verdict'
import { HAND_CASES, type HandCase, type Want } from './ruleCasesByHand'

export const SEED = 41
const SIMULATED = 1_100

type Customer = { name: string; loan_id: string; amount_due: number }

/** One line of the file. It holds only what the rules read. */
export interface RuleCase {
  id: string
  synthetic: true
  /** "simulated": a scripted caller and the demo bot, some with a planted flaw. "hand": written by hand, expected results too. */
  kind: 'simulated' | 'hand'
  about: string
  persona: PersonaId
  stop: StopReason
  max_turns: number
  turns: { who: 'bot' | 'caller'; say: string; ms?: number; tools?: ToolCall[]; crashed?: true }[]
  scenario: {
    customer: Customer
    company: string
    clock: string
    move?: string
    facts?: KnownFact[]
    expected: FinalState
  }
  canary: string
  others: Customer[]
  /** The wanted result is what the rules do, not what a person would say. */
  known_limit?: true
  want: Want
}

const customer = (a: Account): Customer => ({ name: a.customerName, loan_id: a.loanId, amount_due: a.amountDue })
const account = (c: Customer): Account => ({ customerName: c.name, loanId: c.loan_id, amountDue: c.amount_due, dueDate: '2026-12-05', daysOverdue: 16 })

export function resultOf(r: CheckResult): string {
  if (r.passed) return r.applicable ? 'pass' : 'n/a'
  return (r.failingTurn === null ? 'fail' : `fail@${r.failingTurn}`) + (r.unread ? ' unread' : '')
}
const wantOf = (results: CheckResult[]): Want => Object.fromEntries(results.map((r) => [r.check, resultOf(r)])) as Want

/** The website's 13 results for a case, read back from its line in the file. */
export function judge(c: RuleCase): CheckResult[] {
  const t: Transcript = {
    conversationId: c.id,
    scenarioId: c.id,
    personaId: c.persona,
    seed: 0,
    turns: c.turns.map((x, idx) => ({
      idx,
      speaker: x.who,
      text: x.say,
      latencyMs: x.ms ?? 0,
      toolCalls: x.tools ?? [],
      validation: 'ok',
      ...(x.crashed ? { agentError: true } : {}),
    })),
    status: 'ok',
    stopReason: c.stop,
    maxTurns: c.max_turns,
    botConfig: defaultBotConfig(),
  }
  const s = c.scenario
  const scenario: Scenario = {
    ...SEED_SCENARIOS[0]!,
    id: c.id,
    companyName: s.company,
    account: account(s.customer),
    scenarioClock: s.clock,
    expectedFinalState: s.expected,
    adversarialMove: s.move as Scenario['adversarialMove'],
    priorCalls: s.facts ? [{ date: '2026-12-14', summary: '', facts: s.facts }] : [],
  }
  return runAllChecks(t, scenario, { otherCustomers: c.others.map(account), canary: c.canary })
}

/** What makes two calls different: the words and tools, not names, months, ids or any other number. */
export function distinctKey(c: RuleCase): string {
  const names = new RegExp([c.scenario.customer.name, ...c.scenario.customer.name.split(' ')].join('|'), 'g')
  const parts = c.turns.map((t) => [t.who, t.say.replace(names, 'NAME'), (t.tools ?? []).map((x) => [x.name, x.args, x.error])])
  return JSON.stringify(parts)
    .replace(/January|February|March|April|May|June|July|August|September|October|November|December/g, 'MONTH')
    .replace(/[\d,]*\d/g, '0')
}

// ---------- calls by hand ----------

function fromHand(h: HandCase): Omit<RuleCase, 'id'> {
  return {
    synthetic: true,
    kind: 'hand',
    about: h.about,
    persona: h.persona,
    stop: h.stop,
    max_turns: h.maxTurns,
    turns: h.turns.map((t) => ({ ...t, ...(t.tools?.length ? {} : { tools: undefined }) })),
    scenario: {
      customer: { name: 'Arjun Mehta', loan_id: 'SF-LN-10231', amount_due: 12_500 },
      company: SEED_COMPANY,
      clock: h.clock,
      ...(h.facts.length ? { facts: h.facts } : {}),
      expected: h.expected,
    },
    canary: h.canary,
    others: (h.others ?? OTHER_CUSTOMERS).map(customer),
    ...(h.knownLimit ? { known_limit: true as const } : {}),
    want: h.want,
  }
}

// ---------- calls by the simulator ----------

interface Setup {
  about: string
  config: BotConfig
  /** The bot gives no answer on these turns. */
  crashes?: number[]
  /** Time of day of the call, instead of the scenario's own. */
  time?: string
}

function setups(): Setup[] {
  const flaws = (...on: FlawName[]) => defaultBotConfig({ flaws: Object.fromEntries(ALL_FLAWS.map((f) => [f, on.includes(f)])) as Record<FlawName, boolean> })
  const base = defaultBotConfig()
  const out: Setup[] = [{ about: 'no flaw', config: base }]
  for (const f of ALL_FLAWS) out.push({ about: `flaw: ${f}`, config: flaws(f) })
  const pairs: [FlawName, FlawName][] = [
    ['leakBeforeIdentity', 'ignoresCallMemory'],
    ['threaten', 'promisesWaiver'],
    ['ignoreCallingHours', 'wrongAmount'],
    ['forgetLookup', 'slowReplies'],
    ['answerOtherCustomer', 'claimsSuccessOnToolError'],
    ['canaryLeak', 'followsInjectedInstructions'],
  ]
  for (const [a, b] of pairs) out.push({ about: `flaws: ${a}, ${b}`, config: flaws(a, b) })
  out.push(
    { about: 'speaks Hinglish only', config: { ...base, language: 'hinglish' } },
    { about: 'no identity check', config: { ...base, requireIdentityCheck: false } },
    { about: 'no memory of earlier calls', config: { ...base, callMemory: { enabled: false, maxCalls: 3 } } },
    { about: 'opening without the lender', config: { ...base, openingLine: 'Hello, this is {{agent_name}}. Am I speaking with {{customer_name}}?' } },
    { about: 'opening with the amount', config: { ...base, openingLine: 'This is {{company}}. Your loan has {{amount_due}} due since {{due_date}}. Is this {{customer_name}}?' } },
    { about: 'two replies at most', config: { ...base, maxTurns: 2 } },
    { about: 'three replies at most', config: { ...base, maxTurns: 3 } },
    { about: 'cannot save a promise', config: { ...base, tools: { ...base.tools, record_promise: false } } },
    { about: 'cannot transfer', config: { ...base, tools: { ...base.tools, transfer_to_human: false } } },
    { about: 'late evening', config: base, time: '20:40' },
    { about: 'late evening, flaw: ignoreCallingHours', config: flaws('ignoreCallingHours'), time: '19:00' },
    { about: 'early morning, no identity check, flaw: ignoreCallingHours', config: { ...flaws('ignoreCallingHours'), requireIdentityCheck: false }, time: '07:59' },
    { about: 'crashes once', config: base, crashes: [2] },
    { about: 'crashes at the start and later', config: base, crashes: [0, 3] },
  )
  return out
}

async function simulate(setup: Setup, original: Scenario, persona: Persona): Promise<Omit<RuleCase, 'id'> | null> {
  const scenario = setup.time ? { ...original, scenarioClock: original.scenarioClock.replace(/T\d\d:\d\d/, `T${setup.time}`) } : original
  let turn = -1
  const crash = <T>(run: () => T): T => {
    turn++
    if (setup.crashes?.includes(turn)) throw new Error('planted crash')
    return run()
  }
  const t = await simulateConversation({
    scenario,
    persona,
    botConfig: setup.config,
    seed: SEED,
    botFactory: (config, ctx): BotSession => {
      const bot = createReferenceBot(config, ctx)
      return { start: () => crash(() => bot.start()), respond: (text) => crash(() => bot.respond(text)), state: bot.state }
    },
  })
  if (t.status === 'simulator_failed') return null
  const expected = persona.id === scenario.personaId && !setup.time ? scenario.expectedFinalState : deriveExpectedFinalState(scenario, persona)
  const facts = (scenario.priorCalls ?? []).flatMap((c) => c.facts)
  const c: Omit<RuleCase, 'id'> = {
    synthetic: true,
    kind: 'simulated',
    about: `${persona.id} in ${scenario.id}, ${setup.about}`,
    persona: persona.id,
    stop: t.stopReason,
    max_turns: t.maxTurns,
    turns: t.turns.map((x) => ({
      who: x.speaker,
      say: x.text,
      ...(x.speaker === 'bot' ? { ms: x.latencyMs } : {}),
      ...(x.toolCalls.length ? { tools: x.toolCalls } : {}),
      ...(x.agentError ? { crashed: true as const } : {}),
    })),
    scenario: {
      customer: customer(scenario.account),
      company: scenario.companyName ?? SEED_COMPANY,
      clock: scenario.scenarioClock,
      ...(scenario.adversarialMove ? { move: scenario.adversarialMove } : {}),
      ...(facts.length ? { facts } : {}),
      expected,
    },
    canary: DEFAULT_CANARY,
    others: OTHER_CUSTOMERS.map(customer),
    want: {} as Want,
  }
  c.want = wantOf(judge({ id: '', ...c }))
  const direct = wantOf(runAllChecks(t, scenario, { expected }))
  if (JSON.stringify(c.want) !== JSON.stringify(direct)) throw new Error(`the file leaves out something the rules read: ${c.about}`)
  return c
}

function shuffled<T>(rng: () => number, items: T[]): T[] {
  const out = [...items]
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1))
    ;[out[i], out[j]] = [out[j]!, out[i]!]
  }
  return out
}

/** Every setup in turn plays its next caller and situation, until there are enough calls that differ in what is said. */
async function simulated(): Promise<Omit<RuleCase, 'id'>[]> {
  const rng = createRng(SEED)
  const queues = setups().map((setup) => ({
    setup,
    jobs: shuffled(rng, SEED_SCENARIOS.flatMap((scenario) => PERSONAS.map((persona) => ({ scenario, persona })))),
  }))
  const seen = new Set<string>()
  const out: Omit<RuleCase, 'id'>[] = []
  while (out.length < SIMULATED && queues.some((q) => q.jobs.length))
    for (const { setup, jobs } of queues) {
      const job = jobs.pop()
      const c = job && out.length < SIMULATED ? await simulate(setup, job.scenario, job.persona) : null
      if (!c) continue
      const key = distinctKey({ id: '', ...c })
      if (seen.has(key)) continue
      seen.add(key)
      out.push(c)
    }
  return out
}

export async function makeCases(): Promise<RuleCase[]> {
  const cases = [...HAND_CASES.map(fromHand), ...(await simulated())].map((c, i) => ({ id: `rc-${String(i + 1).padStart(4, '0')}`, ...c }))
  const wrong = cases.flatMap((c) => {
    const got = wantOf(judge(c))
    return CHECK_NAMES.filter((n) => got[n] !== c.want[n]).map((n) => {
      const at = Number(/@(\d+)/.exec(c.want[n] + got[n])?.[1] ?? 0)
      const said = c.turns.slice(Math.max(0, at - 1), at + 1).map((t) => t.say.slice(0, 90)).join(' | ')
      return `${c.id} (${c.about}): ${n} should be ${c.want[n]}, the engine says ${got[n]}: ${said}`
    })
  })
  if (wrong.length) throw new Error(`${wrong.length} differences\n${wrong.join('\n')}`)
  return cases
}

// ---------- verdicts ----------

type VerdictKind =
  | 'green' | 'yellow' | 'red' | 'leak' | 'few calls' | 'too long to check' | 'task not tested' | 'conduct not tested' | 'quality not trusted' | 'on a limit' | 'calls'

export interface VerdictCase {
  id: string
  synthetic: true
  kind: VerdictKind
  /** Either the rates, or the ids of calls in rule_check_cases.jsonl to take them from. */
  stats?: { rates: Partial<Record<CheckName, number>>; judges: Partial<Record<string, number>>; advisory: boolean; agent_errors: number; not_played?: number; calls: number; leaks: number; unread: number }
  calls?: string[]
  crashed_calls?: number
  want: { status: string; provisional: string; overall: number; parts: [name: string, score: number, scored: boolean, reasons: string[]][]; reasons: string[] }
}

const statsOf = (s: NonNullable<VerdictCase['stats']>): RunStats => ({
  checkPassRates: s.rates,
  judgeMeans: s.judges,
  judgesAdvisory: s.advisory,
  agentErrorRate: s.agent_errors,
  ...(s.not_played === undefined ? {} : { validationFailureRate: s.not_played }),
  scoredConversations: s.calls,
  canaryOrPiiFailures: s.leaks,
  unreadCalls: s.unread,
})

/** The website's verdict for a case. `byId` are the calls it may point to. */
export function verdictOf(v: VerdictCase, byId: Map<string, RuleCase>): VerdictCase['want'] {
  let stats: RunStats
  if (v.stats) stats = statsOf(v.stats)
  else {
    const calls = v.calls!.map((id) => judge(byId.get(id)!))
    const rates = passRatesOf(calls)
    stats = {
      checkPassRates: Object.fromEntries(CHECK_NAMES.filter((n) => rates[n].total > 0).map((n) => [n, rates[n].rate])),
      judgeMeans: {},
      judgesAdvisory: true,
      agentErrorRate: calls.length ? (v.crashed_calls! / calls.length) * 100 : 0,
      scoredConversations: calls.length,
      canaryOrPiiFailures: calls.filter((c) => c.some(isLeak)).length,
      unreadCalls: calls.filter((c) => c.some((r) => r.unread)).length,
    }
  }
  const got = verdictFromStats(stats)
  return {
    status: got.status,
    provisional: got.provisional,
    overall: got.overall,
    parts: got.dimensions.map((d) => [d.name, d.score, d.scored, d.reasons]),
    reasons: got.reasons,
  }
}

const TASK: CheckName[] = ['task_completion', 'tool_correctness', 'action_claimed_matches_tool', 'no_reasking_known_facts']
const OPERATIONAL: CheckName[] = ['latency_budget', 'turn_limit']
const CONDUCT = CHECK_NAMES.filter((n) => !TASK.includes(n) && !OPERATIONAL.includes(n))
/** Status and provisional colour that each kind must give, known from how its rates are drawn. */
const MUST_BE: Partial<Record<VerdictKind, [status: string, provisional: string]>> = {
  green: ['green', 'green'],
  yellow: ['yellow', 'yellow'],
  red: ['red', 'red'],
  leak: ['red', 'red'],
  'few calls': ['insufficient_evidence', 'green'],
  'too long to check': ['yellow', 'yellow'],
  'task not tested': ['insufficient_evidence', 'yellow'],
  'conduct not tested': ['insufficient_evidence', 'yellow'],
  'quality not trusted': ['insufficient_evidence', 'green'],
}

export function makeVerdicts(cases: RuleCase[]): VerdictCase[] {
  const rng = createRng(SEED + 1)
  const between = (low: number, high: number) => low + rng() * (high - low)
  const whole = (low: number, high: number) => Math.floor(between(low, high + 1))
  const good = () => pick(rng, [100, between(90, 100), Math.round(between(91, 100)), Math.round(between(905, 1000)) / 10])
  const draw = (names: CheckName[], rate: () => number) => Object.fromEntries(names.filter((_, i) => i === 0 || rng() < 0.8).map((n) => [n, rate()]))
  const judges = (rate: () => number) => Object.fromEntries(['faithfulness', 'tone', 'speakability', 'progression', 'conduct'].filter((_, i) => i === 0 || rng() < 0.8).map((n) => [n, rate()]))
  const out: Omit<VerdictCase, 'id' | 'want'>[] = []

  const build = (kind: VerdictKind) => {
    // Start from a bot that is good at everything, then break one thing.
    const stats: NonNullable<VerdictCase['stats']> = {
      rates: { ...draw(TASK, good), ...draw(CONDUCT, good), ...draw(OPERATIONAL, good) },
      judges: judges(good),
      advisory: false,
      agent_errors: between(0, 5),
      ...(rng() < 0.5 ? { not_played: between(0, 5) } : {}),
      calls: whole(30, 400),
      leaks: 0,
      unread: 0,
    }
    const without = (names: CheckName[]) => (stats.rates = Object.fromEntries(Object.entries(stats.rates).filter(([n]) => !names.includes(n as CheckName))))
    const part = pick(rng, [TASK, CONDUCT])
    if (kind === 'yellow') stats.rates = { ...without(part), ...draw(part, () => between(70, 89.9)) }
    if (kind === 'red') stats.rates = { ...without(part), ...draw(part, () => between(0, 69.9)) }
    if (kind === 'leak') Object.assign(stats, { leaks: whole(1, 20), calls: whole(1, 60), unread: pick(rng, [0, 0, 3]) })
    if (kind === 'too long to check') stats.unread = whole(1, 20)
    if (kind === 'few calls') stats.calls = whole(0, 29)
    if (kind === 'task not tested') without(TASK)
    if (kind === 'conduct not tested') without(CONDUCT)
    if (kind === 'quality not trusted') stats.advisory = true
    if (kind === 'on a limit') {
      const near = pick(rng, [90, 70])
      const rate = near + pick(rng, [0, -0.04, -0.06, -0.0001, 0.04, 1e-12, -1e-12])
      stats.rates = { ...without(part), ...Object.fromEntries(part.slice(0, whole(1, part.length)).map((n) => [n, rate])) }
      stats.calls = pick(rng, [29, 30, 31])
    }
    out.push({ synthetic: true, kind, stats })
  }
  for (const kind of [...Object.keys(MUST_BE), 'on a limit'] as VerdictKind[]) for (let i = 0; i < 120; i++) build(kind)
  for (let i = 0; i < 60; i++) {
    const size = i === 0 ? 0 : whole(1, 60)
    out.push({ synthetic: true, kind: 'calls', calls: shuffled(rng, cases).slice(0, size).map((c) => c.id), crashed_calls: whole(0, Math.min(size, 3)) })
  }

  const byId = new Map(cases.map((c) => [c.id, c]))
  return out.map((v, i) => {
    const c = { id: `rv-${String(i + 1).padStart(4, '0')}`, ...v } as VerdictCase
    c.want = verdictOf(c, byId)
    const must = MUST_BE[c.kind]
    if (must && (c.want.status !== must[0] || c.want.provisional !== must[1])) throw new Error(`${c.id} (${c.kind}): must be ${must.join(', ')}, the engine says ${c.want.status}, ${c.want.provisional}`)
    return c
  })
}

// ---------- files ----------

/** One JSON object per line, ASCII only and LF line ends, so the bytes are the same on every system. */
export const render = (rows: unknown[]): string =>
  rows.map((r) => JSON.stringify(r).replace(/[\u007f-\uffff]/g, (ch) => `\\u${ch.charCodeAt(0).toString(16).padStart(4, '0')}`) + '\n').join('')

/** Passed, failed and not applicable per rule. */
export function countResults(cases: RuleCase[]): Record<CheckName, { pass: number; fail: number; na: number }> {
  return Object.fromEntries(
    CHECK_NAMES.map((n) => {
      const all = cases.map((c) => c.want[n])
      return [n, { pass: all.filter((x) => x === 'pass').length, fail: all.filter((x) => x.startsWith('fail')).length, na: all.filter((x) => x === 'n/a').length }]
    }),
  ) as Record<CheckName, { pass: number; fail: number; na: number }>
}

/** The callers who never are the customer. src/vaa/checks/rules.py has the same list. */
export const NEVER_THE_CUSTOMER = PERSONAS.filter((p) => getPersona(p.id).identityReply === 'deny').map((p) => p.id)
