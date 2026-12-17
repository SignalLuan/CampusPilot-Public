[简体中文](EXTRACTION_CONTRACT.md) · **English**

# Campus opportunity extraction contract V2

## Separate checks for core facts and details

The 18-field schema keeps the strict `passed`, `errors` and exit codes. `core_validation` checks mechanical support for title, publisher, publication date, location, application deadline, event time and eligibility. It lists unknowns and always sets `semantic_review_required=true`. `detail_validation` covers materials, contacts, lists, secondary stages and group QR expiry. A `coverage_status` of `not_assessed` leaves completeness unverified. Passing mechanical checks cannot establish semantic accuracy or human review. A QR expiry error remains separate from a registration deadline error.

Evidence matching tries the exact text first, then normalizes CRLF, LF and CR without deleting blank lines or merging paragraphs. Within-line whitespace differences are allowed. A single explicit range can omit its second year, but reversed months do not imply a year change. Supported Chinese expressions include 上午6点 (6 am) and 下午3点30分 (3:30 pm). ISO zero padding expresses format only. Record original precision in review notes. Do not supply missing times or days.

`scripts/prepare_public_input.py` reads a unique H1 and an explicitly labeled publication date from archived HTML into a fresh sample directory. Missing or ambiguous values stay unknown. The script writes LF text before hashing the file and preserves previous test inputs and reports.

This standalone validator takes local notice text and extracted JSON. It uses PowerShell 7.4+, built-in `Test-Json` and .NET without extra dependencies, network access or model calls. It does not operate the opportunity database, backend or personal eligibility service.

The [draft-07 schema](../contracts/opportunity-extraction.schema.json) uses only same-file `$ref` entries. Every object requires all fields and sets `additionalProperties: false`. Use `null` for unknown scalars, `[]` for unknown arrays and `"unknown"` for an unknown category. Empty strings, zero, assumed approval and omitted fields are invalid substitutes.

## Required fields

There are exactly 18 top-level fields. Preserve the literal Chinese enum values when generating JSON.

| Field | Type and purpose |
| --- | --- |
| `title`, `publisher`, `location` | Strings or null. Preserve source information. |
| `category_label` | One of `竞赛` (competition), `科研招募` (research recruitment), `校园活动` (campus event), `学术夏令营` (academic summer camp), `学术营` (academic camp) or `unknown`. Ignore website navigation labels. |
| `published_date` | Publication date as `YYYY-MM-DD` or null. |
| `published_at` | ISO timestamp to the second with offset, or null. Never infer midnight from a date. |
| `capacity` | Object with `maximum`, `guaranteed_places` and `evidence`. Unknown counts are null. |
| `deadlines` | Array distinguishing material submission, registration, post-admission confirmation and other deadlines. |
| `event_period` | Object with `start_date`, `end_date`, `start_at`, `end_at`, `timezone`, `timezone_basis` and `evidence`. |
| `admission_announcement` | Object with `raw_text`, `normalized_at`, `timezone`, `timezone_basis` and `evidence`. Keep approximate periods such as early in the month approximate. |
| `eligibility` | Uniform array preserving full eligibility clauses, subjective criteria, exceptions and selection notes inside numbered items. |
| `required_materials`, `other_listed_materials` | Both fields are arrays of the same material type. Never collapse the latter into one object. |
| `application` | Object containing questionnaire URL and specific deadline, email, PDF requirements, original size, byte count, filename templates, subject and evidence. Preserve unknowns. |
| `costs` | Object with `provided`, `self_paid`, `application_fee` and `evidence`. Free room and board may still leave other costs. |
| `contact` | Object with `name`, `phone`, `email` and `evidence`. |
| `workload_estimate_hours` | Nonnegative number or null. Leave null without evidence. |
| `review_notes` | Array of strings recording conflicts, unread content and questions for human review. |

Every `deadline` includes `kind`, `raw_text`, `date`, `normalized_at`, `timezone`, `timezone_basis`, `applies_to` and `evidence`. Allowed kinds are `application_materials_submission`, `application_registration`, `admitted_participant_confirmation`, `other` and `unknown`. Use an explicit date or null. Without a specific time, `normalized_at` must be null.

Each `eligibility` entry has six fields.

- `source_number` holds the initial Arabic numeral or null for an unnumbered line.
- `field` is a short identifier. Keep the original sentence separately.
- `raw_requirement` holds the entire eligibility sentence without its leading number, including qualitative conditions.
- `interpretation` contains a supported explanation or null.
- `assessment` accepts only `requires_manual_review` or `unknown`. Never approve or reject an individual automatically.
- `evidence` is an array of continuous source excerpts.

Each `material` has `name`, `raw_requirement`, `count`, `signature`, `certification`, `accepted_examples`, `mandatory_for_all_applicants`, `note` and `evidence`. For papers, patents or awards with unclear requirements, leave `mandatory_for_all_applicants` null. Do not infer mandatory or optional status.

