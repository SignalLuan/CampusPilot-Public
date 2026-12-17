[简体中文](NOTICE_DETAILS_CONTRACT.md) · **English**

# Supplemental notice details

The 18-field V2 extraction remains traceable. A fixed `notice_details.json` in a registered sample directory holds multiple roles, groups, stages and submission links. The API neither scans arbitrary directories nor accepts client file paths. Keep `annotation_info.json` as a historical review record.

## File and API types

```typescript
type ContentSummary = {
  location: string | null;
  schedule: string | null;
  capacity: string | null;
};
type NoticeDetails = {
  schema_version: 1;
  summary: ContentSummary;
  sections: Array<{
    id: string; // Unique. Start with a lowercase letter and use only lowercase letters, digits and hyphens.
    title: string;
    items: Array<{
      title: string;
      facts: Array<{label: string; value: string}>;
      links: Array<{label: string; url: string}>;
      evidence: Array<{excerpt: string}>;
    }>;
  }>;
  coverage: {
    body_scope: string;
    unread: string[];
    omitted: string[];
    not_stated: Array<"application_deadline" | "location" | "capacity" | "costs" | "materials" | "workload">;
    contact_status: "published" | "not_provided" | "redacted" | "unknown";
  };
};
```

Items in `GET /api/v1/opportunities` and the detail view include `content_summary: ContentSummary | null`. The response from `GET /api/v1/opportunities/{id}` also includes `notice_details: NoticeDetails | null`. Existing samples without a supplement return null and need no baseline rewrite. The frontend tolerates absent fields but validates supplied values.

`summary` describes evidence for display. It must not overwrite canonical location, capacity, event dates or deadlines. For example, four roles with different shifts cannot be represented as one continuous attendance period. Preserve month and day when the year is unknown.

Each item requires nonempty evidence found as a continuous excerpt in the saved `source.txt`. Fact values use source wording. Links must come from the public source and pass checks for public HTTP(S) URLs without credentials. Forms are never opened automatically. Summaries and subheadings are editorial text.

When a reviewer actually reads public rules in an image, append a labeled transcription to `source.txt` with the image URL and scope. Record illegible content in `unread`. Unread images and attachments do not establish that information was absent. Navigation, footers and example student IDs may be excluded and listed in `omitted`. Bundled samples use placeholders for contact information.

## Display and validation

- Show supplemental sections before eligibility so roles, stages, groups and links are easy to find. Keep source text accessible.
- Lists and sidebars prefer nonempty `content_summary` descriptions of location, schedule and capacity. Leave unknown numeric fields empty.
- Coverage distinguishes processed, unread and deliberately omitted material. Contact status must match the content. Use “not provided by source” only for verified `not_stated` fields. Other missing values await verification.
- The two supplemental examples remain AI-assisted references with `human_review_status=pending` and `model_tested=false`. No model API is required.
- Reject symlinks, directory junctions, invalid structures, duplicate section IDs, discontinuous evidence and unsafe links. Errors must hide internal paths.
- Check both test suites, types, builds, browser integration and privacy before publishing changes.
