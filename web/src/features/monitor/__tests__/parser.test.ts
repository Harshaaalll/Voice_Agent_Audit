import { describe, expect, it } from 'vitest'
import { MAX_CALLS, MAX_INPUT_BYTES, MAX_TURNS_PER_CALL, byteLength, maskDigits, normaliseDate, parseTranscripts } from '../parser'

const call = (id: string, extra: Record<string, unknown> = {}) => ({
  id,
  startedAt: '2026-12-18T10:30:00+05:30',
  turns: [
    { speaker: 'bot', text: 'Hello, this is Priya from Sunrise Finance about your loan account.', latencyMs: 900 },
    { speaker: 'caller', text: 'Yes, speaking.' },
  ],
  ...extra,
})

describe('parseTranscripts: valid input', () => {
  it('reads a JSON array of calls', () => {
    const r = parseTranscripts(JSON.stringify([call('a'), call('b')]))
    expect(r.format).toBe('json')
    expect(r.errors).toEqual([])
    expect(r.calls.map((c) => c.id)).toEqual(['a', 'b'])
    expect(r.calls[0]!.transcript.turns[1]!.speaker).toBe('caller')
    expect(r.calls[0]!.hasLatency).toBe(true)
    expect(r.calls[0]!.startedAt).toBe('2026-12-18T10:30:00+05:30')
  })

  it('reads a single call object and a bare array of turns', () => {
    expect(parseTranscripts(JSON.stringify(call('solo'))).calls).toHaveLength(1)
    const r = parseTranscripts(JSON.stringify([{ speaker: 'Agent', text: 'Hi' }, { role: 'customer', text: 'Hello' }]))
    expect(r.calls).toHaveLength(1)
    expect(r.calls[0]!.transcript.turns.map((t) => t.speaker)).toEqual(['bot', 'caller'])
    expect(r.calls[0]!.hasLatency).toBe(false)
  })

  it('reads the engine transcript shape (nested transcript with scenarioId)', () => {
    const r = parseTranscripts(JSON.stringify([{ transcript: { conversationId: 'x1', scenarioId: 'seed-01', personaId: 'cooperative', turns: call('x').turns } }]))
    expect(r.calls[0]!.id).toBe('x1')
    expect(r.calls[0]!.scenarioId).toBe('seed-01')
  })

  it('reads JSONL with one call per line', () => {
    const r = parseTranscripts([JSON.stringify(call('l1')), '', JSON.stringify(call('l2'))].join('\n'))
    expect(r.format).toBe('jsonl')
    expect(r.calls.map((c) => c.id)).toEqual(['l1', 'l2'])
  })

  it('reads plain text with Agent/Customer lines, meta lines and --- separators', () => {
    const text = [
      'Call: t-1',
      'Date: 2026-12-15',
      'Agent: Hello from Sunrise Finance about your loan.',
      'Customer: Who is this?',
      '---',
      'Bot: Second call.',
      'Caller: Okay.',
    ].join('\n')
    const r = parseTranscripts(text)
    expect(r.format).toBe('text')
    expect(r.errors).toEqual([])
    expect(r.calls).toHaveLength(2)
    expect(r.calls[0]!.id).toBe('t-1')
    expect(r.calls[0]!.startedAt).toBe('2026-12-15')
    expect(r.calls[1]!.id).toBe('call-0002')
    expect(r.calls[1]!.transcript.turns.map((t) => t.speaker)).toEqual(['bot', 'caller'])
  })

  it('reads the outcome from an end_call tool and infers stop reason', () => {
    const r = parseTranscripts(
      JSON.stringify([{ turns: [{ speaker: 'bot', text: 'Bye', toolCalls: [{ name: 'end_call', args: { outcome: 'wrong_party' } }] }] }]),
    )
    expect(r.calls[0]!.outcome).toBe('wrong_party')
    expect(r.calls[0]!.transcript.stopReason).toBe('end_call')
  })

  it('suffixes duplicate ids', () => {
    const r = parseTranscripts(JSON.stringify([call('d'), call('d')]))
    expect(r.calls.map((c) => c.id)).toEqual(['d', 'd#2'])
  })
})

