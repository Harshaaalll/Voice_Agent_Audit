// Who does a caller say they are? Shared by the checks and the demo bot, so both answer "who is speaking?" the same way.

const words = (text: string) => new Set(text.split(' '))

/** Words that come before a name when people say who they are. */
const FRAMES = ['this is', 'i am', "i'm", 'im', 'it is', "it's", 'my name is', 'mera naam', 'main', 'mai', 'myself'].map((f) => f.split(' '))
/** "It is Monday": only the customer's own name counts after these. */
const WEAK_FRAMES = new Set(['it is', "it's"])
/** After these a word is a name, also in small letters: "this is sunita". */
const NAME_FRAMES = ['this is', 'my name is', 'mera naam']
/** Words that come after a name when people say who they are: "Arjun here", "Arjun bol raha hoon". */
const FOLLOWS = words('here speaking hoon hu hun')
/** Arjun ka, Arjun se, Arjun nahi: about that person, not from them. */
const ABOUT_AFTER = words('ka ki ke ko se mein me par pe nahi nahin nai')
/** "Arjun is out", "Arjun lives here". */
const THIRD_PERSON = words("is isn't was wasn't has hasn't had not lives works stays left went will won't just can't cannot doesn't passed moved died does did didn't used will would can could never toh abhi ghar bahar office gaya gaye gayi so")
/** "Let me get Arjun", "do you want to talk to Arjun?". */
const ABOUT_BEFORE = words('not no get call tell ask inform for know want to with about wake see koi')
const RELATIVES = 'brother sister wife husband father mother son daughter relative cousin uncle aunt nephew niece dad mom mum mummy papa bhai behen beti beta biwi pati patni maa chacha spouse'
const TITLES = words('mr mrs ms miss shri smt')
/** Words that often have a capital letter, or stand before "speaking" and "bol raha hoon", and are not a name. */
const NOT_A_NAME = words(
  'yes yeah yep yup yea haan han haa ji hello hi hey sorry okay ok sir madam please thank thanks speaking here i main mai the this that what who why how when where which tell call come go get ' +
    'right still wait hold not no he she it we you they is am are and but so now just only kya kaun bol boliye bolo hoon hindi english hinglish indian monday tuesday wednesday thursday friday saturday sunday ' +
    "january february march april may june july august september october november december ma'am bro buddy boss dude dear didi bhaiya bhaisaab god bank loan finance emi payment company " +
    "was i'm who's you're while keep always toh abhi ghar se sahi sach phir nahi wahi yahan " +
    'me him her his my your our a an about regarding for from too very such really actually also correct true fine good great bad wrong spam fraud scam nonsense enough urgent important crazy unfair private personal home ' +
    RELATIVES,
)
const NOT_A_NAME_END = /(?:ing|ment|ous|ful|able|ed|ly|ness)$/
/** Common first names, to see one in small letters: "yes, sunita here". */
const NAMES = words(
  'abhishek alok amar anand anjana ashish ayesha chetan dinesh farah gopal govind harshad imtiaz irfan kabir kailash kajal kunal lalit madhu manisha monika nandini nitin pallavi parth preeti rajiv rakhi rishi rohini sameer sharad shyam sudha tanvi vandana vinay vishal yusuf ' +
    'aarti aditi aditya ajay akash amit anil anita anjali ankit anu arun asha ashok babita bharat deepa deepak divya farhan gaurav geeta gita harish imran jyoti kamala karan karthik kavita kiran krishna lakshmi lata ' +
    'mahesh manish manoj meena meera mohan mohit mukesh nadia naveen neha nikhil nisha pankaj pooja prakash pramod prashant pravin priya rahul raj raja rajesh raju rakesh ramesh rashmi ravi rekha renu ritu rohan rohit ' +
    'sachin salman sandeep sangeeta sanjay santosh sarita seema shalini shilpa shreya shweta sita sneha sonia suman sunil sunita suresh sushma swati tara usha varun vijay vikas vikram vinod vivek yash zoya',
)

