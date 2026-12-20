import { readFileSync } from 'node:fs'
import { expect, type Page } from '@playwright/test'

export async function fakeSession(page: Page, status = 200, role = 'quality') {
  await page.addInitScript(() => {
    if (sessionStorage.getItem('seeded')) return
    sessionStorage.setItem('seeded', '1')
    localStorage.setItem(
      'packproof.session',
      JSON.stringify({
        access_token: 'synthetic',
        refresh_token: 'test',
        token_type: 'bearer',
        expires_at: Math.floor(Date.now() / 1000) + 3600,
        expires_in: 3600,
        user: { id: 'fixture', email: 'tester@example.invalid' },
      }),
    )
  })
  await page.route('**/auth/v1/**', (route) => route.fulfill({ status: 204 }))
  await page.route('**/api/v1/auth/me', (route) =>
    route.fulfill({
      status,
      json:
        status === 200
          ? {
              user_id: 'fixture',
              email: 'tester@example.invalid',
              display_name: 'Tester',
              role,
            }
          : { detail: 'Access denied' },
    }),
  )
}

export async function liveSignIn(page: Page) {
  await page.goto('/products')
  await expect(page).toHaveURL(/\/login$/)
  const file = new URL(
    '../../backend/.private/demo-credentials.json',
    import.meta.url,
  )
  const account = JSON.parse(readFileSync(file, 'utf8')).accounts.designer
  await page.getByLabel('Email address').fill(account.email)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/products$/, { timeout: 15000 })
  await expect(page.getByRole('link', { name: 'Design access' })).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Product master' }),
  ).toBeVisible()
}
