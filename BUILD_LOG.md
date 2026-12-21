# PackProof build log

## 20 December 2026 · Phase 1

### Problem and users

A packaging team can spend days reviewing a label and still send the wrong revision to print. A designer needs to know what to fix and where. A reviewer needs the relevant rule, the evidence and the decision history. The print vendor needs a single version that has passed every required human review.

This first milestone establishes the connection between the web client and API. It does not yet decide whether any artwork is printable.

### How the current system works

```text
React status page
    │  TanStack Query requests GET /api/health
    ▼
Vite development proxy
    │  GET /health
    ▼
Uvicorn → FastAPI → Pydantic response
    │  HTTP 200 with {"status":"ok"}
    ▼
Browser validates the response and shows status or retry
```

The planned artwork path is separate from this liveness check.

```text
Authenticated upload → private file + version record
                              ↓
          Multimodal extraction + OCR locations
                              ↓
      Product match → rule checks → findings and evidence
                              ↓
              Human review → decision history → report
```

### Decisions and assumptions

- **One backend and one shared client.** Separate services would add more deployments and network failure points. A modular API keeps workflow transactions together and gives all roles one place to see the same version. The API will enforce permissions.
- **Model observations and deterministic checks.** A model can read varied layouts and help interpret paraphrases. Exact prices, quantities, ingredient order and permitted state transitions should be reproducible in Python. OCR geometry can support highlights and size comparisons. Low-confidence evidence needs explicit review. Only the required human approvals can authorize printing.
- **Local proxy.** The browser can use a relative route in development without permissive cross-origin settings. A production host will need a matching route or an explicitly configured API origin.
- **Separate liveness from readiness.** An API process can respond even when a database or model is unavailable. The first endpoint checks the process alone.
- **Submission scope.** Treat the revised example as a version-history case. The eventual batch export covers the twelve original artworks. No placeholder findings have been generated.

### Cases and verification

- Reviewed all eight product records and thirteen two-panel images locally. Quoted commas inside CSV cells, wrapped text, repeated quantities, tiny print and different address types need explicit handling. These are observations for future tests.
- The client handles initial loading, a valid response, a failed request and manual retry. A five-second timeout bounds each request. A successful HTTP status with an unexpected body, including an HTML fallback, fails the check.
- Verified Python dependency consistency, Ruff lint and formatting, one Pytest contract test and an independent HTTP 200 from a running Uvicorn server.
- Verified a clean npm install, ESLint, Prettier, four Vitest cases and the TypeScript/Vite production build. One Playwright test in Chrome simulated an outage, restored access and confirmed the real response through the proxy.

### What failed and where AI assistance needed correction

The initial AI-generated API test used FastAPI's TestClient with HTTPX. The installed Starlette version raised a deprecation warning. Switching to HTTPX's asynchronous ASGI transport kept the contract test warning-free without another client dependency.

The first AI-generated browser test intercepted only one request. The page was already online when the assertion expected an outage. The corrected test holds all health requests at HTTP 503 until the error appears, removes the interception and verifies the status code, response body and visible recovery after retry.

### Limitations and next work

There is no persistent catalogue, identity, storage, extraction, validation, review workflow, audit trail, CSV output or deployment yet. The production bundle was built locally. Hosted routing, unseen inputs and reviewer access remain untested.

Next, create a PostgreSQL migration and an idempotent product importer. Test ordered ingredients, quoted values, invalid rows and a repeated import before matching artwork to those records. Then add authenticated version storage and work through checks and human decisions.

### Running cost

The local health check costs **$0 in external API calls per run**. No model calls, paid services or hosting resources were used. Hosting spend so far is **$0**. Measure requests, token usage, retries and storage on real test runs before estimating the cost per artwork. Keep services within free quotas with billing disabled.

## 20 December 2026 · Phase 2

### Database boundary

The first migration creates a separate PostgreSQL schema for the catalogue and Alembic history. This keeps application tables out of the default public schema. Direct Supabase client grants are revoked and row-level security is enabled. An owner connection can bypass row policies, so the API uses read-only transactions. Identity and role checks remain future work.

A preflight verified TLS on the session pooler and an unused schema. After migration, Alembic reported no schema differences. Read-only queries confirmed RLS on all four tables and no schema or table privileges for the three Supabase client roles. The API pool allows two connections per process with no overflow to limit idle sessions.

### Seeding and validation

A private UTF-8 CSV goes through a strict CSV reader, then quantity, price and ordered-list validation, then one SQLAlchemy transaction. Repeated rows across runs are compared using exact decimal values and ordered text. A changed existing record stops the import so a seed cannot silently rewrite a reference value. The running app only needs the database.

The first Supabase import inserted eight products. The second left all eight unchanged. An independent SQL read matched every source field including 56 ingredient entries and 24 claims. Synthetic tests used an isolated in-memory database, including a simulated failure after the parent inserts to verify rollback. No invalid input was applied to hosted records.

### Read API

The browser can request summaries and then fetch the selected product with both ordered lists. The API returns decimal strings. A separate database probe executes a single query while the original health check stays independent. The live server returned all eight matching details and a 404 for an unknown code. Isolated failure tests confirmed generic 503 responses. The routes are read-only and currently unauthenticated, so the API must stay private.

### Product master view and corrections

```text
React product list → Vite proxy → FastAPI → read-only session → PostgreSQL
Expand row → product detail query → ordered ingredients and approved claims
Private CSV → seed CLI → validate all rows → transactional insert or no change
```

TanStack Query fetches details when a row opens. A separate liveness indicator keeps a database outage distinguishable from a process outage. The original proxy stripped the API prefix from every request. That would break the versioned routes, so only health paths are rewritten.

