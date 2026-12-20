import { expect, test } from '@playwright/test'
import { fakeSession } from './session'

test('redirects private routes and gives generic sign-in errors', async ({
  page,
}) => {
  await page.route('**/auth/v1/token*', (route) =>
    route.fulfill({
      status: 400,
      json: {
        error_code: 'invalid_credentials',
        msg: 'Private provider error',
      },
    }),
  )
  await page.goto('/access')
  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Email address').fill('fictional@example.invalid')
  await page.getByLabel('Password', { exact: true }).fill('incorrect')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toHaveText(
    'Unable to sign in. Check your email and password and try again.',
  )
  await expect(page.getByRole('link', { name: 'Product master' })).toHaveCount(
    0,
  )
})

test('restores the review workspace and clears it at logout', async ({
  page,
}) => {
  await fakeSession(page)
  await page.goto('/access')
  await expect(page.getByRole('link', { name: 'Review access' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Quality' })).toBeVisible()
  await page.reload()
  await expect(page.getByText('tester@example.invalid')).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goto('/products')
  await expect(page).toHaveURL(/\/login$/)
})

test('expires a rejected session and requests sign-in', async ({ page }) => {
  await fakeSession(page, 401)
  await page.goto('/products')
  await expect(page).toHaveURL(/\/login$/)
  await expect(
    page.getByText('Your session ended.', { exact: false }),
  ).toBeVisible()
})

test('shows an access denial for unassigned accounts', async ({ page }) => {
  await fakeSession(page, 403)
  await page.goto('/products')
  await expect(page.getByRole('alert')).toContainText(
    'Access has not been assigned.',
  )
  await expect(
    page.getByRole('heading', { name: 'Product master' }),
  ).toHaveCount(0)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
})
