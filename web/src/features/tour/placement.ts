// Where the tour popover goes (pure). It must not cover the spotlighted target when there is any room.

export interface Rect {
  top: number
  left: number
  width: number
  height: number
}

export interface Placement {
  top: number
  left: number
  side: 'below' | 'above' | 'right' | 'left' | 'docked' | 'center'
}

const GAP = 12
const EDGE = 12

const clamp = (n: number, lo: number, hi: number) => Math.min(Math.max(n, lo), Math.max(lo, hi))

/**
 * Try below, above, right, left of the target. If none fits (the target fills the screen), dock the popover
 * at the bottom of the viewport; the caller scrolls the target's top into view first.
 */
export function placePopover(rect: Rect | null, vw: number, vh: number, w: number, h: number): Placement {
  const width = Math.min(w, vw - EDGE * 2)
  if (!rect) return { top: Math.max(EDGE, vh / 2 - h / 2), left: Math.max(EDGE, vw / 2 - width / 2), side: 'center' }
  const bottom = rect.top + rect.height
  const right = rect.left + rect.width
  const hLeft = clamp(rect.left, EDGE, vw - width - EDGE)
  const vTop = clamp(rect.top, EDGE, vh - h - EDGE)
  if (bottom + GAP + h <= vh - EDGE) return { top: bottom + GAP, left: hLeft, side: 'below' }
  if (rect.top - GAP - h >= EDGE) return { top: rect.top - GAP - h, left: hLeft, side: 'above' }
  if (right + GAP + width <= vw - EDGE) return { top: vTop, left: right + GAP, side: 'right' }
  if (rect.left - GAP - width >= EDGE) return { top: vTop, left: rect.left - GAP - width, side: 'left' }
  return { top: vh - h - EDGE, left: clamp(vw / 2 - width / 2, EDGE, vw - width - EDGE), side: 'docked' }
}

export function overlaps(a: Rect, b: Rect): boolean {
  return a.left < b.left + b.width && b.left < a.left + a.width && a.top < b.top + b.height && b.top < a.top + a.height
}

/** Scroll position that puts the target's top just under the sticky header (room below it for the popover). */
export function scrollTargetTop(targetTopInPage: number, headerH: number): number {
  return Math.max(0, targetTopInPage - headerH - 16)
}
