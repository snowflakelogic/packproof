import { useSearchParams } from 'react-router'
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Files } from 'lucide-react'
import type { Version } from './artwork'
import type { Selection } from './Extraction'
import { authorizedCsv, authorizedGet } from './session'
import { Results, type Saved } from './Validation'

interface Snapshot {
  id: string
  created_at: string
  engine: string
  extraction_status: string
}

function DownloadCheck({
  path,
  id,
  version,
}: {
  path: string
  id: string
  version: Version
}) {
  const [status, setStatus] = useState<'idle' | 'pending' | 'sent' | 'error'>(
    'idle',
  )
  const [request, setRequest] = useState<AbortController>()
  useEffect(() => () => request?.abort(), [request])
  async function start() {
    const controller = new AbortController()
    setRequest(controller)
    setStatus('pending')
    try {
      const blob = await authorizedCsv(
        path + '/reports/check.csv?report_id=' + encodeURIComponent(id),
        controller.signal,
      )
      if (controller.signal.aborted) return
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download =
        'packproof-' +
        version.artwork_id +
        '-v' +
        version.version_number +
        '-' +
        id +
        '.csv'
      try {
        link.click()
      } finally {
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
      setStatus('sent')
    } catch {
      if (!controller.signal.aborted) setStatus('error')
    }
  }
  return (
    <div>
      <button
        type="button"
        className="art-primary w-full"
        disabled={status === 'pending'}
        onClick={() => void start()}
      >
        <Download size={16} />
        {status === 'pending'
          ? 'Preparing CSV…'
          : status === 'error'
            ? 'Retry download'
            : 'Download CSV'}
      </button>
      {status === 'sent' && <p role="status">Download requested.</p>}
      {status === 'error' && (
        <p role="alert">Download failed. Check access and try again.</p>
      )}
    </div>
  )
}

export function Reports({
  path,
  version,
  current,
  state,
  printable,
  locate,
}: {
  path: string
  version: Version
  current: string | null
  state: string
  printable: boolean
  locate: (s: Selection | undefined) => void
}) {
  const [params, setParams] = useSearchParams()
  const open = params.has('report')
  const selection = params.get('report')
  const index = useQuery<Snapshot[]>({
    queryKey: ['reports', version.id, current],
    queryFn: ({ signal }) => authorizedGet(path + '/reports', signal),
    enabled: open,
    retry: false,
    networkMode: 'always',
  })
  const chosen = selection
    ? index.data?.find((s) => s.id === selection)
    : (index.data?.find((s) => s.id === current) ?? index.data?.[0])
  const report = useQuery<Saved>({
    queryKey: ['snapshot', version.id, chosen?.id],
    queryFn: ({ signal }) =>
      authorizedGet(path + '/validation/' + chosen?.id, signal),
    enabled: open && !!chosen,
    retry: false,
    networkMode: 'always',
  })
  return (
    <section
      aria-label="Saved checks"
      className="art-panel space-y-3 p-4 text-xs leading-5 [overflow-wrap:anywhere]"
    >
      <button
        className="flex w-full cursor-pointer items-center gap-2 text-left text-base font-semibold"
        aria-expanded={open}
        onClick={() =>
          setParams(
            open
              ? { version: version.id }
              : { version: version.id, report: current ?? '' },
            { replace: true },
          )
        }
      >
        <Files size={18} />
        {open ? 'Close reports' : 'Check reports & CSV'}
      </button>
      {open && (
        <>
          <p>
            <strong>
              {version.original_filename} · v{version.version_number}
            </strong>
            <br />
            Artwork {version.artwork_id}
          </p>
          <p>
            Version review · {state} ·{' '}
            {printable ? 'Ready to print' : 'Print not authorized'}
          </p>
          {index.isError ? (
            <p role="alert">
              Reports unavailable.{' '}
              <button
                className="underline"
                onClick={() => void index.refetch()}
              >
                Retry reports
              </button>
            </p>
          ) : index.isPending ? (
            <p role="status">Loading reports…</p>
          ) : !chosen ? (
            <p>
              {selection
                ? 'Selected check unavailable for this version. Close reports and reopen to view available checks.'
                : 'No saved checks for this version.'}
            </p>
          ) : (
            <>
              <label className="block font-semibold">
                Saved report
                <select
                  className="mt-1 block w-full rounded-md border border-[#cdd9d2] p-2"
                  value={chosen.id}
                  onChange={(e) => {
                    locate(undefined)
                    setParams(
                      { version: version.id, report: e.target.value },
                      { replace: true },
                    )
                  }}
                >
                  {index.data.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.id === current ? 'Current check' : 'Historical'} ·{' '}
                      {s.engine} · {new Date(s.created_at).toLocaleString()} ·{' '}
                      {s.id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                Report {chosen.id}
                <br />
                Extraction · {chosen.extraction_status} ·{' '}
                {chosen.id === current
                  ? 'Current check for this version'
                  : 'Historical check'}
              </p>
              {report.isError ? (
                <p role="alert">
                  Check unavailable.{' '}
                  <button
                    className="underline"
                    onClick={() => void report.refetch()}
                  >
                    Retry check
                  </button>
                </p>
              ) : report.isPending ? (
                <p role="status">Loading check…</p>
              ) : report.data.id !== chosen.id ||
                report.data.version_id !== version.id ? (
                <p role="alert">Report does not match this version.</p>
              ) : (
                <>
                  {chosen.extraction_status === 'success' ? (
                    <DownloadCheck
                      key={chosen.id}
                      id={chosen.id}
                      path={path}
                      version={version}
                    />
                  ) : (
                    <p>Incomplete evidence. CSV unavailable.</p>
                  )}
                  <Results
                    saved={report.data}
                    show={(field, raw, boxes) => {
                      locate({
                        version: version.id,
                        item: {
                          field,
                          raw,
                          evidence: boxes.map((box) => ({ box })),
                        },
                      })
                      document
                        .getElementById('source-image')
                        ?.scrollIntoView({ block: 'center' })
                    }}
                  />
                </>
              )}
            </>
          )}
        </>
      )}
    </section>
  )
}