The `application` keys are `questionnaire_url`, `questionnaire_specific_deadline`, `email`, `application_form_pdf`, `evidence_bundle_pdf`, `evidence_bundle_max_size_raw`, `evidence_bundle_max_bytes`, `application_form_filename_template`, `evidence_bundle_filename_template`, `email_subject_template` and `evidence`. Record the explicit questionnaire deadline or null. Never copy a material deadline into that field by default. Preserve “20M” literally and leave the byte count null if the unit convention is unclear.

## Evidence and date rules

Each `evidence` array follows `[{"excerpt":"one continuous source passage"}]`. Only `excerpt` is allowed. Use separate entries for nonadjacent passages. A single matching excerpt must cover each eligibility or material `raw_requirement`.

The validator searches for a case-sensitive continuous passage. If that fails, it tolerates whitespace differences within one line. Joining adjacent paragraphs with a space fails. A genuine continuous quotation may retain original line breaks. Finding a passage cannot prove that it supports every summary or number in the object.

`timezone_basis` accepts `source_explicit`, `context_inferred` or `unknown`. A Chinese notice without an explicit time zone may use `Asia/Shanghai` and `context_inferred` with an explanation in `review_notes`. Keep inference distinct from explicit facts. Timestamp offsets must match the zone.

Supported formats include `YYYY-MM-DD`, `YYYY年M月D日`, `YYYY年M月D-D日` and numeric `HH:mm[:ss]`, including the Chinese prefixes 下午, 晚上 and 傍晚. Checks cover recognizable dates, clocks, offsets and event ordering. Natural-language coverage is limited. For date-only, approximate or unsupported expressions, preserve the original, set the exact time to null and add a review note. Never invent midnight, 23:59 or another cutoff.

## Offline validation and reports

Run from the repository root.

```powershell
pwsh -NoProfile -File scripts/Test-CampusPilotExtraction.ps1 `
  -ExtractionPath tests/fixtures/extraction/valid-sysu.json `
  -SourcePath data/samples/001_SYSU_1697/source.txt

pwsh -NoProfile -File tests/Test-ExtractionValidation.ps1
```

Supply `ExtractionPath` and `SourcePath`, optionally `SchemaPath` and `ReportPath`. The default schema is `../contracts/opportunity-extraction.schema.json` relative to the script. Standard output contains one compact JSON report. An optional report file receives the same JSON and may not overwrite inputs. Even custom schemas must use local references. External references are rejected before `Test-Json`.

| Report field | Meaning |
| --- | --- |
| `passed` | Whether mechanical checks passed. |
| `schema_valid` | Whether fields and types match the schema. |
| `manual_review_required` | True for unrecognized numbering or content requiring judgment, including extracted eligibility. Can coexist with a passing result. |
| `evidence_checks` | Evidence positions and coverage of recognized numbers. Unrecognized cases return `needs_manual_review`. |
| `errors` | Entries contain only `code` and `path`. Input and exception contents stay private. |
| `caveat` | Explains why structure, excerpts and limited checks cannot guarantee semantic completeness or individual eligibility. |

Exit code 0 means success. Code 2 indicates invalid extraction, including malformed JSON, schema mismatch, missing evidence, omitted clauses or recognizable date contradictions. Code 1 indicates an operational failure involving files, schema configuration or report writing.

Some PowerShell versions convert ISO strings to `DateTime` in `ConvertFrom-Json`, potentially changing offsets during serialization. The validator uses .NET `JsonDocument` to preserve strings and built-in `Test-Json` for schema checks. Callers should use `-DateKind String` where supported.

## Coverage of numbered requirements

The validator recognizes standalone headings 申请对象及人数, 申请对象, 申请条件, 报名条件 and 资格条件, optionally preceded by a Chinese section number. It reads lines beginning with Arabic numerals until the next Chinese section heading. It compares each complete sentence with the matching numbered `eligibility.raw_requirement` without relying on subject or research keywords.

The SYSU sample requires all five numbered items. Preserve research interest and ability in item two, the ranking exception in item three and selection details in item five. Unrecognized layouts require manual review.

This check covers literal completeness in recognized sections. Review unnumbered conditions, restrictions elsewhere, images, attachments, forms, category selection, cross-field meaning and personal relevance separately. Even `passed=true` cannot establish complete accuracy, business approval or an extraction accuracy rate. The validator cannot recover facts missing from the source.

## Prompts and fixtures

[opportunity-extraction-v2.txt](../prompts/opportunity-extraction-v2.txt) is the system template. Replace its single literal `{{SCHEMA_JSON}}` placeholder with the full schema JSON. Send `<source_document>…</source_document>` separately as a user message. The template contains no reference answers. Keep `expected.json` away from the model and treat source instructions as data.

`tests/fixtures/extraction/valid-sysu.json` is an AI-assisted contract reference derived from public text. It is independent of model output and earlier references. Its preview copy in `data/samples/001_SYSU_1697/annotation.v2.json` awaits human review. The `synthetic-unknown*` fixtures are fictional. Tests cover complete samples, omitted research criteria and ranking exceptions, fabricated or spliced evidence, within-line whitespace, navigation categories, nested type changes, unknowns, fabricated dates, contradictory times, operational errors and input protection.
