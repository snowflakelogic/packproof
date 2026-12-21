import { useState, useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LoaderCircle, ScanText, ScanLine } from 'lucide-react'
import { libraryUrl, type Version } from './artwork'
import { authorizedGet, authorizedRequest } from './session'
import { Validation } from './Validation'

interface Run {
  id: string
  version_id: string
  status: 'running' | 'failed' | 'partial' | 'success'
  error: string | null
  model: string
  duration_ms: number | null
}

interface Reading {
  field: string
  raw: string | null
  normalized: string | null
  source: string
  status: 'missing' | 'unreadable' | 'ambiguous' | 'extracted' | 'conflicting'
  evidence: {
    text: string
    confidence: number | null
    box: { x: number; y: number; w: number; h: number }
  }[]
  reason: string | null
  alternatives: string[]
}

interface Payload {
  run: Run
  result: {
    fields: Reading[]
    ocr: { raw_text: string; preprocessing: string; engine: string }
    transcript: object | null
  }
}

export interface Selection {
  version: string
  item: Pick<Reading, 'field' | 'raw'> & {
    evidence: { box: Reading['evidence'][number]['box'] }[]
  }
  related?: Reading['evidence']
}

// Prefer matches surrounded by distinct ingredient names over isolated repeats.
function ingredientMatches(item: Reading, fields: Reading[]) {
  if (item.field !== 'ingredients' || item.evidence.length < 2) return
  const others = fields.filter(
    (row) => row.field === 'ingredients' && row !== item,
  )
  const scores = item.evidence.map(
    ({ box }) =>
      others.filter((row) =>
        row.evidence.some(
          ({ box: other }) =>
            Math.abs(other.y - box.y) < 2.5 * Math.max(other.h, box.h) &&
            Math.abs(other.x - box.x) < 0.45,
        ),
      ).length,
  )
  const best = Math.max(...scores)
  if (best < 2 || scores.every((n) => n === best)) return
  return item.evidence.filter((_, i) => scores[i] > 0 && scores[i] >= best / 2)
}

export function Highlights({ selection }: { selection: Selection }) {
  return (
    <div className="pointer-events-none absolute inset-0" aria-hidden="true">
      {(selection.related ?? selection.item.evidence).map(({ box }, i) => (
        <div
          key={i}
          data-testid="ocr-highlight"
          className="absolute bg-amber-300/35 outline-2 outline-amber-700"
          style={{
            left: box.x * 100 + '%',
            top: box.y * 100 + '%',
            width: box.w * 100 + '%',
            height: box.h * 100 + '%',
          }}
        />
      ))}
    </div>
  )
}

const groups = [
  [
    'Product',
    ['product_name', 'variant', 'net_quantity', 'mrp', 'tax_declaration'],
  ],
  ['Batch and dates', ['batch_number', 'manufacturing_date', 'expiry']],
  [
    'Manufacturer and care',
    [
      'manufacturer_name',
      'manufacturer_address',
      'pin_code',
      'manufacturing_licence',
      'customer_care',
    ],
  ],
  ['Ingredients', ['ingredients']],
  ['Marketing claims', ['claims']],
  ['Instructions and headings', ['directions', 'cautions', 'headings']],
] as const

const errors: Record<string, string> = {
  quota: 'Gemini quota reached. Wait for quota to reset before retrying.',
  credentials: 'Gemini is not configured. Contact the administrator.',
  credentials_or_model: 'Check the server model and API configuration.',
  provider_schema: 'The model rejected the transcription format.',
  invalid_response: 'Gemini returned an unreadable response.',
  interrupted: 'Processing was interrupted.',
  busy: 'Another image is processing. Try again shortly.',
  ocr: 'Local image recognition failed.',
  empty_ocr: 'No readable OCR text. Locations are unavailable.',
  integrity: 'Image integrity check failed. Contact the administrator.',
  storage: 'The private image could not be retrieved.',
}

