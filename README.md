# PackProof

PackProof is a packaging artwork review tool in development. Its goal is to help design and compliance teams find label issues, follow revisions and see who authorized a file for print.

**[Open PackProof](https://packproof-neon.vercel.app)** · [API health](https://packproof-api.onrender.com/health) · [API documentation](https://packproof-api.onrender.com/docs)

### Reviewer access

Use the six role accounts provided separately through the review portal. Sign in as Designer to upload a fictional pack, select its product and confirm analysis. Run packaging checks when extraction finishes. Open a finding to see its evidence. Use **Check reports & CSV** to inspect another snapshot or download a completed report. The first request can take about a minute after inactivity.

Use a new artwork for decisions. Leave the original A02 pair and labeled QA records intact. Sign out between roles. The Dashboard shows **Awaiting my review** to reviewers. Reject with a reason to return a version to design. Upload a corrected revision as Designer and run checks again. Review the evidence as Design Lead, Brand Manager, Regulatory, Quality and Print Vendor in order. Only the final human confirmation authorizes printing.

The browser sends a Supabase access token to FastAPI. The API checks its signature and claims, then reads the current active profile and application role from PostgreSQL. Health probes are public. Keep the demo private and use synthetic data.

## Local setup

Verified on Windows x64 with PowerShell 5.1, Python 3.14.7, uv 0.12.21, Node.js 26.13.0 and npm 11.20.0. Use Python 3.14 and the tested Node major version for reproducible results.

### Prepare PostgreSQL

From the repository root, install the backend and create a settings file only if one does not already exist.

```powershell
Set-Location backend
uv sync --locked
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set the following values in `backend/.env` or the host's secret settings. Pydantic Settings reads them lazily, with environment variables taking precedence. Only the project URL and publishable key belong in the browser.

| Setting | Value |
| --- | --- |
| `DB_HOST` | Session pooler hostname without a URL scheme |
| `DB_PORT` | 5432 for the session pooler |
| `DB_NAME`, `DB_USER` | Database and pooler username from the private connection settings |
| `DB_PASSWORD` | Original password, without URL encoding |
| `DB_SSLMODE` | `require` for encrypted transport, or `verify-ca` / `verify-full` with appropriate trust configuration |
| `SUPABASE_URL` | Hosted project HTTPS URL used to pin the Auth issuer |
| `SUPABASE_PUBLISHABLE_KEY` | Browser-safe key for the same project |
| `SUPABASE_SECRET_KEY` | Required on the trusted API server for private Storage and on the provisioning workstation. Never set in Vite |
| `SUPABASE_STORAGE_BUCKET` | `artworks` (default) |
| `GEMINI_API_KEY` | Server-only Gemini Developer API key from a free project. Leave empty for OCR-only partial results |
| `GEMINI_MODEL` | Defaults to `gemini-3.1-flash-lite`. Check image input, structured JSON and free-tier availability before changing |
| `TESSERACT_CMD` | Optional absolute path to the Tesseract executable when outside PATH |

Use a free test project and a migration connection that can create a schema. Run the following in `backend/` against the intended project.

```powershell
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
```

Revision `0001_product_master` creates the `packproof` schema, its version table and three catalogue tables. Product codes are unique. Ingredients and claims reference the product ID and have one-based positions. The composite primary keys index these ordered lookups. RLS is enabled and Supabase client grants are revoked. The backend connection must have appropriate database access. See [Supabase's guide to grants and RLS](https://supabase.com/docs/guides/api/securing-your-api). Use reviewed forward migrations for changes. No startup migration or destructive downgrade is provided.

Revision `0002_identity` adds `profiles` keyed by the Supabase Auth UUID and `user_roles` with one role per profile. Both tables use the same private schema, RLS and restricted grants. The administrator creates the association using the Auth Admin response. No application triggers or migrations change managed Auth tables.

Revision `0003_artwork_versions` links each artwork to a product and each immutable version to an artwork and uploading profile. The version number is unique within the artwork. The highest number is current. A PostgreSQL trigger rejects deletion and changes to file evidence. The initial status is `uploaded`. Review state lives separately in the reviews table.

Revision `0004_extraction_runs` adds a private run history with a JSONB evidence snapshot per completed attempt. It references the source version and requesting profile, records the digest, pipeline, model, timings and any sanitized error code, and protects finished attempts against update and delete.

### Prepare text recognition

Install Tesseract 5 and English language data separately from the Python packages. On Windows run `tesseract --version` and `tesseract --list-langs` and check for `eng`. If missing, use `winget install --id UB-Mannheim.TesseractOCR --exact`. The backend also checks the standard installation under Program Files. On Debian or Ubuntu install `tesseract-ocr`, `tesseract-ocr-eng` and `libgomp1` in the runtime image, run the same checks, and ensure the process has writable temporary storage. Linux hosting has not been tested.

Use only fictional challenge content. The configured Google Gen AI client sends the original image bytes and a fixed transcription schema to the Gemini Developer API on explicit request. No product master, storage link or filename is included. Consult [Google's free-tier terms and pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite). Do not enable billing. Keep HTTP debugging off. Use the same model and Tesseract configuration across workers.

### Configure private Storage

In the same Supabase project create a **private** bucket named `artworks`. Limit it to 10 MiB (10,485,760 bytes) and MIME types `image/png` and `image/jpeg`. Keep public access off and grant no direct client object access. The API uses the server secret for Storage requests. Restrict that key to trusted infrastructure. Keep HTTP bodies, authorization headers and signed links out of logs and analytics.

### Configure Auth and provision the demo

Use a private free-tier project with the email provider enabled and ES256 signing keys. In [Supabase Auth settings](https://supabase.com/docs/guides/auth/general-configuration) turn off **Allow new users to sign up** for an invite-only demo. This project-level setting requires dashboard or management access. PackProof exposes no registration or role assignment endpoint. A Supabase account alone cannot read business data.

After migrating, run the following once from `backend/` on a trusted administrator machine.

```powershell
uv run --locked python -m app.provision
```

The command creates one fictional account per role and confirms each email through the [Supabase Auth Admin API](https://supabase.com/docs/reference/javascript/auth-admin-createuser). No invitation emails are sent. It stores individual random passwords in ignored `backend/.private/demo-credentials.json`. Restrict this directory to the operator. Open the file locally in an editor and copy only the account email and password pairs into the challenge portal's reviewer-access field. Never publish the file, share the marker or include credentials in screenshots or recordings.

Retain the file for reruns. The script verifies an administrator-controlled marker before reusing accounts. If the file is lost, an existing identity differs or a profile was deactivated, stop for administrative review. The script deliberately avoids resetting passwords or overwriting access decisions.

All six roles can read the catalogue. The designer sees **Design access** and reviewers see **Review access** with their assigned responsibility. The role vocabulary is `designer`, `design_lead`, `brand_manager`, `regulatory`, `quality` and `print_vendor`. Future write routes must enforce allowed roles in FastAPI and check version ownership and workflow state separately.

### Seed a new environment

Run the seed once from a trusted workstation with access to the fictional CSV. No sample inputs or database credentials are bundled. In `backend/` use the original file locally, or supply an absolute path to a privately transferred copy.

```powershell
uv run --locked python -m app.seed ../challenge/03-pack-artwork-checker/data/product_master.csv
```

For a checkout without the assignment directory, place the authorized CSV in ignored `backend/seeds/product_master.csv` and run `uv run --locked python -m app.seed seeds/product_master.csv` from `backend/`. The seed may run separately from the server. A deployment using the seeded database needs neither the CSV nor the challenge directory.

The UTF-8 file must have exactly these headers, in any order.

```csv
product_code,product_name,variant,net_quantity,mrp_inr,ingredients_in_order,approved_claims
```

All fields are required. Quote comma-containing fields and separate list entries with semicolons. Codes are trimmed and uppercased. Quantities must be positive with up to three decimal places and a unit of ml, l, g or kg. Prices must be positive INR amounts with up to two decimal places. The importer validates the file before writing and commits new records together. Repeating the supplied seed should report zero inserts and eight unchanged products. Duplicates in the input or conflicts with stored values stop the batch. Omitted records are left alone.

### Start the API

Open a terminal at the repository root.

```powershell
Set-Location backend
uv run --locked uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open the [interactive API docs](http://127.0.0.1:8000/docs) for response schemas. Business routes require an Authorization header with a bearer access token. A missing or invalid token returns HTTP 401. An authenticated subject without an active mapped profile receives HTTP 403. Database or key service outages return sanitized HTTP 503 responses.

| GET endpoint | Result |
| --- | --- |
| [`/health`](http://127.0.0.1:8000/health) | Process liveness, independent of configuration and database |
| [`/health/db`](http://127.0.0.1:8000/health/db) | Database round trip, HTTP 200 with `{"status":"ok"}` on success |
| `/api/v1/auth/me` | Verified user ID, email, display name and trusted application role |
| [`/api/v1/products`](http://127.0.0.1:8000/api/v1/products) | Array of summaries by product code, empty before seeding |
| `/api/v1/products/{product_code}` | Summary with ordered ingredients and claims, HTTP 404 for unknown codes |

Quantities and MRPs are decimal strings. The session pool is limited to two connections per process with no overflow. Account for all worker processes before scaling.

#### Artwork API

All paths below are relative to `/api/v1/artworks`. Only designers can POST. Use multipart form data with one `file`. Both writes return HTTP 201 with version metadata. Each version records the source name, original byte count, detected MIME type, pixel dimensions, SHA-256, uploader, status and timestamp.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | base | Latest version of each artwork, newest uploads first |
| POST | base | Create with `product_code` and `file` |
| GET | `/{id}` | Product and current version |
| POST | `/{id}/versions` | Append with `base_version` (current number) and `file` |
| GET | `/{id}/versions` | History, newest first |
| GET | `/{id}/versions/{version_id}` | Metadata for one version of this artwork |
| GET | `/{id}/versions/{version_id}/preview` | [Temporary signed link](https://supabase.com/docs/reference/javascript/storage-from-createsignedurl) and expiry in seconds |

PNG and JPEG files must match their extension and declared type, decode as one static image, and fit within 10,000 pixels per side and 25 megapixels total. The multipart request allows 64 KiB for framing beyond the 10 MiB file limit. Errors include 404 for missing resources, 409 for stale revisions, 413 for size, 415 for unsupported types, 422 for invalid input and 502/503 for provider failures. After a conflict, refresh and review the latest file before revising it.

The API stores the original bytes under a new UUID path with overwrite disabled. PostgreSQL stores a private path. A signed link grants anyone holding it access for 60 seconds. Never share links. Select the version again or use Retry to request another link.

Database and Storage writes have separate failure modes. The API removes the new object after a confirmed pre-commit failure. If a network interruption leaves the result uncertain, check the library before resubmitting. For operator reconciliation, find the version UUID in the server warning, compare the exact bucket path with `packproof.artwork_versions` after the transaction has resolved and preserve all referenced files. Automatic background cleanup is outside this release.

The API verifies the signature using the configured project's [public signing keys](https://supabase.com/docs/guides/auth/jwts). It requires the configured issuer, authenticated audience, subject, session ID, issue time and expiry. Signing keys are cached for five minutes. Local JWT verification means an already-issued token may remain valid until expiry after sign-out. Deactivating the private profile blocks the next authorized request. Client state and editable metadata cannot grant a role.

#### Extract a single version

Open **Artworks**, choose a version, confirm that it is fictional challenge material and select **Analyze artwork**. Other roles can inspect completed runs. Select a field to see matching OCR words and confidence, or expand **Raw OCR text**. The interface separates an absent declaration reported by the model from unreadable text, uncertain matches and disagreements. A complete run means both extractors returned usable output. Reviewers should verify the readings against the source.

All paths below are relative to `/api/v1/artworks/{artwork_id}/versions/{version_id}/extraction`. Use the existing bearer access token. The server resolves the version within its parent before reserving work.

| Request | Result |
| --- | --- |
| POST base with `{"confirm_fictional":true}` | Designer only. 202 for a new attempt, 200 for an active or successful one |
| GET base | Current run status for this model and pipeline, or JSON null before analysis |
| GET `/result?run_id={uuid}` | Run metadata and evidence for a specific successful or partial attempt |
| POST `/retry` with `{"confirm_fictional":true,"run_id":"<latest-run-uuid>"}` | Designer only. 202 for an eligible retry following failure, interruption or partial extraction |

Missing resources return 404. Stale retries, duplicate reservations and unavailable results can return 409. The UI polls every two seconds during processing. Network and transient Gemini server errors receive one delayed retry. Quota errors stop immediately. With usable OCR, a model failure returns partial evidence. Missing or damaged source data stops before model access. Resolve the underlying cause before retrying.

The worker runs in the API process. A restart may interrupt an active task. After five minutes the status endpoint treats it as interrupted and a retry closes the abandoned run. The browser never resubmits automatically. A completed result survives restart. Keep a single worker on small instances. Bump `PIPELINE` in `backend/app/extraction/service.py` when changing OCR settings, prompts, schemas or matching logic. Stored evidence stays accessible by run ID.

#### Check a version

Migration `0005_validation_reports` adds saved checks. Choose a version with completed or partial extraction and select **Run packaging checks**. Open the product match to see how the title and supporting fields compare with other candidates. Each finding shows its rule number, observed text, expected value and reason. Use **Show on artwork** for available locations or **Text size evidence** for measured digits. A missing item may have no location. Review uncertain readings against the original even if there are zero confirmed issues.

All active mapped roles can use these routes under `/api/v1/artworks/{artwork_id}/versions/{version_id}/validation`.

| Method and input | Result |
| --- | --- |
| GET `?run_id=<uuid>` | Current report or JSON null when no check exists for these inputs |
| POST with `{"run_id":"<uuid>"}` | Compute or reuse a report from the saved run and server-side product master |
| GET `/{report_id}` | Retained snapshot for this version, including earlier catalogue and engine versions |

An unknown or mismatched resource returns 404. Evidence that is unavailable or fails the version digest check returns 409. Requests require an authenticated account and active role. Checks use no additional AI requests. Partial extractions produce only manual review items.

The engine compares the observed title, variant, ordered ingredients, quantity and price to the catalogue independently of the upload selection. It checks declarations, spelling, relative type size and claims under the exercise rules. Unresolved identity withholds catalogue comparisons. Size measurements approximate visible glyph height in image pixels. Reviewers should inspect unusual layouts, limited evidence, near matches and new paraphrases. See [the build log](BUILD_LOG.md) for thresholds and evaluation.

Report snapshots are append-only and keyed by extraction run, engine revision and the digest of the selected code and ordered catalogue. Bump `ENGINE` in `backend/app/validation/report.py` when check behavior changes. The original version remains reachable through the immutable run. The [evaluation CSV](output/check_results.csv) covers A01–A12 only. The revised A02 is evaluated separately.

#### Review a version

Apply migrations through `0006_review_history` before starting the new API. Stop older API processes that can still upload without creating review records. Use **Artworks** and **Awaiting my review** to find the current stage. Designers can filter for **Returned to design**. Select a version to inspect its stage tracker, prior actions, evidence, actor names, role snapshots, notes and timings. Use **Refresh review** after another user acts. The review panel also refreshes every 30 seconds.

| From | Permitted action | Result |
| --- | --- | --- |
| New upload or revision | Designer submits through the existing upload route | Design Lead |
| Design Lead | Review design and approve this stage | Brand Manager |
| Brand Manager | Approve | Regulatory |
| Regulatory | Approve | Quality |
| Quality | Approve | Print Vendor |
| Print Vendor | Confirm printability | Ready to print |
| Any pending stage | Assigned reviewer rejects with a reason | Returned to design, closed for this version |
| Any current version | Designer submits a newer revision | Prior version superseded, including any previous print authorization |

Only an active mapped user in the current role can decide. Uploader identity bars approval even after a role change. No reopening, skipping, editing or deleting past decisions. A designer corrects a rejection through **Upload revision**. The previous version keeps its original outcome and times in **Review history**.

**Evidence policy.** Review begins at upload. An assigned reviewer may reject immediately. Missing, failed or partial analysis and missing current checks block approval. For any uncertain readings, each approving reviewer must acknowledge the report and describe the evidence reviewed. A Design Lead may forward a known issue with a note for brand review. Confirmed issues block all later approvals. A changed report after sign-off requires fresh review on a new upload. A previous final decision remains in history while the API withholds print eligibility if its report is no longer current. Always use `printable_version_id` on the latest version before printing.

**API.** Use the existing bearer token. Routes below are relative to `/api/v1/artworks/{artwork_id}/versions/{version_id}/workflow`.

| Request | Response |
| --- | --- |
| GET | Ordered stages, current role, allowed actions, evidence ID, block reason, pending and total milliseconds, chronological events and print eligibility |
| POST `/approve` | Advance one stage after rechecking identity, version, stage and evidence |
| POST `/reject` | Record the reason and end the review |

Send the last GET's `cursor` and `report_id` (null when absent), plus `comment` and `acknowledged`. The cursor identifies the last event. For rejection, supply a reason with at least one letter or digit. For findings, an approval requires `acknowledged: true` and a note. Use `GET /api/v1/artworks/{artwork_id}/versions/{version_id}/validation/{report_id}` to retrieve a historical snapshot. The API returns 401 for unauthenticated requests, 403 for denied actions, 404 for unknown associations, 409 for conflicts or missing prerequisites and 422 for invalid input. After a conflict or lost response, read history before deciding again.

Review events use server UTC timestamps. A pending duration starts at submission or the preceding approval. Total duration stops at the first terminal transition. Older uploads received an initialization event at migration time. Historical uploads without a known start have no inferred duration.

### Dashboard and reporting

Sign in and select **Dashboard**. Choose a count or use the queue selector to open an artwork. Reviewers can jump to **Awaiting my review**. Designers can open returns for revision. The dashboard refreshes on entry, focus, manual refresh and every minute while visible, or every five seconds during active extraction. Uploads, extraction, checks and review decisions invalidate cached summaries. Refresh before relying on a recently changed queue. The API checks permission again at decision time.

| Metric | Definition |
| --- | --- |
| Artworks and versions | One row per artwork using its highest version number. Total versions includes all revisions. |
| Awaiting review | Current state is one of the five reviewer stages, even if checks still block approval. The personal queue uses the server’s permission to act on that stage. |
| Returned to design | Current version rejected. The designer must submit a revision. |
| Ready to print | Current version ID equals the workflow’s printable_version_id. Previously approved versions with changed evidence are held. |
| Awaiting checks | No successful current extraction with a matching saved report. Failed, partial and running attempts belong here. Missing counts remain unavailable. |
| Confirmed issues and no confirmed issues | Completed checks split by presence of at least one issue. The charts count individual confirmed findings by error code and rule chapter. Bar lengths are relative to the largest count in each chart. |
| Manual review | Completed check has manual items. This can overlap either confirmed category. Human notes leave automated uncertainties intact. |
| Last activity | Latest upload, stage event, current extraction start or finish, or current check timestamp for that version. |
| Stage workload | Current pending count and oldest elapsed wait since stage entry. Decisions count approvals plus rejections across all versions. Rejections are shown separately. Mean and longest completed durations use recorded stage entry to decision, excluding pending, initialization and supersession as decisions. Missing durations display a dash. |
| Version duration | First known entry through the first terminal event, or through server observation time while pending. Inspect older versions in **Version history**. Times use server timestamps and display in the browser’s local time zone. |

FastAPI reads PostgreSQL on demand. SQL groups by artwork and ranks runs of the configured model and pipeline by start time then ID. The current check must match the image hash, run, validation engine and catalogue digest including the selected product. Batches of checks and ordered events feed the same workflow calculations as the detail view. No dashboard tables, workers or extra model requests are needed. The full queue and event history are processed in memory at challenge scale.

| Authenticated GET | Result |
| --- | --- |
| `/api/v1/dashboard` | Current queue, counts, defect breakdowns and stage timings |
| `/api/v1/artworks/{artwork_id}/versions/{version_id}/reports` | Check index including historical snapshots |
| `/api/v1/artworks/{artwork_id}/versions/{version_id}/reports/check.csv` | Current UTF-8 CSV. Add `?report_id={uuid}` for a specific saved check |

Choose **Check reports & CSV** on the selected version. Pick a snapshot to inspect its engine, product match, timestamp, findings and available image evidence. The human state shown belongs to the version. Review history identifies each decision’s exact report. **Download CSV** uses an authenticated request and a temporary browser URL. A mismatched parent or snapshot returns 404. Missing checks and incomplete extractions cannot be exported and return 409. Downloads are private and marked no-store. Protect downloaded local copies.

The header is `artwork,error_type,detail`. The first column identifies the file, artwork and version. Confirmed defects retain their saved rule order and classifications. Each review finding gets a `MANUAL_REVIEW` row, followed by distinct uncertain fields in sorted order unless already covered by a review finding. An unresolved match also prevents a clean result. Only a completed, matched check without findings or uncertainty gets `NONE`. This conveys no print permission.

The CSV writer quotes separators, quotes and line breaks. A leading apostrophe protects cells beginning with formula operators, controls or invisible formatting characters, including after whitespace and Unicode compatibility normalization. Import as UTF-8 text. Use the original snapshot for exact unprefixed data. Attachment names contain server identifiers and version numbers only.

The separately reviewed submission [output/check_results.csv](output/check_results.csv) covers the twelve original images. It excludes the revised image and keeps manual findings separate. Runtime downloads preserve uncertainty even when the submission has a reviewed NONE row.

### Start the client

In a second terminal at the repository root, run the following.

```powershell
Set-Location frontend
npm.cmd ci
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
```

Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` in `frontend/.env.local` to the browser-safe values for the same project. Never copy the complete backend environment file. Start Vite from `frontend/`.

```powershell
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [PackProof](http://127.0.0.1:5173) and sign in. The header reports API liveness. Use **Artworks** to search by product, code or filename, filter by revision history and open a version. As a designer choose **Upload artwork**, select a product and drop or browse for the image. Open that artwork and choose **Upload revision** to keep both versions together. The client restores your session after a refresh. Use **Sign out** on shared devices. A production host will need an SPA fallback for direct navigation.

The Vite proxy preserves `/api/v1/` routes and maps `/api/health` to `/health` on the backend. The default `VITE_API_BASE_URL` is `/api`. A future production gateway must handle both paths. Browser variables are public.

## Verification

Run these checks after installing both projects. Start from the repository root.

```powershell
Set-Location backend
uv run --locked python -m pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv pip check

Set-Location ../frontend
npm.cmd run lint
npm.cmd run format:check
npm.cmd test
npm.cmd run build
```

The browser test starts its own servers. Stop any running copies on ports 8000 and 5173 first. In `frontend/`, use an installed Chrome browser with the following commands.

```powershell
$env:PLAYWRIGHT_CHANNEL = 'chrome'
npm.cmd run test:e2e
```

The default browser suite uses synthetic identities. Set `$env:LIVE_CATALOG = '1'` before the browser command to exercise Supabase sign-in, page refresh, the seeded catalogue and logout with the local manifest. Also set `$env:LIVE_ARTWORK = '1'` to inspect existing private previews when at least one revised artwork is present. The browser tests simulate writes. Keep tracing, video, screenshots and verbose request logging off for live checks. Never share browser state or test artifacts. Pytest uses local signing keys, mocked provider calls and temporary SQLite databases. Check Alembic separately against PostgreSQL.

Also set `$env:LIVE_EXTRACTION = '1'` with both live flags to check existing extraction results for the original A02 pair in the private test workspace. This opt-in test selects the original fixture by revision filename. It reads results without requesting new model work. The application itself has no filename-based selection logic.

Set `$env:LIVE_VALIDATION = '1'` together with all three live flags to inspect the two saved A02 reports, rule evidence and measurements. For local Pytest install Tesseract with English data first. The validation suite renders new examples, runs real OCR and supplies controlled semantic transcripts. It makes no Gemini requests.

Set `$env:LIVE_REVIEW = '1'` with the other live flags only for the initialized A02 demonstration pair before decisions. This checks that the previous version is historical, the current one awaits Design Lead, and the designer cannot approve. Use disposable records for write scenarios. The API tests use SQLite, synthetic identities and controlled evidence. PostgreSQL-specific verification is documented in the build log.

Set `$env:LIVE_REPORTS = '1'` with the other live flags for the original two-version pair with both saved engine revisions. This checks current dashboard counts across all records, original and revised files, historical report selection and browser downloads. It does not request extraction or submit decisions.

With the channel unset, Playwright uses its managed Chromium browser. Install that browser with `npx.cmd playwright install chromium` if needed.

## Repository guide

| Path | Purpose |
| --- | --- |
| `backend/app/` | FastAPI, token verification, access dependencies, models, provisioning and seed commands |
| `backend/migrations/` | Alembic configuration and forward revisions |
| `backend/tests/` | Isolated API, settings, importer and rollback tests |
| `frontend/src/` | React UI, query client, HTTP validation and unit tests |
| `frontend/e2e/` | Browser tests for status, catalogue states and live records |
| [BUILD_LOG.md](BUILD_LOG.md) | Decisions, verification, corrections, costs and remaining work |

## Production configuration

The deployed frontend uses `VITE_API_BASE_URL=https://packproof-api.onrender.com/api`. The backend accepts the browser origin `FRONTEND_ORIGIN=https://packproof-neon.vercel.app`. Verify [database readiness](https://packproof-api.onrender.com/health/db) separately from liveness. The table below documents the deployment recipe. Preserve the existing Supabase project and private Git repository. Do not add payment details, enable billing, run a seed, or run migrations at startup.

### Provider settings

| Setting | Render API | Vercel SPA |
| --- | --- | --- |
| Source | Private GitHub repository, main | Same private repository, main |
| Plan | Free web service, one instance | Hobby only if eligible |
| Suggested name | packproof-api | packproof |
| Root directory | `backend` | `frontend` |
| Runtime | Docker, Linux amd64 | Vite, Node 26.x |
| Build | Context `.`, Dockerfile `./Dockerfile` relative to root | `npm ci`, then `npm run build` |
| Start or output | Use image CMD. No command override or pre-deploy hook | `dist` |
| Routing | Health check `/health`, provider PORT, region nearest existing database | `vercel.json` rewrites SPA links to `/index.html` |
| Release | Keep auto-deploy off during verification | Production environment only. No preview origins in CORS |

Render [monorepo paths](https://render.com/docs/monorepo-support) depend on the service root. Check the [Free limits](https://render.com/docs/free) and [compute plan](https://render.com/docs/compute-plans) before proceeding. The documented trial offers 512 MB and 0.1 CPU. The workspace shares 750 free hours per month plus separate bandwidth and build quotas. After 15 idle minutes a wake can take around a minute. Disk changes disappear on restart. Budget 90 seconds for the initial health or authenticated read and retry from the UI if needed. Render's [HTTP limit](https://render.com/docs/render-vs-vercel-comparison) is 100 minutes. Extraction returns 202 and continues within the process. A request limit does not guarantee that a background task survives shutdown.

Check [Vercel Hobby eligibility](https://vercel.com/legal/terms) and [private Git restrictions](https://vercel.com/docs/git) first. Confirm personal or non-commercial use. The repository is user-owned. Keep GitHub app access limited to this repository. The build follows [Vite SPA routing](https://vercel.com/docs/frameworks/frontend/vite) and [Node availability](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions). If Hobby is ineligible, evaluate [Cloudflare Pages Free](https://developers.cloudflare.com/pages/platform/limits/) separately before switching. No paid fallback is authorized.

### Environment inventory

Use provider settings. Keep all server-only values out of frontend builds. Local availability was checked without printing credentials. Retain existing values unless specified.

| Name | Scope and sensitivity | Source | Local state and deployment |
| --- | --- | --- | --- |
| DB_HOST | Backend required, private | Supabase Connect, Session pooler host | Present, reuse |
| DB_PORT | Backend required, configuration | Same connection | Present, reuse 5432 |
| DB_NAME | Backend required, private | Same connection | Present, reuse |
| DB_USER | Backend required, private | Same connection | Present, reuse pooler username |
| DB_PASSWORD | Backend required, secret | Existing database credential | Present, reuse |
| DB_SSLMODE | Backend required, configuration | TLS policy | Present, keep require or correctly configured stronger verification |
| SUPABASE_URL | Backend required, public identifier | Existing project API settings | Present, reuse |
| SUPABASE_SECRET_KEY | Backend required for private Storage, secret | Existing Supabase API keys | Present, reuse on backend only |
| SUPABASE_PUBLISHABLE_KEY | Local integration tooling only, public | Same project API keys | Present, omit from Render runtime |
| SUPABASE_STORAGE_BUCKET | Backend optional, configuration | Existing private bucket | Default artworks, omit or retain |
| GEMINI_API_KEY | Backend required for combined extraction, secret | Existing free-tier Google AI Studio project | Present, reuse after checking quota |
| GEMINI_MODEL | Backend optional, configuration | Existing model choice | Default gemini-3.1-flash-lite, retain |
| TESSERACT_CMD | Backend optional, configuration | Linux executable lookup | No override, leave unset. Never copy a Windows path |
| FRONTEND_ORIGIN | Backend required for cross-origin hosting, public | Stable Vercel production origin | Absent locally. Set exact HTTPS scheme and hostname without a path or trailing slash |
| PORT | Backend provider setting, public | Render | Local Docker fallback 10000, let Render supply |
| VITE_API_BASE_URL | Frontend required on Vercel, public | Render public service URL | Replace local /api with https://&lt;api-host&gt;/api |
| VITE_SUPABASE_URL | Frontend required, public | Supabase project URL | Present, reuse |
| VITE_SUPABASE_PUBLISHABLE_KEY | Frontend required, public | Supabase publishable key | Present, reuse |

Vercel supplies `VERCEL=1` for the production configuration check. Frontend settings are compiled into the bundle and require a rebuild after changes. The Dockerfile supplies PATH, TMPDIR, PYTHONUNBUFFERED, PYTHONDONTWRITEBYTECODE, OMP_THREAD_LIMIT, OPENBLAS_NUM_THREADS and MALLOC_ARENA_MAX. No manual settings are needed for these. No secret build arguments are referenced. Keep access logs, browser traces and credential recording disabled.

### Linux build and recovery gates

From the repository root on an authorized Docker machine, test the no-secret image first.

```sh
docker build --platform linux/amd64 -t packproof-api:local backend
docker run --rm packproof-api:local tesseract --list-langs
docker run --rm --memory=512m --cpus=0.1 -e PORT=10000 -p 127.0.0.1:10000:10000 packproof-api:local
```

Check `/health` for liveness. Without database configuration `/health/db` should return 503. Corresponding readiness with real backend settings must return 200. The image uses [Bookworm Tesseract](https://packages.debian.org/bookworm/tesseract-ocr) and [English data](https://packages.debian.org/bookworm/tesseract-ocr-eng). Confirm actual OCR output and coordinates. Linux recognition can differ from Windows. Measure the entire container under representative and high-resolution workloads. See BUILD_LOG.md for Windows measurements. There is no local Docker runtime on the preparation machine.

If the Linux trial fails, the verified Windows backend can support an attended demonstration with a separately authorized [Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) at no additional hosting cost. It requires an awake machine, creates a public endpoint and has a temporary URL without an uptime guarantee. A URL change requires rebuilding the client. This fallback cannot guarantee continuous reviewer access. No tunnel was created.

Keep one worker. The database pool has two connections, no overflow, a five-second checkout timeout, pre-ping and a ten-minute recycle. The [session pooler](https://supabase.com/docs/guides/database/connecting-to-postgres) uses port 5432. [Nano defaults](https://supabase.com/docs/guides/platform/compute-and-disk) include 60 database connections, 200 pooler clients and a pool size of 15. Client TLS was confirmed via libpq. The separate pooler-to-PostgreSQL hop reported no SSL in pg_stat_ssl. Confirm provider controls if an end-to-end TLS assurance is necessary.

One extraction runs at a time, with up to 30 seconds to acquire its slot. Storage uses 25-second HTTP timeouts, OCR has a 45-second timeout and Gemini has a 45-second request timeout with one bounded retry for transient failures. A 429 is never retried automatically. Recheck [model pricing](https://ai.google.dev/gemini-api/docs/pricing) and [project quotas](https://ai.google.dev/gemini-api/docs/rate-limits) without enabling billing. OCR-only partial results cannot authorize print. Private preview links last 60 seconds. Retry preview to request a fresh URL.

A hard stop may discard temporary files and the in-memory task. After five minutes an expired running lease appears interrupted. A designer can explicitly retry the latest attempt. The reservation closes stale rows and keeps previous evidence. Successful results are reused for unchanged inputs. Even with these guards, a provider request whose response was lost may consume quota again on manual retry. No background replay runs on boot.

### Deployment verification checklist

1. Confirm free accounts, quotas and GitHub access. Keep registration disabled. Use the latest reviewed commit. Validate Docker on Linux or use the first authorized Render build as the container gate.
2. Configure Render with the backend settings. Leave FRONTEND_ORIGIN unset until the stable frontend URL is known. Verify both health endpoints, region, memory, startup logs and database access. Never run a migration or import automatically.
3. Configure the Vercel production build with the three public variables, including the Render origin plus /api. Set the resulting stable frontend origin on Render and restart. Review the Supabase Auth Site URL and allowed redirects. Use only intended URLs. Email/password login does not require a new OAuth callback.
4. Confirm preflight restrictions, login, refresh, private image access, artwork history, dashboard, historical reports, authenticated CSVs and logout across real origins. Preserve the existing A02 pair.
5. On a separate fictional artwork verify fresh extraction, OCR quality, recovery after interruption, validation, rejection, revision and all five human approvals using the six accounts. Verify after restart and after idle wake. If memory or timeouts fail, pause release, review measurements and roll back to the verified revision without changing hosted data. No paid upgrades.
