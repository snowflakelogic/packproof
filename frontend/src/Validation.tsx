import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ClipboardCheck, ScanLine } from 'lucide-react'
import { libraryUrl, type Version } from './artwork'
import type { Selection } from './Extraction'
import { authorizedGet, authorizedRequest } from './session'

type Box = Selection['item']['evidence'][number]['box']

interface Finding {
  rule: string
  code: string
  field: string
  level: 'issue' | 'review'
  observed: string
  expected: string
  detail: string
  boxes: Box[]
}

interface Report {
  engine: string
  outcome: 'issues' | 'review' | 'no_findings'
  match: {
    selected_code: string
    matched_code: string | null
    state: 'matched' | 'selection_conflict' | 'ambiguous' | 'unresolved'
    candidates: {
      code: string
      name: string
      title_similarity: number
      supports: string[]
      observed_title: string
    }[]
  }
  findings: Finding[]
  uncertain_fields: string[]
  measurements: {
    field: string
    glyph_px: number
    ingredient_px: number
    box: Box
  }[]
}
export interface Saved {
  id: string
  report: Report
  run_id: string
  version_id: string
  created_at: string
}

function label(value: string) {
  return value
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\bmrp\b/g, 'MRP')
}

export function Results({
  saved,
  show,
}: {
  saved: Saved
  show: (field: string, text: string, boxes: Box[]) => void
}) {
  const { match, findings, uncertain_fields, measurements, engine, outcome } =
    saved.report
  const count = findings.filter((f) => f.level === 'issue').length
  return (
    <>
      <div role="status" className="rounded-lg bg-[#eef5f0] p-3 text-sm">
        <p className="font-semibold">
          {count
            ? count + (count === 1 ? ' issue' : ' issues')
            : 'No confirmed issues'}
        </p>
        <p className="mt-1 text-xs">
          {outcome === 'no_findings'
            ? 'Human approval still required.'
            : 'Review the evidence before approval.'}
        </p>
      </div>
      <details
        className="rounded-lg border border-[#d8dfd9] p-3"
        open={match.state !== 'matched'}
      >
        <summary className="cursor-pointer text-sm font-semibold">
          {match.state === 'matched'
            ? 'Product match · ' + match.matched_code
            : 'Check product · ' + label(match.state)}
        </summary>
        <p className="my-2">
          Linked {match.selected_code} · Evidence{' '}
          {match.matched_code ?? 'inconclusive'}
        </p>
        <ol className="space-y-2">
          {match.candidates.map((c) => (
            <li key={c.code}>
              <strong>
                {c.code} · {c.name}
              </strong>
              <p>
                Title similarity {c.title_similarity}%
                {c.observed_title && ' · “' + c.observed_title + '”'}
              </p>
              {c.supports.length > 0 && (
                <p>Also matches {c.supports.map(label).join(', ')}</p>
              )}
            </li>
          ))}
        </ol>
      </details>
      {findings.map((f, i) => (
        <article
          key={i}
          className={
            'space-y-2 rounded-lg border p-3 ' +
            (f.level === 'issue'
              ? 'border-rose-200 bg-rose-50 text-rose-950'
              : 'border-amber-200 bg-amber-50 text-amber-950')
          }
        >
          <h4 className="font-semibold">
            Rule {f.rule} · {f.level === 'issue' ? 'Issue' : 'Manual review'}
          </h4>
          <p className="text-sm font-semibold first-letter:uppercase">
            {label(f.code)}
          </p>
          <p>
            <strong>Observed</strong> {f.observed}
          </p>
          <p>
            <strong>Expected</strong> {f.expected}
          </p>
          <p>{f.detail}</p>
          {f.boxes.length ? (
            <button
              type="button"
              aria-label={'Locate rule ' + f.rule + ' ' + label(f.code)}
              className="inline-flex cursor-pointer items-center gap-1 font-semibold underline underline-offset-2"
              onClick={() =>
                show(
                  'Rule ' + f.rule + ' · ' + label(f.field),
                  f.observed,
                  f.boxes,
                )
              }
            >
              <ScanLine size={15} /> Show on artwork
            </button>
          ) : (
            <p>No reliable location</p>
          )}
        </article>
      ))}
      {uncertain_fields.length > 0 && (
        <p className="rounded-lg bg-amber-50 p-3 text-amber-950">
          <strong className="block">Verify uncertain readings</strong>
          {uncertain_fields.map(label).join(', ')}
        </p>
      )}
      {measurements.length > 0 && (
        <details>
          <summary className="cursor-pointer font-semibold">
            Text size evidence
          </summary>
          <p className="my-2">
            Digit height compared with ingredient capitals in original image
            pixels.
          </p>
          {measurements.map((m, i) => (
            <button
              type="button"
              key={i}
              className="block cursor-pointer py-1 text-left underline underline-offset-2"
              onClick={() =>
                show(
                  label(m.field),
                  m.glyph_px + ' px vs ' + m.ingredient_px + ' px',
                  [m.box],
                )
              }
            >
              {label(m.field)} · {m.glyph_px} vs {m.ingredient_px} px
            </button>
          ))}
        </details>
      )}
      <p className="text-[#526961]">
        {engine} · {new Date(saved.created_at).toLocaleString()}
      </p>
    </>
  )
}

