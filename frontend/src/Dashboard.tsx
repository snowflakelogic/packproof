import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowUpRight, RefreshCw, Clock3, ChartColumn } from 'lucide-react'
import { Link } from 'react-router'
import { baseUrl } from './api'
import { authorizedGet } from './session'
import { duration, stageName } from './Review'

interface Item {
  artwork_id: string
  version_id: string
  filename: string
  product_code: string
  product_name: string
  version_number: number
  state: string
  responsible: string | null
  mine: boolean
  printable_version_id: string | null
  pending_ms: number | null
  total_ms: number | null
  activity: string
  checked: boolean
  manual: number | null
  confirmed: number | null
  extraction: string | null
}
interface Stage {
  role: string
  pending: number
  longest_pending_ms: number | null
  completed: number
  rejected: number
  average_ms: number | null
  longest_completed_ms: number | null
}
interface Summary {
  as_of: string
  artworks: number
  versions: number
  pending: number
  returned: number
  printable: number
  awaiting_checks: number
  with_issues: number
  with_manual: number
  no_confirmed: number
  by_type: Record<string, number>
  by_category: Record<string, number>
  items: Item[]
  stages: Stage[]
}

const categories: Record<string, string> = {
  '1': 'Mandatory declarations',
  '2': 'Text size and spelling',
  '3': 'Product claims',
}
const time = (ms: number | null) => (ms === null ? '—' : duration(ms))

function Breakdown({
  counts,
  labels,
}: {
  counts: Record<string, number>
  labels?: Record<string, string>
}) {
  const max = Math.max(1, ...Object.values(counts))
  return (
    <ul className="mt-3 space-y-3 text-sm">
      {Object.entries(counts)
        .sort((a, b) => b[1] - a[1])
        .map(([key, n]) => (
          <li key={key}>
            <div className="flex justify-between gap-3">
              <span className="first-letter:uppercase">
                {labels?.[key] ?? key.toLowerCase().replaceAll('_', ' ')}
              </span>
              <strong>{n}</strong>
            </div>
            <div aria-hidden className="mt-1 h-1.5 rounded-full bg-stone-100">
              <div
                className="h-full rounded-full bg-[#357860]"
                style={{ width: (n / max) * 100 + '%' }}
              />
            </div>
          </li>
        ))}
    </ul>
  )
}

