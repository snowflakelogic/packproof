import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, X, ClipboardList, RefreshCw } from 'lucide-react'
import { libraryUrl, type Version } from './artwork'
import { AccessError, authorizedGet, authorizedRequest } from './session'
import { Results, type Saved } from './Validation'
import { Reports } from './Reports'
import type { Selection } from './Extraction'

interface Event {
  id: string
  prior: string | null
  resulting: string
  action: string
  actor_role: string | null
  actor_name: string | null
  comment: string
  acknowledged: boolean
  occurred_at: string
  duration_ms: number | null
  report_id: string | null
}

interface Workflow {
  cursor: string
  stages: string[]
  responsible: string | null
  state: string
  events: Event[]
  total_ms: number | null
  elapsed_ms: number | null
  pending_since: string | null
  printable_version_id: string | null
  can_reject: boolean
  can_approve: boolean
  report_id: string | null
  needs_note: boolean
  block: string | null
}

type Locate = (selection: Selection) => void

export function stageName(key: string) {
  if (key === 'ready') return 'Final approval recorded'
  if (key === 'rejected') return 'Returned to design'
  return key[0].toUpperCase() + key.slice(1).replaceAll('_', ' ')
}
export function duration(ms: number) {
  const seconds = Math.floor(ms / 1000)
  if (seconds < 1) return '<1s'
  if (seconds < 60) return seconds + 's'
  if (seconds < 3600)
    return Math.floor(seconds / 60) + 'm ' + (seconds % 60) + 's'
  return (
    Math.floor(seconds / 3600) + 'h ' + Math.floor((seconds % 3600) / 60) + 'm'
  )
}
function date(value: string) {
  return new Date(value).toLocaleString()
}

function Snapshot({
  id,
  current = false,
  path,
  version,
  locate,
}: {
  id: string
  current?: boolean
  path: string
  version: string
  locate: Locate
}) {
  const [open, setOpen] = useState(false)
  const snapshot = useQuery<Saved>({
    queryKey: ['snapshot', version, id],
    enabled: open,
    queryFn: ({ signal }) => authorizedGet(path + '/validation/' + id, signal),
    retry: false,
  })
  return (
    <div className="mt-1 space-y-2">
      <button
        type="button"
        className="cursor-pointer font-semibold underline"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open
          ? 'Hide report'
          : current
            ? 'Inspect report for this decision'
            : 'View decision report'}
      </button>
      {open &&
        (snapshot.isError ? (
          <button type="button" onClick={() => void snapshot.refetch()}>
            Report unavailable. Retry
          </button>
        ) : snapshot.isPending ? (
          <p>Loading report…</p>
        ) : (
          <Results
            saved={snapshot.data}
            show={(field, raw, boxes) => {
              locate({
                version,
                item: { field, raw, evidence: boxes.map((box) => ({ box })) },
              })
              document
                .getElementById('source-image')
                ?.scrollIntoView({ block: 'center' })
            }}
          />
        ))}
    </div>
  )
}

