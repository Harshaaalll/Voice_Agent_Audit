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

/** Money amounts mentioned with a currency marker or 4+ digits. */
export function amountsIn(text: string): number[] {
  const out: number[] = []
  const re = /(?:₹|rs\.?\s*|inr\s*)?(?<![\w-])(\d[\d,]{2,})(?:\s*(?:rupees|rupaye|rs))?/gi
  let m: RegExpExecArray | null
  while ((m = re.exec(text)) !== null) {
    const raw = m[1]!.replace(/,/g, '')
    const hasMarker = /₹|rs|inr|rupees|rupaye/i.test(m[0])
    if (hasMarker || raw.length >= 4) out.push(Number(raw))
  }
  return out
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
