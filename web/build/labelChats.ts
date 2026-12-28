// The chats of the hidden page /label, read from evals/judges at build time. They become a module of their own, which
// only that page imports. The build stops when they are missing, changed, or not blind.
import type { Plugin } from 'vite'

const MODULE = 'virtual:label-chats'

/** Paths from the web folder. */
export interface ChatFiles {
  chats: string
  meta: string
  /** Set by tests only: these are made-up chats. The real build refuses them. */
  testFixture: true
}
const REAL = { chats: '../evals/judges/chats-v1.jsonl', meta: '../evals/judges/chats-v1.meta.json', testFixture: false }

// No @types/node in this repo: the node calls are typed by hand, as in vite.config.ts.
type Fs = { readFileSync(p: string, encoding: 'utf8'): string }
type Crypto = { createHash(name: 'sha256'): { update(text: string): { digest(form: 'hex'): string } } }

interface Turn {
  speaker: 'bot' | 'caller'
  text: string
}

/** Makers and models of the two bots. A chat that says one of them is not blind; a person must decide what to do with it. */
const BOT_NAMES = /qwen|alibaba|gemini|google|ollama/i

const isObject = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x)
const hasOnly = (x: Record<string, unknown>, keys: string) => Object.keys(x).sort().join() === keys

function readTurn(turn: unknown): Turn {
  if (!isObject(turn) || !hasOnly(turn, 'speaker,text')) throw new Error()
  const { speaker, text } = turn
  if ((speaker !== 'bot' && speaker !== 'caller') || typeof text !== 'string' || !text.trim()) throw new Error()
  return { speaker, text }
}

/** Only id and words may be in the file: anything else could tell which bot it was. Throws. */
function readChat(line: string, number: number): { id: string; turns: Turn[] } {
  try {
    const chat: unknown = JSON.parse(line)
    if (!isObject(chat) || !hasOnly(chat, 'id,turns')) throw new Error()
    if (chat.id !== `c${String(number).padStart(2, '0')}` || !Array.isArray(chat.turns) || !chat.turns.length) throw new Error()
    return { id: chat.id, turns: chat.turns.map(readTurn) }
  } catch {
    throw new Error(`Line ${number} of the chats for /label is not a chat with only an id and turns.`)
  }
}

/** The module's code. The checksum it carries is the one from the meta file. Throws with a plain message. */
export function chatsModule(chatsFile: string, metaFile: string, sha256: (text: string) => string, testFixture = false): string {
  const text = chatsFile.replace(/\r\n/g, '\n')
  let meta: unknown
  try {
    meta = JSON.parse(metaFile)
  } catch {
    meta = null
  }
  if (!isObject(meta) || typeof meta.chats_sha256 !== 'string' || !isObject(meta.counts)) throw new Error('The meta file of the chats for /label cannot be read.')
  if (sha256(text) !== meta.chats_sha256) throw new Error('The chats for /label were changed: their checksum is not the one in the meta file.')
  if ('test_fixture' in meta !== testFixture) throw new Error('The chats for /label are test data. They must never be published.')
  const chats = text.replace(/\n$/, '').split('\n').map((line, i) => readChat(line, i + 1))
  if (chats.length !== meta.counts.chats) throw new Error('The chats for /label are not as many as the meta file says.')
  // The word itself is not in the message: the owner, who will label this chat, may read it.
  const named = chats.filter((chat) => chat.turns.some((turn) => BOT_NAMES.test(turn.text))).map((chat) => chat.id)
  if (named.length) throw new Error(`Not blind: these chats for /label name a model or its maker: ${named.join(', ')}. Decide what to do with them before publishing.`)
  return `export const CHATS = ${JSON.stringify(chats)}\nexport const HASH = ${JSON.stringify(meta.chats_sha256)}\n`
}

export function labelChats(files: ChatFiles | typeof REAL = REAL): Plugin {
  let root = ''
  let building = false
  const load = async () => {
    const fs = (await import('node:' + 'fs')) as Fs
    const crypto = (await import('node:' + 'crypto')) as Crypto
    const read = (path: string) => {
      try {
        return fs.readFileSync(`${root}/${path}`, 'utf8')
      } catch {
        throw new Error(`The chats for /label are missing: no ${path.replace('../', '')}. Make them with scripts/make_label_chats.py.`)
      }
    }
    return chatsModule(read(files.chats), read(files.meta), (text) => crypto.createHash('sha256').update(text).digest('hex'), files.testFixture)
  }
  return {
    name: 'vaa-label-chats',
    configResolved(config) {
      root = config.root
      building = config.command === 'build'
    },
    async buildStart() {
      if (building) await load() // at once, before anything else can go wrong; other pages work in dev without the chats
    },
    resolveId: (id) => (id === MODULE ? `\0${MODULE}` : null),
    load: (id) => (id === `\0${MODULE}` ? load() : null),
  }
}
