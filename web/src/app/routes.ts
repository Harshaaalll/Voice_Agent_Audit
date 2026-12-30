// The one list of pages. The router, header, footer, tab titles, sitemap and the build (vite.config.ts) all read it.
// Pure string code: it also runs in node at build time, so no DOM types here.

export interface PageRoute {
  path: string
  id: string
  /** Name in the menu, the footer and wherever the page is named. */
  label: string
  /** Shorter name for the header. Nine pages only just fit at 1024 px. */
  short: string
  group: 'learn' | 'use'
  /** Browser tab and search result title. */
  title: string
  description: string
  /** Only for people who have the address: noindex, and not in the header, footer, not-found list or sitemap. */
  hidden?: true
}

/** The pages everybody finds. Menus and the sitemap read this list. */
export const ROUTES = [
  {
    path: '/',
    id: 'landing',
    label: 'Home',
    short: 'Home',
    group: 'learn',
    title: 'Voice Agent Audit',
    description:
      'Fake callers test a built-in demo voice bot, in text. See each broken rule and a Green, Yellow or Red verdict. Free, in your browser, fictional data.',
  },
  {
    path: '/how-it-works',
    id: 'how',
    label: 'How it works',
    short: 'How it works',
    group: 'learn',
    title: 'How it works · Voice Agent Audit',
    description: 'From fake call to verdict in three steps: what Green, Yellow, Red and "not enough evidence" mean, and what the demo cannot do.',
  },
  {
    path: '/callers',
    id: 'callers',
    label: 'AI callers',
    short: 'Callers',
    group: 'learn',
    title: 'AI callers · Voice Agent Audit',
    description: 'Meet the fake customers who test a bot: angry, confused, Hinglish, wrong person and more. What each one says and what the bot must do.',
  },
  {
    path: '/rules',
    id: 'rules',
    label: 'Rules',
    short: 'Rules',
    group: 'learn',
    title: 'Rules · Voice Agent Audit',
    description: 'The rules checked on every simulated call, in plain words: what each rule means, how it is checked and how to fix a break.',
  },
  {
    path: '/checklist',
    id: 'checklist',
    label: 'Go-live checklist',
    short: 'Checklist',
    group: 'learn',
    title: 'Go-live checklist · Voice Agent Audit',
    description: 'Twelve questions to answer before a voice bot calls real people. Some you can test with this project, some only you can check.',
  },
  {
    path: '/test-studio',
    id: 'studio',
    label: 'Test Studio',
    short: 'Test Studio',
    group: 'use',
    title: 'Test Studio · Voice Agent Audit',
    description: 'Pick fake callers, run them against the built-in demo bot in text, and see the exact turn where a rule broke.',
  },
  {
    path: '/bot-studio',
    id: 'bot',
    label: 'Bot Studio',
    short: 'Bot Studio',
    group: 'use',
    title: 'Bot Studio · Voice Agent Audit',
    description: "Change the demo bot's script, limits and tools in plain forms, chat with it, save versions and roll back.",
  },
  {
    path: '/monitor',
    id: 'monitor',
    label: 'Monitor',
    short: 'Monitor',
    group: 'use',
    title: 'Monitor · Voice Agent Audit',
    description: 'Paste or upload call transcripts and check them with the same rules. See what fails most and whether it is getting worse.',
  },
  {
    path: '/connect',
    id: 'connect',
    label: 'Connect your bot',
    short: 'Connect',
    group: 'use',
    title: 'Connect your bot · Voice Agent Audit',
    description: 'Check from the command line that your own bot can connect: the three addresses it must answer and the five checks we run.',
  },
] as const satisfies readonly PageRoute[]

const HIDDEN_ROUTES = [
  {
    path: '/label',
    id: 'label',
    label: 'Label chats',
    short: 'Label',
    group: 'use',
    title: 'Label chats · Voice Agent Audit',
    description: 'For the project owner: read made-up calls and answer two questions about each one. Nothing is sent by itself.',
    hidden: true,
  },
] as const satisfies readonly PageRoute[]

/** Every page that has an address: the build and the router read this list. */
export const ALL_ROUTES = [...ROUTES, ...HIDDEN_ROUTES] as const

