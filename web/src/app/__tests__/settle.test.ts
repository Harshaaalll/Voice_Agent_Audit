// Focus and scroll after a move, with a page that takes its time to load. A small stand-in for the browser: no jsdom here.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { GROW_MS, settle } from '../settle'

const VIEW = 800
let height: number
let scrollY: number
let page: { hidden: boolean; h1: { tabIndex: number; focus: () => void } | null } | null
let focused: string
let inTour: boolean
let mutate: Set<() => void>
let resize: Set<() => void>
let listeners: Map<string, Set<() => void>>
const onEnd = vi.fn()

const observer = (all: () => Set<() => void>) =>
  class {
    cb: () => void
    constructor(cb: () => void) {
      this.cb = cb
    }
    observe() {
      all().add(this.cb)
    }
    disconnect() {
      all().delete(this.cb)
    }
  }
const fire = (set: Iterable<() => void> = []) => [...set].forEach((f) => f())
const input = (type: string) => fire(listeners.get(type))
/** The lazy page appears. */
const load = (h = 3000) => {
  page = { hidden: false, h1: { tabIndex: 0, focus: () => { focused = 'h1' } } }
  height = h
  fire(mutate)
}
const idle = () => mutate.size === 0 && resize.size === 0 && vi.getTimerCount() === 0 && [...listeners.values()].every((s) => s.size === 0)

beforeEach(() => {
  vi.useFakeTimers()
  onEnd.mockClear()
  height = VIEW
  scrollY = 0
  page = { hidden: false, h1: null } // "Loading…"
  focused = 'link'
  inTour = false
  mutate = new Set()
  resize = new Set()
  listeners = new Map()
  vi.stubGlobal('MutationObserver', observer(() => mutate))
  vi.stubGlobal('ResizeObserver', observer(() => resize))
  vi.stubGlobal('window', {
    innerHeight: VIEW,
    scrollTo: ({ top }: { top: number }) => { scrollY = Math.max(0, Math.min(top, height - VIEW)) },
    addEventListener: (t: string, f: () => void) => listeners.set(t, (listeners.get(t) ?? new Set()).add(f)),
    removeEventListener: (t: string, f: () => void) => listeners.get(t)?.delete(f),
    setTimeout,
  })
  vi.stubGlobal('document', {
    documentElement: { get scrollHeight() { return height } },
    getElementById: () => ({}),
    querySelector: () => page && { hidden: page.hidden, querySelector: () => page!.h1 },
    get activeElement() { return { closest: () => (inTour ? {} : null) } },
  })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('settle', () => {
  it.each([0, 3_500, 60_000])('a page that arrives after %i ms gets the focus and the old scroll position', (ms) => {
    settle('rules', 1200, true, onEnd)
    vi.advanceTimersByTime(ms)
    expect([focused, scrollY, onEnd.mock.calls.length]).toEqual(['link', 0, 0])
    load()
    expect([focused, scrollY, onEnd.mock.calls.length]).toEqual(['h1', 1200, 1])
    expect(idle()).toBe(true)
  })
  it('waiting costs no timers and no polling', () => {
    settle('rules', 1200, true, onEnd)
    expect(vi.getTimerCount()).toBe(0)
  })
  it('a page that was already visited is in place once it is shown', () => {
    load()
    page!.hidden = true
    focused = 'link'
    settle('rules', 500, true, onEnd)
    expect(focused).toBe('link')
    page!.hidden = false
    fire(mutate)
    expect([focused, scrollY, idle()]).toEqual(['h1', 500, true])
  })
  it.each(['wheel', 'touchstart', 'keydown', 'pointerdown'])('the visitor\'s own input wins: %s', (type) => {
    settle('rules', 1200, true, onEnd)
    input(type)
    expect([onEnd.mock.calls.length, idle()]).toEqual([1, true])
    load()
    expect([focused, scrollY]).toEqual(['link', 0])
  })
  it('a page that grows is followed, until the visitor scrolls', () => {
    settle('rules', 1200, true, onEnd)
    load(1000)
    expect([focused, scrollY]).toEqual(['h1', 200])
    height = 1500
    fire(resize)
    expect(scrollY).toBe(700)
    input('wheel')
    height = 3000
    fire(resize)
    expect([scrollY, idle()]).toEqual([700, true])
  })
  it('a page that is now too short ends at its bottom and stops', () => {
    settle('rules', 1200, true, onEnd)
    vi.advanceTimersByTime(10_000)
    load(1000)
    expect(idle()).toBe(false)
    vi.advanceTimersByTime(GROW_MS)
    expect([scrollY, onEnd.mock.calls.length, idle()]).toEqual([200, 1, true])
  })
  it('a newer move gives up the old one, once', () => {
    const giveUp = settle('rules', 1200, true, onEnd)
    giveUp()
    giveUp()
    load()
    expect([focused, scrollY, onEnd.mock.calls.length, idle()]).toEqual(['link', 0, 1, true])
  })
  it('leaves the focus alone in the tour and after a refresh', () => {
    inTour = true
    settle('studio', 0, true, onEnd)
    load()
    expect(focused).toBe('link')
    inTour = false
    settle('studio', 300, false, onEnd)
    expect([focused, scrollY]).toEqual(['link', 300])
  })
})
