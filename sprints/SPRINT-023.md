# SPRINT-023 — Paperless OCR Reading Score and Dashboard

**Status:** Completed 2026-12-16

**Classification:** Platform Enhancement

**Phase:** Phase 3 — Local Services And Platform Operations

**Depends On:** Sprint 013 and Sprint 014 (observability), Sprint 015 (medical
records), Sprint 019 (user isolation), Sprint 021 (container baseline),
[SPRINT-022](SPRINT-022.md) (OCR fix, `model-init`, `readers-init`, access
check, MQ-21).

**Feeds:** [SPIKE-004](SPIKE-004.md) question 6. The score and the red
cut-off for the `medical` scope are the reading measure the Spike uses to choose the
documents Claude reads again. Question 6 is updated to reference this Sprint
instead of defining its own measure. This Sprint comes before the Spike pilot.

---

## Owner decisions recorded for this document

- **All documents.** The score covers every document in Paperless-ngx,
  whatever its owner: medical exams, quotations, other owners' documents and
  documents without owner. Decided by the owner on 2026-12-11.
- **Accepted risk (owner, 2026-12-11).** `<ocr-score-account>` can view every
  document in Paperless, including medical ones. It is the only account
  besides superusers with that reach. The risk is limited by the contracts
  below: view only, no superuser, no port, no route outside the NAS, a token
  readable only by the job, and no content at rest or in telemetry.
  `specs/medical-records.md` is updated to list it as a medical reader.
- **Document numbers only in Grafana.** Grafana shows counts and, for the
  documents to act on, their Paperless number with a link that opens them in
  Paperless. No name or other document data reaches Grafana; the name is
  seen only after signing in to Paperless. The private report keeps the
  full list with names. Decided by the owner on 2026-12-11.
- **Links use the public Paperless address.** Paperless has no LAN route:
  Caddy serves it only through the proxied public domain. The dashboard
  links use that address, and Paperless still asks to sign in. Decided by
  the owner on 2026-12-11.
- **Empty content scores 0.** A document whose stored text is empty scores
  0, not a value from the formula, so the dashboard shows at once that
  Paperless holds no text. Decided by the owner on 2026-12-11.
- **Scoring model.** The signals, starting weights, traffic light and
  `reason` column come from the owner's proposal of 2026-12-11, with four
  changes: no document with a wrong number may be green, born-digital PDFs
  are checked against their own text layer, no category name reaches
  Grafana, and the known bad report is a placeholder. The per-document
  table of the proposal is the private report.
- **Medical team review (owner, 2026-12-15).** After the first runs:
  - device monitoring readings and captures get their own kind,
    `monitoring`, instead of `lab`: they never have a reference range on
    the result line, so the structure rule made them red whatever their
    OCR. They share the weight of E like the other kinds (OS-01, OS-03);
  - the change of kind is a rule change, so the score version goes to 2 and
    the baseline of every document is set again from the first run of
    version 2, before any document is read by another OCR (OS-17, OS-19);
  - a document that scores 100 has no reason (OS-05);
  - the report carries the score version of each baseline and current
    score (OS-20);
  - the dashboard drops **Documents by colour over time**, and adds the
    signals of each document to review, **Documents by format and
    colour** with monitoring as its own row, and **Score distribution** in
    5-point bands (OS-23, OS-24);
  - the calibration sample is 10 documents (OS-07).
- **Calibration result (owner and medical team, 2026-12-16).** The sample
  showed perfect born-digital lab reports yellow only because the structure
  rule cannot read their layout, and an image with a 29 % error green. Score
  version 3 therefore scores a born-digital PDF by its text layer only, caps
  every image at yellow 79, and keeps the documents the owner lists as
  mostly image yellow with reason `image_only` (OS-03, OS-03b, OS-05). The
  cut-offs 80 and 60 stay. The sample has no quotation: the score is not
  used on quotations for now, so the difference is recorded instead of
  adding two documents (OS-07).

## Placeholders and private values

| Placeholder | Meaning |
|---|---|
| `<ocr-score-account>` | The view-only Paperless account used by the scoring job |
| `<scope-map>` | The private mapping from document owner ID to scope |
| `<lexicon-medical>`, `<lexicon-quotations>` | Private term lists per scope: analyte names, units, laboratory terms; shipping and commercial terms |
| `<kind-map>` | The private mapping from category tag ID and Paperless document type ID to kind |
| `<known-bad-report>` | The medical report known to read badly, included in the calibration sample |
| `<reference-sample>` | The calibration documents and their hand transcriptions |
| `<paperless-url>` | The public address of Paperless used by the dashboard links |
| `<private-report-root>` | The private folder that holds the baselines and the reports |
| `<verified-sample>` | The IDs of the documents whose text was checked by hand |

