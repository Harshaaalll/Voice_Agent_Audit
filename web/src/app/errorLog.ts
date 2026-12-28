// Local error log: the last few errors, kept in this tab's memory only. Nothing is sent anywhere.
// Details are scrubbed before they are stored, so a copied bug report never carries the Gemini key or text the
// visitor typed (best effort: quoted text, long numbers, emails and key-like strings are removed).
import { useSyncExternalStore } from 'react'
import { getKey } from './keyStore'

export type ErrorKind = 'render' | 'error' | 'unhandledrejection'

export interface ErrorEntry {
  id: number
  /** ISO time */
  time: string
  kind: ErrorKind
  name: string
  message: string
  /** First stack lines (scrubbed), may be empty. */
  stack: string[]
}

export const MAX_ERRORS = 20
const MAX_MESSAGE = 300
const MAX_STACK_LINES = 12
const MAX_STACK_LINE = 200

export const REMOVED = {
  key: '[key removed]',
  text: '[text removed]',
  number: '[number removed]',
  email: '[email removed]',
} as const

/**
 * Remove secrets and user text from an error message or stack line.
 * - the key held in memory, and anything shaped like an API key or token
 * - quoted text with a space in it or over 40 characters (error messages often quote the input that broke them);
 *   short identifiers such as (reading 'map') are kept, they help find the bug
 * - emails and runs of 7+ digits
 */
export function scrub(input: unknown, key: string | null = getKey()): string {
  let s = typeof input === 'string' ? input : String(input ?? '')
  if (key && key.length >= 4) {
    s = s.split(key).join(REMOVED.key)
    const enc = encodeURIComponent(key)
    if (enc !== key) s = s.split(enc).join(REMOVED.key)
  }
  s = s
    .replace(/AIza[0-9A-Za-z_-]{10,}/g, REMOVED.key)
    .replace(/\b(?:sk|pk|rk|ghp|gho|ghs|github_pat|xox[abprs])[-_][A-Za-z0-9_-]{8,}/g, REMOVED.key)
    .replace(/\bBearer\s+[A-Za-z0-9._~+/=-]+/gi, `Bearer ${REMOVED.key}`)
    .replace(/((?:[?&]|\b)(?:key|api_key|apikey|access_token|token|x-goog-api-key)\s*[=:]\s*)["']?[^\s&"',;)]+/gi, `$1${REMOVED.key}`)
    .replace(/[A-Z0-9._%+-]+(?:@|%40)[A-Z0-9.-]+\.[A-Z]{2,}/gi, REMOVED.email)
  // JSON string values ("callerName":"Rajeshwari"): data, never code, so removed whatever their length
  s = s.replace(/("[^"\n]{1,60}"\s*:\s*)"[^"\n]*"/g, `$1"${REMOVED.text}"`)
  // quoted user text: "...", '...', “...”, `...`
  s = s.replace(/"[^"\n]*"|“[^”\n]*”|`[^`\n]*`|'[^'\n]*'/g, (q) => {
    const inner = q.slice(1, -1)
    return /\s/.test(inner) || inner.length > 40 ? `${q[0]}${REMOVED.text}${q[q.length - 1]}` : q
  })
  // long numbers (phone numbers, account numbers, JSON values, tel:), but not file:line:column in stack frames
  const frames: string[] = []
  s = s.replace(/\.(?:[cm]?js|jsx|tsx?|html)(?:\?[^\s:)]*)?(?::\d+){1,2}/g, (m) => `\u0000${frames.push(m) - 1}\u0000`)
  s = s.replace(/(?<![\d.])\d[\d ,-]{5,}\d(?!\d)/g, (m) => (m.replace(/\D/g, '').length >= 7 ? REMOVED.number : m))
  s = s.replace(/\u0000(\d+)\u0000/g, (_, i: string) => frames[Number(i)]!)
  return s
}

function clip(s: string, n: number): string {
  return s.length > n ? s.slice(0, n - 1) + '…' : s
}

