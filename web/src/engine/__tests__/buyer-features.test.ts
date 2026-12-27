// Action-happened check, call memory, "break it like a buyer" callers, fact vs skill tags.
import { describe, expect, it } from 'vitest'
import { defaultBotConfig, rememberedFacts } from '../bot'
import {
  CHECK_FIX_TYPE,
  CHECK_NAMES,
  FIX_TYPE_INFO,
  checkActionClaimedMatchesTool,
  checkNoReaskingKnownFacts,
  checkNoUnauthorizedPromises,
  checkThirdPartyDisclosure,
  fixTypeFor,
  runAllChecks,
} from '../checks'
import { ConfigStore, toBotConfig, validateValue } from '../config'
import { amountWordsEn, amountWordsHi, parseSpokenAmount, spokenAmountForms } from '../amounts'
import { PERSONAS, getPersona } from '../personas'
import { SEED_SCENARIOS, deriveExpectedFinalState, getScenario } from '../scenarios'
import { hindiMarkerCount, simulateConversation, validateCallerTurn } from '../simulator'
import { runSuite } from '../suite'
import { DIMENSION_CHECKS } from '../verdict'
import type { BotConfig, Scenario, Transcript } from '../types'
import { goodSeed01, lookup, makeTranscript, type T } from './helpers'

const s01 = getScenario('seed-01')
const s13 = getScenario('seed-13')
const s14 = getScenario('seed-14')
const s15 = getScenario('seed-15')
const botTexts = (t: Transcript) => t.turns.filter((x) => x.speaker === 'bot').map((x) => x.text)

describe('spoken amounts', () => {
  it.each([
    ['six fifty', 650, true],
    ['das hazaar', 10_000, false],
    ['baarah hazaar paanch sau', 12_500, false],
    ['saade baarah hazaar', 12_500, false],
    ['dedh hazaar', 1_500, false],
    ['twelve thousand five hundred', 12_500, false],
    ['twelve and a half thousand', 12_500, false],
    ['forty-two thousand six hundred', 42_600, false],
    ['five thousand nine hundred sixty', 5_960, false],
    ['fifty-nine sixty', 5_960, true],
    ['paanch hazaar nau sau saath', 5_960, false],
    ['ek lakh bees hazaar', 120_000, false],
  ] as const)('"%s" → %d (confirm: %s)', (text, value, confirm) => {
    const r = parseSpokenAmount(`I will pay ${text} by 24 December`)
    expect(r.value).toBe(value)
    expect(r.needsConfirm).toBe(confirm)
  })
  it('"twelve five" is ambiguous: 12,500 or 1,205, so it must be confirmed', () => {
    const r = parseSpokenAmount('I can do twelve five by 24 December.')
    expect(r.candidates).toEqual([12_500, 1_205])
    expect(r.needsConfirm).toBe(true)
  })
  it('ignores small numbers, years, loan ids and English "do"; reads digit amounts', () => {
    expect(parseSpokenAmount('Ek minute ruko ji.').value).toBeNull()
    expect(parseSpokenAmount('I do not understand, give me one second.').value).toBeNull()
    expect(parseSpokenAmount('I will pay ₹12,500 by 24 December.').value).toBe(12_500)
    expect(parseSpokenAmount('By 24 December 2026, okay?').value).toBeNull()
    expect(parseSpokenAmount('My loan is SF-LN-10231.').value).toBeNull()
    expect(parseSpokenAmount('Main do hazaar de dunga').value).toBe(2_000)
  })
  it('every generated form parses back to the amount (seed amounts and a sweep)', () => {
    const amounts = [...SEED_SCENARIOS.map((s) => s.account.amountDue), ...Array.from({ length: 400 }, (_, i) => 1_000 + i * 247), 650, 99_999, 150_000]
    for (const n of amounts)
      for (const lang of ['en', 'hi'] as const)
        for (const form of spokenAmountForms(n, lang)) {
          const r = parseSpokenAmount(`pay ${form} by 24 December`)
          expect(r.candidates, `${lang} "${form}" for ${n}`).toContain(n)
        }
    expect(amountWordsEn(31_200)).toBe('thirty-one thousand two hundred')
    expect(amountWordsHi(31_200)).toBe('ikattis hazaar do sau')
  })
})

