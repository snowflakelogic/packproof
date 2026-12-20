import { useQuery } from '@tanstack/react-query'
import {
  Box,
  CircleCheck,
  CircleAlert,
  LoaderCircle,
  RefreshCw,
} from 'lucide-react'
import { checkHealth } from './health'
import { ProductMaster } from './ProductMaster'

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
      <main className="py-8 sm:py-12">
        <ProductMaster />
      </main>
    </div>
  )
}
