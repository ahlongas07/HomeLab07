# Paperless OCR Score Version 4 — Proposal

**Status:** Proposal kept for impact review at the owner's request
(2026-12-16); not a Sprint and not approved.

**Depends On:** [SPRINT-023](../../sprints/SPRINT-023.md) (score version 3,
job, baselines, dashboard, calibration).

**Feeds:** [SPIKE-004](../../sprints/SPIKE-004.md). As proposed, stage 2 of
the Spike (real documents) would not start until this proposal is
implemented and every baseline is set with score version 4.

---

## Owner decisions recorded for this document

- **Why version 4 (owner, 2026-12-16).** The owner's review of score
  version 3 and of the dashboard found these gaps:
  - a PDF counts as `born_digital` with 20 non-space characters in its own
    text layer, and is scored by T alone. T is a containment measure, so a
    PDF whose layer covers only part of the document scores green however
    bad the rest of its text is: a digital cover before scanned pages, a
    scan with a stamped header, or a PDF from a scanning app that brings its
    own OCR layer;
  - an image is never green, so after Claude reads one it is still below the
    SPIKE-004 threshold and would be selected again;
  - documents yellow by rule (`image`, `image_only`) fill **Documents to
    review**;
  - an empty document listed in `image-only.txt` shows yellow 60;
  - monitoring captures that share the exact signals of document 255,
    which had 64 % error in the calibration, are yellow by density and the
    score cannot tell whether they read well;
  - with images capped and born-digital PDFs scored by T, the D/R/N/E
    formula decides only for scans, and the calibration had two of the 14
    scans in the archive.
- **Rule-held documents apart by reason (owner, 2026-12-16).** The
  dashboard separates documents whose reason is `image` or `image_only`
  (10 today), not every image. Images yellow by their own signals stay in
  **Documents to review**.
- **Read by AI (owner, 2026-12-16).** The job knows a document was read by AI
  from the Paperless tag that paperless-gpt adds, stored by tag number, or,
  if SPIKE-004 stage 1 shows that paperless-gpt adds no tag, from a private
  list of document IDs. The scoring account keeps its `403` on `/api/tags/`.
- **Empty content wins (owner, 2026-12-16).** This changes the SPRINT-023
  decision that applied `image_only` to empty content. An empty document
  means the OCR produced nothing, which always needs action; the
  `image_only` yellow is for text that exists but is not what the document
  is about.
- **Calibration inside this proposal (owner, 2026-12-16).** The scan and
  monitoring calibration is part of this proposal, not later work.

## Placeholders and private values

| Placeholder | Kept in | Meaning |
|---|---|---|
| `<ai-read-tag-id>` | private configuration | Number of the Paperless tag paperless-gpt adds after OCR, if it adds one. |
| `<verified-sample>` | private configuration | As in SPRINT-023, extended with the documents checked by hand in this proposal. |

The coverage thresholds and the list of OCR producers are public values in
the repository.

## Objective

Make the score trustworthy for every source before AI reads any real
document: score a PDF by its text layer only when that layer is the whole
document, never select again a document already read by AI, show apart the
documents held yellow by a rule, and calibrate the formula on scans and
monitoring captures.

## Scope

### Included

- Layer coverage, the source `mixed_pdf` and OCR-produced layers (OV-01 to
  OV-03).
- Empty content over `image_only` (OV-04).
- The reader of each document and the new SPIKE-004 threshold (OV-05,
  OV-06).
- Calibration of scans and monitoring captures, and its result on the score
  (OV-07 to OV-09).
- Dashboard changes and the job heartbeat (OV-10 to OV-12).
- Rehearsal and baselines at score version 4 (OV-13, OV-14).

### Excluded

- Any AI reading, or any change to Paperless content, documents or
  permissions beyond what OV-05 reads.
- Changing the colour cut-offs 80 and 60.
- Quotation-specific scoring.
- Any change to the scoring account's permissions.

## Requirements and acceptance criteria

### Source (OV-01 to OV-04)