export type PageId = (typeof ALL_ROUTES)[number]['id']
export type Path = (typeof ALL_ROUTES)[number]['path']
export type Route = PageId | 'notfound'

export function pageOf(id: PageId): (typeof ALL_ROUTES)[number] {
  return ALL_ROUTES.find((r) => r.id === id)!
}

export function pathOf(id: PageId): Path {
  return pageOf(id).path
}

export const APP_NAME = 'Voice Agent Audit'

/** Browser tab title for a route, e.g. "Test Studio · Voice Agent Audit". */
export function titleFor(r: Route): string {
  return r === 'notfound' ? `Page not found · ${APP_NAME}` : pageOf(r).title
}

// ---------- the resolver ----------

/**
 * The page a URL path names, or null. Accepts "/rules", "/rules/" and "/rules/index.html" (what a static host serves
 * for the same file). Case matters, as on the host. Percent-encoding is decoded once; an encoded slash is not a slash.
 */
export function matchPath(pathname: string): PageId | null {
  if (/%(2f|5c)/i.test(pathname)) return null
  let p: string
  try {
    p = decodeURIComponent(pathname)
  } catch {
    return null
  }
  const dir = (path: string) => (path === '/' ? '/' : `${path}/`)
  return ALL_ROUTES.find((r) => p === r.path || p === dir(r.path) || p === `${dir(r.path)}index.html`)?.id ?? null
}

const TOUR = /(^|[?&])tour=1(&|$)/
/** Hash addresses from before the site had real pages ("/#/studio"). Shared links still use them. */
const OLD_HASH: Record<string, PageId> = { '': 'landing', studio: 'studio', bot: 'bot', monitor: 'monitor' }

/**
 * An old hash link: "#/studio" → studio, "#how" → how; "", "#", "#/" and other in-page anchors ("#main") → landing;
 * an unknown "#/path" → notfound. "?tour=1" or "#/studio?tour=1" asks for the tour.
 */
export function parseRoute(hash: string, search = ''): { route: Route; tour: boolean } {
  const [path = '', query = ''] = hash.replace(/^#\/?/, '').split('?')
  const tour = TOUR.test(query) || TOUR.test(search)
  if (!hash.startsWith('#/')) return { route: path === 'how' ? 'how' : 'landing', tour }
  const p = path.replace(/\/$/, '')
  return { route: Object.hasOwn(OLD_HASH, p) ? OLD_HASH[p]! : 'notfound', tour }
}

export interface Resolved {
  route: Route
  /** The page's address, always taken from ROUTES. Null when there is no such page. */
  path: Path | null
  /** Start the guided tour. */
  tour: boolean
  /** The address is an old one: replace it with `path`. */
  replace: boolean
}

const NOT_FOUND: Resolved = { route: 'notfound', path: null, tour: false, replace: false }

/**
 * Which page a location shows. Never throws. Old hash links count only at "/". "?tour=1" on any page opens the
 * Test Studio, where the tour runs.
 */
export function resolveUrl(pathname: string, search = '', hash = ''): Resolved {
  const page = matchPath(pathname)
  if (!page) return NOT_FOUND
  const asked = parseRoute(page === 'landing' ? hash : '', search)
  if (asked.route === 'notfound') return NOT_FOUND
  const target = page === 'landing' ? asked.route : page
  const route = asked.tour ? 'studio' : target
  return { route, path: pathOf(route), tour: asked.tour, replace: route !== page || (page === 'landing' && hash.startsWith('#/')) }
}

/** A query string without "tour=1" (other parameters stay). */
export function withoutTour(search: string): string {
  const rest = search.replace(/^\?/, '').split('&').filter((p) => p && p !== 'tour=1')
  return rest.length ? `?${rest.join('&')}` : ''
}

/** What to show on the not-found page for "#/nope?x=1" or "/nope": "/nope". Path only, max 80 characters. */
export function hashPath(hash: string): string {
  const p = '/' + hash.replace(/^#?\/?/, '').split('?')[0]!
  return p.length > 80 ? p.slice(0, 79) + '…' : p
}
