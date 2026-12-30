// The checklist answers of one browser: saved after every tap. Knows when saving failed, and takes over what another tab
// saved before it writes.
import { keep, readKept } from '../../app/prefs'
import { ANSWERS, QUESTIONS, type Answer, type Answers, type QuestionId } from './questions'

export const KEY = 'vaa.checklist'

export interface Shelf {
  /** Throws when the browser blocks storage. */
  read: (key: string) => string | null
  /** False when the text is not there afterwards. */
  write: (key: string, text: string) => boolean
}
const BROWSER: Shelf = { read: readKept, write: keep }

const isObject = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x)

export function writeAnswers(answers: Answers): string {
  return JSON.stringify({ v: 1, answers })
}

/** Null when the text is not ours. Questions and answers that we do not know are left out. */
export function readAnswers(text: string): Answers | null {
  let saved: unknown
  try {
    saved = JSON.parse(text)
  } catch {
    return null
  }
  if (!isObject(saved) || saved.v !== 1 || !isObject(saved.answers)) return null
  const given = saved.answers
  const out: Answers = {}
  for (const { id } of QUESTIONS) {
    const answer = Object.hasOwn(given, id) ? ANSWERS.find((a) => a.id === given[id]) : undefined
    if (answer) out[id] = answer.id
  }
  return out
}

export class CheckStore {
  /** What the page shows. */
  answers: Answers = {}
  /** The browser does not let us read. */
  blocked = false
  /** Something is saved that we cannot read. The next answer replaces it. */
  unreadable = false
  /** What we last read or wrote. */
  private saved: Answers = {}
  /** Changed here and not saved yet; null: the answer was taken away. */
  private pending = new Map<QuestionId, Answer | null>()
  private cleared: Answers | null = null

  constructor(private shelf: Shelf = BROWSER) {
    this.look()
  }

  get notSaved(): boolean {
    return this.pending.size > 0
  }

  get canUndo(): boolean {
    return this.cleared !== null && Object.keys(this.answers).length === 0
  }

  /** Take over what another tab saved. False when we do not know what is saved: then nothing may be written. */
  look(): boolean {
    let text: string | null
    try {
      text = this.shelf.read(KEY)
    } catch {
      this.blocked = true
      return false
    }
    const wasBlocked = this.blocked
    this.blocked = false
    const saved = text === null ? null : readAnswers(text)
    this.unreadable = text !== null && saved === null
    if (!saved) return true // the answers on the page stay, and the next change saves them all
    // Another tab changed it after us, so theirs is newer. After a block we cannot tell: then ours stays.
    if (!wasBlocked) for (const { id } of QUESTIONS) if (saved[id] !== this.saved[id]) this.pending.delete(id)
    this.saved = saved
    this.show()
    return true
  }

  answer(id: QuestionId, answer: Answer): void {
    this.change(() => [[id, answer]])
    this.cleared = null
  }

  clear(): void {
    this.change(() => {
      this.cleared = this.answers
      return QUESTIONS.map((q) => [q.id, null])
    })
  }

  /** Bring the cleared answers back. One given in another tab since then stays. */
  undoClear(): void {
    const cleared = this.cleared ?? {}
    this.change(() => QUESTIONS.flatMap(({ id }) => (cleared[id] && !this.answers[id] ? [[id, cleared[id]]] : [])))
    this.cleared = null
  }

  /** `changes` is asked after we have seen what is saved now. */
  private change(changes: () => [QuestionId, Answer | null][]): void {
    const mayWrite = this.look()
    for (const [id, answer] of changes()) this.pending.set(id, answer)
    this.show()
    if (!mayWrite || !this.shelf.write(KEY, writeAnswers(this.answers))) return
    this.saved = this.answers
    this.pending.clear()
    this.unreadable = false
  }

  private show(): void {
    const answers: Answers = {}
    for (const { id } of QUESTIONS) {
      const answer = this.pending.has(id) ? this.pending.get(id) : this.saved[id]
      if (answer) answers[id] = answer
    }
    this.answers = answers
  }
}
