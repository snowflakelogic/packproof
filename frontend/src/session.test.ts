import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const auth = vi.hoisted(() => ({ getSession: vi.fn(), signOut: vi.fn() }))
vi.mock('@supabase/supabase-js', () => ({ createClient: () => ({ auth }) }))

beforeEach(() => {
  vi.stubEnv('VITE_SUPABASE_URL', 'https://example.invalid')
  vi.stubEnv('VITE_SUPABASE_PUBLISHABLE_KEY', 'sb_publishable_test')
  auth.getSession.mockResolvedValue({
    data: { session: { access_token: 'synthetic' } },
  })
  auth.signOut.mockResolvedValue({ error: null })
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.resetAllMocks()
})

it('downloads CSV through authenticated fetch and rejects HTML fallbacks', async () => {
  const { authorizedCsv } = await import('./session')
  const request = vi
    .fn()
    .mockResolvedValueOnce(
      new Response('₹499', {
        headers: { 'Content-Type': 'text/csv; charset=utf-8' },
      }),
    )
    .mockResolvedValueOnce(new Response('private html'))
  vi.stubGlobal('fetch', request)
  const signal = new AbortController().signal
  expect(await (await authorizedCsv('/check.csv', signal)).text()).toBe('₹499')
  expect(request).toHaveBeenCalledWith(
    '/check.csv',
    expect.objectContaining({
      headers: { Authorization: 'Bearer synthetic' },
      redirect: 'error',
      cache: 'no-store',
    }),
  )
  await expect(authorizedCsv('/check.csv', signal)).rejects.toMatchObject({
    status: 502,
    message: 'Access unavailable',
  })
})

it('uses bearer credentials only for authorized calls', async () => {
  const { authorizedGet } = await import('./session')
  const request = vi.fn().mockResolvedValue(Response.json([]))
  vi.stubGlobal('fetch', request)
  await authorizedGet('/api/v1/products', new AbortController().signal)
  expect(request).toHaveBeenCalledWith(
    '/api/v1/products',
    expect.objectContaining({
      headers: { Authorization: 'Bearer synthetic' },
      cache: 'no-store',
      redirect: 'error',
    }),
  )
})

it.each([401, 403, 503])(
  'handles HTTP %i without leaking provider messages',
  async (status) => {
    const { authorizedGet } = await import('./session')
    vi.stubGlobal('fetch', async () => new Response('private', { status }))
    await expect(
      authorizedGet('/api/v1/auth/me', new AbortController().signal),
    ).rejects.toMatchObject({ status, message: 'Access unavailable' })
    expect(auth.signOut).toHaveBeenCalledTimes(status === 401 ? 1 : 0)
  },
)

it('keeps a newer session when an old request returns 401', async () => {
  const { authorizedGet } = await import('./session')
  auth.getSession.mockResolvedValueOnce({
    data: { session: { access_token: 'old' } },
  })
  vi.stubGlobal('fetch', async () => new Response(null, { status: 401 }))
  await expect(
    authorizedGet('/api/v1/auth/me', new AbortController().signal),
  ).rejects.toMatchObject({ status: 401 })
  expect(auth.signOut).not.toHaveBeenCalled()
})

it('sends extraction confirmation with bearer auth and hides provider failures', async () => {
  const { authorizedRequest } = await import('./session')
  const send = vi
    .fn()
    .mockResolvedValue(new Response('provider detail', { status: 403 }))
  vi.stubGlobal('fetch', send)
  await expect(
    authorizedRequest('/extraction', new AbortController().signal, {
      confirm_fictional: true,
    }),
  ).rejects.toMatchObject({ status: 403, message: 'Access unavailable' })
  expect(send).toHaveBeenCalledWith(
    '/extraction',
    expect.objectContaining({
      method: 'POST',
      headers: {
        Authorization: 'Bearer synthetic',
        'Content-Type': 'application/json',
      },
      body: '{"confirm_fictional":true}',
    }),
  )
})

it('blocks a request when there is no session', async () => {
  const { authorizedGet } = await import('./session')
  auth.getSession.mockResolvedValue({ data: { session: null } })
  const request = vi.fn()
  vi.stubGlobal('fetch', request)
  await expect(
    authorizedGet('/api/v1/products', new AbortController().signal),
  ).rejects.toMatchObject({ status: 401 })
  expect(request).not.toHaveBeenCalled()
})
