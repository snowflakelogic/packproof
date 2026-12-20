import { useQuery } from '@tanstack/react-query'
import {
  Box,
  CircleCheck,
  CircleAlert,
  LoaderCircle,
  RefreshCw,
} from 'lucide-react'
import { checkHealth } from './health'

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
        <span className="font-mono text-xs tracking-widest uppercase">
          System status
        </span>
      </header>
      <main className="flex flex-1 items-center justify-center py-10">
        <section className="grid w-full max-w-4xl overflow-hidden rounded-3xl border border-[#d8dfd9] bg-white shadow-sm md:grid-cols-[1.15fr_1fr]">
          <div className="self-center p-7 sm:p-12 md:py-20">
            <p className="mb-5 font-mono text-xs font-semibold tracking-[.16em] text-[#497265] uppercase">
              Artwork review API
            </p>
            <div role="status">
              <h1 className="flex items-center gap-3 text-3xl font-semibold tracking-tight sm:text-4xl">
                <StatusIcon
                  aria-hidden="true"
                  size={32}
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
              </h1>
              <p className="mt-4 min-h-14 max-w-sm leading-7 text-[#50665e]">
                {isError && !isFetching
                  ? 'Could not reach a healthy API. Check the server and connection, then try again.'
                  : 'This check only tests the API connection. Artwork checks and approvals are not available yet.'}
              </p>
            </div>
            <button
              type="button"
              disabled={isFetching}
              onClick={() => void refetch()}
              className="mt-7 inline-flex cursor-pointer items-center gap-2 rounded-lg bg-[#153e36] px-5 py-3 text-sm font-semibold text-white hover:bg-[#23594b] focus-visible:outline-2 focus-visible:outline-offset-4 disabled:cursor-wait disabled:opacity-60"
            >
              <RefreshCw size={16} aria-hidden="true" />
              Check again
            </button>
          </div>
          <div className="drafting-grid row-start-1 flex items-center justify-center p-6 md:col-start-2 md:p-10">
            <img
              src="/carton.svg"
              alt=""
              className="h-40 md:h-auto md:w-full"
            />
          </div>
        </section>
      </main>
    </div>
  )
}