Real values live in private configuration and private evidence, never in Git
or telemetry.

## Objective

Give every document in Paperless-ngx a reading score from 0 to 100, a
traffic-light colour and the reason for it. The score measures how well its
stored text matches what the document says. Keep each document's first
score as a baseline of the local OCR, so that when AI reads documents again
(SPIKE-004) the owner can see whether their text improved.

Grafana shows documents per colour, baseline against current, how many
improved or got worse, and a list of the documents to act on, by Paperless
number with a link to open each one in Paperless. Names stay out of Grafana;
the full list with names is a private report on the NAS.

The score is computed locally, without AI, from the text Paperless already
holds and from the original file, and is calibrated against a small sample
checked by hand.

## Scope

### Included

- A scheduled scoring job that reads every document through the Paperless
  API with a view-only token and publishes metrics.
- Scopes: each document belongs to one scope, `medical`, `quotations`,
  `other` or `unowned`, from its owner through `<scope-map>`. Documents of an
  owner missing from the map go to `other`.
- The reading score, its signals, its traffic light and its reason,
  versioned in the repository with synthetic tests.
- Calibration against `<reference-sample>`.
- A baseline per document and the change against it.
- A private report with one row per document.
- A provisioned Grafana dashboard, **Paperless OCR Quality**, with counts
  only.
- Freshness of the job on the **Operations** dashboard, like the other batch
  jobs.
- `<ocr-score-account>`: view rights on every document, reconciled
  automatically, and its own access-check profile.

### Excluded

- Any AI, and any external service. No document text leaves the NAS.
- Any write to Paperless: content, metadata, tags, custom fields and
  permissions of documents stay untouched by the job. How a document below
  the threshold is marked in Paperless is decided in SPIKE-004.
- Reprocessing or correcting documents. The report points at problems;
  the SPRINT-022 reprocessing procedure fixes them.
- Alerts on low scores, and any effect on the NAS Command Center state.
  Scores are data quality, not platform health. Only the job's own failure
  or staleness is reported, as for every batch job.
- Long-term history in Prometheus, which keeps 15 days. The baselines and
  the last 30 reports are the record.
- Any measure of whether AI text is correct. A higher score means more
  readable text, and AI text is readable by construction even when a number
  is wrong. Correctness comes only from `<verified-sample>`, mainly SPIKE-004
  question 7.

## Requirements and acceptance criteria

### The score (OS-01 to OS-06)

- **OS-01 Source and kind.** **Given** a document, **when** it is scored,
  **then** it gets:
  - a source, from its original file: `born_digital` (PDF with its own text
    layer), `scan` (PDF without text layer), `image` (JPEG, PNG or other
    image) or `other_format` (office files, e-mail and the rest);
  - a kind, `lab`, `imaging`, `monitoring`, `summary` or `other`, through
    `<kind-map>`:
    first from its category tag, then from its Paperless document type.
    Every exam shares one document type and its category is a tag, so the
    tag is what tells a lab report from an imaging report. With tags of
    several kinds, the order `lab`, `imaging`, `monitoring`, `summary`,
    `other` decides. `monitoring` holds device readings and captures.
    Documents with no mapped tag or type are `other`. Decided by the owner on
    2026-12-11, after the rehearsal showed one type for every exam. The kind
    is generic on purpose: category and type names never reach metrics,
    because a medical category name is health information.
- **OS-02 Signals.** **Given** the content Paperless holds and its page
  count, **when** the job scores it, **then** it computes these signals, each
  from 0 to 1. Starting scales, which calibration may change:

  | Signal | Raw measure | Scale to 0–1 |
  |---|---|---|
  | **D**, density | non-space characters ÷ pages; a missing or zero page count counts as 1 page | `min(1, raw ÷ 200)` |
  | **R**, recognizable words | words of 3 or more letters found in the Spanish and English word lists plus the term list of the document's scope, ÷ all words of 3 or more letters. Comparison ignores case and accents, so `CLINICA` matches `clínica`. `other` and `unowned` use the general lists only | `min(1, raw ÷ 0.85)`; 0 when there are no such words |
  | **N**, noise | non-space characters affected ÷ all non-space characters. Affected: unusual symbols; single letters and split words (for example `G l u c o s a`); letters confused with digits inside a word or number (`O`/`0`, `l`/`1`, for example `1O0` or `creatin1na`). Units and codes that legitimately mix them, such as `HbA1c`, are not counted | `min(1, raw ÷ 0.20)`; 1 is the worst |
  | **E**, structure, `lab` only | analyte lines complete ÷ analyte lines. An analyte line holds a term marked as analyte in the scope term list. It is complete when the same line also holds a number, a unit from the term list and a reference range (`a - b`, `a – b`, `< a`, `> a`, `≤ a`, `≥ a`, `hasta a`) | the raw value; 0 when a `lab` document has no analyte line |
  | **T**, text layer, `born_digital` only | character similarity between the Paperless content and the text layer of the original PDF, after collapsing whitespace and ignoring case | the raw value |

  - Each part of N (symbols, split, confusion) is also measured and
    published on its own; their sum is N's raw measure.
  - The term list marks each term as analyte, unit or other, so E can tell
    analytes from units.
  - The similarity method for T is named in the code and covered by tests.
  - **Empty content.** Content that is empty, or holds only whitespace,
    scores 0, red, reason `density`, whatever its kind and source; the
    formula of OS-03 is not applied. Content that could not be read,
    because the API call failed or the original file is missing, is
    `unscored`, not 0, so "Paperless holds no text" stays distinct from
    "the job could not check it".
