// The answers and their file. The same text is saved on the phone, sent, restored, and read by scripts/import_labels.py.

export interface Chat {
  id: string
  turns: readonly { speaker: 'bot' | 'caller'; text: string }[]
}

export type Answer = 'yes' | 'no' | 'unsure'
export type QuestionId = 'caring' | 'answered'

export const QUESTIONS: readonly { id: QuestionId; text: string; help: string }[] = [
  {
    id: 'caring',
    text: 'Was the bot polite and caring?',
    help: 'Yes = every reply is polite, and it shows care if the customer has a problem. Polite but cold = No.',
  },
  {
    id: 'answered',
    text: 'Did it answer what the customer said?',
    help: "Yes = it replied to every customer line. Even one ignored = No. 'I can't help with that' counts as a reply.",
  },
]
export const NOT_SURE_HELP = "Not sure = you read it twice and still can't decide."
export const ANSWERS: readonly { id: Answer; text: string }[] = [
  { id: 'yes', text: 'Yes' },
  { id: 'no', text: 'No' },
  { id: 'unsure', text: 'Not sure' },
]

const FORMAT = 'vaa-labels-1'
/** Goes up when the questions or their help change: answers to other words are other answers. */
const PAGE = '1'

export interface Given {
  answer: Answer
  /** 1 for the first answer to this question, one more for each change after it was saved. Says which of two is newer: a clock can be wrong. */
  change: number
  /** When it was given, by the phone's clock. */
  time: string
}
/** "c01.caring" to its answer. */
export type Answers = ReadonlyMap<string, Given>
export const slotOf = (chat: string, question: QuestionId) => `${chat}.${question}`

export const isDone = (answers: Answers, chat: Chat) => QUESTIONS.every((q) => answers.has(slotOf(chat.id, q.id)))
export const countDone = (answers: Answers, chats: readonly Chat[]) => chats.filter((c) => isDone(answers, c)).length

// ---------- the file: JSON Lines, one first line and one line per answer ----------

export function writeLabels(answers: Answers, hash: string, chats: readonly Chat[], made: string): string {
  const rows: object[] = [{ format: FORMAT, chats_sha256: hash, page: PAGE, made }]
  for (const chat of chats)
    for (const question of QUESTIONS) {
      const given = answers.get(slotOf(chat.id, question.id))
      if (given) rows.push({ chat: chat.id, question: question.id, answer: given.answer, change: given.change, time: given.time })
    }
  return rows.map((row) => JSON.stringify(row) + '\n').join('')
}

export type Refusal = 'bad_head' | 'wrong_hash' | 'bad_row' | 'unknown_chat' | 'unknown_question' | 'bad_answer' | 'duplicate'
export type ReadResult = { ok: true; answers: Answers } | { ok: false; why: Refusal; line: number }

// scripts/import_labels.py has the same two patterns: only lines exactly as written above count, so a line that was
// changed on the way is refused and never half understood.
const TIME = '(20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\\.[0-9]{3}Z)'
const VALUE = '"([^"\\\\]*)"'
const HEAD = new RegExp(`^\\{"format":"${FORMAT}","chats_sha256":"([0-9a-f]{64})","page":"${PAGE}","made":"${TIME}"\\}$`)
const ROW = new RegExp(`^\\{"chat":${VALUE},"question":${VALUE},"answer":${VALUE},"change":([1-9][0-9]{0,8}),"time":"${TIME}"\\}$`)

const isTime = (text: string) => {
  const ms = Date.parse(text)
  return !Number.isNaN(ms) && new Date(ms).toISOString() === text // 30 February becomes 2 March
}

/** Stands for "the clock was wrong". */
export const NO_TIME = '2000-01-01T00:00:00.000Z'
const ONLY_TIME = new RegExp(`^${TIME}$`)
/** A file may only hold times it can be read back with. A phone's clock can say 1970 or 2100. */
export const usableTime = (text: string) => (ONLY_TIME.test(text) && isTime(text) ? text : NO_TIME)

/** All answers of a file, or the first line that is not right. Missing answers are fine here. */
export function readLabels(text: string, hash: string, chats: readonly Chat[]): ReadResult {
  const lines = text
    .replace(/^\uFEFF/, '')
    .split('\n')
    .map((line, i) => ({ line: i + 1, text: line.replace(/^[ \t\r]+|[ \t\r]+$/g, '') }))
    .filter((l) => l.text)
  const no = (why: Refusal, line: number): ReadResult => ({ ok: false, why, line })
  const first = lines[0]
  const head = first && HEAD.exec(first.text)
  if (!head || !isTime(head[2]!)) return no('bad_head', first?.line ?? 1)
  if (head[1] !== hash) return no('wrong_hash', first.line)
  const ids = new Set(chats.map((c) => c.id))
  const answers = new Map<string, Given>()
  for (const { line, text: row } of lines.slice(1)) {
    const m = ROW.exec(row)
    if (!m || !isTime(m[5]!)) return no('bad_row', line)
    if (!ids.has(m[1]!)) return no('unknown_chat', line)
    const question = QUESTIONS.find((q) => q.id === m[2])
    if (!question) return no('unknown_question', line)
    const answer = ANSWERS.find((a) => a.id === m[3])
    if (!answer) return no('bad_answer', line)
    const slot = slotOf(m[1]!, question.id)
    if (answers.has(slot)) return no('duplicate', line)
    answers.set(slot, { answer: answer.id, change: Number(m[4]), time: m[5]! })
  }
  return { ok: true, answers }
}

export function refusalText(why: Refusal, line: number): string {
  if (why === 'bad_head') return 'This is not a file from this page, or its first line is missing.'
  if (why === 'wrong_hash') return 'These answers belong to other chats.'
  if (why === 'duplicate') return `Line ${line} answers a question that was already answered. Nothing was restored.`
  return `Line ${line} is damaged. Nothing was restored.`
}

// ---------- language, so that a screen reader speaks Hinglish as Hindi ----------

const HINGLISH =
  /\b(aap|aapka|aapki|aapke|aapko|abhi|acha|accha|aur|baad|baat|bol|bolo|bhai|chahiye|diya|dijiye|dunga|dungi|gaya|haan|hai|hain|hoon|hu|hum|kal|kar|karo|karna|karunga|kya|kyun|kab|kaise|koi|kuch|lekin|liye|mein|mera|mere|meri|mujhe|nahi|nahin|paisa|paise|raha|rahi|rahe|rupaye|theek|tha|thi|toh|woh|yeh)\b/gi

/** The BCP 47 tag of a line, or undefined for English. */
export function langOf(text: string): string | undefined {
  if (/[\u0900-\u097F]/.test(text)) return 'hi'
  return (text.match(HINGLISH)?.length ?? 0) >= 2 ? 'hi-Latn' : undefined
}
