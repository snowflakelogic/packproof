import { useState, type FormEvent } from 'react'
import {
  ArrowRight,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  Mail,
} from 'lucide-react'
import { supabase } from './session'

export function Login({ expired }: { expired: boolean }) {
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const [visible, setVisible] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!supabase || busy) return
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setFailed(false)
    try {
      const { error } = await supabase.auth.signInWithPassword({
        email: String(fields.get('email')).trim(),
        password: String(fields.get('password')),
      })
      if (error) setFailed(true)
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-1 items-center justify-center py-8 sm:py-14">
      <div className="grid w-full max-w-4xl overflow-hidden rounded-3xl border border-[#d8dfd9] bg-white shadow-sm md:grid-cols-[.9fr_1.1fr]">
        <aside className="proof-grid hidden flex-col justify-between p-10 md:flex">
          <div className="font-mono text-xs font-semibold tracking-[.16em] uppercase">
            Artwork review
          </div>
          <img src="/carton.svg" alt="" className="mx-auto w-64" />
          <div className="flex items-center justify-between border-t border-[#bfd1c6] pt-5">
            <span className="text-sm font-medium">PackProof workspace</span>
            <span aria-hidden="true" className="flex">
              <i className="size-4 bg-[#153e36]" />
              <i className="size-4 bg-[#94c8b2]" />
              <i className="size-4 bg-[#ffad70]" />
            </span>
          </div>
        </aside>
        <section className="px-6 py-10 sm:p-14">
          <h1 className="text-3xl font-semibold tracking-tight">Sign in</h1>
          <p className="mt-2 text-sm leading-6 text-[#526961]">
            Use your assigned PackProof account.
          </p>
          <form className="mt-7 space-y-5" onSubmit={submit}>
            <div>
              <label htmlFor="email" className="text-sm font-medium">
                Email address
              </label>
              <div className="relative mt-2">
                <Mail className="input-icon" size={18} aria-hidden="true" />
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  required
                  className="login-field"
                />
              </div>
            </div>
            <div>
              <label htmlFor="password" className="text-sm font-medium">
                Password
              </label>
              <div className="relative mt-2">
                <LockKeyhole
                  className="input-icon"
                  size={18}
                  aria-hidden="true"
                />
                <input
                  id="password"
                  name="password"
                  type={visible ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  className="login-field pr-12"
                />
                <button
                  type="button"
                  aria-label={visible ? 'Hide password' : 'Show password'}
                  onClick={() => setVisible(!visible)}
                  className="absolute inset-y-0 right-0 cursor-pointer px-4 text-[#526961]"
                >
                  {visible ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>
            {!supabase ? (
              <p role="alert">Sign-in is not configured.</p>
            ) : failed ? (
              <p role="alert" className="text-sm text-red-800">
                Unable to sign in. Check your email and password and try again.
              </p>
            ) : (
              expired && (
                <p role="status" className="text-sm text-orange-900">
                  Your session ended. Please sign in again.
                </p>
              )
            )}
            <button
              type="submit"
              disabled={busy || !supabase}
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-[#153e36] px-5 py-3 font-semibold text-white hover:bg-[#23594b] disabled:cursor-wait disabled:opacity-60"
            >
              {busy ? (
                <>
                  <LoaderCircle
                    size={18}
                    className="motion-safe:animate-spin"
                  />
                  Signing in…
                </>
              ) : (
                <>
                  Sign in
                  <ArrowRight size={18} aria-hidden="true" />
                </>
              )}
            </button>
          </form>
          <p className="mt-6 text-xs leading-5 text-[#526961]">
            For access or password help, contact your workspace administrator.
          </p>
        </section>
      </div>
    </div>
  )
}