export function Validation({
  version,
  runId,
  partial,
  locate,
}: {
  version: Version
  runId: string
  partial: boolean
  locate: (selection: Selection) => void
}) {
  const cache = useQueryClient()
  const key = ['validation', version.id, runId]
  const url =
    libraryUrl +
    '/' +
    version.artwork_id +
    '/versions/' +
    version.id +
    '/validation'
  const query = useQuery<Saved | null>({
    queryKey: key,
    queryFn: ({ signal }) => authorizedGet(url + '?run_id=' + runId, signal),
    retry: false,
    networkMode: 'always',
  })
  const start = useMutation<Saved>({
    mutationFn: () =>
      authorizedRequest(url, new AbortController().signal, { run_id: runId }),
    retry: false,
    networkMode: 'always',
    onSuccess: (data) => {
      cache.setQueryData(key, data)
      void cache.invalidateQueries({ queryKey: ['dashboard'] })
      void cache.invalidateQueries({ queryKey: ['reports', version.id] })
      void cache.invalidateQueries({ queryKey: ['workflow', version.id] })
    },
  })
  return (
    <section
      aria-label="Packaging checks"
      className="mt-4 space-y-3 border-y border-[#d8dfd9] py-4 text-xs leading-5 [overflow-wrap:anywhere]"
    >
      <h3 className="flex items-center gap-2 text-base font-semibold">
        <ClipboardCheck size={18} />
        Packaging checks
      </h3>
      {partial && <p>Partial evidence. All findings require manual review.</p>}
      {query.isPending ? (
        <p role="status">Looking for saved checks…</p>
      ) : query.isError ? (
        <p role="alert">
          Checks unavailable.{' '}
          <button
            type="button"
            className="underline"
            onClick={() => void query.refetch()}
          >
            Retry checks
          </button>
        </p>
      ) : query.data ? (
        <Results
          saved={query.data}
          show={(field, raw, boxes) =>
            locate({
              version: version.id,
              item: { field, raw, evidence: boxes.map((box) => ({ box })) },
            })
          }
        />
      ) : (
        <>
          <p>
            Compare the saved readings with the product master and packaging
            rules.
          </p>
          <button
            type="button"
            disabled={start.isPending}
            className="art-primary w-full"
            onClick={() => start.mutate()}
          >
            {start.isPending ? 'Checking…' : 'Run packaging checks'}
          </button>
          {start.isError && (
            <p role="alert">Could not run checks. Try again.</p>
          )}
        </>
      )}
    </section>
  )
}
