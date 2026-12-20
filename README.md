# PackProof

PackProof is a packaging artwork review tool in development. Its goal is to help design and compliance teams find label issues, follow revisions and see who authorized a file for print.

**Phase 1 provides a working connection check.** The React client calls a FastAPI health endpoint and offers a retry when the API is unavailable. Uploads, artwork analysis, sign-in, approval history and reports are still planned. No external accounts or secrets are needed to run this version.

## Local setup

Verified on Windows x64 with PowerShell 5.1, Python 3.14.7, uv 0.12.21, Node.js 26.13.0 and npm 11.20.0. Use Python 3.14 and the tested Node major version for reproducible results. Run the following commands from the repository root in separate terminals.

### Start the API

```powershell
Set-Location backend
uv sync --locked
uv run --locked uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

[GET /health](http://127.0.0.1:8000/health) returns HTTP 200 and `{"status":"ok"}` when the process is responsive. [OpenAPI documentation](http://127.0.0.1:8000/docs) is available locally. This endpoint makes no external calls.

### Start the client

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [PackProof](http://127.0.0.1:5173). The page should show **API online**. Stop the API and select **Check again** to see the unavailable state. Restart it and retry to confirm recovery.

Vite forwards `/api/health` to `http://127.0.0.1:8000/health` in development. For a different API base, copy `frontend/.env.example` to `frontend/.env.local`, change `VITE_API_BASE_URL` and restart Vite. Browser variables are public. Keep credentials on the server. The backend template reserves settings for later integrations.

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

With the channel unset, Playwright uses its managed Chromium browser. Install that browser with `npx.cmd playwright install chromium` if needed.

## Repository guide

| Path | Purpose |
| --- | --- |
| `backend/app/` | FastAPI application and typed HTTP contract |
| `backend/tests/` | In-process API contract test |
| `frontend/src/` | React UI, query client, HTTP validation and unit tests |
| `frontend/e2e/` | Browser test of error handling and recovery through the development proxy |
| [BUILD_LOG.md](BUILD_LOG.md) | Decisions, verification, corrections, costs and remaining work |

The next milestone is PostgreSQL persistence and a tested product catalogue importer. The planned architecture keeps extraction, rule evaluation and human approval decisions separate within one backend. Original input files, credentials and local runtime data stay out of version control.
