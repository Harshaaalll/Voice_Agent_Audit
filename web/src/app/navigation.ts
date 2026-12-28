// Moving between pages in the browser: history API, one click handler, scroll position and focus.
// Which page an address means is decided in routes.ts; nothing here ever navigates to a path that is not in that table.
import { useEffect, useRef, useState } from 'react'
import { hashPath, pathOf, resolveUrl, titleFor, withoutTour, type PageId, type Resolved, type Route } from './routes'
import { settle } from './settle'

const here = (): Resolved =>
  typeof window === 'undefined' ? resolveUrl('/') : resolveUrl(window.location.pathname, window.location.search, window.location.hash)

/** The unknown address, for the not-found page. */
const missingPath = (): string => {
  if (typeof window === 'undefined') return '/'
  const { pathname, hash } = window.location
  return hashPath(pathname === '/' ? hash : pathname)
}

interface Click {
  button: number
  metaKey: boolean
  ctrlKey: boolean
  shiftKey: boolean
  altKey: boolean
  defaultPrevented: boolean
}
interface Link {
  href: string
  target: string
  download: boolean
}

/** The page a click should open inside the app, or null to let the browser handle it. `href` is the absolute URL. */
export function clickTarget(click: Click, link: Link, origin: string): Resolved | null {
  if (click.defaultPrevented || click.button !== 0 || click.metaKey || click.ctrlKey || click.shiftKey || click.altKey) return null
  if ((link.target && link.target !== '_self') || link.download) return null
  let url: URL
  try {
    url = new URL(link.href)
  } catch {
    return null
  }
  // Links with a hash (skip link, old "#/studio" links) stay with the browser; a hash change is handled below.
  if (url.origin !== origin || url.hash) return null
  const to = resolveUrl(url.pathname, url.search)
  return to.path ? to : null
}

/** Rewrite an old address ("/#/studio") to the page's real one, without a new history entry. */
export function replaceOldAddress(): void {
  const at = here()
  if (!at.replace || !at.path) return
  const rest = withoutTour(window.location.search)
  window.history.replaceState(window.history.state, '', at.path + (at.tour ? `${rest ? `${rest}&` : '?'}tour=1` : rest))
}

// ---------- scroll position, one per history entry ----------

let nextKey = 0
const newKey = () => `${Date.now().toString(36)}-${nextKey++}`
const stateOf = () => (window.history.state ?? {}) as { key?: string; y?: number }

export interface Navigation {
  route: Route
  /** The unknown address when route is "notfound". */
  missing: string
  go: (page: PageId) => void
}

/** The current page, and `go` to open another. `onTour` runs when an address asks for the guided tour. */
export function useNavigation(onTour: () => void): Navigation {
  const [at, setAt] = useState(() => ({ route: here().route, missing: missingPath() }))
  const tourRef = useRef(onTour)
  tourRef.current = onTour
  const open = useRef<(to: Resolved) => void>(() => {})

  useEffect(() => {
    const saved = new Map<string, number>()
    let stopSettling = () => {}
    /** Where the page should be once it has loaded; null when it is there. */
    let wanted: number | null = null
    const position = () => wanted ?? window.scrollY
    let scrollTimer = 0
    let current = { key: '', href: '', route: here().route }

    /** Remember which history entry we are on (giving it a key if it has none) and start the tour if asked to. */
    const arrive = (to: Resolved) => {
      clearTimeout(scrollTimer) // it belongs to the entry we just left
      if (to.tour && to.path) window.history.replaceState(stateOf(), '', to.path + withoutTour(window.location.search))
      const key = stateOf().key ?? newKey()
      if (!stateOf().key) window.history.replaceState({ ...stateOf(), key }, '')
      const moved = current.route !== to.route
      current = { key, href: window.location.href, route: to.route }
      setAt({ route: to.route, missing: missingPath() })
      if (to.tour) tourRef.current()
      return moved
    }
    /** Keep the position in the history entry itself too, so it survives a refresh. */
    const keepScroll = () => window.history.replaceState({ ...stateOf(), y: position() }, '')
    const show = (route: Route, y: number, moveFocus = true) => {
      stopSettling()
      wanted = y
      stopSettling = settle(route, y, moveFocus, () => {
        wanted = null
      })
    }

    open.current = (to) => {
      if (!to.path) return
      if (to.route !== current.route) {
        saved.set(current.key, position())
        keepScroll()
        window.history.pushState({ key: newKey() }, '', to.path)
      }
      arrive(to)
      show(to.route, 0)
    }

    const onClick = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.('a')
      if (!(a instanceof HTMLAnchorElement) || !a.hasAttribute('href')) return
      const to = clickTarget(e, { href: a.href, target: a.target, download: a.hasAttribute('download') }, window.location.origin)
      if (!to) return
      e.preventDefault()
      open.current(to)
    }

    // Back, Forward, or a hash typed or clicked. A hash change fires both events; the second one finds nothing new.
    const onHistory = () => {
      if (window.location.href === current.href && stateOf().key === current.key) return
      saved.set(current.key, position())
      replaceOldAddress()
      const to = here()
      const y = saved.get(stateOf().key ?? '') ?? stateOf().y
      if (arrive(to)) show(to.route, y ?? 0)
      else if (y !== undefined) window.scrollTo({ top: y, behavior: 'instant' })
    }

    // We restore the position ourselves: the browser would do it before the page has its content.
    window.history.scrollRestoration = 'manual'
    const onScroll = () => {
      clearTimeout(scrollTimer)
      scrollTimer = window.setTimeout(keepScroll, 200)
    }

    const y = stateOf().y
    arrive(here())
    if (y) show(current.route, y, false)

    document.addEventListener('click', onClick)
    window.addEventListener('popstate', onHistory)
    window.addEventListener('hashchange', onHistory)
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      stopSettling()
      document.removeEventListener('click', onClick)
      window.removeEventListener('popstate', onHistory)
      window.removeEventListener('hashchange', onHistory)
      window.removeEventListener('scroll', onScroll)
      clearTimeout(scrollTimer)
    }
  }, [])

  useEffect(() => {
    document.title = titleFor(at.route)
    // The build wrote this page's canonical link; after an in-app move it must name the new page. Unknown pages keep the last one.
    const link = document.querySelector<HTMLLinkElement>('link[rel="canonical"]')
    if (link && at.route !== 'notfound') link.href = new URL(pathOf(at.route), link.href).href
  }, [at.route])

  return {
    ...at,
    go: (page) => open.current(resolveUrl(pathOf(page))),
  }
}
