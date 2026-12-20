import { describe, expect, it } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { BotStudio, BotStudioModel } from '..'
import { ReduceMotionContext } from '../../../ui/motion'

const text = (html: string) => html.replace(/<!-- -->/g, '').replace(/<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/&#x27;/g, "'").replace(/&quot;/g, '"')

describe('BotStudio smoke render', () => {
  it('renders the three columns without throwing', () => {
    const html = renderToString(h(BotStudio, {}))
    const t = text(html)
    for (const s of ['Bot Studio', 'Prompt', 'Role', 'Goal', 'Instructions', 'Call flow', 'Guardrails', 'Rebuttals', 'Live preview', 'Settings', 'Break it on purpose', 'Where values come from', 'Emergency stop', 'Versions', 'Change history', 'Test chat', 'Run in Test Studio', 'Changes apply from the next call'])
      expect(t).toContain(s)
    expect(t).not.toMatch(/undefined/)
    expect(t).toMatch(/Help\s+Arjun Mehta\s+agree a date to pay\s+₹12,500/)
    expect(t).toContain('Arjun Mehta')
  })

  it('every input / select / textarea has a label', () => {
    const html = renderToString(h(BotStudio, {}))
    const ids = [...html.matchAll(/<(?:input|select|textarea)[^>]*\sid="([^"]+)"/g)].map((m) => m[1])
    const labelled = new Set([...html.matchAll(/<label[^>]*for="([^"]+)"/g)].map((m) => m[1]))
    const unlabelledById = ids.filter((id) => !labelled.has(id) && !new RegExp(`<label[^>]*>(?:(?!</label>).)*id="${id}"`, 's').test(html))
    expect(unlabelledById).toEqual([])
  })

  it('shows the switched-off state and the reduced-motion class', () => {
    const m = new BotStudioModel()
    m.setEmergencyStop(true)
    const html = renderToString(h(ReduceMotionContext.Provider, { value: true }, h(BotStudio, { model: m })))
    expect(html).toContain('bs-reduce')
    expect(text(html)).toContain('Switched off')
    expect(text(html)).toContain('The bot is switched off (emergency stop). Turn it back on to run.')
  })
})