The first AI-written browser test used Promise.withResolvers, which the configured ES2022 library does not support. TypeScript caught it even though Chrome ran the test. A standard Promise now holds the simulated request until the loading message appears. The target stayed at ES2022.

Final local checks passed with 31 Pytest cases, four Vitest cases, four Playwright tests in Chrome, Ruff, ESLint, Prettier and the production frontend build. Browser checks included all eight database records and their expanded lists. Synthetic states covered retry, an empty list and a 360-pixel viewport.

### Limits, next work and cost

A clean archive of the tracked backend served the eight products using environment settings alone. Creating a fresh database still requires a private copy of the seed file. The importer deliberately has no edit or deletion mode. SQLite tests cover isolated error cases, while successful migration and reads were exercised against the hosted PostgreSQL project.

The app has no user authentication yet. Keep it private until verified identities and server-side permissions are implemented. Artwork uploads, automated checks, approval decisions, reports and live app deployment are pending.

Estimated additional spend for this phase is $0 on the provisioned free tier. No billing was enabled, no paid service was requested and no model calls were made by the application. Database storage and reads consume the project's existing quota.

## 20 December 2026 · Phase 3

### Identity schema

The second migration adds profiles and one role mapping per Supabase user ID. The profile can be deactivated independently of Auth. A database constraint limits the mapping to six application roles. The schema stays separate from managed Auth tables. RLS and revoked client grants were verified on all six PackProof tables after migration. All eight products remained present.

### Demo provisioning

An administrator runs a local command that generates six independent passwords and stores them outside Git. The official Auth Admin endpoint confirms the addresses at creation without sending email. The first run created six accounts and the second found all six unchanged. An administrator-set marker prevents an unrelated account at the same address from acquiring access. The command inserts missing profiles in one transaction and stops on role conflicts or deactivation. An interrupted Auth batch can be retried with the original local manifest.

### Server authorization and an intermittent login error

FastAPI verifies the project signature with PyJWT and the configured Supabase JWKS. It checks ES256, issuer, authenticated audience, expiry, session ID and subject before loading an active profile and role. Role hints in requests or editable metadata do not affect the lookup. The catalogue and identity routes require access. Both health probes remain public.

The first live run intermittently returned 401 immediately after login. A diagnostic measured the signed issue time about 82 milliseconds ahead of the local clock. I added two seconds of clock tolerance and explicitly retained strict expiration. A regression test accepts a slightly future issue time and rejects a token expiring now. All six real accounts then passed on the first attempt, including role and catalogue checks. A wrong password was rejected. Negative token and role tests used ephemeral local signing keys and isolated databases.

### Shared sign-in and verification

```text
React sign-in → Supabase Auth → browser session
    ↓ access token
FastAPI → verify project signature and claims → active profile + role
    ↓
Identity and catalogue → shared workspace with role-aware navigation
```

The browser uses the official Supabase client for password sign-in, session storage and refresh. It clears private query data on account changes and checks that a 401 belongs to the current token before signing out. A production build warning identified a large shared bundle. Splitting the Supabase dependency into a separate bundle brought each below the warning threshold.

57 backend tests, 10 frontend unit tests and 8 browser tests passed. The live Chrome case signed in as a designer, refreshed the page, opened all eight products, checked both ordered lists, signed out and verified that a protected route redirected to login. Other browser cases used simulated identity responses or the public health endpoint. No live credential traces or screenshots were recorded.

### Remaining limits and cost

The dashboard still allowed new Supabase signups at the final settings check. The supplied Auth Admin credentials cannot change this project setting. Before sharing the demo, disable public signup in Auth settings. PackProof has no self-registration or role editing route. An Auth identity without a trusted active mapping receives 403. Access tokens validated locally may remain usable until expiry after sign-out. Disabling the profile denies new application requests.

The runtime bundle contained the expected public key and URL and no matching private settings or demo credentials. Estimated incremental spend is $0 on the existing free tier. No billing or paid resource was activated. Next work is private file upload and version history. Approval stages and artwork validation remain unimplemented.

## 20 December 2026 · Phase 4

### Private file and version schema

The Supabase bucket check returned private access, a 10 MiB limit and PNG/JPEG restrictions. The third migration adds product-linked artworks and version records with immutable file evidence. The newest committed version number identifies the current file. Each version starts as uploaded. The database rejects duplicate numbers within an artwork, and a PostgreSQL trigger protects version evidence. The migration check found no drift. All eight application tables retained RLS and restricted client grants.

### Private uploads and version API

Designers can upload originals and revisions. All six assigned roles can request a 60-second preview for a specific version. Pillow checked all 13 supplied images locally. The original bytes stay intact for later text and type measurements. To avoid tying up the two-connection pool, FastAPI releases the read transaction before Storage I/O. A duplicate revision number rolls back the SQL insert and triggers cleanup of only that request's object. An ambiguous commit requires checking for a durable row before any manual cleanup.

The isolated suite passed 76 tests. A two-writer SQLite race produced one 201 and one 409. Mock failures verified rollback, cleanup and preservation of older objects. On hosted Supabase, a designer uploaded A02 and A02_v2 to the same product-linked artwork. A fresh API process and Quality session recovered both versions, confirmed uploader, timestamps and dimensions, and downloaded byte-identical files with matching SHA-256 digests. Anonymous direct reads failed. No hosted failure injection or data resets were used.

### Shared library and browser verification

The library searches product names, codes and filenames and filters first or revised versions. Designers can drop or select a file, preview it locally, watch transfer progress and revise an existing record. The form remembers the version at the time it opens. Mutations do not retry automatically because a timeout could follow a successful write.

