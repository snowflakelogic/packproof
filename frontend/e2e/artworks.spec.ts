import { test, expect, type Page } from '@playwright/test'
import { fakeSession, liveSignIn } from './session'

const root = '**/api/v1/artworks'
const image =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/aZkAAAAASUVORK5CYII='
const file = {
  name: 'pack.png',
  mimeType: 'image/png',
  buffer: Buffer.from(image, 'base64'),
}
const product = { product_code: 'T1', product_name: 'Test moisturiser' }
function version(n: number) {
  return {
    id: 'v' + n,
    artwork_id: 'art',
    version_number: n,
    original_filename: file.name,
    mime_type: file.mimeType,
    size_bytes: 100,
    width: 1,
    height: 1,
    uploader_name: 'Test designer',
    uploaded_at: '2026-01-02T10:20:30Z',
    status: 'uploaded',
  }
}
function artwork(n: number) {
  return { ...product, id: 'art', current_version: version(n) }
}
const pendingReview = {
  state: 'design_lead',
  responsible: 'design_lead',
  stages: [
    'design_lead',
    'brand_manager',
    'regulatory',
    'quality',
    'print_vendor',
  ],
  events: [],
  elapsed_ms: 0,
  total_ms: 0,
  can_approve: false,
  can_reject: false,
  report_id: null,
  cursor: 'start',
}
async function mockReview(page: Page) {
  await page.route(root + '/art/versions/*/workflow', (route) =>
    route.fulfill({ json: pendingReview }),
  )
}
async function fits(page: Page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360)
}
async function visibleImage(page: Page, name: string) {
  const img = page.getByRole('img', { name })
  await expect(img).toBeVisible({ timeout: 15000 })
  await expect
    .poll(() => img.evaluate((i) => (i as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0)
}

test('reviewer sees library states and filters but cannot start uploads', async ({
  page,
}) => {
  await fakeSession(page)
  await mockReview(page)
  await page.setViewportSize({ width: 360, height: 780 })
  let calls = 0
  await page.route(root, (route) => {
    calls++
    if (calls === 1) return route.fulfill({ status: 503 })
    return route.fulfill({ json: calls === 2 ? [] : [artwork(2)] })
  })
  await page.goto('/artworks/new')
  await expect(page).toHaveURL(/\/artworks$/)
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByText('No artworks yet')).toBeVisible()
  await page.reload()
  await expect(page.getByText(product.product_name)).toBeVisible()
  await expect(page.getByText('Upload artwork')).toHaveCount(0)
  await fits(page)
  await page.getByLabel('Search artworks').fill('unmatched')
  await expect(page.getByText('No matching artworks')).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await page.getByLabel('Search artworks').fill('PACK.PNG')
  await page.getByLabel('Filter versions').selectOption('first')
  await expect(page.getByText('No matching artworks')).toBeVisible()
  await page.getByLabel('Filter versions').selectOption('revised')
  await page.route(root + '/art', (route) =>
    route.fulfill({ json: artwork(2) }),
  )
  await page.route(root + '/art/versions', (route) =>
    route.fulfill({ json: [version(2), version(1)] }),
  )
  await page.route(root + '/art/versions/*/preview', (route) =>
    route.fulfill({ status: 404 }),
  )
  await page.route(root + '/art/versions/*/extraction', (route) =>
    route.fulfill({ body: 'null', contentType: 'application/json' }),
  )
  await page.getByText(product.product_name).click()
  await expect(page.getByText('No analysis yet')).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Analyze artwork' }),
  ).toHaveCount(0)
  await expect(page.getByText('Preview unavailable.')).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Upload revision' }),
  ).toHaveCount(0)
  await fits(page)
})

