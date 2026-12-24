import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { fetchBusinessProfile } from '@/api/business'
import { http } from '@/api/client'
import { fixtures, clone } from '@/test/fixtures'
import { renderRoute } from '@/test/render'

vi.mock('@/api/business', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/business')>(), fetchBusinessProfile: vi.fn(),
}))
vi.mock('./composition', async importOriginal => ({
  ...await importOriginal<typeof import('./composition')>(), layoutIssue: () => '',
}))

it('requires a saved shop before showing the form', async () => {
  vi.mocked(fetchBusinessProfile).mockResolvedValueOnce(clone(fixtures.profileNotSaved))
  renderRoute('/app/creative')
  expect(await screen.findByRole('link', { name: 'Ouvrir Ma boutique' })).toHaveAttribute('href', '/app/business')
  expect(screen.queryByText('Générer les annonces')).toBeNull()
})

it('uses the session routes and requires a fresh review before image generation', async () => {
  vi.mocked(fetchBusinessProfile).mockResolvedValueOnce(clone(fixtures.profileSaved))
  const user = userEvent.setup()
  const post = vi.spyOn(http, 'post')
    .mockResolvedValueOnce({ data: [{
      ad_id: 'draft', version: 'first', review_token: 'editor', origin: 'generated', source_model: 'qwen3:4b',
      language: 'French', title: 'La pause du matin', body: 'Un café à partager.', cta: 'Voir la carte',
      analysis: { status: 'claim_detected', human_validation_required: true },
    }] })
    .mockResolvedValueOnce({ data: { approval_token: 'one-use' } })
    .mockResolvedValueOnce({ data: { invalidated: true } })
  try {
    renderRoute('/app/creative')
    await user.type(await screen.findByLabelText('Produit ou service'), 'Café')
    await user.click(screen.getByText('Générer les annonces'))
    expect(await screen.findByText(/qwen3:4b/)).toBeVisible()
    expect(post.mock.calls[0]?.[0]).toBe('/api/creative/ads/generate')
    const approve = screen.getByText('Approuver le texte')
    const image = screen.getByText('Générer une image')
    expect(image).toBeDisabled()
    await user.click(screen.getByLabelText(/informations de ce brouillon/))
    expect(approve).toBeDisabled()
    await user.click(screen.getByLabelText(/justificatifs de chaque/))
    await user.click(approve)
    expect(post).toHaveBeenCalledWith('/api/creative/ads/approve',
      expect.objectContaining({ evidence_confirmed_for: 'first' }),
      expect.objectContaining({ headers: { Authorization: 'Bearer editor' } }))
    expect(image).toBeEnabled()
    await user.type(screen.getByLabelText('Titre'), ' !')
    expect(screen.getByText('Générer une image')).toBeDisabled()
    expect(post.mock.calls[2]?.[0]).toBe('/api/creative/ads/invalidate')
  } finally {
    post.mockRestore()
  }
})