My first AI-assisted browser test called requestSubmit on a generic element. Chrome ran it but TypeScript rejected the build. I added an HTMLFormElement check and reran the build and tests. All 17 Vitest and 11 Chrome tests passed. Simulated writes covered mobile layout, duplicate submission, revision conflict, file selection and drag-and-drop. The two opt-in Chrome checks used real sign-in, private previews and the seeded product master. Separately, an authenticated direct Storage request failed. A signed URL worked initially, failed after a 72-second wait and worked with a fresh signature.

### Additional failure checks

The first test setup raised a deprecation warning for the Starlette test client with HTTPX. I switched the artwork suite to the existing async HTTPX transport. That also let the size test stream a multipart body in separate chunks. All 80 backend tests passed without warnings. New isolated cases verified a failed first version rolls back its parent, a profile deactivated during transfer cannot complete the write and a failed object cleanup keeps provider details out of logs. Ruff, dependency checks, TypeScript, the production build, ESLint and Prettier passed.

### Current data flow, trade-offs and cost

```text
Designer → FastAPI role and image checks → private Storage object
                 ↓ confirmed upload
           PostgreSQL artwork + version + verified uploader
                 ↑ authorized lookup
Reviewer → FastAPI → short-lived signed link → original file in Storage
```

A direct browser upload would save an API transfer, but server-side inspection keeps untrusted filenames out of object paths and allows one access policy. A single replaceable file would lose the evidence reviewers need to compare revisions. Separate UUID objects preserve both versions. The final database check found one P2 artwork, two distinct version paths and all eight products.

Library filtering runs in the browser for this small dataset. A larger library will need server-side search and paging. Signed links work for anyone holding them until expiry. Interrupted writes may need manual reconciliation. Public signup at the Auth provider still needs to be disabled before external sharing. The app currently runs locally with hosted persistence. The next step is to extract text, structured fields and evidence for each immutable version, flag uncertain readings, then apply deterministic packaging rules in a later phase.

The two source objects occupy 216,873 bytes together. Estimated incremental API and storage spend for this run is $0 within existing free allowances. No model calls, paid resources or billing changes.

## Phase 5 · Reading the artwork

The goal is to show what a reviewer can actually see, including typos and ambiguous readings. The model gets a fictional image and transcription instructions. It gets no reference catalogue, credentials in the prompt or tools for taking actions. The Python 3.14 environment accepted binary wheels for the Google Gen AI SDK, pytesseract, headless OpenCV, NumPy and RapidFuzz. Tesseract 5.4 with English was already installed.

