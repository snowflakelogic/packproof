# PackProof

PackProof is a packaging artwork review tool in development. Its goal is to help design and compliance teams find label issues, follow revisions and see who authorized a file for print.

**Phase 2 provides a read-only product master.** Browse names, variants, quantities and MRPs, then expand a row to inspect ingredients and approved claims in source order. The React client reads PostgreSQL records through FastAPI. Uploads, artwork analysis, sign-in, approvals and reporting remain planned.

Keep the app on a private network or loopback during this phase. Anyone who can reach these HTTP endpoints can read the catalogue. Supabase database roles and API authorization are separate controls.

## Local setup

Verified on Windows x64 with PowerShell 5.1, Python 3.14.7, uv 0.12.21, Node.js 26.13.0 and npm 11.20.0. Use Python 3.14 and the tested Node major version for reproducible results.

### Prepare PostgreSQL

From the repository root, install the backend and create a settings file only if one does not already exist.

```powershell
Set-Location backend
uv sync --locked
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set the following values in `backend/.env` or the host's secret settings. Pydantic Settings reads them lazily, with environment variables taking precedence. Never place these settings in the frontend.

| Setting | Value |
| --- | --- |
| `DB_HOST` | Session pooler hostname without a URL scheme |
| `DB_PORT` | 5432 for the session pooler |
| `DB_NAME`, `DB_USER` | Database and pooler username from the private connection settings |
| `DB_PASSWORD` | Original password, without URL encoding |
| `DB_SSLMODE` | `require` for encrypted transport, or `verify-ca` / `verify-full` with appropriate trust configuration |

Use a free test project and a migration connection that can create a schema. Run the following in `backend/` against the intended project.

```powershell
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
```

Revision `0001_product_master` creates the `packproof` schema, its version table and three catalogue tables. Product codes are unique. Ingredients and claims reference the product ID and have one-based positions. The composite primary keys index these ordered lookups. RLS is enabled and Supabase client grants are revoked. The backend connection must have appropriate database access. See [Supabase's guide to grants and RLS](https://supabase.com/docs/guides/api/securing-your-api). Use reviewed forward migrations for changes. No startup migration or destructive downgrade is provided.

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

Open the [interactive API docs](http://127.0.0.1:8000/docs) for response schemas. Database errors return HTTP 503 with a generic message.

| GET endpoint | Result |
| --- | --- |
| [`/health`](http://127.0.0.1:8000/health) | Process liveness, independent of configuration and database |
| [`/health/db`](http://127.0.0.1:8000/health/db) | Database round trip, HTTP 200 with `{"status":"ok"}` on success |
| [`/api/v1/products`](http://127.0.0.1:8000/api/v1/products) | Array of summaries by product code, empty before seeding |
| `/api/v1/products/{product_code}` | Summary with ordered ingredients and claims, HTTP 404 for unknown codes |

Quantities and MRPs are decimal strings. The session pool is limited to two connections per process with no overflow. Account for all worker processes before scaling.

### Start the client

In a second terminal at the repository root, run the following.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [PackProof](http://127.0.0.1:5173). The status in the header describes API liveness only. Expand a product to inspect its ordered lists. Use **Retry** if a catalogue request fails.

The Vite proxy forwards `/api/v1/products` unchanged and maps `/api/health` to `/health` on the backend. The default `VITE_API_BASE_URL` is `/api`. A future production gateway must handle both paths. Browser variables are public.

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

Set `$env:LIVE_CATALOG = '1'` before the browser command to include the read-only check of all eight seeded products. The other browser tests use simulated catalogue states or the live local liveness route. Pytest uses synthetic data and in-memory SQLite for write, conflict and rollback cases. Run the Alembic checks separately to verify PostgreSQL migration state.

With the channel unset, Playwright uses its managed Chromium browser. Install that browser with `npx.cmd playwright install chromium` if needed.

## Repository guide

| Path | Purpose |
| --- | --- |
| `backend/app/` | FastAPI, database sessions, ORM models, typed catalogue and seed CLI |
| `backend/migrations/` | Alembic configuration and forward revisions |
| `backend/tests/` | Isolated API, settings, importer and rollback tests |
| `frontend/src/` | React UI, query client, HTTP validation and unit tests |
| `frontend/e2e/` | Browser tests for status, catalogue states and live records |
| [BUILD_LOG.md](BUILD_LOG.md) | Decisions, verification, corrections, costs and remaining work |

The next milestone is Supabase Auth with server-enforced roles for the shared application. Original input files, credentials and local runtime data stay out of version control.
