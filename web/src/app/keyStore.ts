// The visitor's Gemini key: kept in memory only (never localStorage/sessionStorage, never logged).
// Reloading the page forgets it.
import { useSyncExternalStore } from 'react'

let key: string | null = null
const listeners = new Set<() => void>()

export function getKey(): string | null {
  return key
}

export function setKey(k: string | null) {
  const v = k?.trim() ? k.trim() : null
  if (v === key) return
  key = v
  for (const l of listeners) l()
}

export function hasKey(): boolean {
  return key !== null
}

/** Last 4 characters only, for display. */
export function maskKey(k: string | null): string {
  if (!k) return ''
  return k.length <= 4 ? '••••' : `••••${k.slice(-4)}`
}

/** Calls `l` when the key is removed or replaced. Returns the way to end that. */
export function onKeyChange(l: () => void) {
  listeners.add(l)
  return () => listeners.delete(l)
}

/** React hook: true when a key is held in memory. */
export function useHasKey(): boolean {
  return useSyncExternalStore(onKeyChange, hasKey, () => false)
}