test('designer previews a drop, creates once, revises via file picker and opens history', async ({
  page,
}) => {
  await fakeSession(page, 200, 'designer')
  await page.setViewportSize({ width: 360, height: 780 })
  const posted: string[] = []
  let current = 1
  let conflict = true
  await page.route('**/api/v1/products', (route) =>
    route.fulfill({ json: [product] }),
  )
  await page.route(root + '**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path.endsWith('/workflow'))
      return route.fulfill({ json: pendingReview })
    if (path.endsWith('/extraction'))
      return route.fulfill({ body: 'null', contentType: 'application/json' })
    if (request.method() === 'POST') {
      expect(request.headers().authorization).toBe('Bearer synthetic')
      posted.push(request.postDataBuffer()!.toString('latin1'))
      if (path.endsWith('/versions')) {
        if (conflict) {
          conflict = false
          return route.fulfill({ status: 409 })
        }
        current = 2
      }
      await new Promise((resolve) => setTimeout(resolve, 300))
      return route.fulfill({ status: 201, json: version(current) })
    }
    if (path.endsWith('/preview'))
      return route.fulfill({ json: { url: 'data:image/png;base64,' + image } })
    if (path.endsWith('/versions'))
      return route.fulfill({
        json: current === 2 ? [version(2), version(1)] : [version(1)],
      })
    return route.fulfill({ json: artwork(current) })
  })
  await page.goto('/artworks/new')
  await page.getByLabel('Product', { exact: true }).selectOption('T1')
  await page
    .getByLabel('Artwork file')
    .setInputFiles({ ...file, name: 'test.txt', mimeType: 'text/plain' })
  await expect(page.getByRole('alert')).toContainText('PNG or JPEG')
  await page.getByText('choose a file').evaluate((el, source) => {
    const transfer = new DataTransfer()
    transfer.items.add(
      new File(
        [Uint8Array.from(atob(source), (c) => c.charCodeAt(0))],
        'pack.png',
        { type: 'image/png' },
      ),
    )
    el.dispatchEvent(
      new DragEvent('drop', { bubbles: true, dataTransfer: transfer }),
    )
  }, image)
  await visibleImage(page, 'Local artwork preview')
  await fits(page)
  await page.locator('form').evaluate((form) => {
    if (!(form instanceof HTMLFormElement)) throw new Error('Form missing')
    form.requestSubmit()
    form.requestSubmit()
  })
  await expect(page.locator('progress')).toBeVisible()
  await visibleImage(page, 'Artwork version 1')
  expect(posted).toHaveLength(1)
  expect(posted[0]).toContain('name="product_code"\r\n\r\nT1')
  await page.getByRole('button', { name: 'Upload revision' }).click()
  await page.getByLabel('Artwork file').setInputFiles(file)
  await page.getByRole('button', { name: 'Save revision' }).click()
  await expect(page.getByRole('alert')).toContainText('newer version')
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.reload()
  await page.getByRole('button', { name: 'Upload revision' }).click()
  await page.getByLabel('Artwork file').setInputFiles(file)
  await page.getByRole('button', { name: 'Save revision' }).click()
  await visibleImage(page, 'Artwork version 2')
  expect(posted[2]).toContain('name="base_version"\r\n\r\n1')
  await page.getByRole('button', { name: /Version 1/ }).click()
  await visibleImage(page, 'Artwork version 1')
  await expect(page.getByText('Previous')).toBeVisible()
  await fits(page)
})

