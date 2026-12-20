// Small browser preferences. Safe in node (SSR smoke tests) and when storage is blocked.
// The Gemini key is NOT here: it lives in memory only (see keyStore.ts).

export type Theme = 'dark' | 'light'
export type Route = 'landing' | 'studio' | 'bot' | 'monitor'

export const ROUTE_PATHS: Record<Route, string> = { landing: '', studio: 'studio', bot: 'bot', monitor: 'monitor' }

const KEYS = { theme: 'vaa.theme', tourDone: 'vaa.tourDone', reduceMotion: 'vaa.reduceMotion' } as const

function storage(): Storage | null {
  try {
    return typeof window !== 'undefined' && window.localStorage ? window.localStorage : null
  } catch {
    return null
  }
}

function read(key: string): string | null {
  try {
    return storage()?.getItem(key) ?? null
  } catch {
    return null
  }
}

function write(key: string, value: string | null) {
  try {
    const s = storage()
    if (!s) return
    if (value === null) s.removeItem(key)
    else s.setItem(key, value)
  } catch {
    /* storage full or blocked: preferences are optional */
  }
}

export function initialTheme(): Theme {
  const saved = read(KEYS.theme)
  if (saved === 'dark' || saved === 'light') return saved
  if (typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: light)').matches) return 'light'
  return 'dark'
}

export function saveTheme(t: Theme) {
  write(KEYS.theme, t)
  if (typeof document !== 'undefined') document.documentElement.dataset.theme = t
}

export const tourDone = () => read(KEYS.tourDone) === '1'
export const setTourDone = () => write(KEYS.tourDone, '1')

export const savedReduceMotion = () => read(KEYS.reduceMotion) === '1'
export const saveReduceMotion = (on: boolean) => write(KEYS.reduceMotion, on ? '1' : null)

export function clearSavedData() {
  for (const k of Object.values(KEYS)) write(k, null)
}

/** Hash routing: "#/studio" → studio; anything else → landing. "?tour=1" or "#/studio?tour=1" asks for the tour. */
export function parseRoute(hash: string, search = ''): { route: Route; tour: boolean } {
  const h = hash.replace(/^#\/?/, '')
  const [path = '', query = ''] = h.split('?')
  const tour = /(^|&)tour=1(&|$)/.test(query) || /[?&]tour=1(&|$)/.test(search)
  const p = path.replace(/\/$/, '')
  const route = (Object.keys(ROUTE_PATHS) as Route[]).find((r) => r !== 'landing' && ROUTE_PATHS[r] === p) ?? 'landing'
  return { route, tour }
}

export const APP_NAME = 'Voice Agent Audit'
const ROUTE_TITLES: Record<Route, string | null> = { landing: null, studio: 'Test Studio', bot: 'Bot Studio', monitor: 'Monitor' }

/** Browser tab title for a route, e.g. "Test Studio · Voice Agent Audit". */
export function titleFor(r: Route): string {
  const t = ROUTE_TITLES[r]
  return t ? `${t} · ${APP_NAME}` : APP_NAME
}

export function routeHash(r: Route): string {
  return `#/${ROUTE_PATHS[r]}`
}
