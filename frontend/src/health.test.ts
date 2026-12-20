import { afterEach, expect, it, vi } from 'vitest'
import { checkHealth } from './health'

afterEach(() => vi.unstubAllGlobals())

it('accepts the FastAPI health response', async () => {
  vi.stubGlobal('fetch', async () => Response.json({ status: 'ok' }))
  await expect(checkHealth(new AbortController().signal)).resolves.toBe(true)
})

it.each([
  Response.json({ status: 'ok' }, { status: 503 }),
  Response.json({ status: 'unknown' }),
  new Response('<html>Fallback</html>'),
])('rejects an unsuccessful or malformed response %#', async (response) => {
  vi.stubGlobal('fetch', async () => response)
  await expect(checkHealth(new AbortController().signal)).rejects.toThrow()
})