test('mobile dashboard handles loading, retries, personal filters and refresh', async ({
  page,
}) => {
  await fakeSession(page, 200, 'quality')
  await page.setViewportSize({ width: 360, height: 800 })
  let requests = 0
  let release!: () => void
  const wait = new Promise<void>((resolve) => {
    release = resolve
  })
  const item = {
    ...product,
    artwork_id: 'art',
    version_id: 'v2',
    version_number: 2,
    filename: 'sample.png',
    state: 'quality',
    responsible: 'quality',
    mine: true,
    printable_version_id: null,
    pending_ms: 75000,
    total_ms: 125000,
    activity: version(2).uploaded_at,
    checked: true,
    confirmed: 1,
    manual: 0,
    extraction: 'success',
  }
  await page.route('**/api/v1/dashboard', async (route) => {
    requests++
    if (requests === 1) {
      await wait
      return route.fulfill({ status: 503 })
    }
    const n = requests === 2 ? 0 : 1
    return route.fulfill({
      json: {
        as_of: item.activity,
        artworks: n,
        versions: 2 * n,
        pending: n,
        returned: 0,
        printable: 0,
        awaiting_checks: 0,
        with_issues: n,
        no_confirmed: 0,
        with_manual: 0,
        by_type: n ? { MRP_MISMATCH: 1 } : {},
        by_category: n ? { '1': 1 } : {},
        items: n ? [item] : [],
        stages: [
          {
            role: 'quality',
            pending: n,
            longest_pending_ms: n ? 75000 : null,
            completed: 0,
            rejected: 0,
            average_ms: null,
            longest_completed_ms: null,
          },
        ],
      },
    })
  })
  await page.goto('/dashboard')
  await expect(page.getByText('Loading dashboard…')).toBeVisible()
  release()
  await page.getByRole('button', { name: 'Retry dashboard' }).click()
  await expect(page.getByText(/No artworks yet/)).toBeVisible()
  await page.getByRole('button', { name: 'Refresh' }).click()
  await page.getByRole('button', { name: /Awaiting my review.*1/ }).click()
  await expect(page.getByLabel('Filter work queue')).toHaveValue('mine')
  await expect(page.getByText('Waiting 1m 15s')).toBeVisible()
  await expect(page.getByText(/mrp mismatch/i)).toBeVisible()
  await fits(page)
  await page.getByRole('button', { name: /Ready to print/ }).click()
  await expect(page.getByText(/No artworks in this queue/)).toBeVisible()
  await page.getByLabel('Filter work queue').selectOption('quality')
  await expect(
    page.getByRole('link', { name: /Test moisturiser/ }),
  ).toHaveAttribute('href', '/artworks/art')
})

test('live designer downloads revised, original and historical report snapshots', async ({
  page,
}) => {
  test.skip(
    process.env.LIVE_REPORTS !== '1' || process.env.LIVE_CATALOG !== '1',
    'Requires saved hosted checks',
  )
  test.setTimeout(90000)
  await liveSignIn(page)
  const dashboard = page.waitForResponse('**/api/v1/dashboard')
  await page.getByRole('link', { name: 'Dashboard' }).click()
  const {
    items,
  }: {
    items: {
      version_number: number
      manual: number | null
      printable_version_id: string | null
      version_id: string
    }[]
  } = await (await dashboard).json()
  const total = items.reduce((sum, item) => sum + item.version_number, 0)
  const manual = items.filter((item) => item.manual).length
  const ready = items.filter(
    (item) => item.printable_version_id === item.version_id,
  ).length
  const versionsLabel = new RegExp('^' + total + ' total versions')
  await expect(page.getByText(versionsLabel)).toBeVisible({
    timeout: 15000,
  })
  await expect(
    page.getByRole('button', { name: 'Manual review ' + manual, exact: true }),
  ).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Ready to print ' + ready, exact: true }),
  ).toBeVisible()
  await page.getByRole('link', { name: /A02_v2/i }).click()
  const panel = page.getByRole('region', { name: 'Saved checks' })
  async function open() {
    await panel
      .getByRole('button', { name: /Check reports/ })
      .click({ timeout: 15000 })
    await expect(panel.getByRole('option')).toHaveCount(2, { timeout: 15000 })
  }
  async function download(number: number) {
    const pending = page.waitForEvent('download')
    await panel.getByRole('button', { name: 'Download CSV' }).click()
    const file = await pending
    expect(file.suggestedFilename()).toContain('-v' + number + '-')
    const chunks: Buffer[] = []
    for await (const chunk of await file.createReadStream()) chunks.push(chunk)
    const csv = Buffer.concat(chunks).toString('utf8')
    expect(csv.startsWith('artwork,error_type,detail\r\n')).toBe(true)
    return csv
  }
  await open()
  const revised = await download(2)
  expect(revised.match(/,MANUAL_REVIEW,/g)).toHaveLength(4)
  expect(revised).not.toMatch(/,(NONE|MRP_MISMATCH),/)
  await page.locator('aside button').last().click()
  await open()
  await expect(panel).toContainText('Superseded')
  expect(await download(1)).toMatch(/MRP_MISMATCH,.*499.*449/)
  await panel.getByRole('button', { name: /Locate rule 1.3/ }).click()
  await expect(page.getByTestId('ocr-highlight').first()).toBeVisible()
  await panel.getByRole('combobox').selectOption({ index: 1 })
  await expect(panel).toContainText('Historical check')
  await expect(panel).toContainText('rules-1')
  await expect(page.getByTestId('ocr-highlight')).toHaveCount(0)
  await page.reload()
  await expect(panel).toContainText('Historical check', { timeout: 15000 })
  await expect(panel).toContainText('Superseded')
  await expect(panel).toContainText('rules-1')
  await page.setViewportSize({ width: 360, height: 800 })
  await download(1)
  await fits(page)
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByText(versionsLabel)).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
})

