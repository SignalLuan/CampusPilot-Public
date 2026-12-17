[简体中文](README.zh-CN.md) · **English**

# CampusPilot · Campus Opportunity Assistant

When students open a long campus notice, they usually have three questions. **Am I eligible? When is the deadline? What should I prepare?** CampusPilot puts the answers next to the original text, recommends opportunities based on personal goals and turns selected notices into a checklist for review.

[Demos](#demos) · [Run locally](#run-locally) · [Documentation](docs/README.en.md) · [Report an issue](CONTRIBUTING.en.md)

Have an idea for improving CampusPilot? We’d love to hear from you in [Issues](https://github.com/SignalLuan/CampusPilot-Public/issues)!

## Demos

Click a preview to watch a 12-second in-app walkthrough. The interface is in Chinese and uses sample data.

<table>
<tr><th>Discover</th><th>My interests</th><th>Assistant</th><th>Action center</th></tr>
<tr>
<td><a href="frontend/public/guide-videos/discover.mp4"><img src="frontend/public/guide-videos/discover.webp" width="200" alt="Filter campus notices"></a></td>
<td><a href="frontend/public/guide-videos/direction.mp4"><img src="frontend/public/guide-videos/direction.webp" width="200" alt="See why an opportunity matches"></a></td>
<td><a href="frontend/public/guide-videos/assistant.mp4"><img src="frontend/public/guide-videos/assistant.webp" width="200" alt="Ask about a notice"></a></td>
<td><a href="frontend/public/guide-videos/actions.mp4"><img src="frontend/public/guide-videos/actions.webp" width="200" alt="Confirm a plan"></a></td>
</tr>
</table>

Here is how you might prepare for a competition.

1. Search for the competition in Discover. Check the registration deadline and event date separately. Expand the evidence if dates conflict.
2. Enter your goals, interests and strengths. Review your score and the reasons for the match. Scores based on limited information are marked as estimates.
3. Select one to five notices and ask the assistant about eligibility or required documents. This step requires model configuration.
4. Edit the draft plan. CampusPilot creates projects and tasks only after confirmation. You remain responsible for registering and submitting materials.

## Run locally

This multi-user prototype includes source code and demo data. You run your own instance and create your own accounts. The instructions below use Windows PowerShell, Python 3.13, uv, Node.js 24.20+ and npm 11.19+.

```powershell
git clone https://github.com/SignalLuan/CampusPilot-Public.git
cd CampusPilot-Public
uv sync --project backend --frozen --group dev --python 3.13
$root = (Get-Location).Path
New-Item -ItemType Directory -Force runtime_data | Out-Null
$env:CAMPUSPILOT_ACCOUNTS_DB = Join-Path $root 'runtime_data/accounts.sqlite3'
$env:CAMPUSPILOT_MODEL_BUDGET_DB = Join-Path $root 'runtime_data/model-budget.sqlite3'
$env:CAMPUSPILOT_SITE_ORIGIN = 'http://127.0.0.1:3000'
$env:CAMPUSPILOT_MODEL_DAILY_LIMIT = '0'
cd backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Leave that terminal running. Open another terminal in the repository root.

```powershell
cd frontend
npm ci
npm run dev
```

[Create an account](http://127.0.0.1:3000/account) without an invitation code. Open [Discover](http://127.0.0.1:3000/discover) to explore three [sanitized examples](data/README.en.md), bookmark one and inspect its evidence. The example sets the daily model limit to zero for a fresh ledger. Browsing requires no key. Read the [backend guide](backend/README.en.md) before enabling model calls, which may incur charges.

## Architecture

| Component | Responsibilities |
| --- | --- |
| [Next.js frontend](frontend/README.en.md) | User interactions, same-origin proxy and side-by-side reports and evidence |
| [FastAPI backend](backend/README.en.md) | Accounts, permissions, article reading, matching, model calls and task confirmation |
| [Contracts](contracts/) and [samples](data/README.en.md) | Shared fields, source validation and offline regression tests |
| [Scripts](scripts/) | Collection jobs, data checks and evaluation |

Enable background collection separately. Some notices may be missed, and OCR or model output may contain errors. Check eligibility, dates and registration instructions against the latest official notice.

The CampusPilot team developed this project together. This repository presents the source code prepared after the competition. No open-source license is included. Third-party notices and dependencies belong to their respective rights holders.
