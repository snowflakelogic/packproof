import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router'
import { ArrowLeft, CloudUpload, LockKeyhole, Upload } from 'lucide-react'
import { getProducts } from './api'
import { authorizedUpload } from './session'
import {
  formatSize,
  libraryUrl,
  uploadMessage,
  validateFile,
  type Version,
} from './artwork'

interface Draft {
  id: string
  base: number
}

export function BackLink() {
  return (
    <Link
      className="mb-5 inline-flex items-center gap-2 text-sm font-medium hover:underline"
      to="/artworks"
    >
      <ArrowLeft size={16} />
      Artwork library
    </Link>
  )
}

export function NewArtwork() {
  const navigate = useNavigate()
  return (
    <div className="mx-auto max-w-2xl">
      <BackLink />
      <h1 className="mb-2 text-3xl font-semibold tracking-tight">
        Upload artwork
      </h1>
      <p className="mb-6 text-[#526961]">
        Link the first version to a product in the master.
      </p>
      <UploadForm
        onSaved={(v) =>
          navigate('/artworks/' + v.artwork_id, { replace: true })
        }
      />
    </div>
  )
}

export function UploadForm({
  draft,
  onSaved,
  onCancel,
}: {
  draft?: Draft
  onSaved: (v: Version) => void
  onCancel?: () => void
}) {
  const cache = useQueryClient()
  const products = useQuery({
    queryKey: ['products'],
    queryFn: ({ signal }) => getProducts(signal),
    enabled: !draft,
    retry: false,
    networkMode: 'always',
  })
  const [code, setCode] = useState('')
  const [file, setFile] = useState<File>()
  const [preview, setPreview] = useState('')
  const [problem, setProblem] = useState('')
  const [drag, setDrag] = useState(false)
  const [progress, setProgress] = useState(0)
  const submitting = useRef(false)
  useEffect(() => {
    if (!file) return
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  const mutation = useMutation({
    retry: false,
    networkMode: 'always',
    mutationFn: (source: File) => {
      const form = new FormData()
      form.append('file', source)
      if (draft) form.append('base_version', String(draft.base))
      else form.append('product_code', code)
      const url = draft ? libraryUrl + '/' + draft.id + '/versions' : libraryUrl
      return authorizedUpload<Version>(url, form, setProgress)
    },
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ['artworks'] })
      void cache.invalidateQueries({ queryKey: ['dashboard'] })
      await cache.invalidateQueries({ queryKey: ['workflow'] })
    },
    onSettled: () => {
      submitting.current = false
    },
  })
  const busy = mutation.isPending
  function choose(files: FileList | null) {
    if (busy || !files?.length) return
    const issue =
      files.length > 1 ? 'Select one image at a time.' : validateFile(files[0])
    setProblem(issue)
    setPreview('')
    setFile(issue ? undefined : files[0])
    mutation.reset()
  }

  return (
    <form
      className="art-panel space-y-5 p-5 sm:p-7"
      onSubmit={(event) => {
        event.preventDefault()
        if (!file || (!code && !draft) || problem || submitting.current) return
        submitting.current = true
        setProgress(0)
        mutation.mutate(file, { onSuccess: onSaved })
      }}
    >
      {draft ? (
        <div>
          <h2 className="text-xl font-semibold">Upload revision</h2>
          <p className="mt-1 text-sm text-[#526961]">
            Based on version {draft.base}. Earlier versions remain available.
          </p>
        </div>
      ) : (
        <div>
          <label className="mb-2 block text-sm font-semibold" htmlFor="product">
            Product
          </label>
          <select
            id="product"
            required
            className="art-input w-full"
            disabled={busy || !products.data?.length}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          >
            <option value="">
              {products.isPending
                ? 'Loading products…'
                : products.data?.length === 0
                  ? 'No products available'
                  : 'Select a product'}
            </option>
            {products.data?.map((p) => (
              <option key={p.product_code} value={p.product_code}>
                {p.product_code} · {p.product_name}
              </option>
            ))}
          </select>
          {products.isError && (
            <p role="alert" className="mt-2 text-sm text-orange-900">
              Products unavailable.{' '}
              <button
                type="button"
                className="underline"
                onClick={() => void products.refetch()}
              >
                Retry
              </button>
            </p>
          )}
        </div>
      )}
      <label
        className={
          'flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-8 text-center focus-within:ring-2 hover:border-emerald-700 ' +
          (drag
            ? 'border-emerald-700 bg-emerald-50'
            : 'border-[#b3cabe] bg-[#f5f9f6]')
        }
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          choose(e.dataTransfer.files)
        }}
      >
        <input
          type="file"
          disabled={busy}
          accept="image/png,image/jpeg"
          className="sr-only"
          aria-label="Artwork file"
          onChange={(e) => {
            choose(e.target.files)
            e.target.value = ''
          }}
        />
        {file && preview ? (
          <>
            <img
              className="max-h-64 rounded-md object-contain shadow-sm"
              src={preview}
              alt="Local artwork preview"
              onError={() => {
                setFile(undefined)
                setProblem(
                  'This image cannot be read. Choose a different file.',
                )
              }}
            />
            <strong className="mt-2 max-w-full text-sm break-all">
              {file.name} · {formatSize(file.size)}
            </strong>
            <span className="text-sm underline">Change image</span>
          </>
        ) : (
          <>
            <CloudUpload size={36} strokeWidth={1.5} className="mb-2" />
            <strong>
              Drop artwork here or{' '}
              <span className="underline">choose a file</span>
            </strong>
            <span className="text-sm text-[#526961]">
              PNG or JPEG · Up to 10 MiB
            </span>
          </>
        )}
      </label>
      {busy && (
        <div role="status" className="text-sm">
          <progress
            className="w-full accent-[#153e36]"
            value={progress}
            max={100}
          />
          {progress === 100 ? 'Saving version…' : 'Uploading ' + progress + '%'}
        </div>
      )}
      {(problem || mutation.error) && (
        <p className="text-sm text-orange-900" role="alert">
          {problem || uploadMessage(mutation.error)}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <span className="inline-flex items-center gap-1.5 text-xs text-[#526961]">
          <LockKeyhole size={14} />
          Private workspace
        </span>
        <div className="flex items-center gap-4">
          {onCancel && (
            <button
              type="button"
              disabled={busy}
              className="cursor-pointer text-sm underline"
              onClick={onCancel}
            >
              Cancel
            </button>
          )}
          <button
            type="submit"
            className="art-primary"
            disabled={busy || !file || (!code && !draft) || !!problem}
          >
            <Upload size={16} />
            {draft ? 'Save revision' : 'Upload artwork'}
          </button>
        </div>
      </div>
    </form>
  )
}
