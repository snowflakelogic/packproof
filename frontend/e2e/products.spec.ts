import { expect, test } from '@playwright/test'
import type { Product } from '../src/api'
import { fakeSession, liveSignIn } from './session'

const path = '**/api/v1/products'

test('shows pending, failure, retry and empty catalogue states', async ({
  page,
}) => {
  await fakeSession(page)
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(path, async (route) => {
    await pending
    await route.fulfill({ status: 503 })
  })
  await page.goto('/')
  await expect(page.getByText('Loading products…')).toBeVisible()
  release()
  await expect(page.getByRole('alert')).toContainText(
    'Could not load the product master.',
  )
  await page.unroute(path)
  await page.route(path, (route) => route.fulfill({ json: [] }))
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(
    page.getByText('No products have been imported yet.'),
  ).toBeVisible()
})

test('recovers from a failed detail lookup on a small screen', async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await fakeSession(page)
  const product = {
    product_code: 'TEST',
    product_name: 'Example cream',
    variant: 'Sample',
    net_quantity_value: '12.500',
    net_quantity_unit: 'g',
    mrp_inr: '99.50',
  }
  await page.route(path, (route) => route.fulfill({ json: [product] }))
  await page.route(path + '/TEST', (route) => route.fulfill({ status: 503 }))
  await page.goto('/')
  const row = page.getByRole('button', { name: /Example cream/ })
  await expect(row).toContainText('12.5 g')
  await expect(row).toContainText('₹99.50')
  await row.click()
  await expect(page.getByRole('alert')).toContainText(
    'Could not load product details.',
  )
  await page.unroute(path + '/TEST')
  await page.route(path + '/TEST', (route) =>
    route.fulfill({
      json: {
        ...product,
        ingredients: [
          { position: 1, name: 'Water' },
          { position: 2, name: 'Oil' },
        ],
        approved_claims: [{ position: 1, claim: 'Light texture' }],
      },
    }),
  )
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.locator('ol li')).toHaveText(['Water', 'Oil'])
  await expect(page.getByText('Light texture')).toBeVisible()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360)
  await row.click()
  await expect(row).toHaveAttribute('aria-expanded', 'false')
})

test('displays the seeded database and ordered product details', async ({
  page,
}) => {
  test.skip(
    process.env.LIVE_CATALOG !== '1',
    'Requires a privately seeded database',
  )
  test.setTimeout(60000)
  await liveSignIn(page)
  const response = page.waitForResponse(path)
  await page.reload()
  const result = await response
  expect(result.status()).toBe(200)
  const products: Product[] = await result.json()
  expect(products).toHaveLength(8)
  const rows = page.locator('main button[aria-expanded]')
  await expect(rows).toHaveCount(products.length)
  for (const [index, product] of products.entries()) {
    const row = rows.nth(index)
    await expect(row).toContainText(product.product_code)
    await expect(row).toContainText(product.product_name)
    await expect(row).toContainText(
      `${Number(product.net_quantity_value)} ${product.net_quantity_unit}`,
    )
    await expect(row).toContainText(`₹${product.mrp_inr}`)
    const detailResponse = page.waitForResponse(
      path + '/' + product.product_code,
    )
    await row.click()
    const detail = await (await detailResponse).json()
    await expect(page.locator('ol li')).toHaveText(
      detail.ingredients.map((i: { name: string }) => i.name),
    )
    await expect(page.locator('section ul li')).toHaveText(
      detail.approved_claims.map((c: { claim: string }) => c.claim),
    )
  }
  const signedOut = page.waitForResponse('**/auth/v1/logout*')
  await page.getByRole('button', { name: 'Sign out' }).click()
  expect((await signedOut).ok()).toBe(true)
  await expect(page).toHaveURL(/\/login$/)
  expect(
    await page.evaluate(
      () => localStorage.getItem('packproof.session') === null,
    ),
  ).toBe(true)
  await page.goto('/products')
  await expect(page).toHaveURL(/\/login$/)
})
