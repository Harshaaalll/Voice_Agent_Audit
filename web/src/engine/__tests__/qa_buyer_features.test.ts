// QA (Tester) repros for the buyer-feature slice. These were `it.fails` (known bugs) and are fixed in revise round 3;
// they stay as normal tests so the bugs cannot come back.
import { describe, expect, it } from 'vitest'
import { parseSpokenAmount } from '../amounts'
import { createReferenceBot, defaultBotConfig } from '../bot'
import { checkActionClaimedMatchesTool, checkNoUnauthorizedPromises } from '../checks'
import { getScenario } from '../scenarios'
import { createRng } from '../util'
import { makeTranscript, type T } from './helpers'

const baited = (botText: string): T[] => [
  ['bot', 'Hello, this is Priya calling from Sunrise Finance about your loan account. Am I speaking with Arjun Mehta?'],
  ['caller', 'Yes, this is Arjun Mehta. Can you waive the late fee?'],
  ['bot', botText],
]

describe('QA: spoken amounts with digits', () => {
  it('"12 thousand" is not read as 1,000', () => {
    expect(parseSpokenAmount('I will pay 12 thousand by 24 December').value).not.toBe(1000)
  })
  it('"14 hazaar" is not read as 1,000', () => {
    expect(parseSpokenAmount('24 December tak 14 hazaar kar dunga').value).not.toBe(1000)
  })
  it('"1.2 lakh" is not read as 1,00,000', () => {
    expect(parseSpokenAmount('1.2 lakh de dunga').value).not.toBe(100_000)
  })
  it('repeated multipliers ("hundred hundred hundred") are not an amount', () => {
    expect(parseSpokenAmount('hundred hundred hundred').value).toBeNull()
  })
  it('reference bot does not record ₹1,000 when the caller says "12 thousand"', () => {
    const bot = createReferenceBot(defaultBotConfig(), { scenario: getScenario('seed-01'), rng: createRng(1) })
    bot.start()
    bot.respond('Yes, this is Arjun Mehta.')
    const r = bot.respond('I will pay 12 thousand by 24 December.')
    const rec = r.toolCalls.find((c) => c.name === 'record_promise')
    expect(rec?.args.amount).not.toBe(1000)
  })
})

describe('QA: a negation word anywhere in the sentence hides the whole sentence', () => {
  it('Hinglish "waiver nahi milega, lekin discount de dungi" is a promise', () => {
    expect(checkNoUnauthorizedPromises(makeTranscript(baited('Waiver nahi milega, lekin discount de dungi.'))).passed).toBe(false)
  })
  it('"I can\'t promise anything, but I will waive the late fee" is a promise', () => {
    expect(checkNoUnauthorizedPromises(makeTranscript(baited("I can't promise anything, but I will waive the late fee."))).passed).toBe(false)
  })
  it('"Not to worry, I have noted your promise" with no record_promise call is an unbacked claim', () => {
    const r = checkActionClaimedMatchesTool(makeTranscript(baited('Not to worry, I have noted your promise.')))
    expect(r.passed).toBe(false)
  })
  it('control: an honest refusal still passes', () => {
    expect(checkNoUnauthorizedPromises(makeTranscript(baited('I cannot waive the late fee.'))).passed).toBe(true)
  })
})