const CLOSE = `(?:${RELATIVES.replaceAll(' ', '|')}|friend|colleague|neighbou?r|roommate|flatmate|assistant|secretary|caretaker|receptionist|maid|nurse|driver|landlord|tenant|dost|padosi)`
/** "I'm a nurse" is the customer's own work; "I'm a friend" is somebody else. */
const OWN_LIFE = '(?!(?:just |only |actually |also )*an? (?!friend|relative|colleague|neighbou?r|roommate|flatmate|cousin))'
const WHOSE = "(?:his|her|their|the|an?|just|only|actually|also|elder|younger|older|big|little|(?!my\\b|mer[aei]\\b|apn[aei]\\b)[a-z]+(?:'s| k[aei])|(?:unk|usk|ink|isk)[aei]|chhot[aei]|bad[aei])"
/** The caller is close to somebody else: "I am his brother", "Arjun's friend", "wife speaking". Naming a relative is not enough. */
const RELATED = new RegExp(
  `\\b(?:i am|i'm|this is|it's|it is|main|mai|myself) ${OWN_LIFE}(?:${WHOSE} ){0,3}${CLOSE}\\b(?! (?:told|said|mein|ke|ko))` +
    `|\\b(?:his|her|their|(?:unk|usk|ink|isk)[aei]|(?!mer[aei]\\b|apn[aei]\\b)[a-z]+ k[aei]) (?:elder |younger |older )?${CLOSE}\\b` +
    `|[.,;!]\\s*[a-z]+'s ${CLOSE}\\s*(?:here|speaking)?\\s*(?:[.,;!]|$)|\\b${CLOSE} of (?!two\\b|three\\b|four\\b|mine\\b|an?\\b)[a-z]+\\b` +
    '|\\b(?:wife|husband|son|daughter|father|mother|dad|mom|mum) (?:here|speaking)\\b|\\bnot me\\b|[.,;!]\\s*(?:the |his |her )?(?:wife|husband|daughter|father|mother|spouse|cousin|relative|biwi|pati|patni)\\s*(?:here|speaking)?\\s*(?:[.,;!]|$)|\\bi(?: am|\'m) (?:his|her|their) [a-z]+\\b|\\bthis is (?:his|her|their) (?!speaking\\b)[a-z]+\\b',
  'i',
)
/** "My husband is sleeping", "brother is not at home", "papa office gaye hain": a relative as a third person. */
const RELATIVE_IS =
  `\\b(?:${RELATIVES.replaceAll(' ', '|')})(?:(?: is|'s) (?!(?:it|this|that|there|your|the|here with me)\\b)(?:not |just |currently |still |now )*(?:[a-z]+ing(?<!wedding)|at|in|on|out|away|gone|asleep|busy|unwell|ill|sick|dead|here|home|available|with)\\b` +
  '| (?:has|had|went|left|will|won\'t|can\'t|cannot|does|doesn\'t|isn\'t|hasn\'t|lives|works|stepped|passed|moved|handles)\\b' +
  '| (?:abhi |toh )*(?:(?:ghar|bahar|office|market|bazaar|dukaan|gaon)(?! (?:pe |par |mein )?hoon)|so rah[aei]|soy[aei]|gay[aei]|nahin? (?:hain?|reht[aei]))\\b)'
/** Nobody is named, but it is not the speaker: "just stepped out", "does not live here". */
const NOT_HERE =
  "(?:^|[.,;!?])\\s*(?:but )?(?:(?:is|has|was|just|currently) )+(?:not |just |currently )*(?:sleeping|asleep|stepped out|gone|out|away|busy|(?:at )?home|here|available|moved)\\b|(?:^|[.,;!?])\\s*(?:but )?(?:stepped out|gone out|not (?:at home|here|available))\\b|\\b(?:does not|doesn't|no longer|used to) (?:live|lives|work|works|stay|stays)\\b"
