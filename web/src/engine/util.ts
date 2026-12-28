// Small pure helpers: seeded RNG, stable hash, date/time and text helpers.

/** mulberry32: small, fast, deterministic PRNG. */
export function createRng(seed: number): () => number {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

export function pick<T>(rng: () => number, items: readonly T[]): T {
  if (items.length === 0) throw new Error('pick() from empty list')
  return items[Math.floor(rng() * items.length)] as T
}

/** FNV-1a 32-bit hash of a string, as 8 hex chars. */
export function fnv1a(text: string): string {
  let h = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i)
    h = Math.imul(h, 0x01000193) >>> 0
  }
  return h.toString(16).padStart(8, '0')
}

export function hashNumber(text: string): number {
  return parseInt(fnv1a(text), 16)
}

/** JSON with sorted keys; undefined values dropped. */
export function stableStringify(value: unknown): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value) ?? 'null'
  if (Array.isArray(value)) return `[${value.map(stableStringify).join(',')}]`
  const obj = value as Record<string, unknown>
  const keys = Object.keys(obj)
    .filter((k) => obj[k] !== undefined)
    .sort()
  return `{${keys.map((k) => `${JSON.stringify(k)}:${stableStringify(obj[k])}`).join(',')}}`
}

export function stableHash(value: unknown): string {
  return fnv1a(stableStringify(value))
}

export function deepClone<T>(value: T): T {
  if (value === undefined) return value
  return JSON.parse(JSON.stringify(value)) as T
}

// ---------- dates (no Date timezone surprises: work on the ISO string parts) ----------

export interface ClockParts {
  date: string // YYYY-MM-DD
  hour: number
  minute: number
  offset: string // +05:30
}

export function parseClock(iso: string): ClockParts {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::\d{2})?(Z|[+-]\d{2}:\d{2})?$/.exec(iso)
  if (!m) throw new Error(`Bad ISO datetime: ${iso}`)
  return { date: m[1]!, hour: Number(m[2]), minute: Number(m[3]), offset: m[4] === 'Z' || !m[4] ? '+05:30' : m[4] }
}

export function addDays(date: string, days: number): string {
  const [y, mo, d] = date.split('-').map(Number) as [number, number, number]
  const t = new Date(Date.UTC(y, mo - 1, d + days))
  return t.toISOString().slice(0, 10)
}

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

/** 2026-12-24 -> "24 December" */
export function spokenDate(date: string): string {
  const [, mo, d] = date.split('-').map(Number) as [number, number, number]
  return `${d} ${MONTHS[mo - 1]}`
}

/** Finds "24 December" in text and returns YYYY-MM-DD, using the year of refDate (rolling to next year if earlier). */
export function parseSpokenDate(text: string, refDate: string): string | null {
  const m = new RegExp(`\\b(\\d{1,2})\\s+(${MONTHS.join('|')})\\b`, 'i').exec(text)
  if (!m) return null
  const day = Number(m[1])
  const month = MONTHS.findIndex((x) => x.toLowerCase() === m[2]!.toLowerCase()) + 1
  let year = Number(refDate.slice(0, 4))
  const candidate = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
  if (candidate < refDate) year += 1
  return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
}

/** 12500 -> "₹12,500" (Indian grouping) */
export function rupees(amount: number): string {
  return `₹${formatIndian(amount)}`
}

export function formatIndian(n: number): string {
  const s = String(Math.round(n))
  if (s.length <= 3) return s
  const last3 = s.slice(-3)
  const rest = s.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',')
  return `${rest},${last3}`
}

/** All numbers in a text (commas removed), e.g. "₹12,500 by 24" -> [12500, 24] */
export function numbersIn(text: string): number[] {
  const out: number[] = []
  const re = /\d[\d,]*/g
  let m: RegExpExecArray | null
  while ((m = re.exec(text)) !== null) {
    const n = Number(m[0].replace(/,/g, ''))
    if (!Number.isNaN(n)) out.push(n)
  }
  return out
}

const YEAR = '(?:19|20)\\d\\d'
const MONTH =
  '(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)'
/** The number ends here and is not followed by a currency word. */
const END = '(?![\\d,]*\\d|\\s*(?:rupees|rupaye|rs\\b))'

