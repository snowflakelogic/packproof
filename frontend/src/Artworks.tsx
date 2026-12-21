import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  ChevronRight,
  FileImage,
  History,
  Images,
  Plus,
  Search,
  Upload,
} from 'lucide-react'
import { authorizedGet } from './session'
import { libraryUrl, formatSize, type Artwork, type Version } from './artwork'
import { BackLink, UploadForm } from './ArtworkUpload'
import { Extraction, Highlights, type Selection } from './Extraction'
import { Review, stageName } from './Review'

const date = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

function useArt<T>(path = '', preview = false) {
  return useQuery<T>({
    queryKey: ['artworks', path],
    queryFn: ({ signal }) => authorizedGet(libraryUrl + path, signal),
    networkMode: 'always',
    retry: false,
    ...(preview ? { gcTime: 0, refetchOnWindowFocus: false } : {}),
  })
}

function Notice({ retry, label }: { retry?: () => void; label: string }) {
  return (
    <div
      role={retry ? 'alert' : 'status'}
      className="art-panel flex flex-wrap items-center justify-center gap-4 p-8 text-center text-sm"
    >
      {label}
      {retry && (
        <button type="button" onClick={retry} className="art-primary">
          Retry
        </button>
      )}
    </div>
  )
}

function Status({ version }: { version: Version }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-[#e5f1ea] px-3 py-1 text-xs font-medium capitalize">
      <span className="size-1.5 rounded-full bg-[#41795e]" />
      {version.status}
    </span>
  )
}

