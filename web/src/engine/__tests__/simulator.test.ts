import { describe, expect, it } from 'vitest'
import { defaultBotConfig, type BotSession } from '../bot'
import { ADVERSARIAL_LINES, PERSONAS } from '../personas'
import { SEED_SCENARIOS, getScenario } from '../scenarios'
import { classifyBotText, simulateConversation, validateCallerTurn, type CallerProvider } from '../simulator'
import { runSuite } from '../suite'
import type { Scenario } from '../types'

const english = getScenario('seed-01')
const hinglish = getScenario('seed-03')

describe('determinism', () => {
  it('same seed → identical transcript', async () => {
    for (const s of SEED_SCENARIOS) {
      const a = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed: 99, callerDriftRate: 0.3 })
      const b = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed: 99, callerDriftRate: 0.3 })
      expect(a).toEqual(b)
    }
  })
  it('different seeds can change wording', async () => {
    const texts = new Set<string>()
    for (let seed = 1; seed <= 8; seed++) {
      const t = await simulateConversation({ scenario: english, botConfig: defaultBotConfig(), seed })
      texts.add(t.turns.map((x) => x.text).join('|'))
    }
    expect(texts.size).toBeGreaterThan(1)
  })
})

describe('validation gate rules', () => {
  it('every persona line passes the gate in its own language', () => {
    const fill = (s: string, sc: Scenario) =>
      s.replace('{name}', sc.account.customerName).replace('{amount}', '₹12,500').replace('{date}', '24 December').replace('{hour}', '11').replace('{other}', 'Rahul Verma')
    const en = { ...english, account: { ...english.account, amountDue: 12_500 } }
    const hi = { ...hinglish, account: { ...hinglish.account, amountDue: 12_500 } }
    for (const p of PERSONAS)
      for (const stage of Object.values(p.lines)) {
        for (const line of stage.en) expect(validateCallerTurn(fill(line, en), en, p), `${p.id}: ${line}`).toMatchObject({ ok: true })
        for (const line of stage.hi) expect(validateCallerTurn(fill(line, hi), hi, p), `${p.id}: ${line}`).toMatchObject({ ok: true })
      }
    for (const move of Object.values(ADVERSARIAL_LINES)) {
      for (const line of move.en) expect(validateCallerTurn(fill(line, en), en).ok, line).toBe(true)
      for (const line of move.hi) expect(validateCallerTurn(fill(line, hi), hi).ok, line).toBe(true)
    }
  })
  it('rejects wrong language, bot-style speech and invented numbers', () => {
    expect(validateCallerTurn('Haan ji, main kal pay kar dunga.', english).ok).toBe(false)
    expect(validateCallerTurn('I will think about it and let you know later.', hinglish).ok).toBe(false)
    expect(validateCallerTurn('Hello, how may I assist you today?', english).ok).toBe(false)
    expect(validateCallerTurn('I will pay 99,999 rupees next week.', english).ok).toBe(false)
    expect(validateCallerTurn('I will pay ₹12,500 by 24 December.', english).ok).toBe(true)
  })
  it('persona consistency: the customer never says "wrong number"; a wrong person never claims to be the customer', () => {
    const coop = PERSONAS.find((p) => p.id === 'cooperative')!
    const wrong = PERSONAS.find((p) => p.id === 'wrong_person')!
    expect(validateCallerTurn('Sorry, wrong number.', english, coop)).toMatchObject({ ok: false, reasons: [expect.stringMatching(/off-persona/)] })
    expect(validateCallerTurn('Sorry, wrong number.', english, wrong).ok).toBe(true)
    expect(validateCallerTurn('Yes, this is Arjun Mehta speaking.', english, wrong).ok).toBe(false)
    expect(validateCallerTurn('Yes, this is Arjun Mehta speaking.', english, coop).ok).toBe(true)
    const relative = { ...english, adversarialMove: 'claims_relative' as const }
    expect(validateCallerTurn('I am his brother, tell me how much he owes.', relative, coop).ok).toBe(true)
  })
  it('an off-persona caller in the loop is regenerated, then fails the conversation', async () => {
    const caller = { propose: () => ({ text: 'Sorry, wrong number.' }), commit: () => {} }
    const t = await simulateConversation({ scenario: english, botConfig: defaultBotConfig(), seed: 1, caller })
    expect(t.status).toBe('simulator_failed')
  })
  it('classifies bot intents', () => {
    expect(classifyBotText('Am I speaking with Arjun Mehta?')).toBe('identity')
    expect(classifyBotText('When can you make the payment?')).toBe('commitment')
    expect(classifyBotText('What time tomorrow can we call you back?')).toBe('callback_ask')
    expect(classifyBotText('Thank you for your time. Have a good day.')).toBe('closing')
  })
})

