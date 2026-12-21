import { baseUrl } from './api'
import { AccessError } from './session'

export const libraryUrl = baseUrl + '/v1/artworks'

export interface Version {
  id: string
  artwork_id: string
  version_number: number
  original_filename: string
  mime_type: string
  size_bytes: number
  width: number
  height: number
  sha256: string
  uploader_name: string
  uploaded_at: string
  status: string
}

export interface Artwork {
  review_state: string
  id: string
  product_name: string
  product_code: string
  current_version: Version
}

export function validateFile(file: Pick<File, 'type' | 'size' | 'name'>) {
  if (!file.size) return 'Choose a non-empty image.'
  if (file.size > 10 * 1024 * 1024) return 'Choose an image up to 10 MiB.'
  const ext = file.name.toLowerCase().split('.').pop()
  if (
    !file.name.includes('.') ||
    !(
      (ext === 'png' && file.type === 'image/png') ||
      ((ext === 'jpg' || ext === 'jpeg') && file.type === 'image/jpeg')
    )
  )
    return 'Choose a PNG or JPEG with a matching file extension.'
  return ''
}

export function uploadMessage(error: unknown) {
  const status = error instanceof AccessError ? error.status : 0
  switch (status) {
    case 403:
      return 'Designer access is required.'
    case 404:
      return 'Product or artwork unavailable. Refresh the page.'
    case 409:
      return 'A newer version exists. Refresh and review it before uploading.'
    case 413:
      return 'Choose an image up to 10 MiB.'
    case 415:
      return 'Choose a static PNG or JPEG with a matching file extension.'
    case 422:
      return 'Check the filename and image. Use a readable image up to 10,000 px per side and 25 megapixels.'
    default:
      return 'Could not confirm the upload. Check the library before trying again.'
  }
}

export function formatSize(bytes: number) {
  return bytes < 1048576
    ? Math.ceil(bytes / 1024) + ' KB'
    : (bytes / 1048576).toFixed(1) + ' MB'
}
