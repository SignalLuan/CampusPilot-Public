[简体中文](IMPORT_COMPLETENESS_CONTRACT.md) · **English**

# Import and coverage contract

Each import checks the body, images, attachments and links. Reports show what was read, gaps and date conflicts. See [automatic reports](AUTOMATIC_ACTIVITY_REPORT.en.md) for model configuration.

Records stay in the runtime directory. Only the creator can see a manual report.

## Entry points

- `POST /api/v1/imports` accepts JSON `{ "url": "https://..." }` and returns HTTP 202 with an ImportReport. The restricted reader continues in the background.
- `GET /api/v1/imports/{id}` returns the latest ImportReport. The ID contains 32 lowercase hexadecimal characters and cannot specify arbitrary file paths.
- Open `/import` from the home page to submit a public URL and poll its status. Use `/import?id=...` to reopen a saved report.
- Opportunity details add nullable `source.inspection`. GET attaches the latest saved report for that source without network access. The page displays it directly.
- All live reads share one import service. After fetching the body it inventories images, attachments, archive members, video and subtitle references, and body links. It processes entries before summarizing dates and gaps. Offline scripts reuse the same HTML inventory parser.

## ImportReport shared by frontend and backend

```typescript
type DateClaim = {
  kind: string; label: string; raw_text: string; date: string | null;
  source_url: string; resource_id: string | null; source_location: string;
};
type ImportResource = {
  id: string; url: string; kind: string;
  scope: "body" | "attachment" | "page";
  parent_id: string | null; archive_member: string | null;
  read_state: "discovered" | "fetched" | "text_extracted" | "reviewed" | "decorative" | "not_relevant" | "failed" | "blocked" | "unsupported";
  sha256: string | null; text_excerpt: string | null;
  read_scope: string; gap: string | null;
  review_method: string | null;
  pages_total: number | null; pages_read: number | null;
  ocr_text: string | null;
  content_role: "text" | "decoration" | "unknown";
};
type ImportReport = {
  schema_version: 1; id: string;
  status: "queued" | "running" | "finished" | "failed" | "interrupted";
  source_url: string; created_at: string; updated_at: string;
  origin: "manual" | "automatic"; // Older reports default to manual.
  classification: "opportunity_notice" | "historical_report" | "opening_information" | "information_notice" | "unknown";
  body: {status: "unread" | "read" | "failed" | "blocked"; text: string; sha256: string | null; selector: string | null; reason: string | null; acquisition_method: "bounded_http" | "automated_public_browser" | null; title: string | null; author: string | null; published_at: string | null};
  resources: ImportResource[];
  gaps: Array<{resource_id: string | null; code: string; description: string}>;
  date_claims: DateClaim[];
  date_conflicts: Array<{kind: string; label: string; claims: DateClaim[]; explanation: string}>;
  coverage_status: "body_unavailable" | "needs_review" | "reviewed_scope";
  full_read_verified: false;
  notes: string[];
  activity: ActivityReport | null;
};
type ActivityReport = {
  status: "ready" | "pending" | "failed" | "unavailable";
  title: string | null; summary: string | null;
  sections: Array<{
    id: "overview" | "schedule" | "eligibility" | "materials" | "application" | "costs" | "contact" | "rules";
    title: string; availability: "provided" | "not_stated" | "needs_review";
    items: Array<{text: string; evidence: Array<{source_id: string; excerpt: string}>}>;
    key_points: Array<{text: string; evidence: Array<{source_id: string; excerpt: string}>}> | null; // May be missing from older reports.
  }>;
  warnings: string[]; method: "deepseek" | null;
};
```

A downloaded image still needs review. PDF text extraction leaves diagrams unchecked, and a thumbnail does not establish video coverage. A parsed body may be `read`. Media normally stays `fetched` or `text_extracted` with a gap. The states `reviewed`, `decorative` and `not_relevant` require review records matching the current content hash. Render API content as plain text, validate resource links and never execute source HTML.