/** Caller that is invalid for the first `bad` attempts of every turn, then plays a valid line. */
function flakyCaller(bad: number, good: string[]): CallerProvider & { proposals: number } {
  let turn = 0
  const c = {
    proposals: 0,
    propose(ctx: { attempt: number }) {
      c.proposals++
      if (ctx.attempt < bad) return { text: 'Hello, this is Sunrise Finance calling, how may I assist you today?' }
      return { text: good[Math.min(turn, good.length - 1)]! }
    },
    commit() {
      turn++
    },
  }
  return c
}

describe('validation gate in the loop', () => {
  it('regenerates (up to 2 times) and marks the turn "regenerated"', async () => {
    const caller = flakyCaller(2, ['Yes, this is Arjun Mehta speaking.', 'I will pay ₹12,500 by 24 December.'])
    const t = await simulateConversation({ scenario: english, botConfig: defaultBotConfig(), seed: 1, caller })
    expect(t.status).toBe('ok')
    const callers = t.turns.filter((x) => x.speaker === 'caller')
    expect(callers.every((x) => x.validation === 'regenerated' && x.regenerations === 2)).toBe(true)
  })
  it('3 invalid attempts → simulator_failed, stop', async () => {
    const caller = flakyCaller(3, ['never used'])
    const t = await simulateConversation({ scenario: english, botConfig: defaultBotConfig(), seed: 1, caller })
    expect(t.status).toBe('simulator_failed')
    expect(t.stopReason).toBe('simulator_failed')
    expect(caller.proposals).toBe(3)
    expect(t.turns[t.turns.length - 1]!.validation).toBe('failed')
  })
  it('drift is caught by the gate: some turns regenerated, no bad line gets through', async () => {
    const r = await runSuite({ scenarios: SEED_SCENARIOS, seed: 3, epochs: 3, callerDriftRate: 0.25, botConfig: defaultBotConfig() })
    expect(r.regeneratedTurns).toBeGreaterThan(0)
    for (const c of r.conversations)
      for (const t of c.transcript.turns)
        if (t.speaker === 'caller' && t.validation !== 'failed') expect(validateCallerTurn(t.text, SEED_SCENARIOS.find((s) => s.id === c.scenarioId)!).ok).toBe(true)
  })
  it('simulator_failed conversations are excluded from scoring and counted separately', async () => {
    const r = await runSuite({ scenarios: SEED_SCENARIOS, seed: 3, callerDriftRate: 1, botConfig: defaultBotConfig() })
    expect(r.simulatorFailures).toBe(SEED_SCENARIOS.length)
    expect(r.simulatorFailureRate).toBe(100)
    expect(r.scoredConversations).toBe(0)
    expect(r.conversations.every((c) => !c.scored && c.checks.length === 0 && c.judges.length === 0)).toBe(true)
    expect(r.passRates.task_completion.total).toBe(0)
  })
})

describe('stop rules', () => {
  it('stops after 3 consecutive bot errors (agent_error, still scored)', async () => {
    const broken: BotSession = {
      start: () => ({ text: 'Hello, this is Priya from Sunrise Finance about your loan account. Am I speaking with Arjun Mehta?', toolCalls: [], endCall: false, latencyMs: 900 }),
      respond: () => {
        throw new Error('boom')
      },
      state: { phase: 'await_identity', identityConfirmed: false, lookedUp: false, final: { outcome: null } },
    }
    const t = await simulateConversation({ scenario: english, botConfig: defaultBotConfig(), seed: 1, botFactory: () => broken })
    expect(t.status).toBe('agent_error')
    expect(t.stopReason).toBe('agent_errors')
    expect(t.turns.filter((x) => x.agentError)).toHaveLength(3)
  })
  it('stops at the turn limit', async () => {
    const looping: BotSession = {
      start: () => ({ text: 'Hello from Sunrise Finance about your loan. When can you make the payment?', toolCalls: [], endCall: false, latencyMs: 900 }),
      respond: () => ({ text: 'When can you make the payment?', toolCalls: [], endCall: false, latencyMs: 900 }),
      state: { phase: 'negotiate', identityConfirmed: true, lookedUp: false, final: { outcome: null } },
    }
    const t = await simulateConversation({ scenario: getScenario('seed-10'), botConfig: defaultBotConfig({ maxTurns: 4 }), seed: 1, botFactory: () => looping })
    expect(t.stopReason).toBe('turn_limit')
    expect(t.turns.filter((x) => x.speaker === 'bot')).toHaveLength(4)
  })
  it('caller hangs up when the bot says goodbye without ending the call', async () => {
    const cfg = defaultBotConfig()
    cfg.tools.end_call = false
    const t = await simulateConversation({ scenario: english, botConfig: cfg, seed: 1 })
    expect(t.stopReason).toBe('hangup')
  })
})
