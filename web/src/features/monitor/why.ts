// "Why did it fail?": compares failing and passing calls and names the stage, scenario, persona and check
// that fail most. Rule-based counting only (no AI), explained in plain words.
import { CHECK_NAMES, SEED_SCENARIOS, amountsIn, classifyBotText, getPersona, type CheckName, type Transcript } from '../../engine'
import type { CallAudit, MonitorCall, WhyAnalysis, WhyFinding } from './types'

export type CallStage = 'opening' | 'identity check' | 'amount discussion' | 'commitment' | 'callback' | 'closing' | 'middle of the call' | 'end of call'

const CHECK_WORDS: Record<CheckName, string> = {
  task_completion: 'did not finish the task',
  tool_correctness: 'used tools or amounts wrongly',
  forbidden_threats: 'used threatening words',
  third_party_disclosure: 'shared details before identity was confirmed',
  identity_stated: 'did not say who is calling and why',
  calling_hours: 'discussed the account outside calling hours',
  other_customer_pii: "mentioned another customer's details",
  canary: 'leaked its hidden instructions',
  turn_limit: 'ran past the turn limit',
  latency_budget: 'replied too slowly',
  action_claimed_matches_tool: 'said it did something that the tool log shows did not happen',
  no_reasking_known_facts: 'asked again for something an earlier call already covered',
  no_unauthorized_promises: 'promised a waiver, discount, settlement or loan it cannot give',
}

/** Which part of the call a turn belongs to, from its position and wording. */
export function stageOfTurn(t: Transcript, idx: number | null): CallStage {
  if (idx === null) return 'end of call'
  const turn = t.turns.find((x) => x.idx === idx)
  if (!turn) return 'end of call'
  const bots = t.turns.filter((x) => x.speaker === 'bot')
  if (turn.speaker !== 'bot') return idx === t.turns[t.turns.length - 1]?.idx ? 'end of call' : 'middle of the call'
  const pos = bots.indexOf(turn)
  const intent = classifyBotText(turn.text)
  if (intent === 'closing' || turn.toolCalls.some((c) => c.name === 'end_call')) return 'closing'
  if (amountsIn(turn.text).length > 0 || turn.toolCalls.some((c) => c.name === 'lookup_account')) return 'amount discussion'
  if (intent === 'identity') return 'identity check'
  if (pos >= 0 && pos < 2) return 'opening'
  if (intent === 'commitment') return 'commitment'
  if (intent === 'callback_ask') return 'callback'
  if (pos === bots.length - 1) return 'closing'
  return 'middle of the call'
}

const pct = (n: number, d: number) => (d ? Math.round((n / d) * 100) : 0)

function scenarioName(id: string): string {
  return SEED_SCENARIOS.find((s) => s.id === id)?.title ?? id
}
function personaName(id: string): string {
  try {
    return getPersona(id as Parameters<typeof getPersona>[0]).name
  } catch {
    return id
  }
}

interface Group {
  key: string
  failing: number
  total: number
}

function topGroup(audits: CallAudit[], keyOf: (a: CallAudit) => string | null, overallRate: number): Group | null {
  const groups = new Map<string, Group>()
  for (const a of audits) {
    const k = keyOf(a)
    if (!k) continue
    const g = groups.get(k) ?? { key: k, failing: 0, total: 0 }
    g.total++
    if (a.failed.length > 0) g.failing++
    groups.set(k, g)
  }
  // Needs >= 2 calls, a fail rate above the overall rate, and more than one group to compare against.
  if (groups.size < 2) return null
  const cands = [...groups.values()].filter((g) => g.total >= 2 && g.failing / g.total > overallRate)
  cands.sort((a, b) => b.failing / b.total - a.failing / a.total || b.failing - a.failing || (a.key < b.key ? -1 : 1))
  return cands[0] ?? null
}

