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

async function accessToken() {
  const token = (await supabase?.auth.getSession())?.data.session?.access_token
  if (!token) throw new AccessError(401)
  return token
}

async function checkStatus(status: number, token: string) {
  if (status === 401) {
    // A late response for an old token must not sign out a newer session.
    const current = (await supabase?.auth.getSession())?.data.session
    if (current?.access_token === token) await signOut()
  }
  if (status < 200 || status >= 300) throw new AccessError(status)
}

export async function authorizedGet(url: string, signal: AbortSignal) {
  return authorizedRequest(url, signal)
}

export async function authorizedRequest(
  url: string,
  signal: AbortSignal,
  body?: object,
) {
  return (await authorizedResponse(url, signal, body)).json()
}

export async function authorizedCsv(url: string, signal: AbortSignal) {
  const response = await authorizedResponse(url, signal)
  if (response.headers.get('content-type')?.split(';')[0] !== 'text/csv')
    throw new AccessError(502)
  return response.blob()
}

async function authorizedResponse(
  url: string,
  signal: AbortSignal,
  body?: object,
) {
  const token = await accessToken()
  const response = await fetch(url, {
    method: body ? 'POST' : 'GET',
    body: body ? JSON.stringify(body) : undefined,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    // The first authenticated read can wake a sleeping free instance.
    signal: AbortSignal.any([
      signal,
      AbortSignal.timeout(!body && import.meta.env.PROD ? 90000 : 15000),
    ]),
    cache: 'no-store',
    redirect: 'error',
  })
  await checkStatus(response.status, token)
  return response
}

export async function authorizedUpload<T>(
  url: string,
  data: FormData,
  progress: (percent: number) => void,
): Promise<T> {
  const token = await accessToken()
  const xhr = new XMLHttpRequest()
  await new Promise<void>((resolve, reject) => {
    xhr.open('POST', url)
    xhr.timeout = 90000
    xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    xhr.responseType = 'json'
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable)
        progress(Math.round((event.loaded / event.total) * 100))
    }
    xhr.onload = () => resolve()
    xhr.onerror = xhr.onabort = xhr.ontimeout = () => reject(new AccessError(0))
    xhr.send(data)
  })
  await checkStatus(xhr.status, token)
  return xhr.response
}