function Decision({
  view,
  send,
  busy,
  number,
}: {
  view: Workflow
  send: (action: string, comment: string, ack: boolean) => void
  busy: boolean
  number: number
}) {
  const [action, setAction] = useState('')
  const [comment, setComment] = useState('')
  const [ack, setAck] = useState(false)
  const rejecting = action === 'reject'
  const note = rejecting || view.needs_note
  if (!view.can_reject && !view.can_approve) return null
  if (!action)
    return (
      <div className="flex flex-wrap gap-2">
        {view.can_approve && (
          <button
            type="button"
            className="art-primary grow"
            onClick={() => setAction('approve')}
          >
            {view.state === 'print_vendor'
              ? 'Confirm printable'
              : 'Approve stage'}
          </button>
        )}
        {view.can_reject && (
          <button
            type="button"
            className="cursor-pointer rounded-lg border border-rose-200 px-4 py-2 font-semibold text-rose-800"
            onClick={() => setAction('reject')}
          >
            Reject
          </button>
        )}
      </div>
    )
  return (
    <form
      className="space-y-3 rounded-lg bg-[#f4f7f4] p-3"
      onSubmit={(e) => {
        e.preventDefault()
        if (!busy) send(action, comment.trim(), !rejecting && ack)
      }}
    >
      <p className="font-semibold">
        {rejecting
          ? 'Return to design'
          : view.state === 'print_vendor'
            ? 'Authorize printing'
            : 'Approve this stage'}{' '}
        · v{number}
      </p>
      <p className="text-xs">
        Your name, role, time and decision will be recorded permanently.
      </p>
      {!rejecting && view.needs_note && (
        <label className="flex items-start gap-2 text-xs leading-5">
          <input
            className="mt-1"
            type="checkbox"
            required
            checked={ack}
            onChange={(e) => setAck(e.target.checked)}
          />
          I checked the findings against this version and documented my
          assessment.
        </label>
      )}
      <label className="block text-xs font-semibold">
        {rejecting
          ? 'Reason for rejection'
          : note
            ? 'Evidence review note'
            : 'Comment (optional)'}
        <textarea
          required={note}
          maxLength={1500}
          className="art-input mt-1 w-full font-normal"
          rows={3}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </label>
      <div className="flex flex-wrap gap-2">
        <button
          className="art-primary"
          type="submit"
          disabled={
            busy ||
            (note && !/[\p{L}\p{N}]/u.test(comment)) ||
            (!rejecting && view.needs_note && !ack)
          }
        >
          {busy
            ? 'Saving…'
            : rejecting
              ? 'Confirm rejection'
              : view.state === 'print_vendor'
                ? 'Authorize print'
                : 'Confirm approval'}
        </button>
        <button
          className="cursor-pointer underline"
          type="button"
          disabled={busy}
          onClick={() => {
            setAction('')
            setAck(false)
            setComment('')
          }}
        >
          Cancel
        </button>
      </div>
    </form>
  )
}