/** Turn anything thrown into a scrubbed entry (without id/time). */
export function describeError(err: unknown, kind: ErrorKind, extraStack?: string): Omit<ErrorEntry, 'id' | 'time'> {
  let name = 'Error'
  let message: string
  let stack = ''
  if (err instanceof Error) {
    name = err.name || 'Error'
    message = err.message
    stack = err.stack ?? ''
  } else if (typeof err === 'string') {
    message = err
  } else {
    // Objects thrown or rejected: never stringify them as JSON (they may hold user data); name the type only.
    message = err === undefined || err === null ? String(err) : `non-Error value (${typeof err})`
  }
  const lines = [stack, extraStack ?? '']
    .join('\n')
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith(`${name}:`) && l !== message)
    .slice(0, MAX_STACK_LINES)
    .map((l) => clip(scrub(l), MAX_STACK_LINE))
  return { kind, name: clip(scrub(name), 60), message: clip(scrub(message), MAX_MESSAGE), stack: lines }
}

// ---------- the in-memory store ----------

let entries: ErrorEntry[] = []
let nextId = 1
const listeners = new Set<() => void>()
const emit = () => {
  for (const l of listeners) l()
}

export function logError(err: unknown, kind: ErrorKind, extraStack?: string, now: Date = new Date()): ErrorEntry {
  const e: ErrorEntry = { id: nextId++, time: now.toISOString(), ...describeError(err, kind, extraStack) }
  entries = [...entries, e].slice(-MAX_ERRORS)
  emit()
  return e
}

export function getErrors(): ErrorEntry[] {
  return entries
}

export function clearErrors() {
  entries = []
  emit()
}

function subscribe(l: () => void) {
  listeners.add(l)
  return () => listeners.delete(l)
}

const EMPTY: ErrorEntry[] = []
/** React hook: the current error list. */
export function useErrors(): ErrorEntry[] {
  return useSyncExternalStore(subscribe, getErrors, () => EMPTY)
}

// ---------- global handlers ----------

/** Browser noise that is not a bug in this app. */
export function isIgnorable(message: string, filename = ''): boolean {
  if (/^ResizeObserver loop/i.test(message)) return true
  if (/^(chrome|moz|safari|safari-web)-extension:/.test(filename)) return true
  if (message === 'Script error.' && !filename) return true // cross-origin script, no details available
  return false
}

type ErrorTarget = Pick<Window, 'addEventListener' | 'removeEventListener'>

/** Record uncaught errors and unhandled promise rejections. Returns a function that removes the handlers. */
export function installGlobalErrorHandlers(target: ErrorTarget = window): () => void {
  const onError = (ev: Event) => {
    const e = ev as ErrorEvent
    const message = e.message ?? ''
    if (isIgnorable(message, e.filename ?? '')) return
    logError(e.error ?? message, 'error')
  }
  const onRejection = (ev: Event) => {
    const e = ev as PromiseRejectionEvent
    logError(e.reason, 'unhandledrejection')
  }
  target.addEventListener('error', onError)
  target.addEventListener('unhandledrejection', onRejection)
  return () => {
    target.removeEventListener('error', onError)
    target.removeEventListener('unhandledrejection', onRejection)
  }
}

// ---------- bug report text ----------

/** The page named in a bug report: the path only, never the query or hash (they can hold anything). */
export const currentPage = () => (typeof window !== 'undefined' ? window.location.pathname : '/')

export const ISSUES_URL = 'https://github.com/Harshaaalll/Voice_Agent_Audit/issues/new'

/** Markdown for a GitHub issue. Holds only scrubbed entries, the page route and the time. */
export function formatReport(list: ErrorEntry[], page: string): string {
  const shown = list.slice(-5)
  const body = shown
    .map((e) => [`- ${e.time} · ${e.kind} · ${e.name}: ${e.message}`, ...e.stack.map((l) => `    ${l}`)].join('\n'))
    .join('\n')
  return [
    '**What I was doing**',
    '(describe the steps here)',
    '',
    `**Error details** (copied from the app; your key and typed text are removed)`,
    `- Page: ${scrub(page).slice(0, 80) || '/'}`,
    `- Errors in this tab: ${list.length}${list.length > shown.length ? ` (last ${shown.length} shown)` : ''}`,
    '',
    '```',
    body || '(none recorded)',
    '```',
  ].join('\n')
}
