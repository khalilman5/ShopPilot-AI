export interface ProfileInput {
  business_name: string
  industry: string
  location: string
  preferred_language: string
  description: string | null
  target_audience: string
  marketing_objective: string
  marketing_budget: number
  currency: string
}

export interface Profile extends ProfileInput {
  id: string
}

export interface Conversation {
  id: string
  profile_id: string
  title: string | null
  created_at: string
  updated_at: string
}

type Scope = 'shared' | 'private'
export type ReplyLanguage = 'English' | 'French'

export interface KnowledgeDocument {
  id: string
  name: string
  scope: Scope
  status: 'indexing' | 'ready' | 'failed'
  error: string | null
  created_at: string
}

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

interface ChatTurn {
  conversation: Conversation
  user: ChatMessage
  assistant: ChatMessage
}

const baseUrl = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const profiles = '/api/business/profile'
const profileUrl = (id: string) => `${profiles}/${encodeURIComponent(id)}`
const chatsUrl = (profileId: string) => `/api/copilot/profiles/${encodeURIComponent(profileId)}/conversations`
const documentsUrl = (id: string) => `/api/copilot/profiles/${encodeURIComponent(id)}/documents`
const messagesUrl = (profileId: string, chatId: string) =>
  `${chatsUrl(profileId)}/${encodeURIComponent(chatId)}/messages`

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options: RequestInit = {}, timeoutMs = 10000): Promise<T> {
  const timeout = AbortSignal.timeout(timeoutMs)
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout
  let response: Response
  try {
    response = await fetch(baseUrl + path, { ...options, signal })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new ApiError(timeout.aborted
      ? 'The server took too long to respond. Please try again.'
      : 'Cannot reach ShopPilot. Check that the backend is running and try again.', 0)
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    const message = Array.isArray(detail) ? 'Check the required fields and try again.' : detail
    throw new ApiError(typeof message === 'string' ? message : 'The server could not process your request. Please retry.', response.status)
  }
  if (!data) throw new ApiError('ShopPilot returned an unreadable response. Please retry.', response.status)
  return data as T
}

export const api = {
  health: (signal: AbortSignal) => request<{ status: string }>('/api/health', { signal }),
  getProfile: (id: string, signal: AbortSignal) => request<Profile>(profileUrl(id), { signal }),
  saveProfile: (profile: ProfileInput, id?: string) => request<Profile>(id ? profileUrl(id) : profiles, {
    method: id ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(profile),
  }),
  conversations: (profileId: string, signal?: AbortSignal) =>
    request<Conversation[]>(chatsUrl(profileId), { signal }),
  createConversation: (profileId: string) => request<Conversation>(chatsUrl(profileId), {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
  }),
  messages: (profileId: string, chatId: string, signal?: AbortSignal) =>
    request<ChatMessage[]>(messagesUrl(profileId, chatId), { signal }),
  sendMessage: (profileId: string, chatId: string, content: string, language?: ReplyLanguage) =>
    request<ChatTurn>(messagesUrl(profileId, chatId), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content, response_language: language }),
    }, 560000), // Allow time for retrieval and generation, including cold starts.
  documents: (id: string, signal?: AbortSignal) =>
    request<KnowledgeDocument[]>(documentsUrl(id), { signal }),
  upload: (id: string, file: File, replace: boolean) => {
    const body = new FormData()
    body.append('file', file)
    return request<KnowledgeDocument>(documentsUrl(id) + (replace ? '?replace=true' : ''),
      { method: 'POST', body }, 60000)
  },
  remove: (id: string, doc: string) =>
    request<{ deleted: boolean }>(documentsUrl(id) + '/' + encodeURIComponent(doc), { method: 'DELETE' }),
  guide: (id: string, page?: number | null) =>
    `${baseUrl}/api/copilot/marketing/${encodeURIComponent(id)}${page ? '#page=' + page : ''}`,
}