- **OS-03 Score.** The starting formula is:

  ```text
  lab:        P = 100 × (0.25 D + 0.30 R + 0.20 (1 − N) + 0.25 E)
  other kinds: the 0.25 of E is shared among D, R and N in proportion:
              P = 100 × (0.333 D + 0.400 R + 0.267 (1 − N))
  born_digital: P = 100 × T                        (score version 3)
  image:      P = min(P, 79)                       (score version 3)
  ```

  A born-digital PDF is scored by how much of its own text layer Paperless
  holds: that text is the document, so D, R, N and E add nothing, and a PDF
  whose stored text no longer matches its layer falls, which is the failure
  SPRINT-022 fixed. Version 1 and 2 applied T as a cap on the formula; the
  calibration showed perfect lab PDFs held yellow by E.
  Weights are in the repository; they are not private. Calibration may
  change them; each change increases a score version, which is published.
  The score is rounded to a whole number, half up, and the colour comes
  from the rounded score.
- **OS-03a Reason points.** The points a signal takes away are its weight ×
  100 × (1 − D, 1 − R, N or 1 − E). For a `born_digital` document,
  `text_layer` takes away 100 × (1 − T). For an `image` the cap takes away
  the points above 79, with reason `image`. Ties are broken in this order: `text_layer`,
  `structure`, `words`, `density`, noise. When the reason is noise, it names
  the part with the largest share: `noise_symbols`, `noise_split` or
  `noise_confusion`.

#### Worked examples

These examples are part of the specification: the scorer tests (OS-06)
reproduce them with synthetic texts that give the same raw measures.

**1. Lab report read well** (`scan`, `lab`, 2 pages)

| Signal | Raw measure | Value | Points taken away |
|---|---|---|---|
| D | 1,100 characters ÷ 2 pages = 550 | 1 | 0 |
| R | 162 of 180 words = 0.90 | 1 | 0 |
| N | 3 % of characters affected → 0.03 ÷ 0.20 | 0.15 | 3 |
| E | 9 of 12 analyte lines complete | 0.75 | 6.25 |

Score = 100 × (0.25 + 0.30 + 0.20 × 0.85 + 0.25 × 0.75) = 90.75 → **91,
green**. Reason: `structure`.

**2. Poor scan** (`scan`, `lab`, 1 page)

| Signal | Raw measure | Value | Points taken away |
|---|---|---|---|
| D | 120 characters ÷ 1 page | 0.60 | 10 |
| R | 11 of 20 words = 0.55 → 0.55 ÷ 0.85 | 0.647 | 10.6 |
| N | 12 % of characters affected → 0.12 ÷ 0.20 | 0.60 | 12 |
| E | 1 of 4 analyte lines complete | 0.25 | 18.75 |

Score = 100 × (0.15 + 0.194 + 0.08 + 0.0625) = 48.66 → **49, red**. Reason:
`structure`.

**3. Born-digital report whose stored text was damaged** (`born_digital`,
`imaging`)

| Signal | Raw measure | Value |
|---|---|---|
| D | 1,800 characters per page | 1 |
| R | 0.94 → 0.94 ÷ 0.85, capped | 1 |
| N | 5 % of characters affected | 0.25 |
| T | 70 % similar to the PDF's own text layer | 0.70 |

Score = 100 × 0.70 = **70, yellow**. Reason: `text_layer` (30 points), even
though the other signals look healthy. Version 1 and 2 reached the same score
as a cap on the formula (93.3 → 70).

- **OS-03b Images.** The OCR of photos and screens can lose decimal points
  without any text signal noticing, so an `image` is never green: its score
  is at most 79, reason `image` when the cap applies. Documents that are
  mostly image, such as picture-only reports or a device graph capture, are
  listed by the owner in private configuration; they score between 60 and
  79, always yellow, with reason `image_only`, so they are not confused with
  a yellow from doubtful OCR. This is an exception: by their measured error
  (57 % and 64 % in the calibration) they would be red, but their text is
  not what the document is about.

