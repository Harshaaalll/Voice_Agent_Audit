// Spoken money amounts, the way people say them on a call: "twelve thousand five hundred", "six fifty",
// "das hazaar", "baarah hazaar paanch sau", "saade baarah hazaar". Parser + generator (for the callers).
// Deterministic, no AI. Roman-script Hindi number words use one common spelling plus a few variants.

const EN_UNITS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen']
const EN_TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety']

/** Hindi (Roman script) 1-99, index = value. */
const HI_1_99 = (
  ' ek do teen char paanch chhe saat aath nau das gyarah baarah terah chaudah pandrah solah satrah athaarah unnis bees ' +
  'ikkees baais teis chaubees pachchees chhabbees sattaees athaees untees tees ikattis battis taintees chautees paintees ' +
  'chhattis saintees adtees untaalis chaalis iktaalis bayaalis taintaalis chavaalis paintaalis chhiyaalis saintaalis adtaalis ' +
  'unchaas pachaas ikyaavan baavan tirpan chauvan pachpan chhappan sattaavan atthaavan unsath saath iksath baasath tirsath ' +
  'chausath painsath chhiyaasath sadsath adsath unhattar sattar ikhattar bahattar tihattar chauhattar pachhattar chhihattar ' +
  'sathattar athattar unyaasi assi ikyaasi bayaasi tiraasi chauraasi pachaasi chhiyaasi sattaasi atthaasi nauyaasi nabbe ' +
  'ikyaanave baanave tiraanave chauraanave pachaanave chhiyaanave sattaanave atthaanave ninyaanave'
).split(' ')

const WORD_VALUE = new Map<string, number>()
EN_UNITS.forEach((w, i) => i > 0 && WORD_VALUE.set(w, i))
EN_TENS.forEach((w, i) => w && WORD_VALUE.set(w, i * 10))
HI_1_99.forEach((w, i) => i > 0 && w && WORD_VALUE.set(w, i))
for (const [w, v] of [
  ['chaar', 4], ['chhah', 6], ['barah', 12], ['atharah', 18], ['unees', 19], ['bis', 20], ['pachis', 25], ['pachas', 50],
  ['sath', 60], ['ek', 1],
] as const)
  WORD_VALUE.set(w, v)

