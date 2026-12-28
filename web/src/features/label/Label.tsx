// The hidden page /label: the owner reads each made-up chat and answers two questions. Everything stays on the phone
// until the owner sends it. The page must never show which bot it was, a rule result or any other hint.
import { useEffect, useReducer, useRef, useState, type FormEvent, type MouseEvent, type PointerEvent } from 'react'
import { downloadText } from '../../app/download'
import { Restore } from './Restore'
import { FILE_NAME, SendBox } from './SendBox'
import { ANSWERS, NOT_SURE_HELP, QUESTIONS, countDone, isDone, langOf, slotOf, type Answer, type Chat, type QuestionId } from './labels'
import { LabelStore, PHONE, type Shelf } from './store'
import { TapGuard } from './taps'
import './label.css'

export const REMIND_EVERY = 15
export const ANSWER_BOTH = "Answer both questions. Can't decide? Tap Not sure."
export const NOT_SAVED = 'Not saved. Send your answers now, then reload.'

/** A chat by its place in the list. */
type Screen = 'start' | 'finish' | number

export function Label(props: { chats: readonly Chat[]; hash: string; shelf?: Shelf; first?: Screen }) {
  const { chats } = props
  const [store] = useState(() => new LabelStore(chats, props.hash, props.shelf ?? PHONE))
  const [screen, setScreen] = useState<Screen>(props.first ?? 'start')
  const [remind, setRemind] = useState(false)
  const [, redraw] = useReducer((n: number) => n + 1, 0)
  const heading = useRef<HTMLHeadingElement>(null)
  const moved = useRef(false)
  const [taps] = useState(() => new TapGuard())
  /** On every screen of this page. */
  const guard = {
    onPointerDownCapture: (e: PointerEvent) => taps.down(e.timeStamp),
    onPointerCancelCapture: () => taps.down(null),
    onClickCapture: (e: MouseEvent) => {
      if (!taps.tooSoon(e)) return
      e.preventDefault()
      e.stopPropagation()
    },
  }

  useEffect(() => {
    if (!moved.current) return
    moved.current = false
    taps.opened(performance.now()) // again: a slow phone may have needed a while to show it
    window.scrollTo({ top: 0, behavior: 'instant' })
    heading.current?.focus({ preventScroll: true })
  }, [screen, taps])
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key !== store.key) return
      store.look()
      redraw()
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [store])
  const { notSaved } = store
  useEffect(() => {
    if (!notSaved) return
    const ask = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      e.returnValue = '' // older browsers need it
    }
    window.addEventListener('beforeunload', ask)
    return () => window.removeEventListener('beforeunload', ask)
  }, [notSaved])

  const { answers } = store
  const done = countDone(answers, chats)
  const go = (to: Screen) => {
    moved.current = true
    taps.opened(performance.now())
    setRemind(false)
    setScreen(to)
  }
  const firstOpen = (): Screen => {
    const at = chats.findIndex((c) => !isDone(answers, c))
    return at < 0 ? 'finish' : at
  }
  const next = (from: number) => {
    const to = from + 1 < chats.length ? from + 1 : firstOpen()
    go(to)
    setRemind(typeof to === 'number' && done > 0 && done % REMIND_EVERY === 0 && !isDone(answers, chats[to]!))
  }

  const warning = store.notSaved && (
    <div className="label-warning" role="alert">
      <p>{NOT_SAVED}</p>
      <SendBox label="Send my answers" text={store.text()} saved={false} />
    </div>
  )
  /** The warning has its own buttons. */
  const send = (label: string) => !store.notSaved && <SendBox label={label} text={store.text()} saved />

  if (typeof screen === 'number')
    return (
      <div className="container" {...guard}>
        <div className="label">
          <div className="label-top">
            <h1 ref={heading} tabIndex={-1}>
              Chat {screen + 1} of {chats.length}
            </h1>
            <span>{done} done</span>
          </div>
          <div className="progress" aria-hidden="true">
            <div style={{ width: `${(done / chats.length) * 100}%` }} />
          </div>
          {remind && (
            <div className="banner banner-info">
              <p>{done} chats done. You can send a copy now, to be safe.</p>
              {send('Send so far')}
            </div>
          )}
          <ChatForm
            key={screen}
            chat={chats[screen]!}
            given={(question) => answers.get(slotOf(chats[screen]!.id, question))?.answer}
            last={screen + 1 === chats.length}
            onAnswer={(question, answer) => {
              store.answer(chats[screen]!.id, question, answer)
              redraw()
            }}
            onBack={() => go(screen === 0 ? 'start' : screen - 1)}
            onNext={() => next(screen)}
          />
          {!store.notSaved && <p className="label-small">Your answers save after each tap, so you can stop anytime.</p>}
          {warning}
        </div>
      </div>
    )

  if (screen === 'finish')
    return (
      <div className="container" {...guard}>
        <div className="label label-start">
          <h1 ref={heading} tabIndex={-1}>
            All {chats.length} chats done
          </h1>
          <p>Thank you. Your answers are only on this phone until you send them.</p>
          {send('Send my answers')}
          <button type="button" className="pill label-wide" onClick={() => go(chats.length - 1)}>
            Back to the chats
          </button>
          {warning}
        </div>
      </div>
    )

  return (
    <div className="container" {...guard}>
      <div className="label label-start">
        <h1 ref={heading} tabIndex={-1}>
          Label chats
        </h1>
        <p>
          {chats.length} chats, {QUESTIONS.length} questions each. Stop anytime. Use this same phone and browser.
        </p>
        <p className="label-small">For the project owner. Made-up customers, real bot replies. Nothing is sent by itself.</p>
        {store.blocked && (
          <p className="banner banner-warn" role="alert">
            This browser does not let the page save. Open it in a normal tab, not a private one.
          </p>
        )}
        {store.unreadable !== null ? (
          <Unreadable
            text={store.unreadable}
            onStartNew={() => {
              store.startNew()
              redraw()
            }}
          />
        ) : (
          <button type="button" className="pill pill-primary pill-lg label-wide" onClick={() => go(firstOpen())}>
            {answers.size ? 'Go on' : 'Start'}
          </button>
        )}
        {answers.size > 0 && (
          <>
            <p>
              {done} of {chats.length} chats done.
            </p>
            {send(done === chats.length ? 'Send my answers' : 'Send so far')}
          </>
        )}
        <Restore store={store} onRestored={redraw} />
        {warning}
      </div>
    </div>
  )
}

