// The go-live checklist: its questions, and the counts shown at the top. No verdict: the page counts answers and never
// says that a bot may go live.

export const ANSWERS = [
  { id: 'yes', text: 'Yes', mark: '✓' },
  { id: 'no', text: 'No', mark: '✗' },
  { id: 'unsure', text: 'Not sure', mark: '?' },
] as const
export type Answer = (typeof ANSWERS)[number]['id']

const README = 'https://github.com/Harshaaalll/Voice_Agent_Audit/blob/main/README.md'
const READ_BACK = { name: 'read-back test', href: `${README}#what-works-today` }
const INTERRUPTION = { name: 'interruption test', href: `${README}#what-works-today` }
const FAKE_CALLS = { name: '12 fake calls', href: `${README}#try-it-on-your-machine` }

interface Question {
  /** Part of what is saved in the browser: never change or reuse one. */
  id: string
  text: string
  /** Our test for it. Without one, only the reader can check. */
  test?: { name: string; href: string }
  /** What our test does not cover, or another short remark. */
  note?: string
}

interface Group {
  title: string
  intro?: string
  questions: readonly Question[]
}

export const GROUPS = [
  {
    title: 'Before it saves anything',
    questions: [
      { id: 'read-back', text: 'Does it repeat amounts, dates and times before saving?', test: READ_BACK, note: 'In half of the calls the bot mishears one detail.' },
      { id: 'cut-in', text: 'If the customer cuts in, does it say again what they missed?', test: INTERRUPTION, note: 'Covers a missed amount only.' },
      { id: 'really-done', text: 'When it says “done”, was it really done?', test: FAKE_CALLS, note: 'Compares its words with the actions it reports.' },
    ],
  },
  {
    title: 'Keeping people safe',
    questions: [
      { id: 'who-first', text: 'Does it stay silent about the loan until it knows who is speaking?', test: FAKE_CALLS, note: 'Looks for amounts and loan numbers.' },
      { id: 'person', text: 'Can the customer always reach a person?', test: FAKE_CALLS, note: 'The customer asks for a person in 2 of them.' },
      { id: 'laws', text: 'Do you know the rules on consent, recording and calling hours where you call?', note: 'This page is not legal advice.' },
    ],
  },
  {
    title: 'On a real phone line',
    intro: 'This project tests text, so it cannot answer these.',
    questions: [
      { id: 'noise', text: 'Did you try it with noise, bad lines and different accents?' },
      { id: 'speed', text: 'Does it answer quickly enough that people do not talk over it?' },
      { id: 'stops', text: 'Does it stop talking when someone cuts in?' },
    ],
  },
  {
    title: 'After it goes live',
    questions: [
      { id: 'stop-button', text: 'Can you stop all calls at once?' },
      { id: 'read-calls', text: 'Does a person read real calls every week?' },
      { id: 'ai-down', text: 'Do you know what the customer hears when the AI is down?' },
    ],
  },
] as const satisfies readonly Group[]

export type QuestionId = (typeof GROUPS)[number]['questions'][number]['id']
export const QUESTIONS: readonly (Question & { id: QuestionId })[] = GROUPS.flatMap((g): readonly (Question & { id: QuestionId })[] => g.questions)

export type Answers = Partial<Record<QuestionId, Answer>>

/** "4 of 12 answered · 2 need work". "No" and "Not sure" need work. */
export function summary(answers: Answers): string {
  const given = QUESTIONS.flatMap((q) => answers[q.id] ?? [])
  const work = given.filter((a) => a !== 'yes').length
  const allYes = given.length === QUESTIONS.length && work === 0
  return `${given.length} of ${QUESTIONS.length} answered · ${allYes ? 'none marked as needing work' : `${work} ${work === 1 ? 'needs' : 'need'} work`}`
}
