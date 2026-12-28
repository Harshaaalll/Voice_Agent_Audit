// Bring answers back from a sent file. Asks before any answer on this phone changes.
import { useState } from 'react'
import { readLabels, refusalText, type Answers } from './labels'
import type { LabelStore } from './store'

const MAX_BYTES = 1024 * 1024

export function Restore(props: { store: LabelStore; onRestored: () => void }) {
  const { store } = props
  const [text, setText] = useState('')
  const [said, setSaid] = useState('')
  const [asked, setAsked] = useState<{ answers: Answers; question: string } | null>(null)

  const use = (answers: Answers) => {
    store.restore(answers)
    setAsked(null)
    setText('')
    setSaid(`Restored. ${store.answers.size} of ${store.chats.length * 2} answers are here now.`)
    props.onRestored()
  }

  const read = (from: string) => {
    setAsked(null)
    setSaid('')
    const file = readLabels(from, store.hash, store.chats)
    if (!file.ok) return setSaid(refusalText(file.why, file.line))
    if (!file.answers.size) return setSaid('There are no answers in it.')
    store.look() // another tab may have saved something since
    const different = store.different(file.answers)
    if (store.unreadable !== null) setAsked({ answers: file.answers, question: 'Replace the saved answers that cannot be read?' })
    else if (different) setAsked({ answers: file.answers, question: different === 1 ? '1 answer on this phone is different. Replace it?' : `${different} answers on this phone are different. Replace them?` })
    else use(file.answers)
  }

  return (
    <details className="label-restore">
      <summary>Restore from a file or pasted text</summary>
      <label className="label-small">
        File{' '}
        <input
          type="file"
          accept=".txt,.jsonl,text/plain"
          onChange={(e) => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (!file) return
            if (file.size > MAX_BYTES) return setSaid('This file is too big to be from this page.')
            file.text().then(read, () => setSaid('The file cannot be read.'))
          }}
        />
      </label>
      <textarea className="input" value={text} onChange={(e) => setText(e.target.value)} aria-label="Pasted answers" placeholder="Or paste the text here" />
      <button type="button" className="pill" onClick={() => read(text)} disabled={!text.trim()}>
        Restore pasted text
      </button>
      {asked && (
        <div className="banner banner-warn" role="alert">
          <p>{asked.question}</p>
          <div className="row">
            <button type="button" className="pill" onClick={() => use(asked.answers)}>
              Replace
            </button>
            <button type="button" className="pill" onClick={() => setAsked(null)}>
              Keep mine
            </button>
          </div>
        </div>
      )}
      <p role="status">{said}</p>
    </details>
  )
}