function Unreadable(props: { text: string; onStartNew: () => void }) {
  const [sure, setSure] = useState(false)
  return (
    <div className="banner banner-bad stack" role="alert">
      <p>The answers saved on this phone cannot be read. They are still there. Download them, or restore a file you sent before.</p>
      <div className="row">
        <button type="button" className="pill" onClick={() => downloadText(props.text, `unreadable-${FILE_NAME}`, 'text/plain')}>
          Download them
        </button>
        <button type="button" className="pill" onClick={() => (sure ? props.onStartNew() : setSure(true))}>
          {sure ? 'Yes, give them up' : 'Start again'}
        </button>
      </div>
      {sure && <p>Your first new answer will replace them for good.</p>}
    </div>
  )
}

function ChatForm(props: {
  chat: Chat
  given: (question: QuestionId) => Answer | undefined
  last: boolean
  onAnswer: (question: QuestionId, answer: Answer) => void
  onBack: () => void
  onNext: () => void
}) {
  const [tried, setTried] = useState(false)
  const complete = QUESTIONS.every((q) => props.given(q.id))
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (complete) props.onNext()
    else setTried(true)
  }
  return (
    <form onSubmit={submit}>
      <ol className="label-chat" aria-label="The chat">
        {props.chat.turns.map((turn, i) => (
          <li key={i} className={turn.speaker}>
            <b>{turn.speaker === 'bot' ? 'Bot' : 'Customer'}</b>
            <span lang={langOf(turn.text)}>{turn.text}</span>
          </li>
        ))}
      </ol>
      {QUESTIONS.map((q, i) => (
        <fieldset key={q.id} aria-describedby={`help-${q.id}`}>
          <legend>
            {i + 1}. {q.text}
          </legend>
          <p id={`help-${q.id}`} className="label-help">
            {q.help}
            <br />
            {NOT_SURE_HELP}
          </p>
          <div className="label-options">
            {ANSWERS.map((a) => (
              <label key={a.id}>
                <input type="radio" name={q.id} value={a.id} checked={props.given(q.id) === a.id} onChange={() => props.onAnswer(q.id, a.id)} />
                <span>
                  <i aria-hidden="true">✓</i>
                  {a.text}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      ))}
      <p role="alert">{tried && !complete ? ANSWER_BOTH : ''}</p>
      <div className="label-next">
        <button type="button" className="pill" onClick={props.onBack}>
          Back
        </button>
        <button type="submit" className="pill pill-primary">
          {props.last ? 'Finish' : 'Next chat'}
        </button>
      </div>
    </form>
  )
}
