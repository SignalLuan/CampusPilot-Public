[简体中文](CONFIGURATION.md) · **English**

# Environment settings

The [example file](../.env.example) lists the settings below. The app does not automatically load the root `.env`. Follow [local setup](../README.en.md#run-locally) to set variables before startup.

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_MODEL=deepseek-flash
CAMPUSPILOT_API_BASE_URL=http://127.0.0.1:8000
CAMPUSPILOT_ACCOUNTS_DB=
CAMPUSPILOT_MODEL_BUDGET_DB=
CAMPUSPILOT_SITE_ORIGIN=http://127.0.0.1:3000
CAMPUSPILOT_MODEL_DAILY_LIMIT=0
```

| Process | Settings |
| --- | --- |
| Frontend server | Point `CAMPUSPILOT_API_BASE_URL` to the local API. Keep model keys out of the frontend and variables prefixed with `NEXT_PUBLIC_`. |
| Backend service | Account mode needs separate absolute paths for the account database and usage ledger. Leave both empty for public sample mode. Match `CAMPUSPILOT_SITE_ORIGIN` to the browser origin. |
| Model requests | Set `DEEPSEEK_API_KEY` and `DEEPSEEK_MODEL` only on the backend. The example daily limit is zero. Preserve the policy of any existing ledger. |

Keep credentials and databases out of Git. See [backend configuration](../backend/README.en.md).