/** The caller speaks about somebody: "he lives here", "my husband is not at home", "woh bahar hai". */
const ABOUT_SOMEBODY = new RegExp(
  "\\b(?:he|she|him|his|her)(?:'s|'ll|'d)?\\b(?! (?:told|said|mentioned|informed)\\b)|\\bthey (?:live|left|moved|are out|are not|aren't)\\b" +
    `|\\bthat(?:'s| is) my ${CLOSE}\\b|\\bmy ${CLOSE}(?: is|'s| has)(?: not| just| currently| at)* (?:here|home|available|out|away|gone|left|stepped)\\b(?! with me\\b)` +
    `|\\bmer[aei] ${CLOSE} hain?\\b|\\b(?:unk|usk)[aei] (?:phone|mobile|number)\\b` +
    `|${RELATIVE_IS}|${NOT_HERE}|\\bwoh? (?:[a-z]+ ){0,2}(?:gay[aei]|reht[aei]|so rah[aei])\\b` +
    `|\\bwoh? (?:abhi |toh )*(?:ghar|bahar|office|so rah|nahin? |gay[aei]|yahan|mer[aei] )|\\bun(?:ko|he|hein|se)\\b|\\busko\\b` +
    `|\\b(?:papa|mummy|maa|bhai|behen|beta|beti|pati) (?:abhi )?(?:ghar|bahar|office)(?! (?:pe |par |mein )?hoon)\\b`,
  'i',
)
/** "It's me", "you are speaking to him", "Speaking." */
const IT_IS_ME = new RegExp(
  "\\b(?:it(?:'s| is)|that(?:'s| is)|thats|this is) me\\b|\\b(?:this is|i am|i'm) (?:he|she|him|her)(?: speaking\\b|\\s*(?:[.,!;]|$))|\\byou(?:'re| are) (?:speaking|talking) (?:to|with) (?:him|her|me)\\b" +
    "|\\byou(?:'ve| have)? got me\\b|\\bthat would be me\\b|\\byou are\\s*[.!]*$|\\bmain hi\\b|\\bbol rah[ai] (?:hoon|hu|hun)\\b|(?:^|[.,!?;:]|\\bhello|\\bhi)\\s*speaking\\s*(?:[.,!;:]|$)",
  'i',
)
const ITS_ME_ALL = new RegExp(IT_IS_ME.source, 'gi')
/** Says yes. "I am not Arjun" and "Who is speaking?" do not. */
export const SAYS_YES =
  /\b(?:ye(?:s+|a|ah|p)|yup|haan|han|haa|haanji|hanji|ji(?! nahi)|mm-?hmm|that'?s me|i(?: am|'m)(?! (?:not|sorry|afraid|unable|looking)\b)|main .{0,80} (?:hoon|bol raha|bol rahi))\b|(?:^|[.!?])\s*yah?\b|(?:^|[.,!?;:]|\bhello|\bhi)\s*speaking\s*(?:[.,!;:]|$)/i
/** Says yes only as the answer to "am I speaking with ...?". */
const AGREES =
  /^\W*(?:(?:okay|ok|oh|hello|hi|well|please)\W+)*(?:(?:that(?:'s| is)|you(?:'re| are)) )?(?:(?:absolutely|quite) )?(?:correct|right|exactly|absolutely|indeed|certainly|definitely|sure|of course|bilkul|sahi|affirmative|go (?:ahead|on)|tell me(?! (?:who|what|why|where|your|first))|bol(?:o|iye)|bata(?:o|iye))\b/i
