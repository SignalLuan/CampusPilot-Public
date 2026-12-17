[简体中文](README.md) · **English**

# CampusPilot backend

FastAPI handles public queries, restricted imports, automatic updates, account isolation, profile matching, the assistant and confirmed tasks. SQLite stores runtime data. This local prototype needs separate validation before public deployment.

[Environment variables and example settings](../docs/CONFIGURATION.en.md)

## Enable accounts in a fresh clone

Install dependencies and set the environment from the repository root. Do not reinitialize an existing production database.

```powershell
uv sync --project backend --frozen --group dev
$repoRoot = (Get-Location).Path
$env:CAMPUSPILOT_ACCOUNTS_DB = Join-Path $repoRoot 'runtime_data/accounts.sqlite3'
$env:CAMPUSPILOT_MODEL_BUDGET_DB = Join-Path $repoRoot 'runtime_data/model-budget.sqlite3'
$env:CAMPUSPILOT_SITE_ORIGIN = 'http://127.0.0.1:3000'
$env:CAMPUSPILOT_MODEL_DAILY_LIMIT = '0' # For a new ledger. Keep the stored policy for an existing ledger.
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Register at `/account` with a username and password. No invitation code is required. A fresh database contains no previous accounts, profiles, conversations or collection records. Without a model, you can still register, sign in and browse public samples. Chat will not generate live answers.

### Member imports and administrative access

Registered members can import articles and regenerate their own reports. Only the creator can read a new manual report, even when another user is an administrator. Retrying shared collection failures and approving sources require administrative access. If you manage the instance database, open a second terminal in `backend` and promote an existing account as follows.

```powershell
# Replace the default development path with the absolute path to your instance's account database if needed.
$dbPath = Join-Path (Split-Path (Get-Location).Path -Parent) 'runtime_data/accounts.sqlite3'
./.venv/Scripts/python.exe -m app.accounts.roles --database $dbPath --username 'your-registered-username' --role admin
```

Refresh the page. The command updates only the specified account and never creates a database. Use `--role member` to demote it. Regular users should contact their administrator. There is no web endpoint for promotion and no need to share the database. Configure model credentials only in the API process. Promotion grants neither a key nor extra quota.

For a full regression run, execute `./.venv/Scripts/python.exe -m pytest -q -ra` in `backend` and review the reasons for skipped tests.

If unset, the daily limit defaults to `unlimited`. Provider fees and throttling still apply. You can set a limit from 0 to 1000. An existing ledger retains its policy. If an upgrade reports `model_budget_policy_mismatch`, restore the previous setting and keep the database intact. Stop all writers and back up the instance before migration.

## Optional public sample mode and model settings

Use native Python 3.13 and the dependencies pinned in `backend/uv.lock`. Run these commands from the repository root.

```powershell
uv sync --project backend --frozen --group dev --python 3.13
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

If installed locally, `./.tools/uv/uv.exe` can replace `uv`. The clone excludes `.tools` and `.venv`. The API listens only on loopback. Run a single API instance per report directory.

Browsing and checking reading coverage require no model key. To generate AI summaries, configure the environment before starting the API. The application does not load the root `.env` automatically. The launcher reads it and passes settings only to the API child process. It supports Windows PowerShell 5.1 and PowerShell 7.

```powershell
./scripts/Start-CampusPilotApi.ps1 -Port 8000
```

The launcher checks port ownership and reports an existing healthy instance without starting a second writer. Missing or invalid credentials stop startup before the queue starts. The script keeps the key out of command arguments, output and generated files. For manual startup, reuse the same credential reader.

