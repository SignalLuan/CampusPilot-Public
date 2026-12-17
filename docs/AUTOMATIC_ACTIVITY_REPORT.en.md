[简体中文](AUTOMATIC_ACTIVITY_REPORT.md) · **English**

# Automatic reports and image text

Imported reports distinguish body text, images and attachments. Fixed samples work offline.

## Images and presentation

The report prioritizes event information. Local Windows Chinese OCR accepts up to 24 body images totaling 40 MiB. Original images never reach the model. A decorative blue divider yielded no text. In an offline basketball notice test, 12 of 14 images produced no recognizable text. The remaining two showed a logo and a group QR code. QR patterns can generate noise, so character counts say little about useful rules.

The main view shows event details and expandable evidence. Images without useful text or a known purpose appear in reading details. Text-bearing images include recognized text, source links and an accuracy warning. Maps, diagrams and QR codes may still matter even when OCR finds nothing. Check the source before assuming full coverage.

A fixed local system runner reads data files without executing page scripts or attachments. Limits are 12 MiB input, 24 million pixels, 10,000 pixels per dimension, 50,000 output characters, 512 KiB process output and 30 seconds per run including startup and capability detection. Some Windows servers take 19–22 seconds just to report missing Chinese OCR, exceeding the previous 20-second timeout. Temporary images are removed after use and excluded from Git. Missing OCR support or parsing failures leave explicit gaps.

## Generation and evidence

New imports use one configured DeepSeek request. GET requests and refreshing older reports never trigger extra calls. Reimporting from an old report generates a new ID and preserves the previous record.

Set `DEEPSEEK_API_KEY` in the service environment. Application code does not open `.env`. Select a model with `DEEPSEEK_MODEL`, defaulting to `deepseek-flash`. The launcher injects local credentials only into the backend. The frontend, automated browser and OCR processes need no key. Keep keys out of request parameters, reports, logs and Git.

Only retrieved public text, OCR output and attachment text go to `https://api.deepseek.com/chat/completions`. Original images, private profiles, sessions and key files stay local. The request uses JSON output with reasoning and tools disabled. It ignores environment proxies, redirects and automatic retries. Limits are 60,000 body characters and 24 image or attachment texts totaling 40,000 characters with up to 12,000 each. Excess content remains marked uncovered. Responses allow 8,000 output tokens, 120,000 bytes and 120 seconds. See [JSON mode](https://api-docs.deepseek.com/guides/json_mode/) and [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/).

Each fact in the evidence layer quotes a continuous passage from `body` or a resource ID. The server numbers excerpts. The model selects IDs by section and supplies highlights. The server retrieves original text from its mapping. Splitting follows source lines and preserves line breaks and table text. Limits are 4,000 characters per excerpt and 600 excerpts overall, subject to the original input caps. Sorting and deduplication stay within sections. Sources never get spliced together. Unknown IDs trigger a warning and are discarded. If none remain valid, generation fails. Unclassified or truncated excerpts leave gaps pending verification. Instructions in sources are data. The model cannot invoke tools, register or determine eligibility. Missing, unread and ambiguous information remain distinct. Never invent a year, infer a deadline from an event date or QR expiry, or mistake a publication inbox for a registration address.

Validation prefers literal matches. For whitespace-only differences, a unique match within the specified source allows recovery of the original continuous passage, including its whitespace. Numbers, punctuation, case and wording must match. Ambiguous, cross-source or irreconcilable evidence is rejected. The evidence layer accepts only excerpt references. The `key_points` layer can combine and paraphrase cited excerpts. Numeric identifiers must appear in the cited text. Conservative checks cover prohibitions, exceptions and obligations in eligibility, materials and rules. Summaries can still misinterpret the source.

Poster-only notices may produce reports when OCR finds useful text in the public body. The original lack of body text remains recorded. OCR cannot turn a CAPTCHA or login failure into success. `ready` indicates structural and evidence checks passed. Accuracy, complete coverage and human review remain unverified. `full_read_verified` stays false.

## Status and validation limits

Network reading and OCR each allow 90 seconds. Model requests allow another 120 seconds. Frontend polling stops after 240 attempts or 360 seconds, leaving the report available for manual refresh. Model failures preserve the body and reading results. Fixed messages identify network, truncation, JSON, structure or citation failures without revealing upstream responses or exceptions. A restart during generation marks the report interrupted and ends the pending state.

## Highlight layout

The overview uses one sentence. Single events show date and start/end times on one line and campus, room or participation mode on another. Other sections usually contain up to three points. Multiple sessions retain their own times and places. Each section has one expandable block containing the saved excerpts. Registration deadlines belong in the registration process. Missing locations stay unresolved unless the source confirms an omission.

One model request produces both highlights and citations.
