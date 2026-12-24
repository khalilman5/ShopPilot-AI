import { expect, test } from '@playwright/test'
import profile from '../src/test/fixtures/profile-saved.json' with { type: 'json' }
import account from '../src/test/fixtures/auth/me.json' with { type: 'json' }

test('Creative Studio requires human review for copy and for each Canvas layout', async ({ page }) => {
  // Exercise the built client and real browser Canvas without calling any model.
  const job = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64')
  await page.route('**/api/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const auth = request.headers().authorization
    if (path === '/api/auth/me') return route.fulfill({ json: account })
    if (path === '/api/business/profile') return route.fulfill({ json: profile })
    if (path === '/api/creative/ads/generate') return route.fulfill({ json: [{
      ad_id: 'draft', version: 'v1', review_token: 'edit', origin: 'generated', source_model: 'qwen3:4b',
      title: 'La pause du matin', body: 'Partagez un café entre amis.', cta: 'Voir la carte',
      language: 'French', analysis: { status: 'no_claim_detected', human_validation_required: false },
    }] })
    if (path === '/api/creative/ads/approve' && auth === 'Bearer edit')
      return route.fulfill({ json: { approval_token: 'approved' } })
    if (path === '/api/creative/images/generate' && auth === 'Bearer approved')
      return route.fulfill({ status: 202, json: { job_id: job, status: 'queued', access_token: 'image' } })
    if (path === '/api/creative/images/' + job && auth === 'Bearer image')
      return route.fulfill({ json: { job_id: job, status: 'ready' } })
    if (path === '/api/creative/images/' + job + '/image' && auth === 'Bearer image')
      return route.fulfill({ contentType: 'image/png', body: png })
    return route.fulfill({ status: 404 })
  })
  await page.goto('/app/creative')
  await page.getByLabel('Produit ou service').fill('Café')
  await page.getByText('Générer les annonces').click()
  const image = page.getByText('Générer une image')
  await expect(image).toBeDisabled()
  await page.getByLabel(/informations de ce brouillon/).check()
  await page.getByText('Approuver le texte').click()
  await image.click()
  const exportButton = page.getByText(/Télécharger le PNG/)
  await expect(exportButton).toBeDisabled()
  await page.getByLabel(/cadrage/).check()
  await expect(exportButton).toHaveAttribute('download', /1080x1350.png/)
  await page.getByRole('combobox', { name: 'Format', exact: true }).selectOption('1080')
  await expect(exportButton).toBeDisabled()
  await expect(page.getByLabel(/cadrage/)).not.toBeChecked()
})
