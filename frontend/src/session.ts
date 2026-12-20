import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
const storageKey = 'packproof.session'

export const supabase =
  url && key?.startsWith('sb_publishable_')
    ? createClient(url, key, {
        auth: {
          storageKey,
          autoRefreshToken: true,
          persistSession: true,
          detectSessionInUrl: false,
        },
      })
    : null

export async function signOut() {
  try {
    const result = await supabase?.auth.signOut({ scope: 'local' })
    if (!result?.error || !localStorage.getItem(storageKey)) return
  } catch {
    // A network failure must not leave the catalogue open on a shared device.
  }
  localStorage.removeItem(storageKey)
  window.location.replace('/login')
}

export class AccessError extends Error {
  readonly status: number
  constructor(status: number) {
    super('Access unavailable')
    this.status = status
  }
}

export async function authorizedGet(url: string, signal: AbortSignal) {
  const token = (await supabase?.auth.getSession())?.data.session?.access_token
  if (!token) throw new AccessError(401)
  const response = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    cache: 'no-store',
    redirect: 'error',
  })
  if (response.status === 401) {
    // A late response for an old token must not sign out a newer session.
    const current = (await supabase?.auth.getSession())?.data.session
    if (current?.access_token === token) await signOut()
  }
  if (!response.ok) throw new AccessError(response.status)
  return response.json()
}
