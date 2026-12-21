// How a tool call's failure is shown everywhere (Test Studio player, Bot Studio chat, Monitor call detail).
import type { ToolCall } from '../engine'

/** "timed out" / "failed", or null when the call succeeded. */
export function toolErrorText(call: Pick<ToolCall, 'error'>): string | null {
  if (!call.error) return null
  return call.error === 'timeout' ? 'timed out' : 'failed'
}

/** Visible label: "record_promise ✕ timed out" or "record_promise ✓". */
export function toolLabel(call: Pick<ToolCall, 'name' | 'error'>): string {
  const err = toolErrorText(call)
  return err ? `${call.name} ✕ ${err}` : call.name
}

/** Screen-reader text: "Tool record_promise failed: timed out." */
export function toolSrText(call: Pick<ToolCall, 'name' | 'error'>): string {
  const err = toolErrorText(call)
  return err ? `Tool ${call.name} failed: ${err}.` : `Tool ${call.name} succeeded.`
}
