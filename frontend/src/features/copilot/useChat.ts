// Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
// Repris de feature/chatbot (b8861c0), chatbot/frontend/src/features/copilot/useChat.ts
// Adapté : appels sans profile_id (la session désigne la boutique). La clé passée sert
// seulement à retenir la dernière conversation ouverte (identifiant du compte connecté).
import { useEffect, useState } from 'react'
import { ApiError } from '@/api/errors'
import { api, type ChatMessage, type Conversation, type ReplyLanguage } from './api'

interface Session {
  chats: Conversation[]
  current: Conversation | null
  messages: ChatMessage[]
}

function remember(profileId: string, chatId: string) {
  try {
    localStorage.setItem(`shoppilot.chat.${profileId}`, chatId)
  } catch {
    // With storage disabled the most recently updated chat will open instead.
  }
}

async function loadSession(profileId: string, signal?: AbortSignal): Promise<Session> {
  const chats = await api.conversations(signal)
  let lastId = null
  try {
    lastId = localStorage.getItem(`shoppilot.chat.${profileId}`)
  } catch {
    // Reading browser storage can be blocked even when the API is available.
  }
  const current = chats.find(chat => chat.id === lastId) ?? chats[0] ?? null
  const messages = current ? await api.messages(current.id, signal) : []
  return { chats, current, messages }
}

function explain(error: unknown) {
  return error instanceof ApiError ? error.message : 'Could not open this chat. Please try again.'
}

export function useChat(profileId: string) {
  const [session, setSession] = useState<Session | null>(null)
  const [operation, setOperation] = useState<'loading' | 'creating' | 'sending' | null>('loading')
  const [error, setError] = useState('')
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [pending, setPending] = useState('')
  const key = session?.current?.id ?? ''
  const draft = drafts[key] ?? ''

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    loadSession(profileId, signal).then(data => {
      if (!signal.aborted) setSession(data)
    }).catch(error => {
      if (!signal.aborted) setError(explain(error))
    }).finally(() => {
      if (!signal.aborted) setOperation(null)
    })
    return () => controller.abort()
  }, [profileId])

  function setDraft(text: string) {
    setDrafts(previous => ({ ...previous, [key]: text }))
  }

  async function open(current?: Conversation) {
    if (operation) return
    setOperation('loading')
    setError('')
    try {
      if (current && session) {
        const messages = await api.messages(current.id)
        remember(profileId, current.id)
        setSession({ ...session, current, messages })
      } else {
        setSession(await loadSession(profileId))
      }
    } catch (error) {
      setError(explain(error))
    } finally {
      setOperation(null)
    }
  }

  async function create(previous: Session) {
    const current = await api.createConversation()
    const next = { current, chats: [current, ...previous.chats], messages: [] }
    remember(profileId, current.id)
    setSession(next)
    if (!previous.current) {
      setDrafts({ [current.id]: draft })
    }
    return next
  }

  async function newChat() {
    if (operation || !session) return
    setOperation('creating')
    setError('')
    try {
      await create(session)
    } catch (error) {
      setError(explain(error))
    } finally {
      setOperation(null)
    }
  }

  async function send(language?: ReplyLanguage) {
    const content = draft.trim()
    if (!session || operation || !content) return
    setOperation('sending')
    setPending(content)
    setError('')
    try {
      const active = session.current ? { ...session, current: session.current } : await create(session)
      const chatId = active.current.id
      const turn = await api.sendMessage(chatId, content, language)
      setSession({
        current: turn.conversation,
        chats: [turn.conversation, ...active.chats.filter(chat => chat.id !== chatId)],
        messages: [...active.messages, turn.user, turn.assistant],
      })
      setDrafts(previous => ({ ...previous, [chatId]: '' }))
      remember(profileId, chatId)
    } catch (error) {
      setError(explain(error))
    } finally {
      setOperation(null)
      setPending('')
    }
  }

  return { session, operation, error, draft, setDraft, pending, open, newChat, send }
}

export type Chat = ReturnType<typeof useChat>
