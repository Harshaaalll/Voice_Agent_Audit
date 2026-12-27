import { describe, expect, it } from 'vitest'
import { parseRoute, routeHash } from '../prefs'
import { getKey, hasKey, maskKey, setKey } from '../keyStore'
import { keyErrorMessage } from '../../features/settings/SettingsDrawer'
import { GeminiError } from '../../engine'

describe('hash routing', () => {
  it('parses routes and the tour flag', () => {
    expect(parseRoute('')).toEqual({ route: 'landing', tour: false })
    expect(parseRoute('#/')).toEqual({ route: 'landing', tour: false })
    expect(parseRoute('#/studio')).toEqual({ route: 'studio', tour: false })
    expect(parseRoute('#/studio/')).toEqual({ route: 'studio', tour: false })
    expect(parseRoute('#/studio?tour=1')).toEqual({ route: 'studio', tour: true })
    expect(parseRoute('#/nope')).toEqual({ route: 'notfound', tour: false })
    expect(parseRoute('', '?tour=1').tour).toBe(true)
    expect(routeHash('studio')).toBe('#/studio')
    expect(routeHash('landing')).toBe('#/')
  })
  it('bot and monitor routes round-trip', () => {
    for (const r of ['landing', 'studio', 'bot', 'monitor', 'notfound'] as const) expect(parseRoute(routeHash(r)).route).toBe(r)
    expect(parseRoute('#/bot')).toEqual({ route: 'bot', tour: false })
    expect(parseRoute('#/monitor/')).toEqual({ route: 'monitor', tour: false })
    expect(parseRoute('#/monitor?tour=1')).toEqual({ route: 'monitor', tour: true })
    expect(parseRoute('#/bots')).toEqual({ route: 'notfound', tour: false })
    expect(routeHash('bot')).toBe('#/bot')
    expect(routeHash('monitor')).toBe('#/monitor')
  })
})

describe('Gemini key', () => {
  it('lives in memory only and is masked for display', () => {
    expect(hasKey()).toBe(false)
    setKey('  AIzaTEST1234  ')
    expect(getKey()).toBe('AIzaTEST1234')
    expect(maskKey(getKey())).toBe('••••1234')
    setKey('')
    expect(hasKey()).toBe(false)
  })
  it('no UI source writes the key to storage or the console', () => {
    const sources = import.meta.glob(['../../**/*.ts', '../../**/*.tsx', '!../../**/*.test.ts'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
    const files = Object.keys(sources)
    expect(files.length).toBeGreaterThan(20)
    for (const f of files) {
      const src = sources[f]!
      expect(src, f).not.toMatch(/(sessionStorage|localStorage)\.setItem\([^)]*([kK]ey\b|gemini)/)
      expect(src, f).not.toMatch(/console\.(log|info|debug|warn|error)\([^)]*[kK]ey/)
      if (/localStorage\.setItem|setItem\(/.test(src)) expect(src, f).not.toMatch(/setItem\([^)]*(apiKey|getKey|gemini)/i)
    }
  })
  it('key test errors are plain words and never echo the key', () => {
    expect(keyErrorMessage(new GeminiError('Gemini returned HTTP 403.', 'http'))).toMatch(/^Google rejected this key/)
    expect(keyErrorMessage(new GeminiError('Gemini returned HTTP 429.', 'http'))).toMatch(/slow down/)
    expect(keyErrorMessage(new GeminiError('x', 'network'))).toMatch(/Couldn't reach Google/)
    expect(keyErrorMessage(new Error('AIzaSECRET'))).not.toMatch(/AIzaSECRET/)
  })
})

describe('document title per route', () => {
  it('names the page, then the app', async () => {
    const { titleFor } = await import('../prefs')
    expect(titleFor('landing')).toBe('Voice Agent Audit')
    expect(titleFor('studio')).toBe('Test Studio · Voice Agent Audit')
    expect(titleFor('bot')).toBe('Bot Studio · Voice Agent Audit')
    expect(titleFor('monitor')).toBe('Monitor · Voice Agent Audit')
  })
})