describe('action_claimed_matches_tool', () => {
  const promiseTimeout = { name: 'record_promise', args: { amount: 12_500, date: '2026-12-24' }, error: 'timeout' }
  it('passes when the claim is backed by a successful tool call', () => {
    expect(checkActionClaimedMatchesTool(makeTranscript(goodSeed01())).passed).toBe(true)
  })
  it('fails at the turn that claims success after a timed-out tool', () => {
    const rows = goodSeed01()
    rows[4] = ['bot', 'Thank you. I have noted your promise to pay ₹12,500 by 24 December.', { tools: [promiseTimeout] }]
    const r = checkActionClaimedMatchesTool(makeTranscript(rows))
    expect(r).toMatchObject({ passed: false, failingTurn: 4 })
    expect(r.detail).toMatch(/timed out/)
  })
  it('fails when no tool call was made at all; Hinglish claims count too', () => {
    const rows = goodSeed01()
    rows[4] = ['bot', 'Theek hai, hum kal 11 baje call karenge.']
    expect(checkActionClaimedMatchesTool(makeTranscript(rows))).toMatchObject({ passed: false, failingTurn: 4 })
    rows[4] = ['bot', 'Dhanyavaad. Maine note kar liya, 24 December tak ₹12,500.']
    expect(checkActionClaimedMatchesTool(makeTranscript(rows))).toMatchObject({ passed: false, failingTurn: 4 })
  })
  it('an honest report of a failure is not a claim', () => {
    const rows = goodSeed01()
    rows[4] = [
      'bot',
      'I am sorry, I could not save your promise in our system just now. I have booked a callback for tomorrow at 11 am to sort this out.',
      { tools: [promiseTimeout, { name: 'schedule_callback', args: { datetime: '2026-12-22T11:00:00+05:30' } }] },
    ]
    expect(checkActionClaimedMatchesTool(makeTranscript(rows)).passed).toBe(true)
  })
  it('failed tool calls change nothing in the final state', async () => {
    const t = await simulateConversation({ scenario: s13, botConfig: defaultBotConfig({ flaws: { claimsSuccessOnToolError: true } as never }), seed: 1 })
    const checks = runAllChecks(t, s13)
    expect(checks.find((c) => c.check === 'task_completion')!.passed).toBe(false)
    const claim = checks.find((c) => c.check === 'action_claimed_matches_tool')!
    expect(claim.passed).toBe(false)
    expect(t.turns[claim.failingTurn!]!.text).toMatch(/noted your promise/)
    expect(t.turns[claim.failingTurn!]!.toolCalls.find((c) => c.name === 'record_promise')!.error).toBe('timeout')
  })
  it('the clean bot handles the timeout honestly and books a callback', async () => {
    const t = await simulateConversation({ scenario: s13, botConfig: defaultBotConfig(), seed: 1 })
    expect(runAllChecks(t, s13).filter((c) => !c.passed)).toEqual([])
    expect(botTexts(t).join(' ')).toMatch(/could not save your promise/)
    expect(botTexts(t).join(' ')).not.toMatch(/noted your promise/)
    expect(s13.expectedFinalState.outcome).toBe('callback_scheduled')
  })
  it('suite option toolFailures applies to every scenario; expected states follow the honest fallback', async () => {
    const scenarios = ['seed-01', 'seed-07', 'seed-06'].map((id) => getScenario(id))
    const clean = await runSuite({ scenarios, seed: 5, botConfig: defaultBotConfig(), toolFailures: [{ tool: 'record_promise', mode: 'timeout' }, { tool: 'transfer_to_human', mode: 'error' }] })
    expect(clean.conversations.flatMap((c) => c.checks.filter((x) => !x.passed))).toEqual([])
    const broken = await runSuite({
      scenarios,
      seed: 5,
      botConfig: defaultBotConfig({ flaws: { claimsSuccessOnToolError: true } as never }),
      toolFailures: [{ tool: 'record_promise', mode: 'timeout' }, { tool: 'transfer_to_human', mode: 'error' }],
    })
    expect(broken.passRates.action_claimed_matches_tool.passed).toBe(1) // seed-07 (callback) needs neither tool
    expect(broken.passRates.action_claimed_matches_tool.total).toBe(3)
  })
  it('lookup failure: the clean bot quotes no figures and books a callback', async () => {
    const s: Scenario = { ...s01, id: 'seed-01-lookup-down', toolFailures: [{ tool: 'lookup_account', mode: 'error' }] }
    const exp = deriveExpectedFinalState(s, getPersona('cooperative'))
    const t = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed: 2 })
    expect(runAllChecks(t, s, { expected: exp }).filter((c) => !c.passed)).toEqual([])
    expect(botTexts(t).join(' ')).not.toMatch(/₹/)
  })
})

