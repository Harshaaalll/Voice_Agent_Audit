// Builds or serves the site with the made-up chats of the tests, to look at /label before the real chats exist:
//   npx vite build --config src/__tests__/label-fixture.config.ts      (then: npx vite preview --config ... --port 5199)
// It never writes to dist, and vite.config.ts, which `npm run build` uses, refuses these chats.
import { mergeConfig } from 'vite'
import { siteConfig } from '../../vite.config.ts'
import type { ChatFiles } from '../../build/labelChats.ts'

export const FIXTURE: ChatFiles = {
  chats: '../tests/fixtures/label/chats.jsonl',
  meta: '../tests/fixtures/label/chats.meta.json',
  testFixture: true,
}

export default mergeConfig(siteConfig(FIXTURE), { build: { outDir: 'node_modules/.tmp/label-fixture' } })
