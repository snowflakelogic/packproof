import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, Route, Routes } from 'react-router'
import {
  Box,
  CircleCheck,
  CircleAlert,
  LoaderCircle,
  RefreshCw,
} from 'lucide-react'
import { checkHealth } from './health'
import { Login } from './Login'
import { Workspace } from './Workspace'
import { signOut, supabase } from './session'

function SessionRoutes() {
  const cache = useQueryClient()
  const [subject, setSubject] = useState<string | null | undefined>(
    supabase ? undefined : null,
  )
  const [expired, setExpired] = useState(false)
  const leaving = useRef(false)
  const current = useRef<string | null>(null)
  useEffect(() => {
    if (!supabase) return
    const { data } = supabase.auth.onAuthStateChange((event, session) => {
      const next = session?.user.id ?? null
      if (current.current !== next) {
        cache.removeQueries({
          predicate: (query) => query.queryKey[0] !== 'health',
        })
        current.current = next
      }
      if (event === 'SIGNED_OUT') {
        setExpired(!leaving.current)
        leaving.current = false
      }
      if (session) setExpired(false)
      setSubject(next)
    })
    return () => data.subscription.unsubscribe()
  }, [cache])

  if (subject === undefined)
    return (
      <p role="status" className="py-12 text-center">
        Restoring session…
      </p>
    )
  if (!subject)
    return (
      <Routes>
        <Route path="/login" element={<Login expired={expired} />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    )

  return (
    <Workspace
      key={subject}
      onLogout={() => {
        leaving.current = true
        void signOut()
      }}
    />
  )
}

export default function App() {
  const { isFetching, isError, refetch } = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => checkHealth(signal),
    retry: false,
    networkMode: 'always',
  })
  const StatusIcon = isFetching
    ? LoaderCircle
    : isError
      ? CircleAlert
      : CircleCheck

  return (
    <div className="mx-auto flex min-h-dvh max-w-6xl flex-col px-5 sm:px-10">
      <header className="flex items-center justify-between border-b border-[#d8dfd9] py-6">
        <div className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <Box size={29} aria-hidden="true" />
          PackProof
        </div>
        <div className="flex items-center gap-2 text-sm">
          <h2
            aria-live="polite"
            className="flex items-center gap-1.5 font-medium"
          >
            <StatusIcon
              size={17}
              aria-hidden="true"
              className={
                isFetching
                  ? 'motion-safe:animate-spin'
                  : isError
                    ? 'text-orange-700'
                    : 'text-emerald-600'
              }
            />
            {isFetching
              ? 'Checking…'
              : isError
                ? 'API unavailable'
                : 'API online'}
          </h2>
          <button
            type="button"
            aria-label="Check again"
            title="Check again"
            disabled={isFetching}
            onClick={() => void refetch()}
            className="cursor-pointer rounded-md p-2 hover:bg-emerald-100 disabled:cursor-wait"
          >
            <RefreshCw size={15} aria-hidden="true" />
          </button>
        </div>
      </header>
      <main className="flex flex-1 flex-col">
        <SessionRoutes />
      </main>
    </div>
  )
}