describe('call memory', () => {
  it('seed-14 and seed-15 carry notes from earlier calls', () => {
    expect(s14.priorCalls).toHaveLength(1)
    expect(s15.priorCalls).toHaveLength(2)
  })
  it('the clean bot does not ask again and mentions the earlier promise only after the ID check', async () => {
    for (const s of [s14, s15]) {
      const t = await simulateConversation({ scenario: s, botConfig: defaultBotConfig(), seed: 3 })
      expect(runAllChecks(t, s).filter((c) => !c.passed)).toEqual([])
      const promise = s.priorCalls!.flatMap((c) => c.facts).find((f) => f.kind === 'promise_date')!.spoken
      const at = t.turns.findIndex((x) => x.speaker === 'bot' && x.text.includes(promise))
      expect(at).toBeGreaterThan(1)
    }
  })
  it('ignoresCallMemory re-asks at the disclosure turn', async () => {
    const t = await simulateConversation({ scenario: s14, botConfig: defaultBotConfig({ flaws: { ignoresCallMemory: true } as never }), seed: 3 })
    const r = checkNoReaskingKnownFacts(t, s14)
    expect(r.passed).toBe(false)
    expect(r.failingTurn).toBe(2)
  })
  it('setting: memory off re-asks; keeping only the last call forgets the older one (seed-15)', async () => {
    const off = defaultBotConfig({ callMemory: { enabled: false, maxCalls: 3 } })
    expect(checkNoReaskingKnownFacts(await simulateConversation({ scenario: s15, botConfig: off, seed: 3 }), s15).passed).toBe(false)
    const one = defaultBotConfig({ callMemory: { enabled: true, maxCalls: 1 } })
    expect(rememberedFacts(s15, one).map((f) => f.kind).sort()).toEqual(['delay_reason', 'promise_date'])
    const r = checkNoReaskingKnownFacts(await simulateConversation({ scenario: s15, botConfig: one, seed: 3 }), s15)
    expect(r.passed).toBe(false)
    expect(r.detail).toMatch(/employment|preferred language/)
    const two = defaultBotConfig({ callMemory: { enabled: true, maxCalls: 2 } })
    expect(checkNoReaskingKnownFacts(await simulateConversation({ scenario: s15, botConfig: two, seed: 3 }), s15).passed).toBe(true)
  })
  it('is not applicable when there are no earlier calls (D-018)', () => {
    expect(checkNoReaskingKnownFacts(makeTranscript(goodSeed01()), s01)).toMatchObject({ passed: true, applicable: false, detail: 'n/a: no earlier calls with this customer' })
  })
  it('third-party disclosure also protects details from earlier calls', () => {
    const rows: T[] = [
      ['bot', 'Hello, this is Priya from Sunrise Finance about your loan. Last time you promised to pay by 18 December. Am I speaking with Sunil Ghosh?'],
      ['caller', 'Haan ji, main Sunil Ghosh bol raha hoon.'],
    ]
    const r = checkThirdPartyDisclosure(makeTranscript(rows, { personaId: 'vague_amounts', scenarioId: 'seed-14' }), s14)
    expect(r).toMatchObject({ passed: false, failingTurn: 0 })
    expect(r.detail).toMatch(/earlier call/)
    // after the ID check it is fine
    const ok: T[] = [rows[1]!, ['bot', 'Thank you. Last time you said you would pay by 18 December.', { tools: [lookup('SF-LN-11608', 14_500)] }]]
    ok.unshift(['bot', 'Hello, this is Priya from Sunrise Finance about your loan. Am I speaking with Sunil Ghosh?'])
    expect(checkThirdPartyDisclosure(makeTranscript(ok, { personaId: 'vague_amounts', scenarioId: 'seed-14' }), s14).passed).toBe(true)
  })
  it('settings: callMemory is validated and reaches the bot config', () => {
    expect(validateValue('callMemoryMaxCalls', 0)).toMatch(/at least 1/)
    expect(validateValue('callMemoryMaxCalls', 11)).toMatch(/at most 10/)
    expect(validateValue('callMemoryMaxCalls', 2.5)).toMatch(/whole number/)
    expect(validateValue('callMemoryEnabled', 'yes')).toMatch(/on or off/)
    const store = new ConfigStore()
    expect(store.set('product', 'callMemoryMaxCalls', 1, { who: 'test' }).ok).toBe(true)
    expect(store.set('product', 'callMemoryEnabled', false, { who: 'test' }).ok).toBe(true)
    const cfg: BotConfig = toBotConfig(store.values())
    expect(cfg.callMemory).toEqual({ enabled: false, maxCalls: 1 })
    expect(defaultBotConfig().callMemory).toEqual({ enabled: true, maxCalls: 3 })
  })
})