export function Library({
  canUpload,
  role,
}: {
  canUpload: boolean
  role: string
}) {
  const query = useArt<Artwork[]>()
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const rows = query.data?.filter(
    ({ product_name, product_code, review_state, current_version: v }) =>
      (filter === 'all' ||
        (filter === 'mine'
          ? review_state === (canUpload ? 'rejected' : role)
          : filter === 'revised'
            ? v.version_number > 1
            : v.version_number === 1)) &&
      [product_name, product_code, v.original_filename]
        .join(' ')
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  )
  return (
    <section>
      <div className="mb-7 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">
            Artwork library
          </h1>
          <p className="mt-2 text-[#526961]">
            Browse current packaging and earlier versions.
          </p>
        </div>
        {canUpload && (
          <Link to="/artworks/new" className="art-primary">
            <Plus size={18} />
            Upload artwork
          </Link>
        )}
      </div>
      {query.isPending ? (
        <Notice label="Loading artworks…" />
      ) : query.isError ? (
        <Notice
          label="Could not load artworks."
          retry={() => void query.refetch()}
        />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <label className="relative min-w-0 flex-auto">
              <Search className="input-icon" size={17} />
              <input
                type="search"
                aria-label="Search artworks"
                placeholder="Search product, code or file"
                className="art-input w-full pl-11"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <select
              aria-label="Filter versions"
              className="art-input grow sm:grow-0"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="all">All artworks</option>
              <option value="mine">
                {canUpload ? 'Returned to design' : 'Awaiting my review'}
              </option>
              <option value="first">First version</option>
              <option value="revised">Revised</option>
            </select>
          </div>
          {rows?.length ? (
            <ul className="art-panel divide-y divide-[#e2e9e3] overflow-hidden">
              {rows.map(
                ({
                  id,
                  product_name,
                  product_code,
                  review_state,
                  current_version: v,
                }) => (
                  <li key={id}>
                    <Link
                      className="grid grid-cols-[1fr_auto] items-center gap-4 px-5 py-5 hover:bg-[#f0f7f2] sm:grid-cols-[minmax(0,1fr)_auto_auto_auto] sm:gap-7 sm:px-7"
                      to={'/artworks/' + id}
                    >
                      <div className="flex min-w-0 items-center gap-4">
                        <div className="proof-grid hidden size-12 shrink-0 items-center justify-center rounded-xl sm:flex">
                          <FileImage size={21} />
                        </div>
                        <div className="min-w-0">
                          <span className="font-mono text-xs text-[#516c60]">
                            {product_code}
                          </span>
                          <h2 className="font-semibold">{product_name}</h2>
                          <p className="truncate text-sm text-[#526961]">
                            {v.original_filename}
                          </p>
                        </div>
                      </div>
                      <div className="row-start-2 text-sm sm:row-auto">
                        <p className="font-medium">
                          Version {v.version_number}
                        </p>
                        <time
                          className="text-xs text-[#526961]"
                          dateTime={v.uploaded_at}
                        >
                          {date.format(new Date(v.uploaded_at))}
                        </time>
                      </div>
                      <div>
                        {review_state ? (
                          <p className="text-xs font-semibold">
                            {stageName(review_state)}
                          </p>
                        ) : (
                          <Status version={v} />
                        )}
                      </div>
                      <ChevronRight className="justify-self-end" size={18} />
                    </Link>
                  </li>
                ),
              )}
            </ul>
          ) : (
            <div className="art-panel px-4 py-16 text-center">
              <Images className="mx-auto mb-3" size={32} strokeWidth={1.5} />
              <h2 className="font-semibold">
                {query.data.length ? 'No matching artworks' : 'No artworks yet'}
              </h2>
              {query.data.length > 0 ? (
                <button
                  className="mt-2 cursor-pointer text-sm underline"
                  onClick={() => {
                    setSearch('')
                    setFilter('all')
                  }}
                >
                  Clear filters
                </button>
              ) : (
                <p className="mt-2 text-sm text-[#526961]">
                  New uploads will appear here.
                </p>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}

function Preview({
  version: v,
  selected,
}: {
  version: Version
  selected?: Selection
}) {
  const preview = useArt<{ url: string }>(
    '/' + v.artwork_id + '/versions/' + v.id + '/preview',
    true,
  )
  const [failed, setFailed] = useState(false)
  if (preview.isPending || preview.isFetching)
    return <Notice label="Loading preview…" />
  if (preview.isError || failed)
    return (
      <Notice
        label="Preview unavailable."
        retry={() => {
          setFailed(false)
          void preview.refetch()
        }}
      />
    )
  return (
    <div className="relative mx-auto w-fit max-w-full" id="source-image">
      <img
        src={preview.data.url}
        alt={'Artwork version ' + v.version_number}
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className="block h-auto max-h-[70vh] max-w-full w-auto shadow-md"
      />
      {selected && <Highlights selection={selected} />}
    </div>
  )
}

export function Details({ canUpload }: { canUpload: boolean }) {
  const { id } = useParams()
  return (
    <div>
      <BackLink />
      <RecordView
        key={id}
        path={'/' + encodeURIComponent(id!)}
        canUpload={canUpload}
      />
    </div>
  )
}

function RecordView({ path, canUpload }: { path: string; canUpload: boolean }) {
  const record = useArt<Artwork>(path)
  const history = useArt<Version[]>(path + '/versions')
  const [params, setParams] = useSearchParams()
  const selected = params.get('version')
  const [base, setBase] = useState<number>()
  const [selection, setSelection] = useState<Selection>()
  if (record.isError || history.isError)
    return (
      <Notice
        label="Artwork unavailable."
        retry={() => {
          void record.refetch()
          void history.refetch()
        }}
      />
    )
  if (record.isPending || history.isPending)
    return <Notice label="Loading artwork…" />
  const item = record.data
  const latest = history.data[0] ?? item.current_version
  const v = selected ? history.data.find((row) => row.id === selected) : latest
  if (!v)
    return (
      <p role="alert">
        Version unavailable.{' '}
        <Link className="underline" to={'/artworks' + path}>
          Open current version
        </Link>
      </p>
    )
  const active = selection?.version === v.id ? selection : undefined
  return (
    <section>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="mb-1 font-mono text-sm">{item.product_code}</p>
          <h1 className="text-3xl font-semibold tracking-tight">
            {item.product_name}
          </h1>
        </div>
        {canUpload && base === undefined && (
          <button
            className="art-primary"
            onClick={() => setBase(latest.version_number)}
          >
            <Upload size={16} />
            Upload revision
          </button>
        )}
      </div>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {canUpload && base !== undefined ? (
          <UploadForm
            draft={{ id: item.id, base }}
            onCancel={() => setBase(undefined)}
            onSaved={() => {
              setParams({}, { replace: true })
              setBase(undefined)
            }}
          />
        ) : (
          <div className="art-panel min-w-0 overflow-hidden lg:sticky lg:top-4">
            <div className="flex items-center justify-between gap-3 px-5 py-4">
              <h2 className="font-semibold">
                Version {v.version_number}{' '}
                <span className="ml-1 text-xs font-normal text-[#526961]">
                  {v.id === latest.id ? 'Current' : 'Previous'}
                </span>
              </h2>
              <Status version={v} />
            </div>
            <div className="proof-grid p-4 sm:p-6">
              <Preview key={v.id} version={v} selected={active} />
            </div>
            {active && (
              <div className="flex items-start justify-between gap-3 bg-amber-50 p-4 text-sm text-amber-950">
                <div className="min-w-0 break-words">
                  <strong className="capitalize">
                    {active.item.field.replaceAll('_', ' ')}
                  </strong>
                  <p>{active.item.raw ?? 'No reading'}</p>
                  <p className="mt-1 text-xs">
                    {active.item.evidence.length
                      ? active.related
                        ? 'Showing matches near other ingredients'
                        : 'Highlighted OCR matches'
                      : 'No reliable OCR location'}
                  </p>
                  {active.related && (
                    <button
                      type="button"
                      className="mt-1 cursor-pointer text-xs underline"
                      onClick={() =>
                        setSelection({ ...active, related: undefined })
                      }
                    >
                      Show all matches
                    </button>
                  )}
                </div>
                <button
                  className="cursor-pointer underline"
                  onClick={() => setSelection(undefined)}
                >
                  Clear
                </button>
              </div>
            )}
            <div className="space-y-1 p-5 text-sm text-[#526961]">
              <p className="font-medium break-all text-[#153e36]">
                {v.original_filename}
              </p>
              <p>
                {v.width} × {v.height} px · {formatSize(v.size_bytes)} ·{' '}
                {v.mime_type}
              </p>
              <p>
                Uploaded by {v.uploader_name} ·{' '}
                {date.format(new Date(v.uploaded_at))}
              </p>
            </div>
          </div>
        )}
        <div className="min-w-0 space-y-4">
          {base === undefined && (
            <Review key={'review-' + v.id} version={v} locate={setSelection} />
          )}
          <aside className="art-panel p-4">
            <h2 className="mb-3 flex items-center gap-2 px-2 font-semibold">
              <History size={18} />
              Version history
            </h2>
            <ol className="space-y-2">
              {history.data.map((row) => (
                <li key={row.id}>
                  <button
                    disabled={base !== undefined}
                    aria-pressed={row.id === v.id}
                    onClick={() => {
                      setParams({ version: row.id }, { replace: true })
                      setSelection(undefined)
                    }}
                    className="w-full cursor-pointer rounded-xl border border-transparent p-3 text-left text-sm hover:bg-[#f2f7f4] aria-pressed:border-[#b9d3c5] aria-pressed:bg-[#eaf4ee] disabled:cursor-default"
                  >
                    <span className="flex items-center justify-between font-semibold">
                      Version {row.version_number}
                      {row.id === latest.id && (
                        <span className="text-xs font-medium">Current</span>
                      )}
                    </span>
                    <span className="mt-1 block text-[#526961]">
                      {row.uploader_name}
                    </span>
                    <time
                      className="text-xs text-[#526961]"
                      dateTime={row.uploaded_at}
                    >
                      {date.format(new Date(row.uploaded_at))}
                    </time>
                  </button>
                </li>
              ))}
            </ol>
          </aside>
          {base === undefined && (
            <Extraction
              key={v.id}
              version={v}
              canAnalyze={canUpload}
              selected={active}
              onSelect={setSelection}
            />
          )}
        </div>
      </div>
    </section>
  )
}