Deduplicate sources and resources while keeping attachments outside the body. Label navigation and footer resources separately. Missing bodies, CAPTCHAs, login pages and fetch failures preclude complete coverage. Once the API holds the exclusive lock, it recovers the journal, keeps unstarted queued jobs and marks uncertain running jobs interrupted. It reconciles completed reports with SQLite without a second charge. This design assumes a single machine.

## Resource reviews

The registry lives at `data/import_reviews.json` in the repository.

```typescript
type SourceReview = {
  source_url: string;
  classification: "opportunity_notice" | "historical_report" | "opening_information" | "information_notice" | "unknown";
  body_text_sha256: string | null;
  resources: Array<{
    url: string; archive_member: string | null; sha256: string;
    status: "reviewed" | "decorative" | "not_relevant";
    method: string; scope: string; checked_at: string;
    pages_total: number | null; pages_read: number | null;
    notes: string[];
  }>;
  date_claims: DateClaim[];
  notes: string[];
};
// registry: {schema_version: 1, sources: SourceReview[]}
```

Reviews cover only examined resources. Recheck resources after a hash change. Videos link back to the original notice.

Group dates by purpose. Internal submission, competition registration, event dates and post-admission confirmation stay separate. For conflicting values with one purpose, show both sources and excerpts without picking a winner. Never supply a missing year. The January 22 website date and January 25 attachment date remain an unresolved conflict. List organizer milestones separately.

## Reading and writing limits

- Accept credential-free HTTPS links from approved public university domains such as sysu.edu.cn and its subdomains, and listed media hosts including mp.weixin.qq.com and mmbiz.qpic.cn. Reject arbitrary upstream hosts and local files.
- Check allowed domains and resolved addresses for every request, redirect and resource URL. Reject local, private and special-use IPs. Disable environment proxies and default authentication. Use bounded GET requests with time, count, individual size, total size and archive member limits.
- Never automatically submit forms, log in, send email or join groups via QR codes. Record unread resources and reasons. Link to the original for videos. Show ordinary navigation outside the body separately without counting it as a reading gap. Still inspect attachments and embedded PDFs.
- Local POST requests reject untrusted Origin or Host headers independently of CORS. The API processes one report at a time. Unique IDs and atomic replacement in a fixed runtime directory prevent accidental overwrites and arbitrary path access. API errors exclude local paths, stacks, headers and keys.
- Never execute attachments or unpack archives by member path. Reject traversal, symlinks, decompression bombs and oversized members. Use pinned dependencies for PDF extraction and flag unsupported formats explicitly.

## Acceptance checks

A live import should automatically produce a body result, resource inventory, reading scope and gaps that survive refresh. Controlled HTTP tests cover missing resources or bodies, redirects, private networks, limits, archives, partial failures, date purposes and conflicts, changed hashes and restart recovery. UI tests cover polling, errors, historical articles, resource tables, conflicts and compatibility. Use isolated local ports for integration checks with modeling and sports notices. Record successful and failed resources separately.

## Public WeChat articles

Backward-compatible nullable body fields include `acquisition_method` (`bounded_http` or `automated_public_browser`), `title`, `author` and `published_at`. The API prefers a shared isolated browser for WeChat. Browser limits differ from HTTP limits. See [WeChat reading](WECHAT_AUTOMATIC_READING.en.md). A failed read preserves its blocked state. An old snapshot cannot establish current success.

## Highlights and full evidence

Show `key_points` first, with a one-sentence overview, two lines for a single event's time and place, and a few key requirements elsewhere. Expand `items` by section to see full verbatim evidence. Check paraphrases separately from excerpts. Discarding an invalid summary preserves verified evidence. Keep session pairs and deadline purposes intact. Both import paths share the [activity report](AUTOMATIC_ACTIVITY_REPORT.en.md).
