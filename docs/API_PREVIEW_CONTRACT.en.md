[简体中文](API_PREVIEW_CONTRACT.md) · **English**

# Local read-only opportunities API

Preserve the original title, purpose and precision of application and event dates. Leave unknowns unresolved. List and detail items carry `deadline_conflict: boolean`, default false. If a registered annotation explicitly identifies conflicting application dates, the summary returns null for `application_deadline`, sets the status to unknown and prompts the reader to check the source. Details retain each date. This conservative check uses reference notes and cannot detect every conflict or establish accuracy. Different roles or stages may legitimately have different dates.

Cards and detail headers link directly to the original. Materials and rules are supplementary and may be incomplete. Unread details do not invalidate every primary field. Both servers listen on loopback, with the frontend on 3000 and the API on 8000. Server-side requests keep the CORS allowlist narrow.

Fixed sample queries connect Next.js to FastAPI without private profiles, writes or model calls. Local imports and the background queue can write data and use models. The preview uses reviewed public text and AI-assisted reference annotations. Live model responses stay in ignored directories. The extraction schema stays unchanged.

## Routes

Automatic records have separate read-only endpoints, `GET /api/v1/updates` and `GET /api/v1/updates/{id}`. Their mode is `automatically_collected` and verification remains pending. See [automatic collection](AUTOMATIC_COLLECTION.en.md) for storage, fields and limits. The fixed sample contract below applies only to `/opportunities`.

- `GET /api/v1/health` returns `{status:"ok", service:"CampusPilot", mode:"public_sample_preview"}`.
- `GET /api/v1/opportunities` returns `items`, `total`, `as_of` and `data_mode`.
- `GET /api/v1/opportunities/{id}` returns `item`, `extraction`, `source`, `notice_details`, `as_of` and `data_mode`.

`data_mode` is always `reviewed_public_samples`. The Beijing date `as_of` uses `YYYY-MM-DD` for deadline comparisons. Optional filters are `q` (up to 100 characters) and `category` (extraction enum). Legacy `temporal_status` parameters are ignored. Responses retain `expired`, `open` and `unknown`. An open deadline only means it has not passed. Registration might not have started. Without a reliable deadline the status stays unknown, regardless of the event date.

## List items

Each item follows this structure. The example preserves Chinese values as returned by the API.

```json
{
  "id": "001_SYSU_1697",
  "title": "公开通知标题",
  "category": "学术夏令营",
  "publisher": "公开发布单位",
  "location": "公开地点或null",
  "published_date": "2026-06-17",
  "application_deadline": "2026-06-29T12:00:00+08:00",
  "event_start_date": "2026-07-11",
  "event_end_date": "2026-07-13",
  "temporal_status": "expired",
  "source_url": "https://sges.sysu.edu.cn/article/1697",
  "annotation_status": "reference_reviewed",
  "model_tested": true,
  "manual_review_required": true,
  "content_summary": null
}
```

`title`, `category` and `id` are strings. Publisher, location, publication date, application deadline and event start and end dates may be null. An `application_deadline` can be a date or an ISO timestamp with an offset. Preserve date-only precision. Only application materials or registration deadlines count. Post-admission confirmation is separate. Use the earliest reliable applicable deadline, preserve each purpose in details and surface conflicts. When only today's date is given, the exact cutoff and status remain unknown.

## Details

`item` matches the list entry. `extraction` contains the AI-assisted 18-field reference. The `source` object provides `url`, `published_date` and `text`. Text comes only from reviewed public content or evidence with stated omissions. Fixed samples use registered files only. They never read .env files, credentials, client-specified paths or user profiles. The optional `source.inspection` can read an existing report from `runtime_data/imports`.

`notice_details` adds roles, groups, stages, submission links and coverage. The list and detail field `content_summary` describes locations, schedules and capacity. Both fields are null without a supplement. Never combine distinct roles into one invented schedule, location or headcount. See the [notice details contract](NOTICE_DETAILS_CONTRACT.en.md). Sample contacts are placeholders. Distinguish unread information from confirmed omissions.

Unknown IDs return 404 with `{error:{code:"not_found",message:"未找到该公告"}}` (“Notice not found”). Errors must hide credentials, paths and stack traces. The catalog provides no write endpoint.

The [import contract](IMPORT_COMPLETENESS_CONTRACT.en.md) covers local reports separately. A detail GET can attach a saved report as nullable `source.inspection` without a network fetch. Clients remain compatible when there is no report.

## Local sample registry

Maintain the registry in `data/public_catalog.json` using this structure.

```json
{
  "schema_version": 1,
  "data_mode": "reviewed_public_samples",
  "samples": [
    {
      "id": "001_SYSU_1697",
      "directory": "001_SYSU_1697",
      "annotation_file": "annotation.v2.json",
      "annotation_status": "reference_reviewed",
      "model_tested": true
    }
  ]
}
```

Each `directory` must be a direct child of `data/samples`. Read registered entries only. Never construct disk paths from request IDs. Validate each `annotation.v2.json` against the existing JSON Schema and separately review evidence and annotation status. New AI-assisted references do not count as model-tested.

The API defaults to 127.0.0.1:8000 with CORS limited to the local frontend on port 3000. The frontend binds to 127.0.0.1:3000 and calls the API server-side via `CAMPUSPILOT_API_BASE_URL`. It neither needs a model key nor loads the root .env file. The browser passes only selected IDs and filters.