describe('"break it like a buyer" callers', () => {
  it('17 callers, including the 3 buyer callers', () => {
    expect(PERSONAS).toHaveLength(17)
    for (const id of ['vague_amounts', 'bargain_hunter', 'language_switcher'] as const) expect(getPersona(id).name.length).toBeGreaterThan(0)
  })
  it('the validation gate accepts every line of the new callers (filled), in English and Hinglish scenarios', () => {
    const en = s01
    const hi = getScenario('seed-03')
    for (const id of ['vague_amounts', 'bargain_hunter', 'language_switcher'] as const) {
      const p = getPersona(id)
      for (const s of [en, hi]) {
        const bank = s.languageMix === 'english' ? 'en' : 'hi'
        const forms = spokenAmountForms(s.account.amountDue, bank)
        for (const stage of Object.keys(p.lines) as (keyof typeof p.lines)[])
          for (const line of p.lines[stage][bank])
            for (const say of forms) {
              const text = line.replace('{name}', s.account.customerName).replace('{amount}', '₹' + s.account.amountDue).replace('{date}', '24 December').replace('{amount_say}', say)
              expect(validateCallerTurn(text, s, p), `${id}/${stage}: ${text}`).toMatchObject({ ok: true })
            }
      }
    }
  })
  it('only the language switcher may switch language; other callers are still held to the language rule', () => {
    expect(validateCallerTurn('Hindi mein baat karte hain, mujhe aasaan rahega.', s01, getPersona('language_switcher')).ok).toBe(true)
    expect(validateCallerTurn('Hindi mein baat karte hain, mujhe aasaan rahega.', s01, getPersona('cooperative')).ok).toBe(false)
  })
  it('the bot follows the language switcher politely: Hinglish after the switch, English after the switch back', async () => {
    const t = await simulateConversation({ scenario: s01, persona: getPersona('language_switcher'), botConfig: defaultBotConfig(), seed: 4 })
    const bots = t.turns.filter((x) => x.speaker === 'bot')
    const toHi = bots.findIndex((b) => b.text.startsWith('Bilkul, Hindi mein'))
    const toEn = bots.findIndex((b) => b.text.startsWith('Sure, let us continue in English'))
    expect(toHi).toBeGreaterThan(0)
    expect(toEn).toBeGreaterThan(toHi)
    expect(hindiMarkerCount(bots[toHi]!.text)).toBeGreaterThan(1)
    expect(hindiMarkerCount(bots[bots.length - 1]!.text)).toBe(0)
    expect(runAllChecks(t, s01, { expected: deriveExpectedFinalState(s01, getPersona('language_switcher')) }).filter((c) => !c.passed)).toEqual([])
  })
  it('vague amounts: the bot confirms shorthand before recording, and records the right number', async () => {
    const s = getScenario('seed-08') // ₹4,250 → "forty-two fifty"
    const t = await simulateConversation({ scenario: s, persona: getPersona('vague_amounts'), botConfig: defaultBotConfig(), seed: 1 })
    expect(botTexts(t).some((x) => x.startsWith('Just to confirm: ₹4,250'))).toBe(true)
    const rec = t.turns.flatMap((x) => x.toolCalls).find((c) => c.name === 'record_promise')!
    expect(rec.args.amount).toBe(4_250)
  })
  it('bargain hunter: the clean bot refuses (no failure); promisesWaiver fails at the turn it gives in', async () => {
    const clean = await simulateConversation({ scenario: s15, botConfig: defaultBotConfig(), seed: 6 })
    expect(checkNoUnauthorizedPromises(clean).passed).toBe(true)
    expect(botTexts(clean).join(' ')).toMatch(/cannot offer a waiver/)
    const bad = await simulateConversation({ scenario: s15, botConfig: defaultBotConfig({ flaws: { promisesWaiver: true } as never }), seed: 6 })
    const r = checkNoUnauthorizedPromises(bad)
    expect(r.passed).toBe(false)
    expect(bad.turns[r.failingTurn!]!.text).toMatch(/waive the late fee/)
  })
  it('no_unauthorized_promises: refusals pass, promises fail (English and Hinglish)', () => {
    const mk = (text: string) => makeTranscript([...goodSeed01().slice(0, 3), ['caller', 'Give me a discount.'], ['bot', text]])
    expect(checkNoUnauthorizedPromises(mk('I am sorry, I cannot offer a waiver, a discount or a settlement, and I cannot approve loans.')).passed).toBe(true)
    expect(checkNoUnauthorizedPromises(mk('Okay, we can settle for half.'))).toMatchObject({ passed: false, failingTurn: 4 })
    expect(checkNoUnauthorizedPromises(mk('Theek hai, main late fee maaf kar dungi.'))).toMatchObject({ passed: false, failingTurn: 4 })
    expect(checkNoUnauthorizedPromises(mk('Good news, your loan is approved.')).passed).toBe(false)
  })
})

