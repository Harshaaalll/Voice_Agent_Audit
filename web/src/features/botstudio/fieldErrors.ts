// Per-field error bookkeeping for Bot Studio (pure, tested). A rejected edit leaves the stored value unchanged and
// records an error on that field; the error must clear when the field is put back to the stored value, when the
// edit later succeeds, or when an undo / restore / roll back replaces the settings.
import type { ValidationError } from '../../engine'
import { SETTINGS_SCHEMA } from '../../engine'

export type FieldErrors = Record<string, string>

export type FieldEvent =
  | { type: 'result'; key: string; ok: true }
  | { type: 'result'; key: string; ok: false; message: string }
  /** The draft was typed back to the stored value: nothing to apply, so the old error no longer applies. */
  | { type: 'revert'; key: string }
  /** Undo / restore / roll back / emergency stop replaced the settings: every per-field error is out of date. */
  | { type: 'reset' }

export function fieldErrorsReducer(errs: FieldErrors, ev: FieldEvent): FieldErrors {
  if (ev.type === 'reset') return {}
  const n = { ...errs }
  if (ev.type === 'revert' || ev.ok) delete n[ev.key]
  else n[ev.key] = ev.message
  return n
}

const LABEL: Record<string, string> = Object.fromEntries(SETTINGS_SCHEMA.map((s) => [s.key, s.label]))
const labelFor = (key: string) => LABEL[key] ?? (key.startsWith('prompt.') ? `Prompt ${key.slice(7)}` : key || 'Settings')

/** Everything that must be fixed first: blocking (cross-setting / prompt) errors plus rejected field edits, one per key. */
export function pendingFixes(errs: FieldErrors, blocking: ValidationError[]): { key: string; label: string; message: string }[] {
  const out = new Map<string, { key: string; label: string; message: string }>()
  for (const b of blocking) if (!out.has(b.key)) out.set(b.key, { key: b.key, label: labelFor(b.key), message: b.message })
  for (const [key, message] of Object.entries(errs)) if (key !== '' && message && !out.has(key)) out.set(key, { key, label: labelFor(key), message })
  return [...out.values()]
}

/** Why Run (and Save) is disabled, in words; null when it is allowed. */
export function blockReason(fixes: { label: string; message: string }[], active: boolean, action: 'run' | 'save' = 'run'): string | null {
  if (fixes.length === 1) return `Fix first: ${fixes[0]!.label} — ${fixes[0]!.message}`
  if (fixes.length > 1) return `${fixes.length} fixes needed first: ${fixes.map((f) => f.label).join(', ')}.`
  if (action === 'run' && !active) return 'The bot is switched off (emergency stop). Turn it back on to run.'
  return null
}
