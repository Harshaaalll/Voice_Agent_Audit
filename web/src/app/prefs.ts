// Small browser preferences. Safe in node (SSR smoke tests) and when storage is blocked.
// The Gemini key is NOT here: it lives in memory only (see keyStore.ts).

export type Theme = 'dark' | 'light'
export { hashPath, parseRoute, titleFor, type Route } from './routes'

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

// ---------- the answers of the labelling page and of the go-live checklist ----------
// Not preferences: here a page must know when something could not be read or saved. `clearSavedData` leaves them alone.

/** Null when nothing is saved. Throws when the browser blocks storage. */
export function readKept(key: string): string | null {
  return window.localStorage.getItem(key)
}

/** True only when the text is really there afterwards. */
export function keep(key: string, text: string): boolean {
  try {
    const kept = window.localStorage
    kept.setItem(key, text)
    return kept.getItem(key) === text
  } catch {
    return false
  }
}

export function clearSavedData() {
  for (const k of Object.values(KEYS)) write(k, null)
}