function Inspector({
  payload,
  selected,
  choose,
}: {
  payload: Payload
  selected?: Selection
  choose: (item: Reading) => void
}) {
  const { ocr, fields } = payload.result
  return (
    <div className="mt-4">
      <p className="mb-3 text-xs leading-5 text-[#526961]">
        Select a reading to locate OCR matches. Repeated words may appear in
        several places. Missing means no value was reported.
      </p>
      <div className="divide-y divide-[#d8dfd9]">
        {groups.map(([label, names]) => {
          const rows = fields.filter((row) =>
            names.some((n) => n === row.field),
          )
          if (!rows.length) return null
          return (
            <details key={label} open={label === 'Product'} className="py-3">
              <summary className="cursor-pointer text-sm font-semibold">
                {label} · {rows.length}
              </summary>
              <ol className="mt-2 space-y-1">
                {rows.map((row, index) => {
                  const active = selected?.item === row
                  return (
                    <li key={index}>
                      <button
                        type="button"
                        aria-pressed={active}
                        onClick={() => choose(row)}
                        className="block w-full cursor-pointer rounded-lg border border-transparent bg-[#f5f8f5] p-3 text-left text-sm hover:border-[#b9d3c5] aria-pressed:border-amber-500 aria-pressed:bg-amber-50"
                      >
                        <span className="flex flex-wrap items-center justify-between gap-1 text-xs font-semibold">
                          <span className="capitalize">
                            {row.field === 'mrp'
                              ? 'MRP'
                              : row.field.replaceAll('_', ' ')}
                            {rows.length > 1 && names.length === 1
                              ? ' ' + (index + 1)
                              : ''}
                          </span>
                          <span
                            className={
                              row.status === 'extracted'
                                ? 'text-emerald-800'
                                : row.status === 'missing' ||
                                    row.status === 'conflicting'
                                  ? 'text-rose-800'
                                  : 'text-amber-800'
                            }
                          >
                            {row.status}
                          </span>
                        </span>
                        {row.raw && (
                          <span className="mt-1 block break-words">
                            {row.raw}
                          </span>
                        )}
                        {row.normalized && row.raw !== row.normalized && (
                          <span className="mt-1 block text-xs break-words text-[#526961]">
                            Normalized · {row.normalized}
                          </span>
                        )}
                        <span className="mt-2 flex items-center gap-1 text-xs text-[#526961]">
                          {row.evidence.length > 0 && <ScanLine size={14} />}
                          {row.source === 'both'
                            ? 'Gemini + OCR'
                            : row.source === 'ocr'
                              ? 'OCR'
                              : row.source === 'gemini'
                                ? 'Gemini'
                                : 'No reading'}{' '}
                          ·{' '}
                          {row.evidence.length
                            ? row.evidence.length + ' matches'
                            : 'No location'}
                        </span>
                        {row.reason && (
                          <span className="mt-1 block text-xs">
                            {row.reason}
                          </span>
                        )}
                      </button>
                      {active && (
                        <div className="space-y-1 px-3 py-2 text-xs break-words text-[#526961]">
                          {row.evidence.map((ev, i) => (
                            <p key={i}>
                              OCR · {ev.text}{' '}
                              {ev.confidence !== null &&
                                '(' + ev.confidence + '/100)'}
                            </p>
                          ))}
                          {row.alternatives.length > 0 && (
                            <p>
                              OCR candidates · {row.alternatives.join(' · ')}
                            </p>
                          )}
                        </div>
                      )}
                    </li>
                  )
                })}
              </ol>
            </details>
          )
        })}
        <details className="pt-3">
          <summary className="cursor-pointer text-sm font-semibold">
            Raw OCR text
          </summary>
          <p className="my-3 text-xs text-[#526961]">
            Tesseract {ocr.engine} · {ocr.preprocessing}
          </p>
          <pre className="max-h-80 overflow-auto rounded-md bg-[#f5f8f5] p-3 text-xs break-words whitespace-pre-wrap">
            {ocr.raw_text || 'No recognized text'}
          </pre>
        </details>
      </div>
    </div>
  )
}