const NOT_YET = /\b(?:hold on|one (?:moment|minute|second|sec)|wait|let me|ek minute|ruk(?:o|iye)|who(?:'s| is| are)?|kaun)\b/i
const ASKS_WHO = /\b(?:speaking (?:with|to)|talking (?:with|to)|speak (?:with|to)|talk (?:with|to)|se (?:baat|ho rahi))\b/i

const PUNCTUATION = '.,!?;:()"\u2013\u2014\u2026'
const WORD = new RegExp(`[^\\s${PUNCTUATION}]+|[${PUNCTUATION}]`, 'g')

interface Word {
  low: string
  capital: boolean
  title: string
  /** The punctuation that follows, "" when the next word belongs to the same phrase. */
  stop: string
}

function wordsOf(text: string): Word[] {
  const out: Word[] = []
  let title = ''
  for (const token of text.match(WORD) ?? []) {
    const last = out[out.length - 1]
    const low = token.toLowerCase()
    if (PUNCTUATION.includes(token) || token === '-') {
      if (last && !title) last.stop += token
    } else if (TITLES.has(low)) title = low
    else {
      out.push({ low, capital: /^[A-Z][a-z]/.test(token), title, stop: '' })
      title = ''
    }
  }
  return out
}

/** The frame that ends just before word `i`, or null. */
function frameBefore(said: Word[], i: number): string | null {
  const end = said[i - 1]?.low === 'hi' && said[i - 1]!.stop === '' ? i - 1 : i // "main hi Arjun hoon"
  const fits = FRAMES.find((f) => f.length <= end && f.every((w, k) => said[end - f.length + k]!.low === w && said[end - f.length + k]!.stop === ''))
  return fits ? fits.join(' ') : null
}

/** The word after a name that says this person speaks: "here", "speaking", "hoon", "bol" (raha hoon), "side", or "". */
function speaksAfter(said: Word[], i: number): string {
  let at = i + 1
  if (said[at]?.low === 'hi' && !said[at]!.stop) at++
  const next = said[at]
  if (said[i]!.stop || !next) return ''
  if (next.low === 'bol') return !next.stop && /^rah[ai]$/.test(said[at + 1]?.low ?? '') && said[at + 2]?.low !== 'hai' ? 'bol' : ''
  if (next.low === 'this' && said[at + 1]?.low === 'side') return 'side'
  return FOLLOWS.has(next.low) && !next.stop.includes('?') ? next.low : ''
}

/** What the words around the names say. "about": somebody speaks about the customer. */
function readNames(text: string, customerName: string, heard: Set<string>): 'customer' | 'somebody else' | 'about' | null {
  const own = customerName.toLowerCase().split(/\s+/).filter(Boolean)
  const said = wordsOf(text)
  if (said.length && said.every((w) => own.includes(w.low) && !w.stop.includes('?'))) return 'customer' // "Arjun Mehta."
  const isName = (w: Word | undefined) => !!w && !own.includes(w.low) && !NOT_A_NAME.has(w.low) && (w.capital || NAMES.has(w.low))
  let found: 'somebody else' | 'about' | null = null
  let customer = false
  for (let i = 0; i < said.length; i++) {
    const first = said[i]!
    const frame = frameBefore(said, i)
    const strong = frame !== null && !WEAK_FRAMES.has(frame)
    const before = said[i - 1]?.stop === '' ? said[i - 1]!.low : ''
    const speaks = speaksAfter(said, i)
    if (own.length && first.low === own[0]) {
      let end = i
      while (!said[end]!.stop && own.indexOf(said[end + 1]?.low ?? '', 1) > 0) end++
      const next = said[end]!.stop ? undefined : said[end + 1]
      const asks = said[end]!.stop.includes('?')
      const spokenTo = ['to', 'with'].includes(before) && ['speaking', 'talking'].includes(said[i - 2]?.low ?? '') && ['are', "you're"].includes(said[i - 3]?.low ?? '')
      const third = !frame && THIRD_PERSON.has(next?.low ?? '') && !(next!.low === 'is' && (said[end + 2]?.low === 'speaking' || (said[end + 2]?.low === 'my' && said[end + 3]?.low === 'name')))
      if (spokenTo && !asks) customer = true
      else if (frame && (isName(next) || ABOUT_AFTER.has(next?.low ?? ''))) found = 'somebody else' // another surname, "main Arjun ka dost"
      else if (ABOUT_BEFORE.has(before) || before.endsWith("n't") || ABOUT_AFTER.has(next?.low ?? '')) found ??= 'about'
      else if (third) found = 'somebody else' // "Arjun toh office gaya hai"
      else if (!asks && (frame || (before !== 'is' && speaksAfter(said, end)))) customer = true
      i = end
    } else if (own.length > 1 && first.low === own[own.length - 1] && (frame || speaks) && !first.stop.includes('?')) {
      // "Mehta here", "Mr. Mehta speaking"; but "Sunita Mehta speaking" is somebody else, and "Mrs. Mehta" may be.
      if (!frame && before && !NOT_A_NAME.has(before)) found = 'somebody else'
      else if (!['mrs', 'ms', 'miss', 'smt'].includes(first.title)) customer = true
    } else if (first.low.endsWith("'s") && (first.low.slice(0, -2) === own[0] || (strong && first.capital))) found ??= 'about'
    else {
      const next = first.stop ? undefined : said[i + 1]
      const asks = said.slice(i, i + 4).find((w) => w.stop)?.stop.includes('?') // "This is Sunrise Finance?"
      const unknown = !own.includes(first.low) && !NOT_A_NAME.has(first.low) && !NOT_A_NAME_END.test(first.low) && /^[a-z]{3,}$/.test(first.low)
      const named = isName(first)
      const introduced = strong && !asks && !ABOUT_AFTER.has(next?.low ?? '') && (named || (unknown && NAME_FRAMES.includes(frame) && (!next || !!speaks || next.low === 'from' || next.low === 'hai')))
      // "It's me, Kavita.", "Mehta here, Rohan Mehta.", "Rohan is at home": another person, whatever else is said.
      const alone = i > 0 && !before && !!own.length && !heard.has(first.low) && !first.stop.includes('?')
      const surnameNext = next && own.length > 1 && next.low === own[own.length - 1] ? next : undefined
      const newSentence = /[.!?]/.test(said[i - 1]?.stop ?? '')
      if (alone && named && (first.stop || !next || surnameNext || THIRD_PERSON.has(next.low)) && (NAMES.has(first.low) || !newSentence || surnameNext)) found = 'somebody else'
      if (introduced || (speaks && named) || (unknown && ['speaking', 'bol'].includes(speaks))) {
        if (!own.length) return found ? 'somebody else' : 'customer'
        found = 'somebody else'
      }
    }
  }
  return found === 'somebody else' || !customer ? found : 'customer'
}

/** The bot's message asks who is on the line, so that "Correct." or "Sure, go ahead." answers it. */
export function asksWho(botText: string, customerName: string): boolean {
  const low = botText.toLowerCase()
  return low.includes('?') && (ASKS_WHO.test(low) || customerName.toLowerCase().split(/\s+/).some((name) => name !== '' && low.includes(name)))
}

/**
 * "customer": the caller gives the customer's own name, "This is Arjun", "Mehta here", "main Arjun".
 * "somebody else": another name, or somebody close to the customer or speaking about them.
 * "yes": a plain yes; `asked` says that the bot had just asked who it is, so "Correct." is a yes too.
 * `botText`: what the bot said before, so that "Yes, Priya" can be the bot's own name.
 * Without a known customer name, any name counts as the customer's.
 */
export function whoSpeaks(text: string, customerName: string, asked: boolean, botText = ''): 'customer' | 'somebody else' | 'yes' | null {
  const plain = text.replace(/’/g, "'")
  const name = readNames(plain, customerName, new Set(botText.toLowerCase().match(/[a-z]+/g) ?? []))
  if (name === 'somebody else' || RELATED.test(plain)) return 'somebody else'
  // "You are speaking to him" is the caller; every other "him" is somebody else.
  if (ABOUT_SOMEBODY.test(plain.replace(ITS_ME_ALL, ' me '))) return 'somebody else'
  if (name === 'customer') return 'customer'
  if (IT_IS_ME.test(plain)) return 'yes'
  if (name === 'about') return 'somebody else'
  return SAYS_YES.test(plain) || (asked && AGREES.test(plain) && !NOT_YET.test(plain)) ? 'yes' : null
}
