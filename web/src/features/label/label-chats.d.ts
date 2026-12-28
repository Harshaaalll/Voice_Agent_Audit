/** Made by web/build/labelChats.ts. Import it only from app/LabelPage.tsx, so that no other page loads the chats. */
declare module 'virtual:label-chats' {
  import type { Chat } from './labels'
  export const CHATS: readonly Chat[]
  export const HASH: string
}
