// The three ways to get the answers off the phone. The file is ready before the tap: a phone only shares straight from one.
import { useMemo, useState } from 'react'
import { downloadText } from '../../app/download'
import { copyText } from '../../app/errorUi'

export const FILE_NAME = 'labels-v1.txt'
export const SHARE_FAILED = 'Sharing did not work. Tap Download or Copy.'
export const sharedText = (saved: boolean) =>
  saved ? 'Shared. Check that the file arrived. Your answers are still on this phone.' : 'Shared. Check that the file arrived, then reload this page.'

type Sharer = Partial<Pick<Navigator, 'share' | 'canShare'>>

/** What to say after sharing; empty when the owner closed the share sheet. Never throws. */
export async function shareFile(file: File, saved: boolean, nav: Sharer = navigator): Promise<string> {
  try {
    if (!nav.share || !nav.canShare?.({ files: [file] })) return SHARE_FAILED
    await nav.share({ files: [file] })
    return sharedText(saved)
  } catch (e) {
    return (e as { name?: string } | null)?.name === 'AbortError' ? '' : SHARE_FAILED
  }
}

export function SendBox(props: { label: string; text: string; saved: boolean }) {
  const { text } = props
  const file = useMemo(() => (typeof File === 'undefined' ? null : new File([text], FILE_NAME, { type: 'text/plain' })), [text])
  const [said, setSaid] = useState('')
  const [byHand, setByHand] = useState(false)

  const copy = async () => {
    const copied = await copyText(text)
    setByHand(!copied)
    setSaid(copied ? 'Copied. Paste all of it into a message or a note.' : 'Copying did not work. Select the text below and copy it.')
  }

  return (
    <div className="label-send">
      <button type="button" className="pill pill-primary label-wide" onClick={() => file && void shareFile(file, props.saved).then(setSaid)}>
        {props.label}
      </button>
      <button
        type="button"
        className="pill"
        onClick={() => {
          downloadText(text, FILE_NAME, 'text/plain')
          setSaid(`Look for ${FILE_NAME} in your downloads.`)
        }}
      >
        Download
      </button>
      <button type="button" className="pill" onClick={() => void copy()}>
        Copy as text
      </button>
      <p role="status" className="label-small">
        {said}
      </p>
      {byHand && <textarea className="input" readOnly value={text} aria-label="Your answers as text" onFocus={(e) => e.target.select()} />}
    </div>
  )
}