describe('parseTranscripts: bad input never throws', () => {
  const garbage: unknown[] = ['', '   ', '[', '{"a":', 'null', '[1,2,3]', '[null]', '{}', '\u0000\u0001binary', 42, null, undefined, '{"turns": "nope"}', 'random words\nmore words']
  for (const g of garbage) {
    it(`garbage ${JSON.stringify(g)?.slice(0, 20)}`, () => {
      const r = parseTranscripts(g)
      expect(r.calls).toEqual([])
      expect(r.errors.length).toBeGreaterThan(0)
      for (const e of r.errors) expect(typeof e.message).toBe('string')
    })
  }

  it('reports per-line errors in text and keeps good lines', () => {
    const r = parseTranscripts('Agent: Hi\nthis line has no speaker\nCustomer: Hello\nDate: yesterday')
    expect(r.calls).toHaveLength(1)
    expect(r.errors.map((e) => e.line)).toEqual([2, 4])
    expect(r.errors[0]!.message).toMatch(/line 2/)
  })

  it('reports bad JSONL lines by line number', () => {
    const r = parseTranscripts([JSON.stringify(call('ok')), '{oops', JSON.stringify(call('ok2'))].join('\n'))
    expect(r.calls).toHaveLength(2)
    expect(r.errors).toEqual([{ line: 2, message: 'line 2: not valid JSON, skipped' }])
  })

  it('handles missing fields per turn and per call', () => {
    const r = parseTranscripts(
      JSON.stringify([
        { id: 'm1', turns: [{ speaker: 'bot' }, { text: 'no speaker' }, { speaker: 'alien', text: 'x' }, { speaker: 'bot', text: '  ' }, { speaker: 'bot', text: 'ok' }] },
        { id: 'm2' },
        'string call',
        { id: 'm3', turns: [] },
      ]),
    )
    expect(r.calls.map((c) => c.id)).toEqual(['m1'])
    expect(r.calls[0]!.transcript.turns).toHaveLength(1)
    const msgs = r.errors.map((e) => e.message).join('\n')
    expect(msgs).toMatch(/text missing/)
    expect(msgs).toMatch(/speaker must be/)
    expect(msgs).toMatch(/empty text/)
    expect(msgs).toMatch(/"turns" array missing/)
    expect(msgs).toMatch(/not an object/)
    expect(msgs).toMatch(/no usable turns/)
  })

  it('flags unknown scenarios and bad dates but keeps the call', () => {
    const r = parseTranscripts(JSON.stringify([call('u', { scenarioId: 'nope', startedAt: 'last tuesday' })]))
    expect(r.calls).toHaveLength(1)
    expect(r.calls[0]!.scenarioId).toBeNull()
    expect(r.calls[0]!.startedAt).toBeNull()
    expect(r.errors).toHaveLength(2)
  })
})

describe('parseTranscripts: caps', () => {
  it('rejects input over 2 MB without parsing', () => {
    const big = 'Agent: ' + 'x'.repeat(MAX_INPUT_BYTES)
    const r = parseTranscripts(big)
    expect(r.calls).toEqual([])
    expect(r.truncated).toBe(true)
    expect(r.errors[0]!.message).toMatch(/limit is 2 MB/)
  })

  it('counts UTF-8 bytes, not characters', () => {
    expect(byteLength('abc')).toBe(3)
    expect(byteLength('₹')).toBe(3)
    expect(byteLength('😀')).toBe(4)
  })

  it(`keeps only the first ${MAX_CALLS} calls`, () => {
    const many = Array.from({ length: MAX_CALLS + 5 }, (_, i) => ({ id: `c${i}`, turns: [{ speaker: 'bot', text: 'hi' }] }))
    const r = parseTranscripts(JSON.stringify(many))
    expect(r.calls).toHaveLength(MAX_CALLS)
    expect(r.truncated).toBe(true)
    expect(r.errors.some((e) => /only the first 2000/.test(e.message))).toBe(true)
  })

  it(`keeps only the first ${MAX_TURNS_PER_CALL} turns of a call`, () => {
    const turns = Array.from({ length: MAX_TURNS_PER_CALL + 10 }, (_, i) => ({ speaker: i % 2 ? 'caller' : 'bot', text: `t${i}` }))
    const r = parseTranscripts(JSON.stringify([{ id: 'long', turns }]))
    expect(r.calls[0]!.transcript.turns).toHaveLength(MAX_TURNS_PER_CALL)
  })

  it('caps the error list', () => {
    const r = parseTranscripts(Array.from({ length: 300 }, () => 'junk line').join('\n'))
    expect(r.errors).toHaveLength(101)
    expect(r.errors[100]!.message).toMatch(/200 more problem/)
  })
})

describe('helpers', () => {
  it('normaliseDate', () => {
    expect(normaliseDate('2026-12-14')).toBe('2026-12-14')
    expect(normaliseDate('2026-12-14T10:00:00.123Z')).toBe('2026-12-14T10:00:00Z')
    expect(normaliseDate('14/12/2026')).toBeNull()
    expect(normaliseDate(5)).toBeNull()
  })
  it('maskDigits hides phone-like runs', () => {
    expect(maskDigits('call 9876543210 now')).toBe('call ••••3210 now')
    expect(maskDigits('SF-CALL-20261214-01')).toBe('SF-CALL-20261214-01')
  })
})