- **OV-01 Layer coverage.** **Given** a PDF whose own text layer holds 20
  non-space characters or more, **when** it is scored, **then** the job
  measures:
  - page coverage: the share of pages whose own layer holds at least 100
    non-space characters (half of full density);
  - length coverage: layer non-space characters ÷ content non-space
    characters, capped at 1.

  It is `born_digital` only when page coverage is 1 and length coverage is
  at least 0.80. Both values are starting values, confirmed or changed in
  OV-13; a change before closure is part of version 4.
- **OV-02 Mixed PDFs.** **Given** a PDF with a layer that fails OV-01,
  **then** its source is `mixed_pdf` and it is scored with the formula of
  its kind, capped at `100 × T`; when the cap applies, the reason is
  `text_layer`. `mixed_pdf` is a new value of the `source` and `format`
  labels and appears in the report and in **Documents by format and
  colour**.
- **OV-03 Layers made by other OCR.** **Given** a PDF whose `Producer` or
  `Creator` metadata matches the public list of OCR and scanning tools in
  the repository, **then** its source is `scan`. The team checks whether a
  page made of one full-page image can be detected cheaply. If it can, such
  pages do not count toward page coverage; if not, that is recorded in the
  closure record.
- **OV-04 Empty content.** **Given** empty content, **then** the document
  scores 0, red, reason `density`, also when it is listed in
  `image-only.txt`. The signals of an empty document are shown blank, not
  as values.

### Read by AI (OV-05 and OV-06)

- **OV-05 Reader.** Each document has a reader, `local` or `ai`. It is `ai`
  when the document carries `<ai-read-tag-id>` or, if SPIKE-004 stage 1
  shows that paperless-gpt adds no tag, when its ID is in the private list
  `ai-read.txt`, one numeric ID per line, like `image-only.txt`. The job
  reads the tag numbers already visible on each document; it does not
  query `/api/tags/`. `check` fails on a non-numeric tag ID or list line.
  The reader appears:
  - in the report, as a column;
  - as the allowed label `reader` on the per-document metrics, values
    `local` and `ai`.
- **OV-06 SPIKE-004 threshold.** A document is below the reading threshold
  when it is not green, its reason is not `image_only`, and its reader is
  `local`. A document read by AI is never selected again automatically; the
  owner can send it again by hand. The owner decision on the threshold and
  question 6 of SPIKE-004 are updated, and question 3 or 5 of the lab
  records whether paperless-gpt adds a tag.

### Calibration (OV-07 to OV-09)

- **OV-07 Sample.** The medical team checks, as in SPRINT-023 OS-07:
  - 5 scans outside the SPRINT-023 sample, among them the only yellow scan
    and the `mixed_pdf` documents found in the OV-13 rehearsal;
  - every `monitoring` document that is yellow with reason `density` or
    `image`, starting with 256 and 258, plus 2 green `monitoring`
    documents.

  For each document the team records whether it is a graph or picture or a
  numeric reading. For numeric readings and scans, it transcribes a fragment
  of page 1 without patient identifiers and records CER and exact numbers.
  Transcriptions stay in private evidence.
- **OV-08 Monitoring outcome.** Graphs and pictures go to `image-only.txt`.
  Monitoring numeric readings follow the SPRINT-023 OS-09 rules. If
  readings with CER up to 3 % and every number exact are not green because
  of density, the full-density value for `monitoring` is set from the
  measured readings, as a public value of version 4, so that those readings
  are green and none with a wrong number is.
- **OV-09 Scan outcome.** The OS-09 rules hold on the scan sample with
  version 4: no document with a wrong number is green, CER up to 3 % is
  green, above 10 % is yellow or red. If a rule fails, the weights or scales
  change within version 4 and the rehearsal runs again. The closure record
  holds the calibration table, as in SPRINT-023.

### Dashboard and job (OV-10 to OV-12)