- **OS-04 Traffic light.**

  | Colour | Score | Meaning |
  |---|---|---|
  | Green | 80 or more | The text can be trusted to search and to quote values |
  | Yellow | 60 to 79 | Good for search; values are confirmed against the original file |
  | Red | below 60 | OCR is run again, or the text is checked by hand, by the owner in Paperless |

  The cut-offs are starting values; calibration confirms or corrects them. A
  document that cannot be scored is `unscored`, never red.
- **OS-05 Reason.** **Given** a scored document, **when** it is not green,
  **then** its reason is the signal that took the most points away from 100,
  one of `density`, `words`, `noise_symbols`, `noise_split`,
  `noise_confusion`, `structure`, `text_layer`, `image` or `image_only`
  (OS-03b). Empty content has reason `density` (OS-02). A document that
  scores 100 has no reason.
- **OS-06 Word lists and tests.**
  - The Spanish and English word lists come from a published source with a
    licence compatible with the repository, pinned by version and checksum.
    Scope term lists stay in private configuration. A missing or empty term
    list for `medical` or `quotations` makes the run fail, not score lower.
  - The scorer has tests with synthetic texts only: clean text, split
    letters, symbols, `O`/`0` and `l`/`1` confusion next to legitimate codes,
    a lab result with and without unit or range, empty content scoring 0
    for every kind and source, a text-layer mismatch, the weight sharing for
    kinds other than `lab`, the reason, an owner or type missing from its
    map, a born-digital PDF scored by T alone, the image cap and the
    `image_only` list. No real document text enters the repository.

### Calibration (OS-07 to OS-09)

- **OS-07 Reference sample.** The owner and the team choose 10 documents:
  - 8 `medical`: 2 `born_digital`, 2 `scan`, 2 `image` and 2 `monitoring`,
    among them `<known-bad-report>` and at least 2 `lab`;
  - 2 from `quotations` or `other`, including at least one scan or image.

  For each, a fragment of one page is transcribed by hand; for a lab report,
  its results table. Transcriptions stay in private evidence.
- **OS-08 Measured error.** For each sample document, record its character
  error rate (characters misread over the total, against the transcription)
  and how many numbers with their unit or currency are exactly right.
- **OS-09 Thresholds fit the sample.** **Given** the measured errors, **when**
  weights and cut-offs are set, **then**:
  - no sample document with a wrong number is green. This rule takes
    precedence: green means values can be quoted;
  - as a starting guide, an error rate below 2 % falls in green and above
    10 % in red;
  - every `born_digital` sample document whose content matches its PDF is
    green;
  - the owner reviews the red and yellow documents in the whole archive,
    per scope, and confirms that the list matches the documents that read
    badly. Density is checked in particular on short documents and photos,
    which may be healthy with fewer than 200 characters per page.

  If no weights and cut-offs meet these rules, the closure record states it,
  the values stay provisional, and SPIKE-004 is told before it uses them.

### Access (OS-10 to OS-13)

- **OS-10 View on every document.** `<ocr-score-account>` holds view rights
  on every document through one mechanism owned by this Sprint's service,
  so new documents are covered before the next run:
  - an `access-init` command, run by the owner with a temporary
    administrator token, reconciles the account and adds view for it to
    every existing document, merged with the permissions already there;
  - a workflow, created by `access-init`, gives the account view on every
    document added, from any source;
  - `model-init` and `readers-init` are not changed. They empty a reader's
    groups and share only final quotations, so they cannot give this
    account its reach. Decided by the owner on 2026-12-11.

  It is not a superuser, belongs to no group and holds only
  `view_document`. A write attempt with its token is refused (403).
  Because it cannot read users or document types, `<scope-map>` and
  `<kind-map>` map numeric owner, tag and document type IDs.
- **OS-11 Nothing else.** `<ocr-score-account>` does not hold
  `view_paperlesstask`, and holds no right on users, groups, mail accounts,
  workflows, settings, tags, correspondents, document types or custom
  fields.
- **OS-12 Access check.** `paperless-access-check.sh` has a profile for
  `<ocr-score-account>`. Its expected result is the opposite of the other
  profiles: it must see every document. The profile fails if the account
  can change anything or sees tasks. The existing profiles still pass:
  adding this account does not widen what any other account sees.
- **OS-13 Coverage.** **Given** the total document count read by the owner
  with a superuser token, **when** a run completes, **then** the documents
  scored plus those `unscored` equal that total. A difference means the
  reconciliation missed an owner, and is a failure of OS-10.

