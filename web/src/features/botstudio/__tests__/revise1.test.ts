// W-int revise 1: per-field errors, Run/Save gating with reasons, version label, layer name, local times.
import { describe, expect, it } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { BotStudio } from '../BotStudio'
import { blockReason, fieldErrorsReducer, pendingFixes, type FieldErrors } from '../fieldErrors'
import { BotStudioModel, formatVersionTime, layerName } from '../model'
import { startChat, chatIsStale } from '../chat'
import { SEED_SCENARIOS } from '../../../engine'

/** Drive the model the way the UI does and keep the field errors with the same reducer. */
function session() {
  const m = new BotStudioModel({ now: () => '2026-12-20T06:30:00.000Z' })
  let errs: FieldErrors = {}
  const set = (key: string, v: unknown) => {
    const r = m.setSetting(key, v)
    errs = fieldErrorsReducer(errs, r.ok ? { type: 'result', key, ok: true } : { type: 'result', key, ok: false, message: r.errors[0]!.message })
    return r
  }
  const revert = (key: string) => (errs = fieldErrorsReducer(errs, { type: 'revert', key }))
  const reset = () => (errs = fieldErrorsReducer(errs, { type: 'reset' }))
  const run = () => blockReason(pendingFixes(errs, m.blockingErrors()), m.isActive(), 'run')
  const save = () => blockReason(pendingFixes(errs, m.blockingErrors()), true, 'save')
  return { m, set, revert, reset, run, save, errs: () => errs }
}

describe('per-field errors (repro: maxTurns 2 + calling end 6)', () => {
  it('rejected edits block Run and Save, with the reason in words', () => {
    const s = session()
    expect(s.run()).toBeNull()
    expect(s.set('maxTurns', 2).ok).toBe(false)
    expect(s.run()).toMatch(/^Fix first: Most bot replies per call — /)
    expect(s.save()).toMatch(/^Fix first: Most bot replies per call — /)
    expect(s.set('callingHoursEnd', 6).ok).toBe(false) // end before the 08:00 start
    expect(s.run()).toBe('2 fixes needed first: Most bot replies per call, Calls allowed until (hour).')
  })
  it('typing the stored value back clears that field error and re-enables Run', () => {
    const s = session()
    s.set('maxTurns', 2)
    s.set('callingHoursEnd', 6)
    s.revert('maxTurns') // UI: draft "14" equals the stored 14, so no set is sent, only a revert
    s.revert('callingHoursEnd')
    expect(s.errs()).toEqual({})
    expect(s.run()).toBeNull()
    expect(s.save()).toBeNull()
  })
  it('a later successful edit clears the error; undo / restore clear all field errors', () => {
    const s = session()
    s.set('maxTurns', 2)
    expect(s.set('maxTurns', 20).ok).toBe(true)
    expect(s.errs()).toEqual({})
    s.set('maxTurns', 2)
    expect(s.m.undo().ok).toBe(true)
    s.reset()
    expect(s.run()).toBeNull()
  })
  it('the emergency stop gives its own reason; Save is not blocked by it', () => {
    const s = session()
    s.m.setEmergencyStop(true)
    expect(s.run()).toBe('The bot is switched off (emergency stop). Turn it back on to run.')
    expect(s.save()).toBeNull()
  })
  it('pendingFixes de-duplicates a key that is both blocking and a field error', () => {
    expect(pendingFixes({ maxTurns: 'a' }, [{ key: 'maxTurns', message: 'b' }])).toEqual([{ key: 'maxTurns', label: 'Most bot replies per call', message: 'b' }])
    expect(pendingFixes({ '': 'general' }, [])).toEqual([])
  })
  it('the disabled Run button shows its reason', () => {
    const m = new BotStudioModel()
    m.setEmergencyStop(true)
    const html = renderToString(h(BotStudio, { model: m }))
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*title="The bot is switched off \(emergency stop\)\. Turn it back on to run\."/)
    expect(html).toContain('Run is off.')
  })
})

describe('version label after save / restore', () => {
  it('says the restored version, then marks unsaved edits', () => {
    const m = new BotStudioModel()
    expect(m.versionLabel).toBe('not saved yet')
    m.saveVersion('first')
    m.setSetting('agentName', 'Asha')
    m.saveVersion('second')
    expect(m.versionLabel).toBe('v2')
    expect(m.restoreVersion('v1').ok).toBe(true)
    expect(m.versionLabel).toBe('v1 restored')
    expect(m.baseVersion).toBe('v1')
    expect(m.dirty).toBe(false)
    m.setSetting('agentName', 'Ravi')
    expect(m.versionLabel).toBe('v1 restored')
    expect(m.dirty).toBe(true) // header: "v1 restored" + "unsaved" badge
    m.saveVersion('third')
    expect(m.versionLabel).toBe('v3')
  })
})

describe('layer name follows the company name', () => {
  it('company layer uses the current company name', () => {
    expect(layerName('company', 'Lotus Credit')).toMatch(/· Lotus Credit$/)
    expect(layerName('product', 'Lotus Credit')).not.toMatch(/Lotus/)
    const m = new BotStudioModel()
    m.setSetting('companyName', 'Lotus Credit')
    expect(renderToString(h(BotStudio, { model: m }))).toContain(layerName('company', 'Lotus Credit'))
  })
})

describe('version times are local with a zone', () => {
  it('formats in the given zone', () => {
    expect(formatVersionTime('2026-12-20T06:30:00.000Z', { locale: 'en-IN', timeZone: 'Asia/Kolkata' })).toBe('20 Dec, 12:00 IST')
    expect(formatVersionTime('2026-12-20T06:30:00.000Z', { locale: 'en-GB', timeZone: 'UTC' })).toBe('20 Dec, 06:30 UTC')
    expect(formatVersionTime('not a date')).toBe('not a date')
  })
})

describe('test chat after the emergency stop is undone', () => {
  it('a refused chat becomes restartable and says so', () => {
    const m = new BotStudioModel()
    m.setEmergencyStop(true)
    const chat = startChat(m, SEED_SCENARIOS[0]!)
    expect(chat.status).toBe('refused')
    m.setEmergencyStop(false)
    expect(chatIsStale(chat, m)).toBe(true)
  })
})