test('private live workspace opens a revision and its original', async ({
  page,
}) => {
  test.skip(
    process.env.LIVE_CATALOG !== '1' || process.env.LIVE_ARTWORK !== '1',
    'Requires an existing revised artwork',
  )
  test.setTimeout(60000)
  await liveSignIn(page)
  await page.getByRole('link', { name: 'Artworks' }).click()
  await page.getByLabel('Filter versions').selectOption('revised')
  const revised = page.locator('section li a')
  if (process.env.LIVE_EXTRACTION === '1')
    await revised
      .filter({ hasText: /A02_v2_Rosemary_Hair_Growth_Oil\.png/i })
      .first()
      .click()
  else await revised.first().click()
  const versions = page.locator('aside button')
  await expect(versions.nth(1)).toBeVisible({ timeout: 15000 })
  await visibleImage(page, 'Artwork version ' + (await versions.count()))
  if (process.env.LIVE_EXTRACTION === '1') {
    await expect(page.getByText('Extraction complete')).toBeVisible({
      timeout: 15000,
    })
    await page.getByRole('button', { name: /MRP.*449/ }).click()
    await expect(page.getByTestId('ocr-highlight').first()).toBeVisible()
    if (process.env.LIVE_VALIDATION === '1') {
      if (process.env.LIVE_REVIEW === '1') {
        const tracker = page.getByRole('region', {
          name: 'Human review',
          exact: true,
        })
        await expect(tracker).toContainText('Awaiting Design lead', {
          timeout: 15000,
        })
        await tracker.getByText(/Review history/).click()
        await expect(tracker).toContainText('Initialized · System')
        await expect(
          tracker.getByRole('button', { name: 'Approve stage' }),
        ).toHaveCount(0)
      }
      const panel = page.getByLabel('Packaging checks')
      await expect(panel).toContainText('No confirmed issues')
      await expect(panel).toContainText('Verify uncertain readings')
      await expect(panel).toContainText('Product match · P2')
    }
  }
  await versions.last().click()
  await visibleImage(page, 'Artwork version 1')
  if (process.env.LIVE_EXTRACTION === '1') {
    if (process.env.LIVE_REVIEW === '1') {
      await expect(page.getByLabel('Human review')).toHaveCount(1, {
        timeout: 15000,
      })
      await expect(
        page.getByRole('region', { name: 'Human review', exact: true }),
      ).toContainText('Superseded', { timeout: 15000 })
      await expect(page.getByLabel('Human review')).not.toContainText(
        'Awaiting Design lead',
      )
    }
    await expect(page.getByTestId('ocr-highlight')).toHaveCount(0)
    if (process.env.LIVE_VALIDATION === '1') {
      const panel = page.getByLabel('Packaging checks')
      await expect(panel).toContainText('Rule 1.3 · Issue', { timeout: 15000 })
      await expect(panel.locator('article')).toContainText(
        /Observed.*499.*Expected.*449/,
      )
      await panel.getByRole('button', { name: /Locate rule 1.3/ }).click()
      await expect(page.getByTestId('ocr-highlight').first()).toBeVisible()
      await panel.getByText('Text size evidence').click()
      await panel.getByRole('button', { name: /MRP .*px/ }).click()
      await expect(page.getByTestId('ocr-highlight')).toHaveCount(1)
    }
    await page.getByRole('button', { name: /MRP.*499/ }).click()
    await expect(page.getByTestId('ocr-highlight').first()).toBeVisible()
    await page.getByText('Raw OCR text').click()
    await expect(page.locator('pre')).toContainText('499.00')
    await page
      .locator('summary')
      .filter({ hasText: /^Ingredients/ })
      .click()
    await page.getByRole('button', { name: /ingredients.*Biotin/i }).click()
    await expect(page.getByTestId('ocr-highlight')).toHaveCount(1)
    const bounds = await page.getByTestId('ocr-highlight').boundingBox()
    const original = await page
      .getByRole('img', { name: 'Artwork version 1' })
      .boundingBox()
    expect(bounds!.x).toBeGreaterThan(original!.x + original!.width / 2)
    await page.getByRole('button', { name: 'Show all matches' }).click()
    await expect(page.getByTestId('ocr-highlight')).toHaveCount(2)
  }
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
})

