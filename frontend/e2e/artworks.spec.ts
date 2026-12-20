import { test, expect, type Page } from '@playwright/test'
import { fakeSession, liveSignIn } from './session'

const root = '**/api/v1/artworks'
const image =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/aZkAAAAASUVORK5CYII='
const file = {
  name: 'pack.png',
  mimeType: 'image/png',
  buffer: Buffer.from(image, 'base64'),
}
const product = { product_code: 'T1', product_name: 'Test moisturiser' }
function version(n: number) {
  return {
    id: 'v' + n,
    artwork_id: 'art',
    version_number: n,
    original_filename: file.name,
    mime_type: file.mimeType,
    size_bytes: 100,
    width: 1,
    height: 1,
    uploader_name: 'Test designer',
    uploaded_at: '2026-01-02T10:20:30Z',
    status: 'uploaded',
  }
}
function artwork(n: number) {
  return { ...product, id: 'art', current_version: version(n) }
}
async function fits(page: Page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360)
}
async function visibleImage(page: Page, name: string) {
  const img = page.getByRole('img', { name })
  await expect(img).toBeVisible({ timeout: 15000 })
  await expect
    .poll(() => img.evaluate((i) => (i as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0)
}

test('reviewer sees library states and filters but cannot start uploads', async ({
  page,
}) => {
  await fakeSession(page)
  await page.setViewportSize({ width: 360, height: 780 })
  let calls = 0
  await page.route(root, (route) => {
    calls++
    if (calls === 1) return route.fulfill({ status: 503 })
    return route.fulfill({ json: calls === 2 ? [] : [artwork(2)] })
  })
  await page.goto('/artworks/new')
  await expect(page).toHaveURL(/\/artworks$/)
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByText('No artworks yet')).toBeVisible()
  await page.reload()
  await expect(page.getByText(product.product_name)).toBeVisible()
  await expect(page.getByText('Upload artwork')).toHaveCount(0)
  await fits(page)
  await page.getByLabel('Search artworks').fill('unmatched')
  await expect(page.getByText('No matching artworks')).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await page.getByLabel('Search artworks').fill('PACK.PNG')
  await page.getByLabel('Filter versions').selectOption('first')
  await expect(page.getByText('No matching artworks')).toBeVisible()
  await page.getByLabel('Filter versions').selectOption('revised')
  await page.route(root + '/art', (route) =>
    route.fulfill({ json: artwork(2) }),
  )
  await page.route(root + '/art/versions', (route) =>
    route.fulfill({ json: [version(2), version(1)] }),
  )
  await page.route(root + '/art/versions/*/preview', (route) =>
    route.fulfill({ status: 404 }),
  )
  await page.getByText(product.product_name).click()
  await expect(page.getByText('Preview unavailable.')).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Upload revision' }),
  ).toHaveCount(0)
  await fits(page)
})

test('designer previews a drop, creates once, revises via file picker and opens history', async ({
  page,
}) => {
  await fakeSession(page, 200, 'designer')
  await page.setViewportSize({ width: 360, height: 780 })
  const posted: string[] = []
  let current = 1
  let conflict = true
  await page.route('**/api/v1/products', (route) =>
    route.fulfill({ json: [product] }),
  )
  await page.route(root + '**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (request.method() === 'POST') {
      expect(request.headers().authorization).toBe('Bearer synthetic')
      posted.push(request.postDataBuffer()!.toString('latin1'))
      if (path.endsWith('/versions')) {
        if (conflict) {
          conflict = false
          return route.fulfill({ status: 409 })
        }
        current = 2
      }
      await new Promise((resolve) => setTimeout(resolve, 300))
      return route.fulfill({ status: 201, json: version(current) })
    }
    if (path.endsWith('/preview'))
      return route.fulfill({ json: { url: 'data:image/png;base64,' + image } })
    if (path.endsWith('/versions'))
      return route.fulfill({
        json: current === 2 ? [version(2), version(1)] : [version(1)],
      })
    return route.fulfill({ json: artwork(current) })
  })
  await page.goto('/artworks/new')
  await page.getByLabel('Product', { exact: true }).selectOption('T1')
  await page
    .getByLabel('Artwork file')
    .setInputFiles({ ...file, name: 'test.txt', mimeType: 'text/plain' })
  await expect(page.getByRole('alert')).toContainText('PNG or JPEG')
  await page.getByText('choose a file').evaluate((el, source) => {
    const transfer = new DataTransfer()
    transfer.items.add(
      new File(
        [Uint8Array.from(atob(source), (c) => c.charCodeAt(0))],
        'pack.png',
        { type: 'image/png' },
      ),
    )
    el.dispatchEvent(
      new DragEvent('drop', { bubbles: true, dataTransfer: transfer }),
    )
  }, image)
  await visibleImage(page, 'Local artwork preview')
  await fits(page)
  await page.locator('form').evaluate((form) => {
    if (!(form instanceof HTMLFormElement)) throw new Error('Form missing')
    form.requestSubmit()
    form.requestSubmit()
  })
  await expect(page.locator('progress')).toBeVisible()
  await visibleImage(page, 'Artwork version 1')
  expect(posted).toHaveLength(1)
  expect(posted[0]).toContain('name="product_code"\r\n\r\nT1')
  await page.getByRole('button', { name: 'Upload revision' }).click()
  await page.getByLabel('Artwork file').setInputFiles(file)
  await page.getByRole('button', { name: 'Save revision' }).click()
  await expect(page.getByRole('alert')).toContainText('newer version')
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.reload()
  await page.getByRole('button', { name: 'Upload revision' }).click()
  await page.getByLabel('Artwork file').setInputFiles(file)
  await page.getByRole('button', { name: 'Save revision' }).click()
  await visibleImage(page, 'Artwork version 2')
  expect(posted[2]).toContain('name="base_version"\r\n\r\n1')
  await page.getByRole('button', { name: /Version 1/ }).click()
  await visibleImage(page, 'Artwork version 1')
  await expect(page.getByText('Previous')).toBeVisible()
  await fits(page)
})

test('private live workspace opens a revision and its original', async ({
  page,
}) => {
  test.skip(
    process.env.LIVE_CATALOG !== '1' || process.env.LIVE_ARTWORK !== '1',
    'Requires an existing revised artwork',
  )
  test.setTimeout(60000)
  await liveSignIn(page)
  await page.getByRole('link', { name: 'Artworks' }).click()
  await page.getByLabel('Filter versions').selectOption('revised')
  await page.locator('section li a').first().click()
  const versions = page.locator('aside button')
  await expect(versions.nth(1)).toBeVisible({ timeout: 15000 })
  await visibleImage(page, 'Artwork version ' + (await versions.count()))
  await versions.last().click()
  await visibleImage(page, 'Artwork version 1')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
})