The API listed the stable gemini-3.1-flash-lite model. [Google's pricing table](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) lists free-tier input and output. A real structured image probe read the visible price on A01 correctly (1,106 total tokens). The first dependency check used an unsupported uv add flag. I switched to uv pip install --dry-run with the project constraints before changing the lock.

### Recovery check

I found four uncommitted extraction modules, OCR results for all 13 images and real structured responses for 11. The price probe and dependency checks had been committed. The database still had only the first three migrations. The existing A02 versions matched their original digests. No extraction result was yet connected to the interface. A fresh Auth settings check returned disabled public signup.

### OCR and model corrections

I compared sparse text recognition on original, grayscale 2.5× and adaptively thresholded images. Of the 12 packs with manufacturing details, the original recovered the exact PIN once and the licence identifier zero times. Both enlarged variants recovered both on 12. Grayscale retained the exact care email on two images, thresholding on none. Thresholding also damaged ingredient spelling. The selected full-frame grayscale pass uses an 8 MP processing budget. Coordinates are ratios of the actual processed dimensions. Word heights remain available in original pixels by multiplying by source height.

Gemini rejected my first schema because large bounded arrays exceeded its grammar budget. I simplified only the provider grammar and kept the strict limits in Pydantic. The model often included the separate brand in the product title and confused marketer and manufacturer PINs. The reconciliation code preserves the raw string, shows an uncertain shorter title when the OCR layout supports it and flags marketing text assigned to manufacturer fields. For long spans an 88/100 RapidFuzz threshold permits a few OCR slips. Short strings require exact normalized matches and digit groups must agree. Fuzzy matches and OCR means below 65 require review. These are heuristics, not calibrated probabilities. A missing OCR match never generates a rectangle. 93 isolated backend tests passed.

### Version-specific runs

Designers already control source uploads. Only that role can initiate or retry a request, with explicit confirmation of fictional challenge material to avoid sending arbitrary content on upload. All assigned readers can inspect results. A version row lock and partial unique indexes serialize reservations. An in-process background task retrieves the private original, verifies SHA-256, runs OCR and Gemini and commits validated JSONB. Only one task per worker processes images at a time. A five-minute stale lease makes interrupted attempts eligible for explicit retry. A trigger protects terminal evidence. The two-connection pool remains free during network and OCR work.

Migration 0004 passed the hosted Alembic comparison, RLS and grants checks. Both existing versions survived unchanged. Real authorized API requests read the two A02 prices as Rs 499 and Rs 449 with OCR boxes. The first run took 12.742 seconds and the revision took 8.960. Duplicate POSTs reused the same IDs. A new server process served both results to Quality and rejected the reviewer's POST with 403. All 101 isolated backend tests passed.

### Artwork details and browser checks

The authenticated detail view polls a real run and loads results by ID. It keeps missing, illegible, uncertain and conflicting fields distinct. Reading a field highlights OCR evidence and exposes the recognized words and mean confidence. Relative coordinates keep the overlay aligned during resize. A first pass highlighted ingredient names repeated in marketing subtitles. The viewer now prefers clusters near other ingredient names and keeps the other occurrences accessible with Show all matches.

18 Vitest and 12 Chrome cases passed. Two opt-in Chrome cases used real sign-in and hosted records. The live artwork test switched between both private versions, checked the two price highlights and raw text, and confirmed one ingredient highlight in the list and two with all matches enabled. Synthetic tests exercised starting, polling, partial results, failure, retry and successful recovery. Overlay coordinates tracked the rendered image within one CSS pixel at 360 and 1280 px in the test fixture. ESLint, Prettier, TypeScript and Vite passed.

### Provider and access boundaries

The final isolated 103-test backend run covered the actual SDK request builder with a mocked transport boundary. It sent only an image part with fixed system instructions, schema and no tools. An instruction-like string remained an unverified claim, and an extra approval property failed validation. A missing key made no model request. This reduces the impact of document instructions. A model can still mistranscribe a malicious input. No external synthetic attack images were sent. The API rejected a mismatched artwork parent and a client model override.

Read-only hosted verification confirmed nine RLS tables, no client grants, the two evidence triggers, both immutable original hashes and exact agreement between both API responses and stored JSONB. Storage remained private. Two live Auth configuration checks now report public registration disabled. This resolves the earlier signup limitation.

### Dataset evaluation | 21 December 2026

All 13 fictional sources ran through Tesseract and Gemini. Eleven used local files with the production transcriber and reconciliation functions. The original and revised A02 used the entire authenticated Storage and database path. I read the images before running extraction. For offline comparison only, I used the CSV for text I had visually confirmed and transcribed differences separately, including missing fields. After inspecting A10 again I corrected my reference for customer care. It is absent there. No expected values enter the extraction pipeline.

The table counts image-level matches out of 13. An observed absence matches an empty value. Text comparison ignores case, spaces, parentheses, separators between care channels and final periods. Ingredient and claim lists must match in order. Amounts compare parsed numbers and units. Dates, batch and licence checks below compare displayed values, without requiring the label wording. These counts describe extraction on a shared layout. They are not packaging-rule scores.

| Reading | Matches | What needed inspection |
| --- | ---: | --- |
| Product title, normalized | 12 | Raw model titles included the brand on all 13. A06 separated SPF 50 into the variant |
| Variant | 12 | A06 missed the subtitle as a variant |
| MRP amount | 13 | A11 price was too small for a reliable OCR location |
| Quantity and unit or absence | 13 | A03 lacked quantity, A09 printed g, and OCR saw a spurious 509g on A08 |
| Ordered ingredients | 13 | A05 omission and A07 spelling were retained. OCR disagreed on a word on A04 and A10 |
| Ordered marketing claims | 11 | All five A04 claims were captured. A06 and A08 included subtitle content |
| Batch, manufacture month, expiry month | 13 each | A06 batch and expiry were absent |
| Tax declaration | 13 | Absent on A11. OCR alone failed exact phrase matching on all 12 present cases |
| Manufacturer name and licence | 13 each | No manufacturer or licence on A10 |
| Full address in one field | 9 | A02 revision and A12 separated PIN, A11 omitted PIN and state, A10 supplied marketer text |
| Manufacturer PIN alone | 6 | Six images also returned the marketer PIN. A10 returned only that PIN. All seven were flagged as conflicts |
| Customer care channels or absence | 13 | Compared both phone and email where present |
| Directions and cautions | 13 each | Compared complete body text |
| Section headings | 12 | A04 included extra panel identifiers. A07 retained the printed spelling |

375 of 378 populated field entries had at least one matching OCR span. The three without a match were the tiny A11 price and two address readings that excluded the intervening PIN. For a separate coarse location check I compared the centres of 271 raw rectangles for ten field groups with manually chosen regions. 258 fell in the expected region. The remaining 13 included repeated ingredients in subtitles and claim text in title or variant areas. This measures candidate locations before display filtering. It does not establish precision for every word or unseen artwork.

### Data flow, cost and remaining work

```text
Designer → FastAPI role check → PostgreSQL run reservation
  → private original → verify digest → grayscale copy → Tesseract word boxes
  → original image → Gemini JSON → Pydantic → compare OCR spans
  → immutable PostgreSQL result → authenticated viewer → image highlights
```

The 13 valid full responses reported 23,560 tokens combined. The separate initial price probe reported 1,106. Two schema requests were rejected with HTTP 400 before the corrected schema worked. Estimated incremental spend is $0 under the free-tier configuration. No billing changes were made. The API response is not an account billing statement.

The API uses one processing slot per worker with a 30-second wait. It has no durable queue. The SDK gets one attempt per call with a 45-second timeout. Transport and selected server failures receive one more attempt after two seconds. A 429 stops immediately to conserve quota. A failed or incomplete run can be retried intentionally. The designer confirms synthetic input, which is a user declaration and cannot prove provenance. Recheck settings before sharing externally.

OCR localization can confuse duplicates, small typography and similar characters. Model transcription may merge or split related declarations. Confidence is an average of Tesseract word scores for each matched span. Neither a complete run nor an absent field proves compliance. Next implement content-based product matching and deterministic, rule-referenced findings with uncertainty retained. Approval workflow, final reports and deployment are still pending.

## Phase 6 · Deterministic checks

A designer can select the wrong product or supply an artwork with a wrong price. The matcher therefore ranks the entire catalogue before comparing the selected code. The title contributes up to 80 points. An ordered ingredient match adds 10, the variant 6 and price and quantity 2 each. A nonexact title needs at least 85 similarity, variant or ingredient support, and a six-point lead. These conservative thresholds are heuristics. A unique exact title still needs to lead the ranking. Distinct observed names force review.

All 13 saved real extractions matched their visually identified products with no selected code supplied. The misspelled title scored 98.11 similarity. No reference text replaced the actual reading. 106 backend tests passed, including near matches and conflicts.

### Phase 6 | repeatable rules

Implemented rules 1.1–3.3 using only saved readings and the catalogue. A partial result can only produce review items. Every finding carries the rule, original observation, comparison target, reason and available image regions. No approval decision. I initially included subtitle tokens and punctuation in the reference height. That falsely flagged A01. Restricting comparisons to suitable ingredient words corrected it while retaining A11's tiny MRP. A separate fixture clipped later rows and accidentally treated neighbouring headings as ingredients. Switched to properly bounded word boxes and explicit section placement.

161 backend tests passed including two independent single-panel images rendered locally with real Tesseract and controlled transcripts. All 13 stored OCR and Gemini pairs replayed with a deliberately unrelated selection. All 13 matched the visually identified products. The engine raised 16 issues, 10 with supporting regions, and four rule-specific review findings beyond the deliberate selection conflicts. No additional Gemini requests or paid services.

### Phase 6 | private report history

Applied 0005_validation_reports. Alembic metadata matched PostgreSQL, RLS and the update/delete guard were enabled and direct client grants absent. All active mapped users can check existing evidence because this uses no provider quota and grants no approval. Only designers can start extraction. The server accepts just a run ID and verifies version scope and digest. A unique constraint resolves competing writes for identical inputs. New catalogue or engine revisions retain old snapshots.

164 backend tests passed. Isolated tests covered parallel requests, changed prices, unauthorized profiles, invalid inputs, version isolation and partial evidence. Against the actual hosted records, designer POST took 124 ms for A02 and 213 ms for its revision on this run. Repeats returned identical IDs. A restarted API served identical reports to Quality and denied mismatched version paths. The original price was Rs 499 against Rs 449. The revised price matched, with uncertain readings still surfaced. No uploaded files, extraction records or roles changed.

### Phase 6 | reviewer experience

The React view loads checks for the selected extraction. A reviewer can run a check, expand the match evidence, inspect uncertain fields and locate an issue or measured digit on the image. An empty issue list never marks a pack ready. Vitest passed 18 tests and all 12 Chrome scenarios passed. Live checks opened the existing A02 pair, verified the correction and selected the original price and size evidence. Synthetic browser checks exercised a failed request, retry, partial results and overlay dimensions at 360 and 1280 pixels. ESLint, Prettier, TypeScript and the production build passed.

### Refinements and regression check

A deliberately unreadable section heading was initially presented as a confirmed typo. The updated logic respects the unreliable reading. I also found an overbroad equivalence that silently dropped “helps” from a claim. The revised matcher retains that qualifier, and an ungrouped contact candidate goes to review. Versioned these changes as rules-2. Replayed all 13 records with the same issue counts. A new two-panel synthetic image had reordered text, the wrong linked product, a unit error and a guarantee. Real Tesseract and an independently specified transcript identified the conflicting selection and located both issues on the left.

167 backend tests, Ruff, dependency checks and 12 Chrome scenarios passed. Two more live reports took 146 ms and 99 ms on the first POST for each version. The earlier pair remains intact. Verified both stored extraction snapshots and image hashes, historical report count, all ten application-schema tables with RLS, three enabled guards, private bucket, no direct client grants and disabled registration. No destructive hosted tests.

### Phase 6 | evaluation and boundaries

I replayed the 13 existing Tesseract and Gemini records through reconciliation and the deterministic engine. A deliberately unrelated upload code tested independence from the user's selection. All 13 matched the visually identified catalogue products. The mandatory selection warning from that test is excluded from issue counts. An additional local OCR pass on a renamed A09 copy retained the product and unit error. The scoring and rule code receives no filenames or answer key.

| Input | Product | Findings and visual cross-check |
| --- | --- | --- |
| A01 | P1 | No issue found |
| A02 | P2 | 1.3, Rs 499 instead of Rs 449 |
| A02_v2 | P2 | Corrected to Rs 449. No confirmed defect |
| A03 | P3 | 1.2, missing 30 ml |
| A04 | P7 | 3.2 and 3.3, cure and absolute guarantee. Both phrases also fall outside 3.1. Verify noisy ingredient OCR |
| A05 | P8 | 1.11, missing Ascorbyl Glucoside at position 3 |
| A06 | P4 | 1.5 and 1.7, batch and expiry missing |
| A07 | P3 | 2.2, Niacinamde in title and ingredient list, DIRECTONS heading |
| A08 | P6 | 1.2 manual review. Both visible quantities read 50 g. OCR introduced an extra digit |
| A09 | P2 | 1.2, 200 g instead of 200 ml |
| A10 | P5 | 1.8–1.10, only marketer details, missing manufacturing licence and care contact. Verify noisy ingredient OCR |
| A11 | P1 | 1.4, missing tax wording. 2.1, price 4.8 px against a 10 px ingredient reference |
| A12 | P8 | Ingredient reading flagged for review. Visual inspection found no discrepancy |

[Submission dataset](output/check_results.csv) contains 16 issues across nine originals and three NONE rows after image inspection. Verified header, quoting, ID coverage, mutually exclusive NONE rows, rule references and exact replay equality. The CSV uses the short numbered IDs. The revision is evaluated separately. Four review findings across the sample were kept out of the defect count. Other ambiguous fields, including potential wordmarks attached to titles, remain visible. Ten issues had OCR regions, including nearby context for omissions. Missing text itself has no coordinates. The engine recorded 34 comparisons of numeral and ingredient heights.

### How to interpret the checks

- A unique exact title must lead the ranking. A fuzzy match needs at least 85% title similarity, ingredient or variant support and a six-point lead. The score weights title up to 80 points, ordered ingredient similarity of at least 75% up to 10, variant 6, quantity and MRP 2 each. These are ranking heuristics. A wrong price should have little influence on product identity.
- Quantities and prices use exact decimal amounts and units. A tax line must be within 2.2 text heights vertically and five heights of horizontal separation to accommodate adjacent and wrapped lines. A syntactically plausible address, date or contact cannot establish its real-world validity. A six-digit PIN from marketing text alone is insufficient.
- For 2.1 compare numerals to comparable, high-confidence capitalized ingredient words in original pixels. Allow half a pixel for rounding. Below the tolerance, a ratio above 0.8, weak OCR or an undersized reference requires review. A unique decimal price can locate digits even when the MRP prefix is misread. Short or ornate ingredient lines can yield too few usable words. This happened in both new single-panel examples. The engine withheld the size decision.
- Spelling uses one edit for shorter terms and up to two for longer ones, preserving numbers. The heading vocabulary and phrase equivalences are finite. A listed variant can resemble a marketing line. Medical wording is barred with the stated exception for approved clinically proven claims. Absolute wording remains barred. Similar but unrecognized claims usually require semantic review. Different wording with low text overlap can still create false alarms.
- Verification used controlled transcripts with real local OCR for three newly rendered PNGs. The external provider was never sent synthetic test renders. There was no access to the organizer's hidden examples or official grading key. This is a functional evaluation, with no estimate of general accuracy. No additional model calls, packages, billing or paid services in Phase 6. Incremental paid cost was zero.

Human review, trusted timing and decision history, reusable in-app report export and deployment remain pending.

## Phase 7 · Rule 4

Reproduced the 197-test baseline and original evaluation before implementation. The version guard protects file evidence. Revision inserts relied on uniqueness and a designer profile lock, leaving a need for a shared parent lock with decisions. Eight isolated transition cases first failed because the workflow module did not exist. They passed after implementing ordered roles, uploader exclusion, rejection and terminal states.

### Review storage and verification

Added 0006_review_history, reviews and review_events with private access. Kept uploaded file status and existing guards intact. The newest pre-existing upload entered Design Lead review at migration time. The older version initialized as historical. Neither received a reviewer or retroactive duration. Supabase Alembic check, 12 RLS tables, 4 enabled guards, unchanged hashes and extraction snapshots, 4 retained report records, private Storage and disabled signup verified.

A local PostgreSQL 17.12 test binary ran in ignored cache on loopback. Its inherited output pipe initially kept the test waiting. Detaching the child streams resolved it. Alembic caught a TEXT versus String difference before hosted migration. Corrected the ORM type. All 184 backend tests passed including isolated rollback and rejection at every stage.

Six real Supabase demo logins authenticated through FastAPI with local test profile mappings and isolated PostgreSQL. Temporary file storage, supplied A02 images, fresh Tesseract and cached Gemini transcripts exercised real validation without another model request. Design Lead forwarded the price issue with a note. Brand Manager could not approve it and rejected with a correction request. The corrected revision restarted at stage one and all five approvals completed. Only the last enabled print. The earlier rejection and timing survived an API restart. Simultaneous first and last approvals, and competing approval and rejection, each returned one success and one conflict. A racing approval committed before a revision superseded it. Another revision retired the ready version. PostgreSQL refused duplicate ready rows and changes or deletion of audit events. All write races used disposable data.

### Review interface

Added the role filter, review tracker, explicit confirmations, permanent decision notes, time display and immutable report viewer. Older mocked routes first failed because the new workflow read lacked a fixture. The live test also exposed two review panels after changing version. Narrowing the locator did not fix it. The sibling extraction and review components used identical React keys. Distinct keys fixed it and a regression assertion now checks for exactly one panel and no old stage.

14 Chrome scenarios passed. Real hosted checks inspected the two initialized records. Isolated browser fixtures tested mobile rejection, visible history, a stale print request, confirmation and snapshot retrieval. 18 Vitest tests, ESLint, Prettier, TypeScript and Vite passed.

### Timings and failure cases

Review found an incorrect assumption that timestamp values from PostgreSQL always carry a UTC offset. Relabelling a local time as UTC can distort pending elapsed time. Converted aware values to UTC and repeated the isolated six-account workflow using an Asia/Kolkata database session. The pending stage measured 231 ms after a deliberate 200 ms wait. Completed durations were positive and preserved through restart. Additional regressions verify changed identity display data, a print hold after catalogue edits, competing decisions, and rejection with failed or partial extraction. 189 backend tests passed. The original 13-image replay still returned 16 issues and four manual reviews with the same 19 CSV rows.

### Policy, trust boundary and cost

The brief defines order and human responsibility. It leaves validation gating and supersession timing open. I chose automatic entry into review on submission, immediate retirement of the previous version when a revision commits, and one current printable row enforced by a partial unique index. Users may reject even before analysis. A rejection and return to design are one transition. The version cannot advance again. A Print Vendor approval and print authorization are likewise one transition. These events retain the reason, actor ID, role and display name at decision time.

Only the active role may sign. The uploader cannot approve even after a role change. Approvals require a successful extraction and current check. When readings require review, each signer records an acknowledgement and rationale against that exact report. Design Lead may advance an issue for escalation with a note so Brand Manager can review and reject the problem. Confirmed issues prohibit later approvals. If evidence changes, prior approvals remain attached to their old snapshot and cannot authorize a different one. New evidence after sign-off requires another version. Catalogue-wide invalidation is conservative and can require review even for an unrelated product edit.

The API locks the trusted identity mapping and parent artwork in the same order as the upload path. Decisions also lock the version and stabilize catalogue reads. The event cursor and report ID detect stale browser submissions. Unique constraints guard event sequence and prevent leaving the same stage twice. One transaction appends the event and changes the review row. An injected write failure left both unchanged. The review table is a mutable summary. The event table rejects ordinary updates and deletes by trigger, with RLS and revoked direct grants. Administrative database owners and trusted server code remain inside the security boundary. This is not a cryptographic signature system. Comments are checked for content, but only humans can judge the quality of the reasoning.

Final checks passed with 189 Pytest, 18 Vitest and 14 Chrome tests. Ruff lint and format, ESLint, Prettier, TypeScript, Vite, dependency checks and Alembic metadata checks passed. No extra Gemini calls or runtime dependencies. Incremental paid cost was $0. The local PostgreSQL binary was for isolated testing only. Phase 8 covers dashboard, reports and CSV export. Deployment and the submission demonstration remain pending.

## Phase 8 • Baseline

The initial regression exposed two successful competing decisions in one SQLite test. The previous implementation relied on the earlier cursor check and PostgreSQL locking. Rechecking the expected cursor and role immediately before appending history closed the stale-read path. Added a deterministic regression. Pytest 190 passed, Vitest 18 and Chromium 14 passed at baseline. Replayed saved evidence without another model request. The 19 submission rows matched.

### A. Version exports

Added authenticated report history and downloads from saved checks only. The current check uses workflow evidence selection. Historical IDs must belong to this version and image. Incomplete extraction cannot produce NONE. Manual items have their own classification. Standard UTF-8 CSV quoting preserves line breaks and currency. Prefix risky cells with an apostrophe and use only server IDs and version numbers in filenames. Pytest 194 passed including isolated history, permissions and spreadsheet safety. Ruff and dependency consistency passed.

### B. Reporting API

Grouped versions in SQL and ranked runs by time and ID. Shared workflow and catalogue logic avoids treating a clean check as print permission. The isolated query count stayed constant from one to seven artworks. Pytest 198 passed with Ruff and dependency checks. Real hosted reads via local FastAPI as designer and design lead showed one pending revision, manual attention and no print authorization. Four snapshot exports matched after restarting FastAPI. I initially counted Alembic separately in the verification script. The actual twelve tables include alembic_version. Digests of all twelve were unchanged.

### C. Workspace

Added a responsive dashboard, stage queues, timing cards, current defect breakdown and a version-specific report selector. Reused artwork evidence highlighting and sign-in checks. TanStack Query refreshes after changes and when returning to the dashboard. Chrome passed 16 scenarios including the live designer’s actual downloads, original MRP evidence, a historical check and mobile layout. Synthetic scenarios cover loading, retries, filtering and failed downloads. Vitest 19 passed. ESLint, Prettier, TypeScript and Vite passed.

### D. Verification and limits

Final results were 199 Pytest, 19 Vitest and 16 Chrome tests (234 passed). Ruff lint and format, ESLint, Prettier, TypeScript, Vite production build, Python lock and installed packages, npm dependency tree, Alembic metadata and reporting OpenAPI checks passed. Isolated API tests cover the clean NONE path, wrong parent, manual evidence, active profiles, duplicate historical reports, all stages and a print hold after catalogue change. The clean case used controlled validation output. It also fails if a reporting read invokes the validator, OCR or model.

Direct hosted SQL agreed with the authenticated dashboard. The single current artwork is v2 of two versions and awaits Design Lead. It has four manual signals and zero confirmed defects. The superseded original retains MRP_MISMATCH and five manual signals. Hosted history has initialization events only. Completed averages are unavailable there. The decision and timing tests used isolated data. Real browser downloads covered both versions and earlier engine evidence. No hosted application rows were changed.

The private bucket, disabled registration, RLS on all twelve schema tables including Alembic, four enabled immutability guards, restricted grants, original hashes and saved extraction snapshots were verified. Alembic remains at 0006_review_history. The credential scans covered tracked files, outgoing changes and built assets. No dependencies were added.

A replay of thirteen saved inputs found 16 confirmed issues, four review findings, ten located issues and 34 measurements. The reviewed submission retained exactly artwork,error_type,detail and 19 data rows for twelve originals, including three NONE rows and excluding the revision. The runtime manual rows also include uncertain readings. No new Gemini requests. Incremental paid cost was $0.

The dashboard reads full event history in memory and refreshes periodically. Larger workspaces may require pagination. No deployment was attempted. Phase 9 requires free-tier Linux OCR with English data, environment separation, verified cross-origin login and downloads, private database and Storage access, fresh fictional extraction, interruption recovery and all six roles completing a deployed workflow.

## Phase 9A • Runtime preparation

The Phase 8 checkpoint was clean at fd38f66. Docker, Podman and an installed WSL distribution were absent. A hash-checked uv export installed all 47 locked production wheels into an isolated Linux amd64 target for CPython 3.14 and glibc 2.36. Inspected 102 ELF objects. This verifies wheel availability only.

Measured local Windows working sets with a sampling monitor at approximately 15 ms intervals. A synthetic 25 MP RGBA preprocessing case pushed the original process peak to 504.2 MiB. Replaced whole-frame transparency copies with 128-row composites, serialized upload and extraction decoding and limited OpenCV to one thread. An environment-only OpenCV thread setting still reported 12, so the code now sets the limit explicitly. Peak process memory including the stress case fell to 274.5 MiB. All 13 real Tesseract line sets including words, confidence and coordinates matched cached evidence. Temporary OCR files were removed after each run.

After the change, sampled MiB were 127.1 importing dependencies, 133.0 idle after a real Uvicorn health request, 145.4 decoding, 152.3 preprocessing and 209.5 combined during OCR including up to 57.3 for the child. Tesseract and TSV parsing took 0.80–1.05 seconds locally. SDK processing with mocked HTTP and cached transcripts reached 145.4 MiB, as did local validation and CSV rendering. No live AI requests. These figures exclude Linux overhead, production network conditions and concurrent traffic.

Fixed extraction lease checks and elapsed time for non-UTC database sessions. Stale attempts now also stop appearing active on the dashboard. Explicit retry remains required. 201 Pytest tests, Ruff and package checks passed.

### Docker and origin controls

Verified the official Python 3.14.7 slim Bookworm and uv 0.12.21 amd64 manifests. Docker Hub’s tags API supplied the Python digest after the registry connection failed. Checked Debian runtime package listings and uv's locked wheel-only Linux dry run. The non-root image runs a single Uvicorn worker, uses a private temporary directory and tests English OCR availability at build time. No automatic provisioning, import or migration.

Added an exact optional HTTPS origin, explicit methods and headers, no cookies, and /api/health for direct SPA requests previously rewritten by Vite. 204 Pytest tests passed including denied preflights and authentication with an allowed origin. Ruff and installed dependency checks passed. Static startup command checks and the Docker health probe ran on a temporary Windows copy without challenge files or local settings. Health was ready after 1.61 seconds. Missing settings returned a sanitized 503 on database readiness. Linux startup and memory remain unverified.

Read-only checks confirmed TLS in the client driver on the Session Pooler connection. PostgreSQL reported no SSL on the separate provider-side hop. Confirm that boundary with Supabase if end-to-end transport encryption is required. No connection settings were changed.

### Frontend hosting preparation

Added Vercel SPA rewrites and headers, a build-time public configuration guard, longer production read and health timeouts for cold starts and reloadable version/report selections. The previous Vite proxy masked an API health path difference. Direct production requests now use /api/health. No automatic mutation retries were added.

Fresh isolated npm ci, TypeScript and production builds passed without the challenge folder. Invalid host and non-publishable key fixtures failed the hosted build as intended. The provider schema's own draft-04 self-check failed under services. Direct validation of this configuration reported zero instance errors. Provider acceptance remains untested.

ESLint, Prettier, 19 Vitest and all 16 Chrome tests passed. Repeated three Chrome scenarios using the production bundle over two independent loopback HTTPS origins with a short-lived local certificate, real hosted sign-in, eight products, private previews, current and historical downloads, refresh and logout. The three are reruns. No external service was published.

### Container context review

Replaced a recursive Python inclusion with explicit extraction and validation directory entries to avoid relying on traversal of excluded parents. Simulated path checks covered required source files and excluded private files. A second Windows minimal-context health check passed. Docker context execution still needs a Linux builder.

### 9A verification boundary

204 Pytest, 19 Vitest and 16 Playwright cases passed (239 distinct). Ruff, ESLint, formatting, compilation, build, Python and npm consistency, Alembic checks and local credential scans passed. All twelve application schema table fingerprints matched the pre-9A baseline. Confirmed unchanged A02 hashes, cached extraction evidence, four reports and initialized history, private Storage, disabled signups, RLS, revoked grants and four enabled triggers. Replaying the saved evidence reproduced the unchanged 19-row submission. No migrations, external publication, new model calls or paid services. Incremental paid cost $0.

Render Free is a candidate for this challenge demo. The published 0.1 CPU allocation suggests roughly nine seconds for 0.91 CPU-seconds of OCR at a constant one-tenth core, before I/O or load. This is an estimate. Neither the 45-second OCR deadline nor the 512 MB ceiling was tested on Render. Windows Tesseract 5.4 and Debian Bookworm 5.3 can differ. The image build, actual Linux runtime, resource limits, wake from idle, real service restart, fresh Gemini extraction and six-account deployed review remain Phase 9B gates. See the README for the provider references and setup sequence. The personal Git repository is eligible for the private repository path subject to account ownership and the terms of Vercel Hobby. No eligibility decision was made on behalf of the applicant.

## Phase 9C • Production verification

The live Chrome test initially failed on a fixed count of two versions after a second artwork was added. It also assumed the first revised record was the original. The test now checks dashboard totals against the actual items and selects the intended original fixture in the live regression. No application runtime code changed. A separate ad hoc baseline check also assumed two rows and was replaced with per-record fingerprints and targeted queries. Final local suites passed with 204 Pytest, 19 Vitest and 16 Chrome cases, including opt-in Supabase checks. Ruff, Python package consistency, ESLint, Prettier, TypeScript and Vite passed. The private evaluation reproduced the unchanged 19-row submission CSV.

### Release freeze

[Production frontend](https://packproof-neon.vercel.app) · [Production API](https://packproof-api.onrender.com)

The operator confirmed deployment, API availability, Designer login and eight products. Production checks also verified database readiness, CORS, all six demo logins, catalogue details, private previews, evidence and CSV downloads. On a separate QA pair, fresh Gemini and Linux Tesseract runs completed in 32.737 and 19.639 seconds. Brand rejected v1 after Design Lead escalation. The corrected v2 restarted at Design Lead and received the first four approvals. Print Vendor saw the confirmation screen. Final human authorization and resulting print eligibility were not verified. Cold-start timing, actual Render memory, forced interruption recovery and the exact Render commit remain unverified. No billing was enabled during verification. Provider invoices were not inspected. Reviewer credentials belong only in the portal.
