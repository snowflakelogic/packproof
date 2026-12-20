import { expect, it } from 'vitest'
import { uploadMessage, validateFile } from './artwork'
import { AccessError } from './session'

const png = { name: 'test.PNG', type: 'image/png', size: 10485760 }
it('accepts the size boundary and JPEG extensions', () => {
  expect(validateFile(png)).toBe('')
  for (const ext of ['jpg', 'Jpeg'])
    expect(
      validateFile({ ...png, name: 'test.' + ext, type: 'image/jpeg' }),
    ).toBe('')
})

it.each([
  { size: 0 },
  { size: 10485761 },
  { name: 'pack.svg' },
  { type: 'image/jpeg' },
  { name: 'png' },
])('rejects invalid selection %o', (change) => {
  expect(validateFile({ ...png, ...change })).not.toBe('')
})

it('explains conflicts without displaying server or client errors', () => {
  expect(uploadMessage(new AccessError(409))).toMatch(/newer version/)
  expect(uploadMessage(new Error('confidential'))).not.toContain('confidential')
})
