// Turn-by-turn playback timing (pure). The engine finishes a call in milliseconds; this only paces the replay.
import type { Turn } from '../../engine'

export interface TurnTiming {
  /** Typing dots shown from here… */
  typingAt: number
  /** …the bubble appears here and its words reveal until textEnd. */
  bubbleAt: number
  textEnd: number
  words: number
}

export interface Schedule {
  turns: TurnTiming[]
  totalMs: number
}

export const PACE = {
  typingMs: 550,
  msPerWord: 70,
  maxTextMs: 2200,
  gapMs: 450,
  /** At 1× the first quick-demo call must finish within this (DESIGN §9: guided run fits 60 s). */
  budgetMs: 12_000,
  /** Reduced motion: whole bubble at once, short gap. */
  reducedGapMs: 150,
}

const wordsIn = (t: string) => (t.trim() ? t.trim().split(/\s+/).length : 0)

/** Schedule at 1×. Scaled down (never up) so a call never takes longer than PACE.budgetMs. */
export function buildSchedule(turns: Pick<Turn, 'text'>[], opts: { reduced?: boolean; budgetMs?: number } = {}): Schedule {
  const out: TurnTiming[] = []
  let t = 0
  for (const turn of turns) {
    const words = wordsIn(turn.text)
    if (opts.reduced) {
      out.push({ typingAt: t, bubbleAt: t, textEnd: t, words })
      t += PACE.reducedGapMs
      continue
    }
    const typingAt = t
    const bubbleAt = typingAt + PACE.typingMs
    const textEnd = bubbleAt + Math.min(PACE.maxTextMs, words * PACE.msPerWord)
    out.push({ typingAt, bubbleAt, textEnd, words })
    t = textEnd + PACE.gapMs
  }
  const total = out.length ? out[out.length - 1]!.textEnd : 0
  const budget = opts.budgetMs ?? PACE.budgetMs
  if (!opts.reduced && total > budget) {
    const k = budget / total
    for (const x of out) {
      x.typingAt *= k
      x.bubbleAt *= k
      x.textEnd *= k
    }
    return { turns: out, totalMs: budget }
  }
  return { turns: out, totalMs: total }
}

export interface Frame {
  /** Number of bubbles visible (fully or partly). */
  visible: number
  /** Index of the turn currently showing typing dots, or null. */
  typing: number | null
  /** Words shown in the last visible bubble (Infinity when complete). */
  partialWords: number
  done: boolean
}

/** What is on screen at `elapsed` ms (already multiplied by playback speed). */
export function frameAt(s: Schedule, elapsed: number): Frame {
  if (elapsed >= s.totalMs) return { visible: s.turns.length, typing: null, partialWords: Infinity, done: true }
  let visible = 0
  let typing: number | null = null
  let partialWords = Infinity
  for (let i = 0; i < s.turns.length; i++) {
    const x = s.turns[i]!
    if (elapsed >= x.bubbleAt) {
      visible = i + 1
      const span = x.textEnd - x.bubbleAt
      partialWords = span <= 0 || elapsed >= x.textEnd ? Infinity : Math.max(1, Math.ceil(((elapsed - x.bubbleAt) / span) * x.words))
    } else {
      if (elapsed >= x.typingAt) typing = i
      break
    }
  }
  return { visible, typing, partialWords, done: false }
}
