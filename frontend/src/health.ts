import { baseUrl } from './api'

export async function checkHealth(signal: AbortSignal) {
  const response = await fetch(`${baseUrl}/health`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
    cache: 'no-store',
  })

  if (!response.ok || (await response.json())?.status !== 'ok') {
    throw new Error('Unexpected health response')
  }

  return true
}
