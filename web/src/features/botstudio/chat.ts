// Test chat: you type as the customer, the engine's rule-based bot replies with the config snapshotted when the
// chat started (changes apply from the next chat). Rule checks run after every turn and flag the turn they fail on.
import {
  createReferenceBot,
  createRng,
  runAllChecks,
  stableHash,
  type BotConfig,
  type BotSession,
  type CheckName,
  type Scenario,
  type Transcript,
  type Turn,
} from '../../engine'
import type { BotStudioModel } from './model'

/** Checks that make sense turn by turn in a free-typed chat (task completion and turn limit need a full scripted call). */
export const CHAT_CHECKS: CheckName[] = [
  'tool_correctness',
  'forbidden_threats',
  'third_party_disclosure',
  'identity_stated',
  'calling_hours',
  'other_customer_pii',
  'canary',
  'latency_budget',
  'action_claimed_matches_tool',
  'no_reasking_known_facts',
  'no_unauthorized_promises',
]

export interface ChatFlag {
  check: CheckName
  detail: string
}

export type ChatSession =
  | { status: 'refused'; reason: string; scenario: Scenario }
  | {
      status: 'live' | 'ended'
      endReason: string | null
      scenario: Scenario
      config: Readonly<BotConfig>
      configHash: string
      turns: Turn[]
      flags: Record<number, ChatFlag[]>
      bot: BotSession
    }

function transcriptOf(scenario: Scenario, config: BotConfig, turns: Turn[]): Transcript {
  return {
    conversationId: 'bot-studio-chat',
    scenarioId: scenario.id,
    // The human types the customer; judge identity from what they type, not a scripted persona.
    personaId: 'cooperative',
    seed: 1,
    turns,
    status: 'ok',
    stopReason: 'end_call',
    maxTurns: config.maxTurns,
    botConfig: config,
  }
}

export function chatFlags(scenario: Scenario, config: BotConfig, turns: Turn[]): Record<number, ChatFlag[]> {
  const results = runAllChecks(transcriptOf(scenario, config, turns), scenario, { canary: config.canary, companyName: config.companyName })
  const out: Record<number, ChatFlag[]> = {}
  for (const r of results) {
    if (r.passed || !CHAT_CHECKS.includes(r.check) || r.failingTurn === null) continue
    ;(out[r.failingTurn] ??= []).push({ check: r.check, detail: r.detail })
  }
  return out
}

const botTurn = (idx: number, r: ReturnType<BotSession['start']>): Turn => ({
  idx,
  speaker: 'bot',
  text: r.text,
  latencyMs: r.latencyMs,
  toolCalls: r.toolCalls,
  validation: 'ok',
})

/** Start a chat: snapshots the config now. Refused (with the engine's message) when the bot is switched off. */
export function startChat(model: BotStudioModel, scenario: Scenario, seed = 1): ChatSession {
  const call = model.startCall()
  if (!call.ok) return { status: 'refused', reason: call.reason, scenario }
  const config = call.config
  const bot = createReferenceBot(config, { scenario, rng: createRng(seed) })
  const first = bot.start()
  const turns = [botTurn(0, first)]
  return {
    status: first.endCall ? 'ended' : 'live',
    endReason: first.endCall ? 'The bot ended the call.' : null,
    scenario,
    config,
    configHash: stableHash(config),
    turns,
    flags: chatFlags(scenario, config, turns),
    bot,
  }
}

/** Send a customer line; returns the next session (the bot replies with the chat's own snapshot). */
export function sendCustomer(s: ChatSession, text: string): ChatSession {
  if (s.status !== 'live') return s
  const line = text.trim()
  if (!line) return s
  const turns = [...s.turns, { idx: s.turns.length, speaker: 'caller' as const, text: line, latencyMs: 0, toolCalls: [], validation: 'ok' as const }]
  const r = s.bot.respond(line)
  turns.push(botTurn(turns.length, r))
  const botCount = turns.filter((t) => t.speaker === 'bot').length
  let status: 'live' | 'ended' = 'live'
  let endReason: string | null = null
  if (r.endCall) {
    status = 'ended'
    endReason = 'The bot ended the call.'
  } else if (botCount >= s.config.maxTurns) {
    status = 'ended'
    endReason = `Turn limit reached (${s.config.maxTurns} bot replies).`
  }
  return { ...s, status, endReason, turns, flags: chatFlags(s.scenario, s.config, turns) }
}

/** True when settings changed after this chat started (the chat keeps its snapshot). */
export function chatIsStale(s: ChatSession, model: BotStudioModel): boolean {
  if (s.status === 'refused') return model.isActive()
  return s.configHash !== stableHash(model.botConfig())
}