function Workload({ stages }: { stages: Stage[] }) {
  return (
    <section className="art-panel p-5">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Clock3 size={19} /> Review workload
      </h2>
      <p className="my-2 text-sm text-[#526961]">
        Pending counts use current versions. Decisions include approvals and
        rejections across all versions. A dash means no recorded duration.
      </p>
      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {stages.map((s) => (
          <section
            key={s.role}
            className="border-l-2 border-emerald-200 pl-3 text-sm"
          >
            <h3 className="font-semibold">{stageName(s.role)}</h3>
            <dl className="mt-2 space-y-1 tabular-nums">
              {Object.entries({
                Pending: s.pending,
                'Oldest wait': time(s.longest_pending_ms),
                Decisions: s.completed,
                Rejected: s.rejected,
                'Mean time': time(s.average_ms),
                'Longest time': time(s.longest_completed_ms),
              }).map(([title, value]) => (
                <div
                  key={title}
                  className="flex flex-wrap justify-between gap-1"
                >
                  <dt className="text-[#526961]">{title}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
    </section>
  )
}

function QueueItem({ item: i }: { item: Item }) {
  const status =
    i.printable_version_id === i.version_id
      ? 'Ready to print'
      : i.state === 'ready'
        ? 'Print on hold'
        : i.pending_ms !== null
          ? 'Awaiting ' + stageName(i.state)
          : stageName(i.state)
  return (
    <li>
      <Link
        to={'/artworks/' + i.artwork_id}
        className="grid items-center gap-3 rounded-lg p-3 text-sm hover:bg-[#f2f7f4] md:grid-cols-[1.35fr_1fr_1fr_auto]"
      >
        <div>
          <p className="font-semibold">{i.product_name}</p>
          <p className="text-[#526961]">
            {i.product_code} · {i.filename} · v{i.version_number}
          </p>
          <time className="text-xs text-[#526961]" dateTime={i.activity}>
            Updated {new Date(i.activity).toLocaleString()}
          </time>
        </div>
        <div>
          <strong>{status}</strong>
          {i.pending_ms !== null && <p>Waiting {time(i.pending_ms)}</p>}
          <p className="text-xs">Total review {time(i.total_ms)}</p>
        </div>
        <div>
          {i.checked ? (
            <>
              <p className={i.confirmed ? 'font-semibold text-rose-800' : ''}>
                {i.confirmed} confirmed
              </p>
              <p className={i.manual ? 'text-amber-900' : ''}>
                {i.manual} manual
              </p>
            </>
          ) : (
            <p>
              Awaiting checks ·{' '}
              {i.extraction === 'success'
                ? 'validation needed'
                : (i.extraction ?? 'no extraction')}
            </p>
          )}
        </div>
        <span className="flex items-center gap-1 font-semibold">
          Open <ArrowUpRight size={16} />
        </span>
      </Link>
    </li>
  )
}

export function Dashboard({ designer }: { designer: boolean }) {
  const [filter, setFilter] = useState('all')
  const query = useQuery<Summary>({
    queryKey: ['dashboard'],
    queryFn: ({ signal }) => authorizedGet(baseUrl + '/v1/dashboard', signal),
    retry: false,
    networkMode: 'always',
    refetchOnMount: 'always',
    refetchInterval: (q) =>
      q.state.data?.items.some((i) => i.extraction === 'running')
        ? 5000
        : 60000,
  })
  const refresh = () => void query.refetch()
  if (query.isPending) return <p role="status">Loading dashboard…</p>
  if (query.isError)
    return (
      <div role="alert">
        Dashboard unavailable.{' '}
        <button className="underline" onClick={refresh}>
          Retry dashboard
        </button>
      </div>
    )
  const d = query.data
  const queues: [string, string, number, (i: Item) => boolean][] = [
    ['all', 'All artworks', d.artworks, () => true],
    ['pending', 'Awaiting review', d.pending, (i) => i.pending_ms !== null],
    [
      'returned',
      'Returned to design',
      d.returned,
      (i) => i.state === 'rejected',
    ],
    [
      'ready',
      'Ready to print',
      d.printable,
      (i) => i.printable_version_id === i.version_id,
    ],
    ['checks', 'Awaiting checks', d.awaiting_checks, (i) => !i.checked],
    ['issues', 'Confirmed issues', d.with_issues, (i) => !!i.confirmed],
    ['manual', 'Manual review', d.with_manual, (i) => !!i.manual],
    ['clear', 'No confirmed issues', d.no_confirmed, (i) => i.confirmed === 0],
  ]
  if (!designer)
    queues.push([
      'mine',
      'Awaiting my review',
      d.items.filter((i) => i.mine).length,
      (i) => i.mine,
    ])
  for (const stage of d.stages)
    queues.push([
      stage.role,
      stageName(stage.role),
      stage.pending,
      (i) => i.state === stage.role,
    ])
  const rows = d.items.filter(
    (queues.find(([key]) => key === filter) ?? queues[0])[3],
  )
  return (
    <div className="space-y-6 [overflow-wrap:anywhere]">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">
            Operations dashboard
          </h1>
          <p className="mt-2 text-sm text-[#526961]">
            {d.versions} total versions · Updated{' '}
            {new Date(d.as_of).toLocaleString()}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <button
            className="inline-flex cursor-pointer items-center gap-2 text-sm"
            disabled={query.isFetching}
            onClick={refresh}
          >
            <RefreshCw size={15} />
            {query.isFetching ? 'Refreshing…' : 'Refresh'}
          </button>
          <button
            className="art-primary"
            onClick={() => setFilter(designer ? 'returned' : 'mine')}
          >
            {designer ? 'Returned to me' : 'Awaiting my review'} ·{' '}
            {designer ? d.returned : d.items.filter((i) => i.mine).length}
          </button>
        </div>
      </header>
      <section aria-label="Current artwork counts">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {queues.slice(0, 8).map(([key, title, value]) => (
            <button
              key={key}
              aria-pressed={filter === key}
              onClick={() => setFilter(key)}
              className="cursor-pointer rounded-xl border border-[#d8dfd9] bg-white p-4 text-left hover:border-emerald-700 aria-pressed:border-[#153e36] aria-pressed:bg-[#153e36] aria-pressed:text-white"
            >
              <span className="block text-sm">{title}</span>
              <strong className="mt-2 block text-3xl tabular-nums">
                {value}
              </strong>
            </button>
          ))}
        </div>
        <p className="mt-3 text-sm text-[#526961]">
          Latest version per artwork. Counts can overlap. A check with no
          confirmed issues can still require manual review. Only the approval
          workflow authorizes printing.
        </p>
      </section>
      <section className="art-panel p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold" aria-live="polite">
            Work queue · {rows.length}
          </h2>
          <select
            className="max-w-full rounded-lg border border-[#cdd9d2] p-2 text-sm"
            aria-label="Filter work queue"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            {queues.map(([key, title, value]) => (
              <option key={key} value={key}>
                {title} ({value})
              </option>
            ))}
          </select>
        </div>
        {rows.length ? (
          <ul className="divide-y divide-[#d8dfd9]">
            {rows.map((i) => (
              <QueueItem key={i.version_id} item={i} />
            ))}
          </ul>
        ) : (
          <p className="p-4 text-center">
            {d.artworks ? 'No artworks in this queue.' : 'No artworks yet.'}{' '}
            <Link className="underline" to="/artworks">
              Artwork library
            </Link>
          </p>
        )}
      </section>
      <Workload stages={d.stages} />
      <section className="art-panel p-5">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <ChartColumn size={19} /> Confirmed defects
        </h2>
        {d.with_issues ? (
          <div className="mt-4 grid gap-6 md:grid-cols-2">
            <div>
              <h3 className="font-semibold">By rule category</h3>
              <Breakdown counts={d.by_category} labels={categories} />
            </div>
            <div>
              <h3 className="font-semibold">By error type</h3>
              <Breakdown counts={d.by_type} />
            </div>
          </div>
        ) : (
          <p className="mt-2 text-sm">
            {d.no_confirmed
              ? 'No confirmed defects in current checks.'
              : 'No completed current checks.'}
          </p>
        )}
      </section>
    </div>
  )
}
