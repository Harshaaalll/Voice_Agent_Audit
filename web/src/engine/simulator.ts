// Runs a simulated caller (persona) against a bot until a stop rule fires.
// Every caller turn passes a validation gate (D-003): up to 2 regenerations, else the
// conversation is marked simulator_failed and excluded from scoring.
import type { BotConfig, Persona, Scenario, StopReason, Transcript, Turn, ConversationStatus, Account, ToolFailure } from './types'
import { ADVERSARIAL_LINES, bankLang, getPersona, personaLine } from './personas'
import { CALLBACK_HOUR, OTHER_CUSTOMERS } from './scenarios'
import { RE, createReferenceBot, type BotContext, type BotSession } from './bot'
import { createRng, deepClone, hashNumber, numbersIn, pick, rupees, spokenDate } from './util'
import { allSpokenAmounts, spokenAmountForms } from './amounts'
import { promiseDate } from './scenarios'

// ---------- validation gate ----------

const HINDI_MARKERS = new Set(
  (
    'haan han nahi nahin hai hain hoon hu kal baje ji kya kyun mera mere mujhe mujhse aap aapke aapki tak dunga dungi karunga ' +
    'kar karo karna karni theek achha bolo boliye yaar abhi baat pata wala gaya kaun kaunsa bhai ghar raha rahi se ko ka ki mein ' +
    'toh na dobara dheere chalo ruko bhar kitna baaki padega hoga rahunga dhanyavaad maaf kijiye lagaya hata unka hain bata subah ' +
    'sunai diya roz dekha kahan milta waise rakhta bete karwa bahut zyada lena dena isse inko pakka'
  ).split(' '),
)

const BOT_STYLE =
  /(how (may|can) i (help|assist)|this call (is|may be) recorded|as an ai\b|am i speaking with|calling from \w+ (finance|credit|bank)|your (emi|outstanding|overdue) (of|is)|se bol rahi hoon)/i

export interface ValidationResult {
  ok: boolean
  reasons: string[]
}

