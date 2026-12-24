// Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
// Repris de feature/chatbot (b8861c0), chatbot/frontend/src/api.ts (partie Copilot)
// Adapté : notre client HTTP (même origine, cookie de session), routes sans profile_id
// (la boutique est celle du compte connecté). Documents : phase suivante.
import { get, post, TIMEOUTS } from '@/api/client'

export interface Conversation {
  id: string
  profile_id: string
  title: string | null
  created_at: string
  updated_at: string
}

type Scope = 'shared' | 'private'
export type ReplyLanguage = 'English' | 'French'

export interface Source {
  document_id: string
  name: string
  scope: Scope
  page: number | null
  chunk_id: number
}

export interface ChatMessage {
  sources?: Source[]
  id: number
  role: 'assistant' | 'user'
  content: string
  created_at: string
}

export interface ChatTurn {
  conversation: Conversation
  user: ChatMessage
  assistant: ChatMessage
}

const chats = '/api/copilot/conversations'
const messagesUrl = (chatId: string) => `${chats}/${encodeURIComponent(chatId)}/messages`

export const api = {
  conversations: (signal?: AbortSignal) => get<Conversation[]>(chats, { signal }),
  createConversation: () => post<Conversation>(chats, {}),
  messages: (chatId: string, signal?: AbortSignal) => get<ChatMessage[]>(messagesUrl(chatId), { signal }),
  // Field name of his original api.ts and of MessageCreate (extra="forbid"): response_language.
  // A local model can take minutes on a laptop (OLLAMA_TIMEOUT_SECONDS defaults to 240 s).
  sendMessage: (chatId: string, content: string, language?: ReplyLanguage) =>
    post<ChatTurn>(messagesUrl(chatId), { content, response_language: language }, { timeout: 300_000 }),
}

export { TIMEOUTS }
