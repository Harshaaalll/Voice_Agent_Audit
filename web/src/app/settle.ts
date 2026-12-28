// After a move: put the page at its scroll position and the focus on its h1, once the page is there.
// A lazy page may take any time to load, so this waits for the page itself (observers, no polling and no deadline).
import type { Route } from './routes'

/** Once the page is there, how long it may still grow (fonts, charts) towards the old scroll position. */
export const GROW_MS = 1000

const INPUTS = ['wheel', 'touchstart', 'keydown', 'pointerdown']

/**
 * Returns a function that gives up. `onEnd` runs once: when the page is in place, on the visitor's own input
 * (which wins over a late scroll or focus move), or when given up.
 */
export function settle(route: Route, y: number, moveFocus: boolean, onEnd: () => void): () => void {
  let timer = 0
  let ended = false
  const scroll = () => window.scrollTo({ top: y, behavior: 'instant' })
  const reachable = () => document.documentElement.scrollHeight - window.innerHeight >= y - 1

  const end = () => {
    if (ended) return
    ended = true
    arrival.disconnect()
    growth.disconnect()
    clearTimeout(timer)
    for (const e of INPUTS) window.removeEventListener(e, end)
    onEnd()
  }

  const growth = new ResizeObserver(() => {
    scroll()
    if (reachable()) end()
  })
  const check = () => {
    const page = document.querySelector<HTMLElement>(`[data-page="${route}"]`)
    const h1 = page?.querySelector<HTMLElement>('h1')
    if (!page || page.hidden || !h1) return
    arrival.disconnect()
    // the guided tour moves focus to its own first step
    if (moveFocus && !document.activeElement?.closest('.tour-pop')) {
      h1.tabIndex = -1
      h1.focus({ preventScroll: true })
    }
    scroll()
    if (reachable()) return end()
    growth.observe(page)
    timer = window.setTimeout(end, GROW_MS)
  }
  const arrival = new MutationObserver(check)

  for (const e of INPUTS) window.addEventListener(e, end, { passive: true })
  scroll()
  arrival.observe(document.getElementById('main')!, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden'] })
  check()
  return end
}