- **OV-10 Held by rule.** **Documents to review** lists only documents
  whose reason is not `image` or `image_only`. A collapsed row, **Yellow by
  rule (image, image_only)**, lists those, with the same columns, the
  reader and the Paperless link. Count panels do not change. The mockup
  `docs/observability/paperless-ocr-quality-mockup.svg` is updated; the
  note that the design is open to improvement stays.
- **OV-11 Dashboard fixes.**
  - **Documents by format and colour** shows every colour column, Red and
    Unscored included, without horizontal scrolling at the default width.
  - **Changed documents** shows `No changes` when the last success is
    fresh and no document changed colour; `No evidence` stays for missing
    or stale data. This is an exception to the dashboard convention,
    recorded in the closure record.
  - The document tables show every signal that has a value, structure and
    text layer included, and one link per document: the document number.
    Column headers use the same capitalization.
- **OV-12 Heartbeat.** **Given** an hourly check that finds nothing new to
  score, **when** it completes, **then** it records a success, so **Last
  success age** never exceeds about one hour while the job is healthy.

### Rehearsal and baseline (OV-13 and OV-14)

- **OV-13 Rehearsal.** Before the switch, version 4 runs in dry mode over
  the archive. The private report lists every document whose source,
  score or colour changes against version 3, with the page and length
  coverage of every PDF. The owner and the medical team review it and
  confirm the coverage thresholds. The closure record holds the counts per
  source and colour before and after, without titles.
- **OV-14 Baselines at version 4.** A copy of `baselines.json` at version 3
  is kept in private evidence. The owner sets every baseline again from the
  first version 4 run with the OS-17 command. **Given** any document with
  reader `ai` at that moment, **then** the command stops and leaves that
  document's baseline unchanged.

### Tests

Synthetic only; no real document text enters the repository:

- a PDF whose layer covers every page and the whole content:
  `born_digital`, scored by T;
- a digital first page plus scanned pages with poor OCR: `mixed_pdf`, not
  green;
- a scan with a short stamped layer: never green from T alone;
- a PDF whose `Producer` is in the OCR list: `scan`;
- empty content listed in `image-only.txt`: red 0, `density`, blank signals
  (replaces the SPRINT-023 test that expects yellow 60);
- a document with the AI tag number, and one in `ai-read.txt`: reader `ai`,
  outside the threshold;
- the metric check rejects a `reader` value other than `local` or `ai` and
  accepts `mixed_pdf`;
- a check that finds nothing new records a success;
- if OV-08 sets a monitoring density value, a reading at that density
  scores full density.

## Architecture and security contracts

- The SPRINT-023 contracts hold: view-only scoring account, `403` on every
  other endpoint including `/api/tags/`, no port, no route outside the NAS,
  no document text in the report, baselines, metrics or logs, and document
  numbers only in Grafana.
- `ai-read.txt` and the tag number live in private configuration, like
  `image-only.txt`.
- Reading PDF metadata and per-page layers happens on the original already
  downloaded by the job, in its temporary folder, within the existing memory
  limit.

## Validation

- Tests pass, and `check` validates the new configuration.
- Rehearsal reviewed and thresholds confirmed by the owner (OV-13).
- Calibration tables for scans and monitoring meet the OS-09 rules, with
  the `image_only` exceptions recorded (OV-07 to OV-09).
- No PDF with scanned pages is green from T alone.
- Dashboard: **Documents to review** holds no document with reason `image`
  or `image_only`; **Yellow by rule** lists them; every colour column
  shows; **Changed documents** shows `No changes` on a fresh run without
  changes; **Last success age** stays under about one hour for a day.
- A document added to `ai-read.txt` shows reader `ai` and leaves the
  threshold list; removing it restores it.
- Every document has a baseline at version 4, and the version 3 copy is in
  private evidence (OS-18).
- SPIKE-004 states the new threshold and the tag check (OV-06).
- `specs/medical-records.md`, `specs/observability.md` and the service
  README describe version 4.

## Rollback

Deploy the version 3 code, restore the version 3 `baselines.json` from
private evidence and the previous dashboard template, and remove
`ai-read.txt`. Nothing in Paperless changes, so Paperless needs no
rollback.
