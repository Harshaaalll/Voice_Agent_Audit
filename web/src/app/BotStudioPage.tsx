// Lazy-loaded Bot Studio page. One model for the whole session, so edits survive leaving the page.
import type { BotConfig } from '../engine'
import { BotStudio, BotStudioModel } from '../features/botstudio'

let model: BotStudioModel | null = null

export default function BotStudioPage(props: { onRunInTestStudio: (cfg: BotConfig, meta?: { version: string | null; dirty: boolean }) => void }) {
  model ??= new BotStudioModel()
  return <BotStudio model={model} onRunInTestStudio={props.onRunInTestStudio} />
}
