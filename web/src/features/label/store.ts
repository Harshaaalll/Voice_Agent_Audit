// The answers of one phone: in memory, and saved after every tap. Knows when saving failed, and never writes over saved
// text it cannot read.
import { keep, readKept } from '../../app/prefs'
import { readLabels, slotOf, usableTime, writeLabels, type Answer, type Answers, type Chat, type Given, type QuestionId } from './labels'

export interface Shelf {
  /** Throws when the browser blocks storage. */
  read: (key: string) => string | null
  /** False when the text is not there afterwards. */
  write: (key: string, text: string) => boolean
}
export const PHONE: Shelf = { read: readKept, write: keep }

export class LabelStore {
  readonly key: string
  answers: Answers = new Map()
  /** The last change is only in memory. */
  notSaved = false
  /** The browser does not let us read. */
  blocked = false
  /** Saved text that cannot be read. It stays until the owner decides. */
  unreadable: string | null = null
  /** What we last read or wrote: anything else on the shelf comes from another tab. */
  private known: string | null = null
  /** Changed here and not saved yet. */
  private pending = new Set<string>()
  /** Those of them that were changed while we could not see what is saved. */
  private blind = new Set<string>()

  constructor(
    readonly chats: readonly Chat[],
    readonly hash: string,
    private shelf: Shelf = PHONE,
    readonly now: () => string = () => new Date().toISOString(),
  ) {
    this.key = `vaa.labels.${hash}`
    this.look()
  }

  /** Take over what another tab saved. False when we do not know what is saved: then nothing may be written. */
  look(): boolean {
    let text: string | null
    try {
      text = this.shelf.read(this.key)
      this.blocked = false
    } catch {
      this.blocked = true
      return false
    }
    if (text === null || text === this.known) {
      this.blind.clear()
      return true
    }
    const saved = readLabels(text, this.hash, this.chats)
    if (!saved.ok) {
      this.unreadable = text
      return false
    }
    this.unreadable = null
    this.answers = this.notSaved ? this.join(saved.answers) : saved.answers
    this.blind.clear()
    this.known = text
    return true
  }

  answer(chat: string, question: QuestionId, answer: Answer): void {
    const mayWrite = this.look()
    this.change([[slotOf(chat, question), { answer, time: usableTime(this.now()) }]])
    this.save(mayWrite)
  }

  /** How many of these answers are different from the ones here. */
  different(incoming: Answers): number {
    return [...incoming].filter(([slot, a]) => this.answers.has(slot) && this.answers.get(slot)!.answer !== a.answer).length
  }

  /** Add them. Answers that are only here stay. The owner has agreed to replace different ones and unreadable text. */
  restore(incoming: Answers): void {
    this.look()
    this.change([...incoming].filter(([slot, a]) => this.answers.get(slot)?.answer !== a.answer))
    this.startNew()
    this.save(!this.blocked)
  }

  /** The owner gives up the unreadable text: the next answer writes over it. */
  startNew(): void {
    this.known = this.unreadable ?? this.known
    this.unreadable = null
  }

  /** The file with all answers so far. */
  text(): string {
    return writeLabels(this.answers, this.hash, this.chats, usableTime(this.now()))
  }

  private change(changes: readonly (readonly [slot: string, given: Omit<Given, 'change'>])[]): void {
    const answers = new Map(this.answers)
    for (const [slot, { answer, time }] of changes) {
      const before = answers.get(slot)?.change ?? 0
      answers.set(slot, { answer, change: this.pending.has(slot) ? before : before + 1, time })
      this.pending.add(slot)
      if (this.blocked) this.blind.add(slot)
    }
    this.answers = answers
  }

  /** What another tab saved, and the changes that are only here. The clock decides only between two tabs' equally new changes. */
  private join(saved: Answers): Answers {
    const out = new Map([...this.answers, ...saved])
    for (const slot of this.pending) {
      const mine = this.answers.get(slot)!
      const theirs = saved.get(slot)
      if (!theirs) continue
      // While we were blocked no tab could save: what is saved is older.
      const newer = this.blind.has(slot) || mine.change > theirs.change || (mine.change === theirs.change && mine.time >= theirs.time)
      if (newer) out.set(slot, { ...mine, change: Math.max(mine.change, theirs.change + 1) })
      else this.pending.delete(slot)
    }
    return out
  }

  private save(mayWrite: boolean): void {
    const text = this.text()
    const readable = readLabels(text, this.hash, this.chats).ok
    this.notSaved = !(mayWrite && readable && this.shelf.write(this.key, text))
    if (this.notSaved) return
    this.known = text
    this.pending.clear()
  }
}
