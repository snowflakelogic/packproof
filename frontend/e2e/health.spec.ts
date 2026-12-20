import { expect, test } from '@playwright/test'

test('shows a failed check and recovers against the live API', async ({
  page,
}) => {
  await page.route('**/api/health', (route) => route.fulfill({ status: 503 }))
  await page.goto('/')
  await expect(
    page.getByRole('heading', { name: 'API unavailable' }),
  ).toBeVisible()
  await page.unroute('**/api/health')
  const health = page.waitForResponse('**/api/health')
  await page.getByRole('button', { name: 'Check again' }).click()
  const response = await health
  expect(response.status()).toBe(200)
  expect(await response.json()).toEqual({ status: 'ok' })
  await expect(page.getByRole('heading', { name: 'API online' })).toBeVisible()
})
