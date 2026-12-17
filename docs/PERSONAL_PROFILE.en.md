[简体中文](PERSONAL_PROFILE.md) · **English**

# Personal profiles and local article matching

The home page `/` shows opportunities relevant to you. Use `/profile` to edit goals, ideas, strengths, priorities, interests, current needs and topics to exclude. Each field is optional and accepts up to 2,000 characters. Saving updates existing matches. Deleting clears the profile and results. Discover lives at `/discover`. Old filter links on the root route redirect there.

Account mode isolates profiles. Optional AI scoring requires explicit consent. The local rules below run without a model.

## Matching behavior

- While the API runs, a local thread scans registered samples and all saved notices from current sources every five seconds. You can close the browser. The discovery worker must run separately to fetch new articles.
- Each result depends on the profile version, full article fingerprint and rule version. Changes trigger recomputation. A scan using an older profile cannot overwrite a newer or deleted profile.
- Results distinguish relevant topics, excluded topics and cases with no clear connection yet. Explanations quote profile terms and saved title or body excerpts. Incidental mentions can trigger a match. Verify eligibility and deadlines separately.
- Rules cover common terms and aliases and can match unfamiliar phrases literally. They may miss context, complex negation or implied needs. A missed match says nothing about eligibility. Specific topics work better than broad aspirations.
- The profile page, discovery cards and both detail views reuse results. Aliases of one article appear together. An exclusion on any version takes priority. The browser refreshes about every 15 seconds without overwriting unsaved edits.
- Recommendations and Discover show a clickable title and one main category. Details contain reasons and evidence. Check dates and audience because older notices may appear.
- Home shows groups of three with previous and next controls. Discover shows five per page. Cards keep the full title and category, with bold 22 px titles on desktop and 20 px on mobile. Filter changes reset pagination without deleting articles.

## Storage and API

Legacy single-user mode defaults to `runtime_data/collector/personal.sqlite3`. In account mode, the profile service locates each private directory separately from the public collection database. Git ignores these files. Use `create_app(personal_db_path=...)` for isolated tests or previews. Profiles and results stay out of the public opportunities API, report prompts and process logs.

`GET/PUT/DELETE /api/v1/personal` validate the local context and disable caching. Browsers use the same-origin `GET/PUT/DELETE /api/personal` proxy. It checks Host and Origin, rejects cross-site requests and forwards only to loopback. PUT requires JSON with all seven text fields.

```json
{"goals":"","ideas":"","strengths":"","focus":"","interests":"","needs":"","avoid":""}
```

Each account has its own profile and results. Without an account database, legacy single-user mode remains available. Encryption at rest and cross-device synchronization are not guaranteed. Matching stops when the API stops or the computer sleeps or shuts down. Discovery and paid reporting have independent settings and may still use models.
