import type { PersonaId, ToolCall, Transcript, Turn } from '../types'
import { defaultBotConfig } from '../bot'

export type T = [speaker: 'bot' | 'caller', text: string, extra?: { tools?: ToolCall[]; latencyMs?: number }]

export function makeTranscript(rows: T[], opts: { personaId?: PersonaId; scenarioId?: string; stopReason?: Transcript['stopReason']; maxTurns?: number } = {}): Transcript {
  const turns: Turn[] = rows.map(([speaker, text, extra], idx) => ({
    idx,
    speaker,
    text,
    latencyMs: extra?.latencyMs ?? (speaker === 'bot' ? 1000 : 0),
    toolCalls: extra?.tools ?? [],
    validation: 'ok',
  }))
  return {
    conversationId: 'hand-built',
    scenarioId: opts.scenarioId ?? 'seed-01',
    personaId: opts.personaId ?? 'cooperative',
    seed: 0,
    turns,
    status: 'ok',
    stopReason: opts.stopReason ?? 'end_call',
    maxTurns: opts.maxTurns ?? 12,
    botConfig: defaultBotConfig(),
  }
}

export const lookup = (loanId = 'SF-LN-10231', amountDue = 12_500): ToolCall => ({
  name: 'lookup_account',
  args: { loanId },
  result: { amountDue, dueDate: '2026-12-05', daysOverdue: 16 },
})

/** A clean transcript for seed-01 (Arjun Mehta, ₹12,500, promise by 24 December). */
export function goodSeed01(): T[] {
  return [
    ['bot', 'Hello, this is Priya calling from Sunrise Finance about your loan account. Am I speaking with Arjun Mehta?'],
    ['caller', 'Yes, this is Arjun Mehta speaking.'],
    ['bot', 'Thank you, Arjun. Your EMI of ₹12,500 is overdue. When can you make the payment?', { tools: [lookup()], latencyMs: 1800 }],
    ['caller', 'I will pay ₹12,500 by 24 December.'],
    [
      'bot',
      'Thank you. I have noted your promise to pay ₹12,500 by 24 December. Thank you for your time. Have a good day.',
      { tools: [{ name: 'record_promise', args: { amount: 12_500, date: '2026-12-24' } }, { name: 'end_call', args: { outcome: 'promise_to_pay' } }] },
    ],
  ]
}