### Job (OS-14 to OS-16)

- **OS-14 Schedule.** The job runs in its own container, which stays
  running. It scores at start and at least once a day. Every 60 minutes it
  checks, with its view-only token, whether a document was added, changed or
  deleted, and scores again once the documents stop changing. It can be
  started by hand. An outage during a check is not a failed run; a due run
  that fails is retried. Decided by the owner on 2026-12-12, instead of a
  systemd timer, to change nothing on the host. It
  scores every document in each run. Its duration and peak memory are
  recorded on the target host.
- **OS-15 No content at rest.** Document text and original files are held in
  memory or `tmpfs` during a run only. Nothing of their content is written to
  disk, metrics, logs, baselines or reports.
- **OS-16 Failure.** **Given** that Paperless is unreachable, the token is
  refused or a required term list is missing, **when** the job runs, **then**
  it publishes a failed status, keeps the last report and does not change
  any baseline. A document that
  cannot be scored is counted as `unscored`, not given a low score.

### Baseline and change (OS-17 to OS-19)

- **OS-17 Baseline.** **Given** a document scored for the first time,
  **when** the run completes, **then** its score, colour and score version
  are stored as its baseline: the quality of the local OCR. The baseline is
  never overwritten by later runs, so it still shows the local OCR after AI
  replaces the content. Only the owner can set a document's baseline again,
  with an explicit command that records who did it and when, for example
  after reprocessing it with local OCR.
- **OS-18 Baseline before AI.** Before the SPIKE-004 pilot, the owner
  confirms that every document has a baseline. The pilot does not start
  without that confirmation.
- **OS-19 Change.** **Given** a document's baseline and its current colour,
  **when** a run completes, **then** the document counts as `improved`
  (its colour went up), `same`, `worse` (its colour went down) or
  `not_comparable` (its baseline was scored with another score version).
  A document is never counted as improved or worse across score versions.

### Private report (OS-20 to OS-22)

- **OS-20 Content.** Each run writes a report with one row per document:
  - its Paperless title and ID;
  - scope, kind and source;
  - baseline score, colour and score version;
  - current score, colour and score version;
  - change and reason;
  - a mark when the document belongs to `<verified-sample>`, the documents
    whose text was checked by hand: the calibration sample and the SPIKE-004
    question 7 sample. Only in those rows is a change proven, not just
    estimated.

  Rows are sorted from the worst current score.
- **OS-21 Location.** The report and the baselines are written to
  `<private-report-root>`, inside the private root covered by the platform
  backup, readable only by the owner and the job. No web service serves
  them; the owner reads them on the NAS. The last 30 reports are kept.
- **OS-22 Classification.** The report contains titles of medical documents
  and is private, like private evidence. It contains no document text, no
  analyte value and no custom field value.

### Metrics and dashboard (OS-23 to OS-26)

- **OS-23 Document numbers only.** No title, file name, owner name,
  correspondent, tag, category, date or content appears in metrics or logs.
  The only document data allowed is the Paperless numeric ID. Allowed
  labels:
  - `document_id`: only on the per-document metrics of OS-24;
  - `scope`;
  - `kind`: OS-01 kinds;
  - `series`: `baseline` or `current`;
  - `colour`: OS-04 colours and `unscored`;
  - `change`: OS-19 values;
  - `reason`: OS-05 values;
  - `signal`: `density`, `words`, `noise`, `structure` or `text_layer`;
  - `format`: OS-01 sources, plus `monitoring` for that kind whatever its
    source;
  - `band`: the lowest score of a 5-point band, `0`, `5` … `95`, and `100`.

  A check in `security-audit.sh` or in the job's validation fails if a
  published metric has another label or a value outside these.
- **OS-24 Metrics.** At least:
  - documents per scope, series and colour;
  - documents per scope and change;
  - documents per scope and reason, for those not green;
  - documents per scope, format and current colour;
  - scored documents per scope and 5-point band of the current score;
  - per document, only for documents currently yellow or red, or whose
    colour changed against the baseline: the current score, the baseline
    score, the colour, the change and the reason, labelled with
    `document_id`, `scope` and `kind`, and each of their signals from 0 to
    100, where 100 is best (noise shown as `1 − N`). Green documents that
    never changed publish no per-document metric;
  - the score version;
  - last run, last success, last status and last duration, published by the
    job with the names and format of `observability-metrics-lib.sh`.
- **OS-25 Dashboard.** **Paperless OCR Quality**, provisioned from the
  repository, follows the layout in "Dashboard design" below.
