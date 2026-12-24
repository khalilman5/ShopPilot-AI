import { get, post } from '@/api/client'
import { ApiError } from '@/api/errors'
import type { components } from '@/api/schema'
import type { ProfileData } from '@/api/types'

export { ApiError }
type Schemas = components['schemas']
export type Profile = ProfileData
export type Ad = Schemas['Draft']
export type Brief = Schemas['Brief']
export type Review = Schemas['Review']
export type ImageTicket = Schemas['ImageTicket']
type Revision = Schemas['Revision']
type Checked = Pick<Ad, 'version' | 'title' | 'body' | 'cta' | 'quality_warning' | 'reformulated'> & {
  analysis: Schemas['ClaimGuardResponse']
}

const ads = '/api/creative/ads'
const images = '/api/creative/images'
const timeout = 1_200_000
// Session cookie selects the shop. Ephemeral capabilities stay in memory only.
const access = (token: string, signal?: AbortSignal) => ({
  signal, headers: { Authorization: 'Bearer ' + token },
})

export const api = {
  generateAds: (brief: Brief) => post<Ad[]>(ads + '/generate', brief, { timeout }),
}

export function draftApi(token: string) {
  return {
    invalidate: (body: Revision) => post(ads + '/invalidate', body, access(token)),
    recheck: (body: Review) => post<Checked>(ads + '/recheck', body, { ...access(token), timeout }),
    approve: (body: Review & { evidence_confirmed_for?: string }) =>
      post<{ approval_token: string }>(ads + '/approve', body, access(token)),
  }
}

export const imageApi = {
  start: (body: Review, approval: string, signal: AbortSignal) =>
    post<ImageTicket>(images + '/generate', body, access(approval, signal)),
  status: (ticket: ImageTicket, signal: AbortSignal) =>
    get<Schemas['ImageStatus']>(images + '/' + encodeURIComponent(ticket.job_id), access(ticket.access_token, signal)),
  async png(ticket: ImageTicket, signal: AbortSignal) {
    const blob = await get<Blob>(images + '/' + encodeURIComponent(ticket.job_id) + '/image', {
      ...access(ticket.access_token, signal), responseType: 'blob',
    })
    if (blob.type !== 'image/png' || !blob.size) throw new ApiError('unexpected_response', 'Image indisponible')
    return blob
  },
}
