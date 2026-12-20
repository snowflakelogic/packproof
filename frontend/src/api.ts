export const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api').replace(
  /\/$/,
  '',
)

export interface Product {
  product_code: string
  product_name: string
  variant: string
  net_quantity_value: string
  net_quantity_unit: string
  mrp_inr: string
}

interface ProductDetail extends Product {
  ingredients: { position: number; name: string }[]
  approved_claims: { position: number; claim: string }[]
}

async function request(path: string, signal: AbortSignal) {
  const response = await fetch(`${baseUrl}/v1/products${path}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
  })
  if (!response.ok) throw new Error('Catalogue request failed')
  return response.json()
}

export async function getProducts(signal: AbortSignal): Promise<Product[]> {
  const products = await request('', signal)
  if (!Array.isArray(products)) throw new Error('Invalid catalogue')
  return products
}

export async function getProduct(
  code: string,
  signal: AbortSignal,
): Promise<ProductDetail> {
  const product = await request('/' + encodeURIComponent(code), signal)
  if (
    product?.product_code !== code ||
    !Array.isArray(product.ingredients) ||
    !Array.isArray(product.approved_claims)
  ) {
    throw new Error('Invalid product details')
  }
  return product
}