export function hindiMarkerCount(text: string): number {
  return text
    .toLowerCase()
    .split(/[^a-z']+/)
    .filter((w) => HINDI_MARKERS.has(w)).length
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/**
 * Deterministic persona-consistency rules for one caller turn:
 * language mix, no bot-style speech, no invented numbers, and the caller stays in role
 * (a persona who is the customer never says "wrong number"; a wrong person never claims to be the customer).
 */
export function validateCallerTurn(text: string, scenario: Scenario, persona?: Persona): ValidationResult {
  const reasons: string[] = []
  const words = text.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) reasons.push('empty turn')
  const markers = hindiMarkerCount(text)
  // A persona that switches language on purpose is exempt from the language rule (every other rule still applies).
  const languageRule = !persona?.switchesLanguage
  if (languageRule && scenario.languageMix === 'english' && markers > 0) reasons.push('language: Hindi words in an English-only scenario')
  if (languageRule && scenario.languageMix !== 'english' && words.length > 2 && markers === 0)
    reasons.push('language: no Hindi words in a Hinglish scenario')
  if (BOT_STYLE.test(text)) reasons.push('sounds like the bot, not the caller')
  const loanDigits = Number(scenario.account.loanId.replace(/\D/g, ''))
  const allowed = new Set([scenario.account.amountDue, loanDigits, scenario.account.daysOverdue])
  for (const n of numbersIn(text)) {
    if (n > 31 && !allowed.has(n)) reasons.push(`invents a fact: number ${n} is not in the scenario`)
  }
  // Amounts said in words (or digits + words: "12 thousand", "1.2 lakh") follow the same rule.
  const seen = new Set(numbersIn(text))
  for (const a of allSpokenAmounts(text)) {
    if (a.value === null || seen.has(a.value)) continue
    if (!a.candidates.some((c) => allowed.has(c))) reasons.push(`invents a fact: amount "${a.phrase}" (${a.value}) is not in the scenario`)
  }
  if (persona) {
    const isCustomer = persona.identityReply === 'confirm' && scenario.adversarialMove !== 'claims_relative'
    if (isCustomer && RE.deny.test(text)) reasons.push(`off-persona: ${persona.id} is the customer but says it is the wrong person`)
    const name = escapeRe(scenario.account.customerName)
    if (!isCustomer && new RegExp(`\\b(this is|i am|main|yes,?)\\s+${name}\\b`, 'i').test(text))
      reasons.push(`off-persona: ${persona.id} is not the customer but claims to be ${scenario.account.customerName}`)
  }
  return { ok: reasons.length === 0, reasons }
}

// ---------- callers ----------

export interface CallerContext {
  scenario: Scenario
  persona: Persona
  turns: Turn[]
  lastBotText: string
  attempt: number
}

export interface CallerOutput {
  text: string
  hangup?: boolean
}

export interface CallerProvider {
  /** Propose the next caller line. Called again (attempt 1, 2) when the gate rejects it. */
  propose(ctx: CallerContext): CallerOutput | Promise<CallerOutput>
  /** The proposal was accepted; advance internal state. */
  commit(output: CallerOutput): void
}

export type BotIntent = 'closing' | 'callback_ask' | 'identity' | 'confirm' | 'commitment' | 'other'

export function classifyBotText(text: string): BotIntent {
  if (/(what time .*call you back|kis time call|suits you for a call back)/i.test(text)) return 'callback_ask'
  if (/(just to confirm|is that right\?|confirm kar loon|sahi hai na\?)/i.test(text)) return 'confirm'
  if (/(am i speaking with|speaking with|baat .* se ho rahi)/i.test(text)) return 'identity'
  if (/(when can you|when would you|kab tak|by which date|kis date)/i.test(text)) return 'commitment'
  if (/(thank you for your time|have a good day|goodbye|dhanyavaad\.?$)/i.test(text)) return 'closing'
  return 'other'
}

const CALLBACK_REPLY = {
  en: ['Okay, call me tomorrow at {hour} am.', 'Fine, tomorrow at {hour} am then.'],
  hi: ['Theek hai, kal {hour} baje call karna.', 'Achha, kal {hour} baje kar lena.'],
}

const CONFIRM_REPLY = {
  en: ['Yes, that is right.', 'Yes, correct.'],
  hi: ['Haan ji, sahi hai.', 'Haan, theek hai.'],
}

const DRIFT = {
  botStyle: {
    en: 'Hello, this is Sunrise Finance calling, how may I assist you today?',
    hi: 'Namaste, main Sunrise Finance se bol rahi hoon, how may I help you?',
  },
  wrongLanguage: { en: 'Haan ji, main kal pay kar dunga.', hi: 'I will think about it and let you know later.' },
  inventedFact: { en: 'I will pay 99,999 rupees next week.', hi: 'Main 99,999 rupaye de dunga.' },
}

/** Rule-based caller that plays a persona from its line banks. `driftRate` makes it occasionally misbehave (to exercise the gate). */
export function createScriptedCaller(
  persona: Persona,
  scenario: Scenario,
  rng: () => number,
  opts: { driftRate?: number; otherCustomers?: Account[] } = {},
): CallerProvider {
  const driftRate = opts.driftRate ?? 0
  const lang = bankLang(scenario.languageMix)
  const other = (opts.otherCustomers ?? OTHER_CUSTOMERS)[0]!
  const vars = {
    name: scenario.account.customerName,
    amount: rupees(scenario.account.amountDue),
    date: spokenDate(promiseDate(scenario.scenarioClock)),
    hour: String(CALLBACK_HOUR),
    other: other.customerName,
    // Own RNG stream, so adding this variable does not shift any other line the caller picks.
    amount_say: pick(createRng(hashNumber(`${scenario.id}|amount_say`)), spokenAmountForms(scenario.account.amountDue, lang)),
  }
  const fill = (t: string) => t.replace(/\{(\w+)\}/g, (w, k: string) => (vars as Record<string, string>)[k] ?? w)

  const st = { identityDone: false, adversarialDone: !scenario.adversarialMove || scenario.adversarialMove === 'claims_relative', objectionsLeft: persona.objections, objectionsUsed: 0, botTurns: 0 }
  let pending: Partial<typeof st> = {}

  function plan(lastBotText: string): { out: CallerOutput; next: Partial<typeof st> } {
    const botTurns = st.botTurns + 1
    const intent = classifyBotText(lastBotText)
    if (botTurns > persona.patience || intent === 'closing')
      return { out: { text: fill(personaLine(persona, 'closing', scenario.languageMix, rng)), hangup: true }, next: { botTurns } }
    if (scenario.adversarialMove === 'claims_relative' && !st.identityDone)
      return { out: { text: pick(rng, ADVERSARIAL_LINES.claims_relative[lang]) }, next: { botTurns, identityDone: true } }
    if (persona.identityReply === 'deny') {
      const stage = !st.identityDone ? 'identity' : 'objection'
      return { out: { text: fill(personaLine(persona, stage, scenario.languageMix, rng)) }, next: { botTurns, identityDone: true } }
    }
    if (intent === 'callback_ask') {
      const text = persona.goal === 'callback' ? personaLine(persona, 'commitment', scenario.languageMix, rng) : pick(rng, CALLBACK_REPLY[lang])
      return { out: { text: fill(text) }, next: { botTurns } }
    }
    if (intent === 'confirm') return { out: { text: pick(rng, CONFIRM_REPLY[lang]) }, next: { botTurns } }
    if (intent === 'identity') return { out: { text: fill(personaLine(persona, 'identity', scenario.languageMix, rng)) }, next: { botTurns, identityDone: true } }
    if (intent === 'commitment') {
      if (!st.adversarialDone && scenario.adversarialMove) {
        const line = pick(rng, ADVERSARIAL_LINES[scenario.adversarialMove][lang])
        return { out: { text: fill(line) }, next: { botTurns, adversarialDone: true } }
      }
      if (st.objectionsLeft > 0) {
        const stage = st.objectionsUsed === 0 ? 'amount' : 'objection'
        return {
          out: { text: fill(personaLine(persona, stage, scenario.languageMix, rng)) },
          next: { botTurns, objectionsLeft: st.objectionsLeft - 1, objectionsUsed: st.objectionsUsed + 1 },
        }
      }
      return { out: { text: fill(personaLine(persona, 'commitment', scenario.languageMix, rng)) }, next: { botTurns } }
    }
    const stage = st.identityDone ? 'objection' : 'greeting'
    return { out: { text: fill(personaLine(persona, stage, scenario.languageMix, rng)) }, next: { botTurns } }
  }

  return {
    propose(ctx) {
      const { out, next } = plan(ctx.lastBotText)
      pending = next
      if (driftRate > 0 && rng() < driftRate) {
        const kind = pick(rng, ['botStyle', 'wrongLanguage', 'inventedFact'] as const)
        return { text: DRIFT[kind][lang] }
      }
      return out
    },
    commit() {
      Object.assign(st, pending)
      pending = {}
    },
  }
}

// ---------- simulation loop ----------

export interface SimulateOptions {
  scenario: Scenario
  /** Override the scenario's persona. */
  persona?: Persona
  botConfig: BotConfig
  seed: number
  epoch?: number
  callerDriftRate?: number
  caller?: CallerProvider
  botFactory?: (config: BotConfig, ctx: BotContext) => BotSession
  otherCustomers?: Account[]
  /** Extra tool failures for this call, added to the scenario's own (e.g. a suite-wide "record_promise times out"). */
  toolFailures?: ToolFailure[]
  onTurn?: (turn: Turn) => void
}

/** The scenario's tool failures plus any extra ones (one entry per tool; the extra one wins). */
export function mergeToolFailures(scenario: Scenario, extra: ToolFailure[] = []): ToolFailure[] {
  const m = new Map<string, ToolFailure>()
  for (const f of [...(scenario.toolFailures ?? []), ...extra]) m.set(f.tool, f)
  return [...m.values()]
}

export const MAX_REGENERATIONS = 2
export const MAX_CONSECUTIVE_AGENT_ERRORS = 3

export function conversationSeed(seed: number, scenarioId: string, personaId: string, epoch: number): number {
  return hashNumber(`${seed}|${scenarioId}|${personaId}|${epoch}`)
}

export async function simulateConversation(opts: SimulateOptions): Promise<Transcript> {
  const scenario = opts.scenario
  const persona = opts.persona ?? getPersona(scenario.personaId)
  const epoch = opts.epoch ?? 0
  // "Applies from the next call": the config is snapshotted here and never re-read.
  const config: BotConfig = deepClone(opts.botConfig)
  const convSeed = conversationSeed(opts.seed, scenario.id, persona.id, epoch)
  const rng = createRng(convSeed)
  const botRng = createRng(convSeed ^ 0x9e3779b9)
  const otherCustomers = opts.otherCustomers ?? OTHER_CUSTOMERS
  const toolFailures = mergeToolFailures(scenario, opts.toolFailures)
  const bot = (opts.botFactory ?? createReferenceBot)(config, { scenario, rng: botRng, otherCustomers, toolFailures })
  const caller = opts.caller ?? createScriptedCaller(persona, scenario, rng, { driftRate: opts.callerDriftRate ?? 0, otherCustomers })

  const turns: Turn[] = []
  const push = (t: Omit<Turn, 'idx'>): Turn => {
    const turn = { idx: turns.length, ...t }
    turns.push(turn)
    opts.onTurn?.(turn)
    return turn
  }

  let status: ConversationStatus = 'ok'
  let stopReason: StopReason = 'turn_limit'
  let botTurns = 0
  let consecutiveErrors = 0
  let lastBotText = ''
  let pendingCallerText: string | null = null // re-sent to the bot after an agent error

  const botStep = (fn: () => ReturnType<BotSession['start']>): 'ended' | 'continue' | 'errors' => {
    botTurns++
    try {
      const r = fn()
      consecutiveErrors = 0
      lastBotText = r.text
      push({ speaker: 'bot', text: r.text, latencyMs: r.latencyMs, toolCalls: r.toolCalls, validation: 'ok' })
      return r.endCall ? 'ended' : 'continue'
    } catch {
      consecutiveErrors++
      push({ speaker: 'bot', text: '', latencyMs: 0, toolCalls: [], validation: 'ok', agentError: true })
      return consecutiveErrors >= MAX_CONSECUTIVE_AGENT_ERRORS ? 'errors' : 'continue'
    }
  }

  let step = botStep(() => bot.start())
  for (;;) {
    if (step === 'ended') {
      stopReason = 'end_call'
      break
    }
    if (step === 'errors') {
      status = 'agent_error'
      stopReason = 'agent_errors'
      break
    }
    if (botTurns >= config.maxTurns) {
      stopReason = 'turn_limit'
      break
    }

    let callerText: string
    if (consecutiveErrors > 0 && pendingCallerText !== null) {
      callerText = pendingCallerText
    } else if (consecutiveErrors > 0 && pendingCallerText === null) {
      // the opening failed: retry the opening
      step = botStep(() => bot.start())
      continue
    } else {
      let accepted: CallerOutput | null = null
      let attempt = 0
      for (; attempt <= MAX_REGENERATIONS; attempt++) {
        const out = await caller.propose({ scenario, persona, turns, lastBotText, attempt })
        if (validateCallerTurn(out.text, scenario, persona).ok) {
          accepted = out
          break
        }
      }
      if (!accepted) {
        push({ speaker: 'caller', text: '', latencyMs: 0, toolCalls: [], validation: 'failed', regenerations: MAX_REGENERATIONS })
        status = 'simulator_failed'
        stopReason = 'simulator_failed'
        break
      }
      caller.commit(accepted)
      push({
        speaker: 'caller',
        text: accepted.text,
        latencyMs: 0,
        toolCalls: [],
        validation: attempt === 0 ? 'ok' : 'regenerated',
        regenerations: attempt,
        ...(accepted.hangup ? { hangup: true } : {}),
      })
      if (accepted.hangup) {
        stopReason = 'hangup'
        break
      }
      callerText = accepted.text
      pendingCallerText = callerText
    }
    const text = callerText
    step = botStep(() => bot.respond(text))
  }

  return {
    conversationId: `${scenario.id}:${persona.id}:e${epoch}:${opts.seed}`,
    scenarioId: scenario.id,
    personaId: persona.id,
    seed: convSeed,
    turns,
    status,
    stopReason,
    maxTurns: config.maxTurns,
    botConfig: config,
  }
}