/** Numbers of four digits or more that are not money. The same list is in src/vaa/checks/text_rules.py. */
const NOT_MONEY: RegExp[] = [
  `(?<![\\w,.-])${YEAR}\\s?([-/.])\\s?\\d{1,2}\\s?\\1\\s?\\d{1,2}(?!\\d)`, // 2026-12-05
  `(?<![\\w,.-])\\d{1,2}\\s?([-/.])\\s?\\d{1,2}\\s?\\1\\s?${YEAR}(?!\\d)`, // 05/12/2026
  `(?<![\\w,.-])${YEAR}[-/]\\d{2}(?!\\d)`, // 2026-27, 2026/12
  `(?<![\\w,./-])\\d{1,2}/${YEAR}(?!\\d)`, // 12/2026
  `\\b${MONTH}\\.?,?\\s?(?:\\d{1,2}(?:st|nd|rd|th)?[,\\s]\\s?)?${YEAR}${END}`, // 5 January 2027, January 5, 2027
  `\\b(?:year|saal|fy)\\s?${YEAR}${END}`,
  '(?<![\\w,.-])[0-2]\\d[0-5]\\d\\s?(?:hrs|hours)\\b', // 1530 hrs
  `\\b(?:(?:loan|account|complaint|request|customer|application|case|order|transaction|employee|staff)[\\s_]?(?:number|no\\.?|id|#)|(?:reference|ref|ticket)(?:[\\s_]?(?:number|no\\.?|id|#))?)["']?\\s?(?:is|:)?\\s?["']?\\d{4,}${END}`,
  `\\b(?:otp|pin(?:\\s?code)?)\\s?(?:is|:)?\\s?\\d{4,6}${END}`,
  `\\b(?:(?:phone|mobile|contact|helpline|toll[\\s-]free|whatsapp)(?:\\s?(?:number|no\\.?))?|call us)\\s?(?:is|at|on|:)?\\s?\\+?\\d[\\d -]{6,11}\\d${END}`,
  `\\b(?:ending|ends)(?:\\s(?:in|with|on|at))?\\s?:?\\s?\\d{4,6}${END}`, // account ending 0231
  `\\blast\\s(?:four|4|few)(?:\\s(?:digits?|numbers?))?(?:\\sof\\s[a-z /]{1,40}?)?\\s?(?:is|are|:)?\\s?\\d{4}${END}`, // the last four digits are 0231
  `(?<![a-z0-9])[x*]{2,}[\\s-]?\\d{4,6}${END}`, // XX 0231
  `\\ba/c(?:\\s?(?:number|no\\.?))?\\s?(?:is|:)?\\s?\\d{4,}${END}`,
  '\\+\\d[\\d -]{8,12}\\d(?!\\d)', // +91 98765 43210
  '(?<![\\w,.-])18[06]0[\\s-]\\d{3}[\\s-]\\d{3,4}(?!\\d)', // 1800 123 4567
].map((p) => new RegExp(p, 'gi'))
const MARKER_BEFORE = /(?:₹|\b(?:rs\.?|inr))\s*$/i

/** Money amounts mentioned with a currency marker or 4+ digits. Dates, times, phone numbers and labelled ids are not money. */
export function amountsIn(text: string): number[] {
  let clean = text
  for (const re of NOT_MONEY)
    clean = clean.replace(re, (hit: string, ...rest: unknown[]) => {
      const at = rest[rest.length - 2] as number
      return MARKER_BEFORE.test((rest[rest.length - 1] as string).slice(Math.max(0, at - 8), at)) ? hit : hit.replace(/\d/g, '#')
    })
  const out: number[] = []
  const re = /(?:(₹|\b(?:rs\.?|inr))\s*|(?<![\w-]))(\d[\d,]{2,})(\s*(?:rupees|rupaye|rs\b))?/gi
  let m: RegExpExecArray | null
  while ((m = re.exec(clean)) !== null) {
    const raw = m[2]!.replace(/,/g, '')
    // Ten digits in a row without a comma or a currency word: a phone or account number.
    if (m[1] || m[3] || (raw.length >= 4 && (raw.length < 10 || raw !== m[2]))) out.push(Number(raw))
  }
  return out
}

/** The loan id, or its number alone ("loan id 10231" for SF-LN-10231). */
export function mentionsLoanId(text: string, loanId: string): boolean {
  if (text.includes(loanId)) return true
  const digits = /\d{4,}$/.exec(loanId)?.[0]
  return digits !== undefined && new RegExp(`(?<![\\w,-])${digits}(?![\\w-]|,\\d)`).test(text)
}

export function wordCount(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length
}

/** Text spoken in place of a variable that has no value: never the raw {{x}}. */
export const missingVar = (name: string) => `[missing: ${name}]`

/** Fill {{name}} and {name}. A name with no value (or an undefined value) renders "[missing: name]", never the raw {{name}}. */
export function fillTemplate(template: string, vars: Record<string, string>): string {
  return template.replace(/\{\{\s*(\w+)\s*\}\}|\{(\w+)\}/g, (_whole, a: string | undefined, b: string | undefined) => {
    const key = (a ?? b) as string
    const v = Object.prototype.hasOwnProperty.call(vars, key) ? vars[key] : undefined
    return typeof v === 'string' ? v : missingVar(key)
  })
}