```powershell
. ./scripts/CampusPilotCredentials.ps1
$env:DEEPSEEK_API_KEY = Get-CampusPilotLocalApiKey -ProjectRoot (Get-Location).Path
$model = Get-CampusPilotLocalModel -ProjectRoot (Get-Location).Path
if ($model) { $env:DEEPSEEK_MODEL = $model }
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Never print a key or include it in frontend settings, Git or reports.

## API responsibilities

| Endpoint | Behavior |
| --- | --- |
| `GET /api/v1/health` | Health check only. It does not establish source availability. |
| `GET /api/v1/opportunities`, `/{id}` | Browse registered samples by keyword or category. The legacy deadline filter has no effect. |
| `POST /api/v1/imports` | Import a permitted URL as JSON. In account mode, signed-in members submit reports to a shared queue with ownership recorded. |
| `GET /api/v1/imports/{id}` | Read saved reports without calling the model. Manual reports are private to their owner. Automatically collected reports are public. |
| `GET /api/v1/updates`, `/{id}` | Read records, queue status and reports for enabled sources. |
| `GET /api/v1/personal` | Read the current profile and matches in a local context with `no-store`. |
| `PUT /api/v1/personal` | Save goals, ideas, strengths, focus, interests, needs and exclusions. Recompute matches immediately without a model call. |
| `DELETE /api/v1/personal` | Delete the profile and results. Personal matching stops while public collection continues. |
| `POST /api/v1/updates/{item_id}/retry` | Explicitly retry a failed or interrupted automatic item. Accepts only `expected_report_id` and `expected_fingerprint` from a local Host/Origin. Duplicate submissions or changed versions return 409. Missing generation settings return 503 without creating a job. |

Catalog GET requests are read-only. Imports and the background queue write local data. Browser writes pass through the Next.js same-origin proxy. CORS permits GET requests from the configured loopback origin on port 3000. POST requests still require Host and Origin checks.

The `/profile` page uses the same-origin `/api/personal` proxy. By default, `personal.sqlite3` sits next to the public collection index in a separate file. A default GET does not create the private database. A thread checks saved articles every five seconds while the API runs, even after the browser closes. Report generation receives no profile. See [personal matching](../docs/PERSONAL_PROFILE.en.md).

## Data and execution limits

- `data/public_catalog.json` registers three samples. Other directories stay unpublished. The label `annotation_status=reference_reviewed` does not certify human review.
- Git ignores reports in `runtime_data/imports/`, the discovery and version index in `runtime_data/collector/collection.sqlite3`, and snapshots in `data/samples/AUTO_*/`. Entries in `data/import_reviews.json` cover specific content hashes.
- Manual and automatic jobs share a queue and run one at a time in creation order. Unstarted jobs can resume. Jobs with uncertain outcomes are marked interrupted to avoid duplicate charges. The old standalone ImportService limit of two jobs does not apply here.
- The hourly interval governs discovery. The old model limits of two articles per hour and six calls per day no longer apply. Throttling, authentication issues, insufficient funds or ambiguous network failures pause the queue. The UI gives a reason and leaves unknown recovery times unspecified.
- The [import contract](../docs/IMPORT_COMPLETENESS_CONTRACT.en.md) covers request limits, domains, DNS and archive handling. Readers support bounded PDF text, ZIP/RAR members and Windows OCR. Legacy Office files may remain unsupported or unread. Videos link to the source.
- Evidence preserves traceable excerpts. Summaries may combine facts and paraphrase them, with checks on citations, numbers and selected conditions. Structural validation cannot establish semantic accuracy, full coverage or current availability. `full_read_verified` stays false.
- Storage allows 200 reports, 2 MiB each and 64 MiB in total. Hitting a limit returns an error and preserves existing reports. WeChat uses an isolated Chrome profile without personal logins or cookies. Client requirements and CAPTCHAs remain in effect.

## Checks

Run in `backend/`. A short temporary path avoids Windows sandbox path limits.

```powershell
./.venv/Scripts/python.exe -m pytest -q --basetemp ../runtime_data/pytest-local-check
```

HTTP tests need local loopback and socketpair access. They require no external site or real model key. Tests explicitly skip symlink cases when privileges are missing.

See [architecture](../docs/ARCHITECTURE.en.md), [public queries](../docs/API_PREVIEW_CONTRACT.en.md), [sample details](../docs/NOTICE_DETAILS_CONTRACT.en.md), [WeChat](../docs/WECHAT_AUTOMATIC_READING.en.md), [collection](../docs/AUTOMATIC_COLLECTION.en.md) and [reports and OCR](../docs/AUTOMATIC_ACTIVITY_REPORT.en.md).
