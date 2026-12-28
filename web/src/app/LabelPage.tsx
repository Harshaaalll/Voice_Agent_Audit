// Lazy-loaded labelling page. The only place that imports the chats.
import { CHATS, HASH } from 'virtual:label-chats'
import { Label } from '../features/label/Label'

export default function LabelPage() {
  return <Label chats={CHATS} hash={HASH} />
}