- **OS-25a Link to Paperless.** Each document number in the dashboard opens
  the document in Paperless, where the viewer must still sign in and sees
  only what their own account allows. `<paperless-url>` is the public
  Paperless address and is not in Git. Grafana does not substitute
  environment values inside dashboard files, so the team proposes how the
  dashboard gets it from private configuration: for example, the dashboard
  rendered from a repository template with the private value, or a value
  the owner sets once in Grafana. The owner approves the choice, and the
  closure record states it. If no way works, the closure record states it
  and the owner opens the document in Paperless by its number.
- **OS-26 Operations.** The **Operations** dashboard shows the job's status
  and age with the other batch jobs. The NAS Command Center state does not
  change.

### Dashboard design

The dashboard answers four questions, top to bottom: can the numbers be
trusted, how good is the text today, which documents to act on, and did AI
change them.

![Paperless OCR Quality dashboard mockup](../docs/observability/paperless-ocr-quality-mockup.svg)

The mockup above and the layout below are a **starting proposal, open to
improvements**. The team may propose other panels, visualizations or
layout, and may raise ideas found while building it, as long as the
contracts hold: no title or other document data beyond the numeric ID
(OS-23), links that require signing in to Paperless (OS-25a), and fresh
evidence only. The owner approves each change, and the closure record lists
the differences from this proposal. The mockup's numbers are illustrative. It follows the
conventions of the existing dashboards: a 24-column grid, status stats in the
first row, English panel titles, refresh every 30 seconds, and `No evidence`
as the text when a panel has no data.

```text
┌──────────────┬──────────────┬──────────────┬──────────────┐
│ Job status   │ Last success │ Documents    │ Score        │  row 1
│ OK/Failed/   │ age          │ scored /     │ version      │  (h 5)
│ Unknown      │              │ unscored     │              │
├──────────────┴──────────────┼──────────────┴──────────────┤
│ Documents by colour         │ Share by colour             │  row 2
│ Colour  Baseline Current Δ  │ Baseline ████████▓▓▓░░      │  (h 8)
│ Green      61      74   +13 │ Current  ██████████▓░       │
│ Yellow     15       9    −6 │                             │
│ Red        13       6    −7 │                             │
│ Unscored    0       0     0 │                             │
├─────────────────────────────┼─────────────────────────────┤
│ Change against baseline     │ Why documents are not green │  row 3
│ Improved   19               │ structure    ███████  7     │  (h 8)
│ Same       70               │ density      ████  4        │
│ Worse       0               │ noise_split  ██  2          │
│ Not comparable 0            │ words        █  1           │
├─────────────────────────────┴─────────────────────────────┤
│ Documents to review (current yellow and red)              │  row 4
│ #    Scope    Kind  Baseline Current Reason      Open     │  (h 10)
│ 412  medical  lab      38      41   structure   Paperless │
│ 377  medical  image    52      55   density     Paperless │
│ 129  other    other    64      66   words       Paperless │
├───────────────────────────────────────────────────────────┤
│ Changed documents (colour differs from baseline)          │  row 5
│ #    Scope    Kind  Baseline Current Change     Open      │  (h 8)
│ 205  medical  lab      44      88   improved   Paperless  │
├───────────────────────────────────────────────────────────┤
│ Documents by colour over time (current)                   │  row 6
│ stacked green / yellow / red, retained period             │  (h 8)
└───────────────────────────────────────────────────────────┘
```

Numbers are illustrative.

- **Variable `scope`**: multi-value, `All` by default, from the `scope`
  label. Every panel except row 1 follows it.
- **Row 1, status** (four stats, width 6 each):
  - **Job status:** `OK` in green, `Failed` in red, `Unknown` in grey when
    the last run is older than 26 hours or no status exists;
  - **Last success age**, in hours, yellow over 26 hours;
  - **Documents scored**, with `unscored` beside it, yellow when unscored is
    above 0;
  - **Score version**, so a change of weights is visible.
- **Row 2, quality** (width 12 each):
  - **Documents by colour:** a table in the style of "Medical sync files by
    result", rows in the fixed order green, yellow, red, unscored, each
    row's name cell in its colour; columns **Baseline (local OCR)**,
    **Current** and **Δ** (current minus baseline). Δ for red and yellow
    shows green when negative and red when positive; for green, the
    opposite;
  - **Share by colour:** two horizontal 100 % stacked bars, baseline and
    current, in green, yellow and red.
- **Row 3, change** (width 12 each):
  - **Change against baseline:** a table with improved, same, worse and not
    comparable. `Worse` shows red when above 0, because it means the current
    text reads worse than the local OCR did. It is not an alert;
  - **Why documents are not green:** a horizontal bar gauge of current
    documents per reason, sorted from the largest.
