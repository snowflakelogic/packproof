import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ChevronDown,
  CircleCheck,
  LoaderCircle,
  PackageOpen,
} from 'lucide-react'
import { getProduct, getProducts, type Product } from './api'

const price = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
})

function Loading({ label }: { label: string }) {
  return (
    <p
      role="status"
      className="flex items-center justify-center gap-2 p-8 text-sm"
    >
      <LoaderCircle
        className="motion-safe:animate-spin"
        aria-hidden="true"
        size={18}
      />
      {label}
    </p>
  )
}

function Retry({ label, retry }: { label: string; retry: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-center gap-4 p-8 text-sm text-orange-900"
    >
      {label}
      <button
        type="button"
        onClick={retry}
        className="cursor-pointer rounded-lg bg-[#153e36] px-4 py-2 font-medium text-white hover:bg-[#23594b]"
      >
        Retry
      </button>
    </div>
  )
}

function ProductDetails({ code }: { code: string }) {
  const query = useQuery({
    queryKey: ['products', code],
    queryFn: ({ signal }) => getProduct(code, signal),
    networkMode: 'always',
    retry: false,
    staleTime: 60_000,
  })

  if (query.isPending) return <Loading label="Loading details…" />
  if (query.isError)
    return (
      <Retry
        label="Could not load product details."
        retry={() => void query.refetch()}
      />
    )

  return (
    <div className="grid gap-7 px-5 pt-1 pb-6 text-sm sm:grid-cols-2 sm:px-8 md:pl-32">
      <section>
        <h3 className="mb-3 font-semibold">Ingredients in order</h3>
        <ol className="list-decimal space-y-1.5 pl-5 text-[#35534b] marker:font-mono marker:text-[#55796e]">
          {query.data.ingredients.map(({ position, name }) => (
            <li key={position} value={position} className="pl-1">
              {name}
            </li>
          ))}
        </ol>
      </section>
      <section>
        <h3 className="mb-3 font-semibold">Approved claims</h3>
        <ul className="space-y-2 text-[#35534b]">
          {query.data.approved_claims.map(({ position, claim }) => (
            <li key={position} className="flex items-start gap-2">
              <CircleCheck
                aria-hidden="true"
                size={16}
                className="mt-0.5 shrink-0 text-emerald-700"
              />
              {claim}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

function ProductRow({
  product,
  open,
  toggle,
}: {
  product: Product
  open: boolean
  toggle: () => void
}) {
  const code = product.product_code
  return (
    <li className={open ? 'bg-[#eef6f0]' : ''}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? 'details-' + code : undefined}
        onClick={toggle}
        className="product-grid w-full cursor-pointer rounded-sm px-5 py-5 text-left hover:bg-emerald-900/5 focus-visible:outline-2 focus-visible:-outline-offset-2 sm:px-8"
      >
        <span className="col-start-1 row-start-1 w-fit rounded-md border border-[#d7e3dc] bg-[#f6faf6] px-2 py-1 font-mono text-xs font-semibold">
          {code}
        </span>
        <span className="col-span-2 row-start-2 sm:col-span-1 sm:col-start-2 sm:row-start-1">
          <span className="block font-semibold">{product.product_name}</span>
          <span className="mt-0.5 block text-sm text-[#526961]">
            {product.variant}
          </span>
        </span>
        <span className="text-sm tabular-nums">
          <span className="sm:sr-only">Net qty </span>
          {Number(product.net_quantity_value)} {product.net_quantity_unit}
        </span>
        <span className="text-sm font-medium tabular-nums sm:text-right">
          <span className="sm:sr-only">MRP </span>
          {price.format(Number(product.mrp_inr))}
        </span>
        <ChevronDown
          aria-hidden="true"
          size={18}
          className={`col-start-2 row-start-1 justify-self-end sm:col-start-5 ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open && (
        <div id={'details-' + code}>
          <ProductDetails code={code} />
        </div>
      )}
    </li>
  )
}

export function ProductMaster() {
  const [selected, setSelected] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['products'],
    queryFn: ({ signal }) => getProducts(signal),
    networkMode: 'always',
    retry: false,
    staleTime: 60_000,
  })
  return (
    <>
      <div className="mb-6 flex items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
            Product master
          </h1>
          <p className="mt-2 text-sm text-[#526961] sm:text-base">
            Select a product to inspect its ingredients and approved claims.
          </p>
        </div>
        {query.isSuccess && (
          <span className="hidden shrink-0 text-sm font-medium sm:inline">
            {query.data.length}{' '}
            {query.data.length === 1 ? 'product' : 'products'}
          </span>
        )}
      </div>
      <div className="overflow-hidden rounded-2xl border border-[#d8dfd9] bg-white shadow-sm">
        {query.isPending ? (
          <Loading label="Loading products…" />
        ) : query.isError ? (
          <Retry
            label="Could not load the product master."
            retry={() => void query.refetch()}
          />
        ) : query.data.length === 0 ? (
          <div role="status" className="p-12 text-center">
            <PackageOpen className="mx-auto mb-3" aria-hidden="true" />
            No products have been imported yet.
          </div>
        ) : (
          <>
            <div
              aria-hidden="true"
              className="product-grid hidden border-b border-[#d8dfd9] bg-[#f8faf7] px-8 py-3 text-xs font-semibold tracking-wider text-[#526961] uppercase sm:grid"
            >
              <span>Code</span>
              <span>Product</span>
              <span>Net quantity</span>
              <span className="text-right">MRP</span>
            </div>
            <ul className="divide-y divide-[#e1e8e3]">
              {query.data.map((product) => (
                <ProductRow
                  key={product.product_code}
                  product={product}
                  open={selected === product.product_code}
                  toggle={() =>
                    setSelected(
                      selected === product.product_code
                        ? null
                        : product.product_code,
                    )
                  }
                />
              ))}
            </ul>
          </>
        )}
      </div>
    </>
  )
}