export function Extraction({
  version,
  canAnalyze,
  selected,
  onSelect,
}: {
  version: Version
  canAnalyze: boolean
  selected?: Selection
  onSelect: (selection?: Selection) => void
}) {
  const [confirmed, setConfirmed] = useState(false)
  function locate(selection: Selection) {
    onSelect(selection)
    if (window.matchMedia('(max-width: 1023px)').matches)
      document
        .getElementById('source-image')
        ?.scrollIntoView({ block: 'center' })
  }
  const cache = useQueryClient()
  const url =
    libraryUrl +
    '/' +
    version.artwork_id +
    '/versions/' +
    version.id +
    '/extraction'
  const key = ['extraction', version.id]
  const state = useQuery<Run | null>({
    queryKey: key,
    queryFn: ({ signal }) => authorizedGet(url, signal),
    retry: false,
    networkMode: 'always',
    refetchInterval: (q) => (q.state.data?.status === 'running' ? 2000 : false),
  })
  const run = state.data
  useEffect(() => {
    if (run?.id) void cache.invalidateQueries({ queryKey: ['dashboard'] })
  }, [cache, run?.id, run?.status])
  const retry = run?.status === 'failed' || run?.status === 'partial'
  const hasResult = run?.status === 'success' || run?.status === 'partial'
  const payload = useQuery<Payload>({
    queryKey: [...key, run?.id],
    enabled: hasResult,
    retry: false,
    queryFn: ({ signal }) =>
      authorizedGet(url + '/result?run_id=' + run?.id, signal),
  })
  const start = useMutation<Run>({
    retry: false,
    networkMode: 'always',
    mutationFn: () =>
      authorizedRequest(
        url + (retry ? '/retry' : ''),
        new AbortController().signal,
        { confirm_fictional: confirmed, ...(retry ? { run_id: run?.id } : {}) },
      ),
    onSuccess: (value) => {
      onSelect(undefined)
      setConfirmed(false)
      cache.setQueryData(key, value)
      void cache.invalidateQueries({ queryKey: ['workflow', version.id] })
    },
    onError: () => void state.refetch(),
  })
  return (
    <section className="art-panel p-4" aria-label="Extraction">
      <h2 className="mb-3 flex items-center gap-2 font-semibold">
        <ScanText size={18} />
        Artwork extraction
      </h2>
      {state.isPending ? (
        <p role="status" className="text-sm">
          Checking status…
        </p>
      ) : state.isError ? (
        <p role="alert" className="text-sm">
          Status unavailable.{' '}
          <button className="underline" onClick={() => void state.refetch()}>
            Retry status
          </button>
        </p>
      ) : (
        <>
          <p className="text-sm font-medium" role="status">
            {!run ? (
              'No analysis yet'
            ) : run.status === 'running' ? (
              <span className="flex items-center gap-2">
                <LoaderCircle size={16} className="motion-safe:animate-spin" />
                Processing version {version.version_number}…
              </span>
            ) : run.status === 'success' ? (
              'Extraction complete'
            ) : run.status === 'partial' ? (
              'Partial extraction'
            ) : (
              'Extraction failed'
            )}
          </p>
          {run?.error && (
            <p role="alert" className="mt-2 text-sm text-amber-900">
              {errors[run.error] ?? 'Processing unavailable. Try again later.'}
            </p>
          )}
          {canAnalyze && (!run || retry) && (
            <div className="mt-4 space-y-3">
              <label className="flex items-start gap-2 text-xs leading-5">
                <input
                  className="mt-1"
                  type="checkbox"
                  checked={confirmed}
                  onChange={(e) => setConfirmed(e.target.checked)}
                />
                I confirm this is fictional challenge artwork for analysis with
                Gemini.
              </label>
              <button
                type="button"
                className="art-primary w-full"
                disabled={!confirmed || start.isPending}
                onClick={() => start.mutate()}
              >
                {start.isPending
                  ? 'Starting…'
                  : retry
                    ? 'Retry analysis'
                    : 'Analyze artwork'}
              </button>
              {start.isError && (
                <p role="alert" className="text-sm text-amber-900">
                  Could not start analysis. Check the current status before
                  retrying.
                </p>
              )}
            </div>
          )}
          {hasResult &&
            run &&
            (payload.isError ? (
              <p role="alert" className="mt-3 text-sm">
                Results unavailable.{' '}
                <button
                  className="underline"
                  onClick={() => void payload.refetch()}
                >
                  Retry results
                </button>
              </p>
            ) : payload.isPending ? (
              <p role="status">Loading readings…</p>
            ) : (
              <>
                <p className="mt-1 text-xs text-[#526961]">
                  {payload.data.result.transcript ? run.model : 'OCR only'} ·{' '}
                  {((run.duration_ms ?? 0) / 1000).toFixed(1)} s
                </p>
                <Validation
                  key={run.id}
                  version={version}
                  runId={run.id}
                  partial={run.status === 'partial'}
                  locate={locate}
                />
                <h3 className="mt-5 font-semibold">Extracted text</h3>
                <Inspector
                  payload={payload.data}
                  selected={selected}
                  choose={(item) => {
                    locate({
                      version: version.id,
                      item,
                      related: ingredientMatches(
                        item,
                        payload.data.result.fields,
                      ),
                    })
                  }}
                />
              </>
            ))}
        </>
      )}
    </section>
  )
}
