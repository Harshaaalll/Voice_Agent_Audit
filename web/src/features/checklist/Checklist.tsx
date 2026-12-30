// The go-live checklist. Answers stay in this browser: nothing here sends them anywhere.
import { useEffect, useReducer, useRef, useState } from 'react'
import { ANSWERS, GROUPS, QUESTIONS, summary, type Answer, type QuestionId } from './questions'
import { CheckStore, KEY, type Shelf } from './store'
import '../guide/guide.css'
import './checklist.css'

/** A screen reader hears the count once the answers rest, not at every arrow key. */
const REST_MS = 1000

export function Checklist(props: { shelf?: Shelf }) {
  const [store] = useState(() => new CheckStore(props.shelf))
  const [, redraw] = useReducer((n: number) => n + 1, 0)
  const count = summary(store.answers)
  const [spoken, setSpoken] = useState('')
  const lastSpoken = useRef(count)

  useEffect(() => {
    if (count === lastSpoken.current) return
    const timer = setTimeout(() => {
      lastSpoken.current = count
      setSpoken(count)
    }, REST_MS)
    return () => clearTimeout(timer)
  }, [count])
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key !== KEY && e.key !== null) return
      store.look()
      redraw()
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [store])

  const cannotSave = store.blocked || store.notSaved
  const canClear = Object.keys(store.answers).length > 0
  return (
    <div className="container guide">
      <header className="guide-head">
        <h1>Can your phone bot call real people?</h1>
        <p className="guide-lead">{QUESTIONS.length} questions to answer first. Some you can test with this project. Some only you can check.</p>
      </header>

      <div className="check-sum">
        <p className="check-count">{count}</p>
        <p className="muted">
          Answering all {QUESTIONS.length} does not prove the bot is safe.{!cannotSave && ' Your answers stay in this browser.'}
        </p>
        {cannotSave && (
          <p className="banner banner-warn" role="alert">
            {store.blocked
              ? 'This browser does not let the page save. Your answers are lost when you close or reload the page.'
              : 'Your last change could not be saved. It is lost when you close or reload the page.'}
          </p>
        )}
        {store.unreadable && <p className="banner banner-warn">The answers saved here before cannot be read. Your next answer replaces them.</p>}
        {(canClear || store.canUndo) && (
          <button
            type="button"
            className="pill"
            onClick={() => {
              if (store.canUndo) store.undoClear()
              else store.clear()
              redraw()
            }}
          >
            {store.canUndo ? 'Undo: bring my answers back' : 'Clear answers'}
          </button>
        )}
        <p className="sr-only" role="status">
          {spoken}
        </p>
      </div>

      {GROUPS.map((g, i) => (
        <section key={g.title} className="guide-group" aria-labelledby={`check-group-${i}`}>
          <h2 id={`check-group-${i}`}>{g.title}</h2>
          {'intro' in g && <p className="muted">{g.intro}</p>}
          {g.questions.map((q) => (
            <Item
              key={q.id}
              {...q}
              given={store.answers[q.id]}
              onAnswer={(answer) => {
                store.answer(q.id, answer)
                redraw()
              }}
            />
          ))}
        </section>
      ))}

      <p className="muted">Inspired by Unio’s public list for voice agents. The questions and wording here are our own.</p>
    </div>
  )
}

function Item(props: {
  id: QuestionId
  text: string
  test?: { name: string; href: string }
  note?: string
  given: Answer | undefined
  onAnswer: (answer: Answer) => void
}) {
  const { id, test } = props
  return (
    <fieldset className="check-item" aria-describedby={`check-${id}-how`}>
      <legend>{props.text}</legend>
      <div className="check-options">
        {ANSWERS.map((a) => (
          <label key={a.id}>
            <input type="radio" name={`check-${id}`} value={a.id} checked={props.given === a.id} onChange={() => props.onAnswer(a.id)} />
            <span>
              <i aria-hidden="true">{a.mark}</i>
              {a.text}
            </span>
          </label>
        ))}
      </div>
      <p id={`check-${id}-how`} className="check-how">
        {test ? (
          <>
            You can test this:{' '}
            <a href={test.href} target="_blank" rel="noopener noreferrer">
              {test.name}
            </a>
            .
          </>
        ) : (
          'Only you can check this.'
        )}
        {props.note && ` ${props.note}`}
      </p>
    </fieldset>
  )
}