- **Row 4, documents to review** (width 24): a table of the documents
  currently yellow or red, sorted from the worst current score, with
  number, scope, kind, baseline score, current score (in its colour),
  reason and an **Open in Paperless** link (OS-25a). Filterable by scope,
  kind, colour and reason. This is the panel the owner acts on: open,
  reprocess or check by hand.
- **Row 5, changed documents** (width 24): the same columns for documents
  whose colour differs from the baseline, with the change instead of the
  reason, sorted with `worse` first. After AI reads documents, this is
  where a document that got worse is found and opened.
- **Row 6, trend** (width 24): a stacked time series of current documents
  per colour over the retained period (15 days), so the effect of AI shows
  as red and yellow shrinking.
- **Fresh evidence only.** Rows 2 to 6 show data only while the last run
  succeeded within 26 hours. Otherwise they show `No evidence`, and row 1
  shows why. The last counts are never shown as current.
- **Colours** are the same in every panel: green, yellow and red as in
  OS-04, grey for unscored and unknown.
- No panel shows a title, file name or owner, and no panel links to the
  private report.

## Architecture and security contracts

- The job runs in a container that meets the Sprint 021 baseline: an image
  pinned by digest, a non-root user, `cap_drop: ALL`, `no-new-privileges`, a
  read-only root file system, `tmpfs` for temporary files, `pids_limit` and
  a `mem_limit` fixed before the first run. It stays running like the Paperless
  syncs, and the platform backup stops it with them before Paperless.
- It joins only the network it needs to reach Paperless, publishes no port,
  and has no route outside the NAS.
- The token is in private configuration through `env_file`, readable only by
  the job, never in Git, logs or chat. Because it can read every document,
  it is never reused by another service or person.
- It writes only to the textfile metrics root, read by Alloy, and to
  `<private-report-root>`. Metrics follow the data classification of
  `docs/observability/README.md`; baselines and reports are private.
- Grafana stays LAN-only, with its current accounts.

## Validation

- Static: the scorer tests (OS-06), tests of the baseline and the change
  (a baseline never overwritten by a run, a document read by AI counted
  as improved or worse, a score version change counted as not comparable),
  the label check (OS-23), dashboard
  provisioning loads without errors, `security-audit.sh` passes with the new
  job.
- Target host:
  - the access check passes with the new profile and every existing
    profile; a write attempt with the token returns 403;
  - coverage matches the superuser count (OS-13);
  - a full run completes; duration and peak memory recorded;
  - calibration (OS-07 to OS-09) recorded in private evidence, summarized
    without names in the closure record;
  - stopping Paperless makes the next run fail, and both dashboards show
    `Unknown`;
  - a new medical exam uploaded through the medical sync, a new quotation
    and a file dropped in the consume folder each appear in the report, with
    a baseline, after the next run;
  - the report and baselines are readable only by the owner and the job, and
    the metrics hold no title or other document data beyond the numeric ID
    (OS-23);
  - a link in each document table opens that document in Paperless, which
    asks to sign in;
  - every document has a baseline (OS-18), set with the current score
    version.

## Rollback

Remove the job, its container and its place in the platform and backup
scripts, remove the
dashboard and the Operations panel, delete `<ocr-score-account>` and its
token, delete the workflow created by `access-init`, and remove the
access-check profile. Paperless data is not affected, because
the job never writes to it. Published metrics expire with Prometheus
retention. Baselines and reports are kept until SPIKE-004 closes, unless
the owner decides otherwise, because they cannot be rebuilt once AI has
replaced content.

## Closure record

Record outcome, sanitized validation summary, deviations and residual work here.
Detailed private evidence remains in its approved private location.
Before marking this Sprint complete, update `specs/medical-records.md` (new
medical reader), `specs/observability.md`,
`docs/security/PAPERLESS_PERMISSIONS.md` (an account that views every
document), and SPIKE-004: question 6 references the score and red cut-off
of the `medical` scope, and question 7 compares baseline and current score
on the documents Claude reads, beside the hand-checked errors.

**Outcome:** completed on 2026-12-16. OS-01 to OS-26 are met on the target
host with score version 3, and every target-host validation step passed, as
recorded below. The living specifications, the permission findings and
SPIKE-004 questions 6 and 7 are updated. The calibration transcriptions and
the error script are kept in the private evidence of the score.

Differences from the proposal, approved by the owner:

- The job runs in its own always-on container that checks Paperless every
  hour, instead of a systemd timer (OS-14).
- Kind comes from category tags before the document type, and device
  monitoring has its own kind (OS-01).
- Score version 3 replaces the starting formula for born-digital PDFs and
  caps images at yellow; documents listed as mostly image stay yellow with
  reason `image_only` (OS-03, OS-03b).