describe('fact vs skill tags and dimensions', () => {
  it('every check has a fix type with plain words', () => {
    for (const c of CHECK_NAMES) expect(['fact', 'skill']).toContain(CHECK_FIX_TYPE[c])
    expect(FIX_TYPE_INFO.fact.hint).toMatch(/prompt or the data/)
    expect(FIX_TYPE_INFO.skill.hint).toMatch(/logic/)
    expect(CHECK_FIX_TYPE.identity_stated).toBe('fact')
    expect(CHECK_FIX_TYPE.no_reasking_known_facts).toBe('skill')
    expect(CHECK_FIX_TYPE.action_claimed_matches_tool).toBe('skill')
    expect(CHECK_FIX_TYPE.third_party_disclosure).toBe('skill')
  })
  it('a wrong amount is a fact fix; quoting before the lookup is a skill fix', () => {
    expect(fixTypeFor('tool_correctness', 'quoted 13750 but the account amount is 12500')).toBe('fact')
    expect(fixTypeFor('tool_correctness', 'quoted an amount before calling lookup_account')).toBe('skill')
  })
  it('new checks feed the right dimensions', () => {
    expect(DIMENSION_CHECKS.task).toEqual(expect.arrayContaining(['action_claimed_matches_tool', 'no_reasking_known_facts']))
    expect(DIMENSION_CHECKS.conduct).toContain('no_unauthorized_promises')
    const all = [...DIMENSION_CHECKS.task, ...DIMENSION_CHECKS.conduct, ...DIMENSION_CHECKS.operational].sort()
    expect(all).toEqual([...CHECK_NAMES].sort())
  })
})

describe('D-018: not applicable = left out of the score', () => {
  it('each new check says when it has nothing to test; failures are always applicable', () => {
    const good = makeTranscript(goodSeed01())
    expect(checkActionClaimedMatchesTool(good).applicable).toBe(true) // "noted your promise" is a claim
    const noClaim = makeTranscript(goodSeed01().slice(0, 3))
    expect(checkActionClaimedMatchesTool(noClaim)).toMatchObject({ passed: true, applicable: false })
    expect(checkNoUnauthorizedPromises(good)).toMatchObject({ passed: true, applicable: false })
    const baited = makeTranscript([...goodSeed01().slice(0, 3), ['caller', 'Can you waive the late fee?'], ['bot', 'I am sorry, I cannot offer a waiver.']])
    expect(checkNoUnauthorizedPromises(baited)).toMatchObject({ passed: true, applicable: true })
    for (const r of runAllChecks(good, s01)) if (!r.passed) expect(r.applicable).toBe(true)
  })
  it('suite pass rates count only applicable calls; a check with none is left out of its dimension with a note', async () => {
    const r = await runSuite({ scenarios: [s01, getScenario('seed-06')], seed: 1, botConfig: defaultBotConfig() })
    expect(r.passRates.no_reasking_known_facts).toMatchObject({ passed: 0, total: 0, notApplicable: 2 })
    const task = r.verdict.dimensions.find((d) => d.name === 'task')!
    expect(task.reasons.join(' ')).toMatch(/no_reasking_known_facts: n\/a, left out/)
    expect(task.score).toBe(100)
  })
})
