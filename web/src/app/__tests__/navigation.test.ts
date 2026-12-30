// Which clicks the app handles itself. Everything else is left to the browser.
import { describe, expect, it } from 'vitest'
import { clickTarget } from '../navigation'
import { currentPage } from '../errorLog'

const ORIGIN = 'https://site.test'
const plain = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, defaultPrevented: false }
const link = (href: string, more = {}) => ({ href: new URL(href, `${ORIGIN}/callers`).href, target: '', download: false, ...more })
const go = (href: string, click = {}, more = {}) => clickTarget({ ...plain, ...click }, link(href, more), ORIGIN)?.path ?? null

describe('link clicks', () => {
  it('a plain click on a known page stays in the app', () => {
    for (const p of ['/', '/how-it-works', '/callers', '/rules', '/checklist', '/test-studio', '/bot-studio', '/monitor', '/connect']) expect(go(p), p).toBe(p)
    expect(go('/rules/')).toBe('/rules')
    expect(go('rules')).toBe('/rules')
    expect(go('/monitor', {}, { target: '_self' })).toBe('/monitor')
  })
  it('"?tour=1" opens the Test Studio with the tour', () => {
    expect(clickTarget(plain, link('/?tour=1'), ORIGIN)).toMatchObject({ path: '/test-studio', tour: true })
  })
  it('modified, middle, handled, new-tab and download clicks are the browser\'s', () => {
    for (const c of [{ button: 1 }, { button: 2 }, { metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { altKey: true }, { defaultPrevented: true }])
      expect(go('/rules', c), JSON.stringify(c)).toBeNull()
    expect(go('/rules', {}, { target: '_blank' })).toBeNull()
    expect(go('/rules', {}, { target: 'frame' })).toBeNull()
    expect(go('/rules', {}, { download: true })).toBeNull()
  })
  it('external, unknown, file and hash links are the browser\'s', () => {
    for (const href of ['//evil.com', '//evil.com/rules', 'https://evil.com/rules', 'http://site.test/rules', 'mailto:a@b.c', 'javascript:alert(1)', '/privacy.html', '/nope', '/%00', '/rules%', '#main', '/#/studio', '/rules#x'])
      expect(go(href), href).toBeNull()
    expect(clickTarget(plain, { href: 'not a url', target: '', download: false }, ORIGIN)).toBeNull()
  })
})

describe('the page named in an error report', () => {
  it('is the path only, never the query or hash', () => {
    const g = globalThis as { window?: unknown }
    g.window = { location: { pathname: '/monitor', search: '?q=private', hash: '#/private' } }
    try {
      expect(currentPage()).toBe('/monitor')
    } finally {
      delete g.window
    }
    expect(currentPage()).toBe('/')
  })
})