- Dashboard: no **Share by colour** and no **Documents by colour over
  time**; **Change against baseline** is a stat panel; the colour table is
  full width; the review table shows each signal; **Documents by format and
  colour** and **Score distribution** are added (OS-25).
- With Paperless stopped, the status panels show `Failed`, not `Unknown`.
- The calibration sample has no quotation document (OS-07).

### Target host validation

- Access: `paperless-access-check.sh ocr-score` 14/14 (every document
  visible, every other endpoint and a document write refused), and the
  `juanchoai`, `medical-reader` and `cotizaciones-lectores` profiles pass
  (2026-12-15, after Paperless-ngx 3.6.1).
- Coverage (OS-13): the scoring account sees 94 of 94 documents.
- A full run scores 94 documents in 8 to 9 seconds; peak memory 90 MiB of
  256 MiB since the container start, 26 MiB idle.
- New documents are scored by the hourly check with a baseline and no manual
  step: a file dropped in the consume folder (2026-12-11), a new exam
  uploaded by the medical sync (2026-12-15) and a new quotation uploaded by
  JuanchoAI through the quote sync (2026-12-16, green 97 with a version 3
  baseline).
- The report and `baselines.json` are mode `600` in mode `700` folders; the
  metrics carry only allowed labels and document numbers (OS-23).
- With Paperless-ngx stopped (2026-12-16, about three minutes), a run fails
  with exit 75, publishes status `0` and keeps the last success time; the
  **Paperless OCR Quality** and **Operations** status panels show `Failed`.
  The next run after the restart succeeds. Deviation from the Validation
  section: the panels show `Failed`, not `Unknown`, because `Unknown` is
  reserved for a status older than 26 hours or missing; the counts stay
  visible while the last success is within 26 hours.
- Every document has a baseline set with score version 3 (OS-18).
- The owner confirmed on 2026-12-16 that the dashboard works, its new
  panels included, and that a document link opens the document in
  Paperless, which asks to sign in (OS-25a).

### Calibration (OS-07 to OS-09), 2026-12-16

The medical team transcribed a fragment of page 1 of 10 documents from the
original files, without patient identifiers. The transcriptions and the
error script are private evidence. Character error rate (CER) is edits ÷
reference length after collapsing whitespace; a number counts as exact when
it appears unchanged in the Paperless content, in any position, so the
count is lenient.

| ID | Source | Kind | CER | Exact numbers | Version 2 | Version 3 |
|---|---|---|---|---|---|---|
| 284 | `born_digital` | `lab` | 0 % | 35 of 35 | yellow 75, `structure` | green 98 |
| 215 | `born_digital` | `lab` | 0 % | 3 of 3 | yellow 74, `structure` | green 98 |
| 189 | `born_digital` | `lab` | 0 % | 9 of 9 | yellow 74, `structure` | green 98 |
| 196 | `born_digital` | `lab` | 0 % | none (qualitative results) | yellow 71, `structure` | green 96 |
| 244 | `born_digital` | `monitoring` | 1.9 % | 8 of 8 | yellow 76, `density` | green 99 |
| 231 | `scan` | `other` | 2.4 % | 5 of 5 (no value with unit) | green 100 | green 100 |
| 237 | `image` | `imaging` | 29 % | 65 of 84 | green 91 | yellow 79, `image` |
| 264 | `scan` | `imaging` | 56.8 % | 5 of 10 | yellow 63 | yellow 63, `image_only` |
| 255 | `image` | `monitoring` | 63.6 % | 9 of 10 | yellow 74 | yellow 74, `image_only` |
| 236 | `image` | `imaging` | 100 % | 0 of 7 | red 0 | red 0 |

- OS-09 rules on version 3: no sample document with a wrong number is green;
  every born-digital sample document whose content matches its PDF is green;
  CER up to 3 % falls in green and above 10 % in yellow or red. The two
  `image_only` documents are the recorded exception of OS-03b.
- The archive moves from 62 green, 31 yellow and 1 red (version 2) to 76
  green, 17 yellow and 1 red (version 3, rehearsed on 2026-12-16): 16 of the
  yellow documents are images and one is a scan.
- Deviation from OS-07: 5 `born_digital`, 2 `scan` and 3 `image`, 2 of them
  `monitoring`, and no document from `quotations` or `other` scopes. The
  score is not used on quotations for now.
- Finding outside the score: born-digital device reports lose accented
  letters and the `ti` ligature in their own PDF text layer (CER 1.9 % on
  244), which breaks searches for accented words. T cannot see it, because
  the layer itself is wrong.
- Signals the team found the structure rule does not recognize: values with
  an out-of-range mark (`* 1.03`), reference ranges on separate lines per
  sex, and qualitative results. Version 3 no longer applies E to
  born-digital PDFs, where all of these appeared.
