[简体中文](README.md) · **English**

# CampusPilot frontend

The Chinese Next.js interface reads data from a local FastAPI service. It covers public opportunities, accounts, personal matching, subscriptions, the assistant and action tracking. See the [project overview](../README.en.md) for capabilities and limitations.

## Installation and startup

The tested environment uses Node.js 24 and npm 11. See `package.json` and `package-lock.json` for exact dependencies. Run the following in this directory.

```powershell
npm ci --cache '../.tools/npm-cache' --registry 'https://registry.npmjs.org' --no-audit --no-fund
npm run dev
```

The web app defaults to http://127.0.0.1:3000 and the API to http://127.0.0.1:8000. To use another local API port, set it before startup.

```powershell
$env:CAMPUSPILOT_API_BASE_URL = 'http://127.0.0.1:8100'
node scripts/next.mjs start --hostname 127.0.0.1 --port 3101
```

Run `npm run build` before `start`. For development, use `dev` with the same arguments.

## Pages and data flow

| Path | Purpose |
| --- | --- |
| `/`, `/profile` | Personal recommendations and profile editing |
| `/discover`, `/opportunities/{id}` | Registered opportunities, filters, details and evidence |
| `/saved` | Account bookmarks |
| `/updates`, `/updates/{id}` | Hourly discovery, queue status and automatic reports |
| `/import`, `/import?id={report_id}` | URL import and saved reports |
| `/api/imports`, `/api/imports/{id}` | Next.js server proxy to local FastAPI |
| `/assistant` | Chat, notice selection, streaming responses and conversation history |
| `/actions` | Draft plans, personal projects and task progress |

Automatic and manual reports share ActivityReport. A one-sentence overview leads into separate time and place lines for a single event. Other sections show highlights with expandable evidence. Multiple sessions keep their time and place pairs. Application deadlines appear in the registration steps. Facility notices use opening or reservation labels. Expandable details show gaps and conflicting dates. Unknown information stays distinct from an omission in the source.

## Constraints

- The server reads `CAMPUSPILOT_API_BASE_URL` and accepts only HTTP loopback origins without credentials. The frontend never reads the root `.env`, needs no model key and does not call the model directly.
- Browser imports require same-origin Host and Origin headers and JSON. Next.js forwards the validated Origin and one session cookie to the local API. It drops Authorization and other cookies. Public website readers receive none of these credentials. Signed-in members can import, and only the owner can read the resulting report. GET and refresh never trigger another model request.
- Polling stops after 240 attempts or 360 seconds. The snapshot and manual refresh remain available. Polling may end before processing finishes.
- React renders text nodes without executing source HTML. External links undergo format checks and use `noopener noreferrer`. These checks cannot establish availability or meaning.
- `open` means the deadline has not passed. Registration may still be closed and eligibility may vary. Verify summaries and OCR against the original.

## Checks

```powershell
npm test
npm run typecheck
npm run build
npm run smoke:dev
npm run smoke:start
```

`smoke:dev` and `smoke:start` use free ports to check the home, account, profile, notice, assistant and action pages, then shut down their processes. They skip API and model calls, so login and task flows need separate tests. Build the default production bundle before `smoke:start`.

`next.config.ts` sets the Turbopack root to the repository root so it can read `contracts/direction-estimation.json`. Clone the entire repository. Both development and production builds use Turbopack without external local settings or a Webpack fallback.

See [public queries](../docs/API_PREVIEW_CONTRACT.en.md), [sample details](../docs/NOTICE_DETAILS_CONTRACT.en.md), [imports](../docs/IMPORT_COMPLETENESS_CONTRACT.en.md), [reports and OCR](../docs/AUTOMATIC_ACTIVITY_REPORT.en.md) and the [documentation index](../docs/README.en.md).