test('designer starts, polls, inspects a partial reading, handles a failed retry and recovers', async ({
  page,
}) => {
  await fakeSession(page, 200, 'designer')
  let starts = 0
  await mockReview(page)
  let attempts = 0
  await page.route(root + '/art/versions/v1/validation**', (r) => {
    if (r.request().method() === 'GET')
      return r.fulfill({ body: 'null', contentType: 'application/json' })
    expect(r.request().postDataJSON()).toEqual({ run_id: 'r' })
    if (++attempts === 1) return r.fulfill({ status: 503 })
    return r.fulfill({
      json: {
        created_at: '2026-12-21T01:10:10Z',
        run_id: 'r',
        version_id: 'v1',
        report: {
          engine: 'fixture',
          outcome: 'review',
          measurements: [],
          uncertain_fields: ['mrp'],
          match: {
            state: 'unresolved',
            selected_code: 'T1',
            matched_code: null,
            candidates: [],
          },
          findings: [
            {
              rule: '1.3',
              code: 'VERIFY_MRP',
              level: 'review',
              field: 'mrp',
              observed: 'Rs 42',
              expected: 'MRP Rs X',
              detail: 'Inspect label',
              boxes: [{ x: 0.3, y: 0.2, w: 0.4, h: 0.1 }],
            },
          ],
        },
      },
    })
  })
  const payload = {
    id: 'r',
    version_id: 'v1',
    status: 'running',
    model: 'fixture',
    duration_ms: 100,
  }
  const status = () => ({
    ...payload,
    status: ['running', 'partial', 'failed', 'success'][starts],
    error: starts === 1 ? 'quota' : starts === 2 ? 'ocr' : null,
  })
  await page.route(root + '/art', (r) => r.fulfill({ json: artwork(1) }))
  await page.route(root + '/art/versions', (r) =>
    r.fulfill({ json: [version(1)] }),
  )
  await page.route(root + '/art/versions/v1/preview', (r) =>
    r.fulfill({
      json: {
        url:
          'data:image/svg+xml,' +
          encodeURIComponent(
            '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><rect width="800" height="600" fill="white"/></svg>',
          ),
      },
    }),
  )
  await page.route(root + '/art/versions/v1/extraction**', (r) => {
    if (r.request().method() === 'POST') {
      expect(r.request().postDataJSON()).toEqual(
        starts
          ? { confirm_fictional: true, run_id: 'r' }
          : { confirm_fictional: true },
      )
      starts++
      return r.fulfill({ status: 202, json: payload })
    }
    if (r.request().url().includes('/result?')) {
      return r.fulfill({
        json: {
          run: status(),
          result: {
            ocr: { raw_text: 'Some text', engine: 'fixture' },
            transcript: starts === 1 ? null : {},
            fields: [
              {
                field: 'mrp',
                source: 'ocr',
                raw: 'Rs 42',
                normalized: '42',
                status: 'ambiguous',
                alternatives: [],
                evidence: [
                  {
                    text: 'Rs 42',
                    confidence: 78,
                    box: { x: 0.3, y: 0.2, w: 0.4, h: 0.1 },
                  },
                ],
              },
              {
                field: 'variant',
                status: 'missing',
                evidence: [],
                alternatives: [],
              },
            ],
          },
        },
      })
    }
    return starts
      ? r.fulfill({ json: status() })
      : r.fulfill({ body: 'null', contentType: 'application/json' })
  })
  await page.goto('/artworks/art')
  const start = page.getByRole('button', { name: 'Analyze artwork' })
  await expect(start).toBeDisabled()
  await page.getByRole('checkbox').check()
  await start.click()
  await expect(page.getByText('Processing version 1…')).toBeVisible()
  await expect(page.getByText('Partial extraction')).toBeVisible()
  await expect(
    page.getByText('Gemini quota reached.', { exact: false }),
  ).toBeVisible()
  await page.getByRole('button', { name: /MRP.*42/ }).click()
  const panel = page.getByLabel('Packaging checks')
  await expect(panel).toContainText('Partial evidence')
  const check = panel.getByRole('button', { name: 'Run packaging checks' })
  await check.click()
  await expect(panel.getByRole('alert')).toContainText('Could not run checks')
  await check.click()
  await expect(panel).toContainText('Manual review')
  await expect(panel).toContainText('Evidence inconclusive')
  await page.getByRole('button', { name: 'Clear', exact: true }).click()
  await panel.getByRole('button', { name: /Locate rule 1.3/ }).click()
  await expect(page.getByTestId('ocr-highlight')).toHaveCount(1)
  for (const width of [1280, 360]) {
    await page.setViewportSize({ width, height: 780 })
    const rect = await page
      .getByRole('img', { name: 'Artwork version 1' })
      .boundingBox()
    const hit = await page.getByTestId('ocr-highlight').boundingBox()
    expect(Math.abs(hit!.x - rect!.x - rect!.width * 0.3)).toBeLessThan(1)
    expect(Math.abs(hit!.y - rect!.y - rect!.height * 0.2)).toBeLessThan(1)
    expect(Math.abs(hit!.width - rect!.width * 0.4)).toBeLessThan(1)
    expect(Math.abs(hit!.height - rect!.height * 0.1)).toBeLessThan(1)
  }
  await fits(page)
  for (const label of ['Extraction failed', 'Extraction complete']) {
    await page.getByRole('checkbox').check()
    await page.getByRole('button', { name: 'Retry analysis' }).click()
    await expect(page.getByText(label)).toBeVisible({ timeout: 8000 })
  }
  await expect(page.getByText('missing', { exact: true })).toBeVisible()
  expect(starts).toBe(3)
})