export function Review({
  version,
  locate,
}: {
  version: Version
  locate: (s: Selection | undefined) => void
}) {
  const cache = useQueryClient()
  const key = ['workflow', version.id]
  const path = libraryUrl + '/' + version.artwork_id + '/versions/' + version.id
  const url = path + '/workflow'
  const query = useQuery<Workflow>({
    queryKey: key,
    queryFn: ({ signal }) => authorizedGet(url, signal),
    retry: false,
    networkMode: 'always',
    refetchInterval: 30000,
  })
  const view = query.data
  function refresh() {
    for (const prefix of [
      ['artworks'],
      ['dashboard'],
      ['reports', version.id],
      ['validation', version.id],
      ['extraction', version.id],
    ]) {
      void cache.invalidateQueries({ queryKey: prefix })
    }
  }
  const submit = useMutation<
    Workflow,
    Error,
    { action: string; comment: string; ack: boolean; previous: Workflow }
  >({
    retry: false,
    networkMode: 'always',
    mutationFn: ({ action, comment, ack, previous }) =>
      authorizedRequest(url + '/' + action, new AbortController().signal, {
        cursor: previous.cursor,
        report_id: previous.report_id,
        comment,
        acknowledged: ack,
      }),
    onSuccess: async (data) => {
      await cache.cancelQueries({ queryKey: key })
      cache.setQueryData(key, data)
      void cache.invalidateQueries({ queryKey: ['dashboard'] })
      void cache.invalidateQueries({ queryKey: ['artworks'] })
    },
    onError: () => {
      refresh()
      void query.refetch()
    },
  })
  if (query.isError)
    return (
      <div className="art-panel p-4 text-sm">
        Review unavailable.{' '}
        <button className="underline" onClick={() => void query.refetch()}>
          Retry review
        </button>
      </div>
    )
  if (!view)
    return (
      <p role="status" className="art-panel p-4">
        Loading review…
      </p>
    )
  const ready = view.printable_version_id === version.id
  const closed = ['ready', 'superseded', 'rejected'].includes(view.state)
  return (
    <>
      <Reports
        path={path}
        version={version}
        current={view.report_id}
        state={stageName(view.state)}
        printable={ready}
        locate={locate}
      />
      <section
        aria-label="Human review"
        className="art-panel space-y-3 p-4 text-sm [overflow-wrap:anywhere]"
      >
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <ClipboardList size={18} />
            Human review
          </h2>
          <button
            aria-label="Refresh review"
            type="button"
            disabled={query.isFetching || submit.isPending}
            className="cursor-pointer p-1"
            onClick={() => {
              refresh()
              void query.refetch()
            }}
          >
            <RefreshCw size={15} />
          </button>
        </div>
        <div
          className={
            'rounded-lg p-3 ' +
            (ready
              ? 'bg-emerald-100'
              : view.state === 'rejected'
                ? 'bg-rose-50 text-rose-900'
                : 'bg-[#eef5f0]')
          }
        >
          <strong>
            {ready
              ? 'Ready to print · v' + version.version_number
              : !closed
                ? 'Awaiting ' + stageName(view.state)
                : stageName(view.state)}
          </strong>
          {view.state === 'ready' && !ready && (
            <p>Print on hold. {view.block}</p>
          )}
          {view.state === 'rejected' && (
            <p className="mt-1">{view.events.at(-1)?.comment}</p>
          )}
          {view.pending_since && (
            <p className="mt-1 text-xs">Since {date(view.pending_since)}</p>
          )}
          {view.total_ms !== null && (
            <p className="text-xs">Total review · {duration(view.total_ms)}</p>
          )}
        </div>
        <ol className="space-y-2">
          {view.stages.map((stage, i) => {
            const ev = view.events.find((e) => e.prior === stage)
            const pending = view.responsible === stage
            const done = ev?.action === 'approved',
              rejected = ev?.action === 'rejected'
            return (
              <li
                key={stage}
                className={
                  'flex items-center gap-2 ' + (pending ? 'font-semibold' : '')
                }
              >
                <span
                  className={
                    'grid size-6 shrink-0 place-items-center rounded-full text-xs ' +
                    (done || pending
                      ? 'bg-[#153e36] text-white'
                      : rejected
                        ? 'bg-rose-100 text-rose-900'
                        : 'bg-gray-100')
                  }
                >
                  {done ? (
                    <Check size={14} />
                  ) : rejected ? (
                    <X size={14} />
                  ) : (
                    i + 1
                  )}
                </span>
                {stageName(stage)}
                <span className="ml-auto text-xs">
                  {pending
                    ? 'Pending · ' + duration(view.elapsed_ms ?? 0)
                    : ev
                      ? stageName(ev.action)
                      : closed
                        ? '—'
                        : 'Waiting'}
                </span>
              </li>
            )
          })}
        </ol>
        {!closed && view.block && (
          <p className="rounded-lg bg-amber-50 p-2 text-xs text-amber-950">
            {view.block}
          </p>
        )}
        {view.can_reject && view.report_id && (
          <Snapshot
            key={view.report_id}
            current
            id={view.report_id}
            path={path}
            version={version.id}
            locate={locate}
          />
        )}
        {view.can_approve && view.needs_note && (
          <p className="text-xs">
            A review note is required. Design Lead sign-off can forward issues
            for brand review. Confirmed issues block all later approvals.
          </p>
        )}
        {submit.isError && (
          <p role="alert" className="text-rose-900">
            {submit.error instanceof AccessError && submit.error.status === 409
              ? 'Review changed. Check the latest version and report.'
              : 'Decision could not be confirmed. Check history before retrying.'}
          </p>
        )}
        {submit.isSuccess && <p role="status">Decision recorded.</p>}
        <Decision
          key={view.cursor + view.report_id}
          view={view}
          number={version.version_number}
          busy={submit.isPending}
          send={(action, comment, ack) =>
            submit.mutate({ action, comment, ack, previous: view })
          }
        />
        <details className="border-t border-[#d8dfd9] pt-3">
          <summary className="cursor-pointer font-semibold">
            Review history · {view.events.length}
          </summary>
          <ol className="mt-2 space-y-3 text-xs leading-5">
            {view.events.map((e) => (
              <li className="border-l-2 border-[#b9d3c5] pl-3" key={e.id}>
                <strong>
                  {stageName(e.action)} · {e.actor_name ?? 'System'}
                </strong>
                {e.actor_role && <p>{stageName(e.actor_role)}</p>}
                <p>
                  {date(e.occurred_at)}{' '}
                  {e.duration_ms !== null && ' · ' + duration(e.duration_ms)}
                </p>
                <p>
                  {e.prior && stageName(e.prior) + ' → '}
                  {stageName(e.resulting)}
                </p>
                {e.acknowledged && <p>Evidence reviewed</p>}
                {e.comment && (
                  <p className="whitespace-pre-wrap">{e.comment}</p>
                )}
                {e.report_id && (
                  <Snapshot
                    id={e.report_id}
                    path={path}
                    version={version.id}
                    locate={locate}
                  />
                )}
              </li>
            ))}
          </ol>
        </details>
      </section>
    </>
  )
}