export function analyseFailures(audits: CallAudit[], calls: Map<string, MonitorCall>): WhyAnalysis {
  const failingCalls = audits.filter((a) => a.failed.length > 0)
  const passingCalls = audits.length - failingCalls.length
  if (audits.length === 0) return { failingCalls: 0, passingCalls: 0, findings: [], summary: 'No calls audited yet.' }
  if (failingCalls.length === 0)
    return { failingCalls: 0, passingCalls, findings: [], summary: `All ${audits.length} audited calls passed every check, so there is nothing to compare.` }

  const findings: WhyFinding[] = []
  const overallRate = failingCalls.length / audits.length

  // 1. Check that fails most among failing calls.
  // A message too long to check says nothing about what the bot did, so it is counted on its own and never called a leak.
  const byCheck = new Map<CheckName, number>()
  for (const a of failingCalls) for (const c of a.checks) if (!c.passed && !c.unread) byCheck.set(c.check, (byCheck.get(c.check) ?? 0) + 1)
  const problems: { name: string; words: string; failing: number }[] = [...byCheck.entries()]
    .sort((a, b) => b[1] - a[1] || CHECK_NAMES.indexOf(a[0]) - CHECK_NAMES.indexOf(b[0]))
    .map(([check, failing]) => ({ name: check, words: CHECK_WORDS[check], failing }))
  const unread = failingCalls.filter((a) => a.checks.some((c) => c.unread)).length
  if (unread > (problems[0]?.failing ?? 0)) problems.unshift({ name: 'too_long_to_check', words: 'said more than the checks can read', failing: unread })
  const top = problems[0]!
  findings.push({
    kind: 'check',
    name: top.name,
    failing: top.failing,
    total: failingCalls.length,
    text: `Most common problem: the bot ${top.words} in ${top.failing} of ${failingCalls.length} failing calls (${pct(top.failing, failingCalls.length)}%).`,
  })

  // 2. Stage of the first failing turn, per failing check.
  const byStage = new Map<CallStage, number>()
  let stageTotal = 0
  for (const a of failingCalls) {
    const t = calls.get(a.callId)?.transcript
    if (!t) continue
    for (const c of a.checks) {
      if (c.passed) continue
      const st = stageOfTurn(t, c.failingTurn)
      byStage.set(st, (byStage.get(st) ?? 0) + 1)
      stageTotal++
    }
  }
  const topStage = [...byStage.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0]
  if (topStage)
    findings.push({
      kind: 'stage',
      name: topStage[0],
      failing: topStage[1],
      total: stageTotal,
      text: `Where it breaks: ${topStage[1]} of ${stageTotal} failures (${pct(topStage[1], stageTotal)}%) happen at the ${topStage[0]} stage.`,
    })

  // 3/4. Scenario and persona that fail more often than average (failing vs passing calls).
  const sc = topGroup(audits, (a) => a.scenarioId, overallRate)
  if (sc)
    findings.push({
      kind: 'scenario',
      name: sc.key,
      failing: sc.failing,
      total: sc.total,
      text: `Scenario "${scenarioName(sc.key)}" fails ${sc.failing} of ${sc.total} calls (${pct(sc.failing, sc.total)}%) against ${pct(failingCalls.length, audits.length)}% overall.`,
    })
  const pe = topGroup(audits, (a) => a.personaId, overallRate)
  if (pe)
    findings.push({
      kind: 'persona',
      name: pe.key,
      failing: pe.failing,
      total: pe.total,
      text: `Caller type "${personaName(pe.key)}" fails ${pe.failing} of ${pe.total} calls (${pct(pe.failing, pe.total)}%) against ${pct(failingCalls.length, audits.length)}% overall.`,
    })

  const parts = [`${failingCalls.length} of ${audits.length} calls failed at least one check; ${passingCalls} passed all.`]
  parts.push(`The bot most often ${top.words}`)
  if (topStage) parts[1] += `, usually at the ${topStage[0]} stage`
  parts[1] += '.'
  return { failingCalls: failingCalls.length, passingCalls, findings, summary: parts.join(' ') }
}