for (const reject of [true, false]) {
  test(
    reject
      ? 'mobile rejection requires a reason and shows history'
      : 'print confirmation handles a stale decision and retry',
    async ({ page }) => {
      const role = reject ? 'quality' : 'print_vendor'
      await fakeSession(page, 200, role)
      if (reject) await page.setViewportSize({ width: 360, height: 800 })
      const record = { ...artwork(1), review_state: role }
      const stages = [
        'design_lead',
        'brand_manager',
        'regulatory',
        'quality',
        'print_vendor',
      ]
      const at = '2026-12-21T04:10:20Z'
      let count = 0
      const state = () => ({
        stages,
        cursor: 'c' + count,
        report_id: 'report',
        needs_note: true,
        state: count === 2 ? (reject ? 'rejected' : 'ready') : role,
        responsible: count === 2 ? (reject ? 'designer' : null) : role,
        can_approve: count < 2,
        can_reject: count < 2,
        pending_since: count < 2 ? at : null,
        elapsed_ms: 75000,
        total_ms: 125000,
        printable_version_id: count === 2 && !reject ? 'v1' : null,
        events:
          count === 2
            ? [
                {
                  id: 'event',
                  occurred_at: at,
                  actor_name: 'Sample reviewer',
                  actor_role: role,
                  prior: role,
                  resulting: reject ? 'rejected' : 'ready',
                  duration_ms: 75000,
                  action: reject ? 'rejected' : 'approved',
                  comment: 'Verified the price field',
                  report_id: 'report',
                },
              ]
            : [],
      })
      await page.route(root + '**', async (route) => {
        const request = route.request()
        const path = new URL(request.url()).pathname
        if (request.method() === 'POST') {
          expect(path.endsWith(reject ? '/reject' : '/approve')).toBe(true)
          expect(request.postDataJSON()).toEqual({
            cursor: 'c' + count,
            comment: 'Verified the price field',
            acknowledged: !reject,
            report_id: 'report',
          })
          if (!reject && count === 0) {
            count++
            return route.fulfill({ status: 409 })
          }
          count = 2
          return route.fulfill({ json: state() })
        }
        if (path.endsWith('/workflow')) return route.fulfill({ json: state() })
        if (path.endsWith('/reports'))
          return route.fulfill({
            json: [
              {
                id: 'report',
                engine: 'saved-rules',
                created_at: at,
                extraction_status: 'success',
              },
            ],
          })
        if (path.endsWith('/check.csv')) return route.fulfill({ status: 503 })
        if (path.endsWith('/validation/report'))
          return route.fulfill({
            json: {
              id: 'report',
              created_at: at,
              version_id: 'v1',
              run_id: 'r',
              report: {
                outcome: 'review',
                engine: 'saved-rules',
                match: {
                  state: 'matched',
                  matched_code: 'T1',
                  selected_code: 'T1',
                  candidates: [],
                },
                findings: [],
                measurements: [],
                uncertain_fields: ['mrp'],
              },
            },
          })
        if (path.endsWith('/extraction'))
          return route.fulfill({
            body: 'null',
            contentType: 'application/json',
          })
        if (path.endsWith('/preview'))
          return route.fulfill({
            json: { url: 'data:image/png;base64,' + image },
          })
        if (path.endsWith('/versions'))
          return route.fulfill({ json: [version(1)] })
        return route.fulfill({
          json: path.endsWith('/art') ? record : [record],
        })
      })
      await page.goto('/artworks')
      await page.getByLabel('Filter versions').selectOption('mine')
      await page.getByText(product.product_name).click()
      const tracker = page.getByLabel('Human review')
      const send = async () => {
        await tracker
          .getByRole('button', {
            name: reject ? 'Reject' : 'Confirm printable',
          })
          .click()
        const confirm = tracker.getByRole('button', {
          name: reject ? 'Confirm rejection' : 'Authorize print',
        })
        await expect(confirm).toBeDisabled()
        await tracker.locator('textarea').fill('    ')
        await expect(confirm).toBeDisabled()
        await tracker.locator('textarea').fill('Verified the price field')
        if (!reject) {
          await expect(confirm).toBeDisabled()
          await tracker.getByRole('checkbox').check()
        }
        await confirm.click()
      }
      await send()
      if (!reject) {
        await expect(tracker.getByRole('alert')).toContainText('Review changed')
        await send()
      }
      await expect(tracker).toContainText(
        reject ? 'Returned to design' : 'Ready to print · v1',
      )
      await tracker.getByText(/Review history/).click()
      await expect(tracker).toContainText('Sample reviewer')
      await expect(tracker).toContainText('Verified the price field')
      await expect(tracker).toContainText('1m 15s')
      await tracker
        .getByRole('button', { name: 'View decision report' })
        .click()
      await expect(tracker).toContainText('saved-rules')
      if (reject) {
        await page.getByRole('button', { name: /Check reports/ }).click()
        await page.getByRole('button', { name: 'Download CSV' }).click()
        await expect(
          page.getByRole('button', { name: 'Retry download' }),
        ).toBeVisible()
      }
      if (reject) await fits(page)
    },
  )
}
