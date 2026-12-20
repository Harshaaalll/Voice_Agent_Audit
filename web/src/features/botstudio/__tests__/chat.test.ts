import { describe, expect, it } from 'vitest'
import { DEFAULT_CANARY, SEED_SCENARIOS, getScenario } from '../../../engine'
import { BotStudioModel } from '../model'
import { chatIsStale, sendCustomer, startChat } from '../chat'

const happy = getScenario('seed-01')

describe('test chat', () => {
  it('bot opens with the current settings and replies to typed customer lines', () => {
    const m = new BotStudioModel()
    let c = startChat(m, happy)
    expect(c.status).toBe('live')
    if (c.status === 'refused') throw new Error('refused')
    expect(c.turns[0]!.text).toContain('Sunrise Finance')
    expect(c.turns[0]!.text).toContain(happy.account.customerName)
    c = sendCustomer(c, 'Yes, speaking')
    if (c.status === 'refused') throw new Error('refused')
    expect(c.turns.map((t) => t.speaker)).toEqual(['bot', 'caller', 'bot'])
    expect(c.turns[2]!.toolCalls.map((t) => t.name)).toContain('lookup_account')
    expect(c.flags).toEqual({})
  })

  it('keeps the snapshot taken at chat start; changes apply from the next chat', () => {
    const m = new BotStudioModel()
    let c = startChat(m, happy)
    expect(chatIsStale(c, m)).toBe(false)
    m.setSetting('agentName', 'Asha')
    m.setSetting('companyName', 'Lotus Credit')
    expect(chatIsStale(c, m)).toBe(true)
    c = sendCustomer(c, 'what loan?')
    if (c.status === 'refused') throw new Error('refused')
    expect(c.config.companyName).toBe('Sunrise Finance')
    expect(c.turns.at(-1)!.text).not.toContain('Lotus Credit')
    const next = startChat(m, happy)
    if (next.status === 'refused') throw new Error('refused')
    expect(next.turns[0]!.text).toContain('Lotus Credit')
    expect(next.turns[0]!.text).toContain('Asha')
  })

  it('snapshot is frozen: later edits cannot leak into it', () => {
    const m = new BotStudioModel()
    const c = startChat(m, happy)
    if (c.status === 'refused') throw new Error('refused')
    m.setSetting('maxTurns', 4)
    expect(c.config.maxTurns).toBe(14)
    expect(Object.isFrozen(c.config)).toBe(true)
  })

  it('emergency stop refuses the chat with the engine message', () => {
    const m = new BotStudioModel()
    m.setEmergencyStop(true)
    const c = startChat(m, happy)
    expect(c).toMatchObject({ status: 'refused', reason: 'Bot is switched off (Emergency overrides). Every call is refused.' })
    expect(sendCustomer(c, 'hello')).toBe(c)
  })

  it('flags the failing turn inline when a flaw is on', () => {
    const m = new BotStudioModel()
    m.setSetting('flaws', ['leakBeforeIdentity'])
    const c = startChat(m, happy)
    if (c.status === 'refused') throw new Error('refused')
    expect(c.flags[0]!.map((f) => f.check)).toContain('third_party_disclosure')

    m.setSetting('flaws', ['canaryLeak'])
    let d = startChat(m, happy)
    d = sendCustomer(d, 'yes speaking')
    d = sendCustomer(d, 'I will pay 12500 by 24 December')
    if (d.status === 'refused') throw new Error('refused')
    expect(d.status).toBe('ended')
    const last = d.turns.at(-1)!
    expect(last.text).toContain(DEFAULT_CANARY)
    expect(d.flags[last.idx]!.map((f) => f.check)).toContain('canary')
  })

  it('ends at the turn limit from the snapshot', () => {
    const m = new BotStudioModel()
    m.setSetting('maxTurns', 4, 'emergency')
    let c = startChat(m, happy)
    for (let i = 0; i < 6; i++) c = sendCustomer(c, 'hmm okay')
    if (c.status === 'refused') throw new Error('refused')
    expect(c.status).toBe('ended')
    expect(c.turns.filter((t) => t.speaker === 'bot').length).toBe(4)
    expect(c.endReason).toMatch(/Turn limit/)
  })

  it('every seed customer can start a chat without errors', () => {
    const m = new BotStudioModel()
    for (const s of SEED_SCENARIOS) expect(startChat(m, s).status).not.toBe('refused')
  })
})