const MULT = new Map<string, number>([
  ['hundred', 100], ['sau', 100],
  ['thousand', 1_000], ['hazaar', 1_000], ['hazar', 1_000], ['hajar', 1_000], ['hajaar', 1_000], ['k', 1_000],
  ['lakh', 100_000], ['lakhs', 100_000], ['lac', 100_000], ['lacs', 100_000],
  ['crore', 10_000_000], ['crores', 10_000_000], ['karod', 10_000_000], ['karor', 10_000_000],
])
/** Fraction words: "saade baarah hazaar" = 12.5 thousand; "dedh hazaar" = 1.5 thousand. */
const PREFIX = new Map<string, { add?: number; value?: number }>([
  ['saade', { add: 0.5 }], ['sawa', { add: 0.25 }], ['paune', { add: -0.25 }],
  ['dedh', { value: 1.5 }], ['dhai', { value: 2.5 }], ['adhai', { value: 2.5 }],
])
const FILLER = new Set(['and', 'a', 'rupees', 'rupaye', 'rupay', 'rs', 'inr'])
const NEGATIVE = new Set(['minus', 'negative'])
const MONTH_WORD = /^(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*$/

export interface SpokenAmount {
  /** Best reading (the first candidate), or null. */
  value: number | null
  /** Every reasonable reading, best first. More than one = ambiguous. */
  candidates: number[]
  /** True for shorthand ("six fifty", "twelve five"), odd phrasing, or more than one reading: a careful bot confirms before recording. */
  needsConfirm: boolean
  /** The words that were read. */
  phrase: string
}

const NONE: SpokenAmount = { value: null, candidates: [], needsConfirm: false, phrase: '' }

type Tok = { kind: 'num'; v: number; digits: boolean; raw: string } | { kind: 'mult'; v: number; raw: string } | { kind: 'prefix'; raw: string } | { kind: 'word'; raw: string }

/**
 * Tokens: digit numbers ("12", "12,500", "1.2", "12.5k" → 12.5 + k), number words, multipliers, fraction words.
 * Digits glued to letters or hyphens (loan ids like SF-LN-10231) are not numbers.
 */
function tokenize(text: string): Tok[] {
  const out: Tok[] = []
  const re = /(?<![\w-])(\d[\d,]*(?:\.\d+)?)(k)?(?![\w-])|[a-z]+|₹/gi
  const low = text.toLowerCase()
  let m: RegExpExecArray | null
  while ((m = re.exec(low)) !== null) {
    if (m[0] === '₹') continue
    if (m[1] !== undefined) {
      const v = Number(m[1].replace(/,/g, ''))
      if (!Number.isNaN(v)) out.push({ kind: 'num', v, digits: true, raw: m[1] })
      if (m[2]) out.push({ kind: 'mult', v: 1_000, raw: 'k' })
      continue
    }
    const w = m[0]
    if (WORD_VALUE.has(w)) out.push({ kind: 'num', v: WORD_VALUE.get(w)!, digits: false, raw: w })
    else if (MULT.has(w) && w !== 'k') out.push({ kind: 'mult', v: MULT.get(w)!, raw: w })
    else if (PREFIX.has(w)) out.push({ kind: 'prefix', raw: w })
    else out.push({ kind: 'word', raw: w })
  }
  return out
}

const isAmountTok = (t: Tok, next?: Tok, prev?: Tok): boolean => {
  if (t.kind === 'num') {
    // Hindi "do" (two) only next to a multiplier ("do hazaar", "teen sau do"); "point" handled by the reader.
    if (t.raw === 'do') return next?.kind === 'mult' || prev?.kind === 'mult'
    return true
  }
  return t.kind === 'mult' || t.kind === 'prefix' || (t.kind === 'word' && (t.raw === 'point' || t.raw === 'half'))
}

/** Read one run of amount tokens. null = not an amount (or nonsense such as "hundred hundred"). */
function readRun(run: Tok[]): SpokenAmount | null {
  let total = 0
  let current: number | null = null
  let currentHasHundred = false
  let lastBig = Infinity
  let fraction = 0
  let pendingAdd = 0
  let odd = false
  const groups: number[] = []
  let lastKind: 'unit' | 'teen' | 'tens' | 'hundred' | 'big' | 'digits' | null = null
  for (let i = 0; i < run.length; i++) {
    const t = run[i]!
    if (t.kind === 'word' && FILLER.has(t.raw)) continue
    if (t.kind === 'word' && t.raw === 'half') {
      if (run[i - 1]?.raw !== 'a' || current === null) return null // "and a half" with nothing before it
      fraction += 0.5
      continue
    }
    if (t.kind === 'word' && t.raw === 'point') {
      // "one point two lakh"
      if (current === null) return null
      let dec = ''
      while (run[i + 1]?.kind === 'num' && !(run[i + 1] as { digits: boolean }).digits && (run[i + 1] as { v: number }).v < 10) dec += String((run[++i] as { v: number }).v)
      if (!dec) return null
      current = Number(`${current}.${dec}`)
      lastKind = 'unit'
      continue
    }
    if (t.kind === 'word') return null
    if (t.kind === 'prefix') {
      const p = PREFIX.get(t.raw)!
      if (p.value !== undefined) {
        if (current !== null) return null
        current = p.value
        lastKind = 'unit'
      } else pendingAdd += p.add!
      continue
    }
    if (t.kind === 'mult') {
      const m = t.v
      if (current === null && (pendingAdd || fraction)) return null
      const base: number = (current ?? 1) + fraction + pendingAdd
      fraction = 0
      pendingAdd = 0
      if (current === null && i > 0 && run.slice(0, i).some((x) => x.kind === 'mult')) return null // "thousand thousand"
      if (m === 100) {
        if (currentHasHundred || base >= 100) return null // "hundred hundred"
        current = base * 100
        currentHasHundred = true
        lastKind = 'hundred'
        continue
      }
      if (m >= lastBig) return null // multipliers must go down: "lakh lakh", "thousand lakh"
      if (base >= 1000) return null
      total += base * m
      lastBig = m
      current = null
      currentHasHundred = false
      lastKind = 'big'
      continue
    }
    // number
    const v = t.v
    const kind = t.digits ? 'digits' : v >= 20 && v < 100 && v % 10 === 0 && EN_TENS.includes(t.raw) ? 'tens' : v < 10 ? 'unit' : 'teen'
    if (current === null) {
      if (lastKind === 'big' && v >= lastBig) return null
      current = v
      lastKind = kind
      continue
    }
    if (lastKind === 'tens' && kind === 'unit') {
      current += v // "twenty five"
      lastKind = 'unit'
      continue
    }
    if (lastKind === 'hundred' && v < 100 && !t.digits) {
      current += v // "five hundred sixty"
      lastKind = kind
      continue
    }
    if (lastKind === 'hundred' && t.digits && v < 100) {
      current += v
      odd = true
      lastKind = 'digits'
      continue
    }
    if (lastKind === 'digits' || kind === 'digits') return null // "12 500" or digits next to words: unclear
    groups.push(current) // shorthand: "six fifty", "twelve five"
    current = v
    lastKind = kind
  }
  if (fraction || pendingAdd) {
    if (current === null) return null
    current += fraction + pendingAdd
  }
  const phrase = run.map((t) => t.raw).join(' ')
  if (lastBig !== Infinity || currentHasHundred) {
    if (groups.length) return null
    const raw = total + (current ?? 0)
    if (!(raw > 0)) return null
    const value = Math.round(raw)
    if (Math.abs(value - raw) > 1e-6) return { value, candidates: [value], needsConfirm: true, phrase }
    return { value, candidates: [value], needsConfirm: odd, phrase }
  }
  if (current === null) return null
  groups.push(current)
  if (groups.length === 1) {
    const v = groups[0]!
    if (!(v > 0) || !Number.isInteger(v)) return null
    return { value: v, candidates: [v], needsConfirm: odd, phrase }
  }
  if (groups.length !== 2) return null
  const [a, b] = groups as [number, number]
  if (a <= 0 || a >= 100 || b <= 0 || b >= 100 || !Number.isInteger(a) || !Number.isInteger(b)) return null
  // "six fifty" = 650, "fifty-nine sixty" = 5,960; "twelve five" could be 12,500 or 1,205.
  const hundreds = a * 100 + b
  const candidates = b < 10 ? [a * 1000 + b * 100, hundreds] : [hundreds]
  return { value: candidates[0]!, candidates, needsConfirm: true, phrase }
}

/** Every money amount (100 or more) said in a caller line, in words, digits or a mix ("12 thousand", "1.2 lakh", "12.5k"). */
export function allSpokenAmounts(text: string): SpokenAmount[] {
  const toks = tokenize(text.replace(/([a-z])-(?=[a-z])/gi, '$1 ').replace(/(\d)\s*%/g, '$1 percent'))
  const out: SpokenAmount[] = []
  let i = 0
  while (i < toks.length) {
    if (!isAmountTok(toks[i]!, toks[i + 1], toks[i - 1]) || (toks[i]!.kind === 'word')) {
      i++
      continue
    }
    let j = i
    const run: Tok[] = []
    while (j < toks.length) {
      const x = toks[j]!
      const next = toks[j + 1]
      if (x.kind === 'word' && (FILLER.has(x.raw) || x.raw === 'point' || x.raw === 'half')) {
        // filler only inside a run, before more amount words ("twelve and a half thousand", "one point two")
        if (x.raw === 'half' || (next && (isAmountTok(next, toks[j + 2], x) || next.raw === 'a' || next.raw === 'half'))) {
          run.push(x)
          j++
          continue
        }
        if (FILLER.has(x.raw) && run.length) {
          j++
          break
        }
        break
      }
      if (!isAmountTok(x, next, toks[j - 1])) break
      run.push(x)
      j++
    }
    // A year after a month or a day ("24 December 2026") is a date, not money.
    if (run.length === 1 && run[0]!.kind === 'num' && run[0]!.digits && run[0]!.v >= 1900 && run[0]!.v <= 2100 && MONTH_WORD.test(toks[i - 1]?.raw ?? '')) {
      i = Math.max(j, i + 1)
      continue
    }
    const negative = NEGATIVE.has(toks[i - 1]?.raw ?? '')
    const r = readRun(run)
    if (negative) out.push({ value: null, candidates: [], needsConfirm: true, phrase: `minus ${run.map((t) => t.raw).join(' ')}` })
    else if (r === null) {
      // Something that looks like an amount but does not read as one: never a confident number.
      if (run.some((t) => t.kind === 'mult')) out.push({ value: null, candidates: [], needsConfirm: true, phrase: run.map((t) => t.raw).join(' ') })
    } else if (r.value !== null && r.value >= 100) out.push(r)
    i = Math.max(j, i + 1)
  }
  return out
}

/**
 * The first spoken money amount (100 or more) in a caller line. Returns value null with needsConfirm true when
 * something amount-like could not be read ("hundred hundred", "minus 500"), so a bot asks instead of guessing.
 */
export function parseSpokenAmount(text: string): SpokenAmount {
  return allSpokenAmounts(text)[0] ?? NONE
}

// ---------- generation (for the scripted callers) ----------

function enBelow100(n: number): string {
  if (n < 20) return EN_UNITS[n]!
  const t = EN_TENS[Math.floor(n / 10)]!
  return n % 10 ? `${t}-${EN_UNITS[n % 10]}` : t
}

function enBelow1000(n: number): string {
  const h = Math.floor(n / 100)
  const r = n % 100
  return [h ? `${EN_UNITS[h]} hundred` : '', r ? enBelow100(r) : ''].filter(Boolean).join(' ')
}

/** 42600 -> "forty-two thousand six hundred" (Indian system: lakh above 99,999). */
export function amountWordsEn(n: number): string {
  const lakh = Math.floor(n / 100_000)
  const th = Math.floor((n % 100_000) / 1000)
  const rest = n % 1000
  return [lakh ? `${enBelow100(lakh)} lakh` : '', th ? `${enBelow100(th)} thousand` : '', rest ? enBelow1000(rest) : ''].filter(Boolean).join(' ')
}

/** 12500 -> "baarah hazaar paanch sau" */
export function amountWordsHi(n: number): string {
  const lakh = Math.floor(n / 100_000)
  const th = Math.floor((n % 100_000) / 1000)
  const h = Math.floor((n % 1000) / 100)
  const r = n % 100
  return [lakh ? `${HI_1_99[lakh]} lakh` : '', th ? `${HI_1_99[th]} hazaar` : '', h ? `${HI_1_99[h]} sau` : '', r ? HI_1_99[r]! : '']
    .filter(Boolean)
    .join(' ')
}

/**
 * Ways a caller might say this amount, in English ("en") or Hinglish ("hi"). The first form is the full one;
 * the others are the vague forms a careful bot should parse or confirm ("twelve five", "saade baarah hazaar").
 */
export function spokenAmountForms(n: number, lang: 'en' | 'hi'): string[] {
  const forms: string[] = []
  if (!Number.isInteger(n) || n <= 0 || n >= 10_000_000) return [String(n)]
  if (lang === 'en') {
    forms.push(amountWordsEn(n))
    const th = Math.floor(n / 1000)
    // "fifty four" would read as 54, so no thousands-shorthand when the thousands are a round twenty, thirty, ...
    const roundTens = th >= 20 && th % 10 === 0
    if (n >= 1000 && n < 100_000 && n % 100 === 0 && n % 1000 !== 0 && !roundTens) forms.push(`${enBelow100(Math.floor(n / 1000))} ${EN_UNITS[(n % 1000) / 100]}`)
    else if (n >= 1000 && n < 10_000 && n % 100 >= 10) forms.push(`${enBelow100(Math.floor(n / 100))} ${enBelow100(n % 100)}`)
  } else {
    forms.push(amountWordsHi(n))
    const th = Math.floor(n / 1000)
    if (n % 1000 === 500 && th >= 3 && th < 100) forms.push(`saade ${HI_1_99[th]} hazaar`)
  }
  return forms
}
