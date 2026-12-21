# Paperless OCR Reading Score

## Purpose

Give every document in Paperless-ngx a reading score from 0 to 100, a
traffic-light colour and the reason for it, so the owner can see which
documents Paperless reads badly and, after AI reads documents again
(SPIKE-004), whether their text improved against the local OCR baseline.

## Responsibilities

- Check Paperless every hour with a view-only token and, when a document was
  added, changed or deleted, or once a day, read every document and score it
  locally without AI.
- Keep each document's first score as its baseline; never overwrite it.
- Write a private report with one row per document, titles included.
- Publish counts and, for documents to act on, their numeric Paperless ID to
  Prometheus through the textfile collector.
- Reconcile its own Paperless account and the workflow that covers new
  documents (`access-init`).

It never writes to Paperless documents, reprocesses them or raises alerts on
low scores. Only its own failure or staleness alerts, as for every batch job.

## Technology

| Item | Choice |
|---|---|
| Runtime | Python 3.13 standard library on Alpine 3.25, pinned by digest, with the shared hardening of HomeLab07 Python images (`docs/security/VULNERABILITY_MANAGEMENT.md`) |
| Text layer | `pdftotext` from `poppler-utils` 25.12.0 |
| General word list | hunspell `en_US` (`hunspell-en-us` 2020.12.07) and `es_AR` (`hunspell-es-ar` 2.9) expanded at build time, folded to lower case without accents; SHA-256 pinned in the `Dockerfile` |
| Schedule | The container itself: at start, after a change (hourly check) and at least once a day |
| Dashboard | **Paperless OCR Quality** and a status panel on **Operations** |

The dictionaries are installed only in the build stage; the runtime image
holds the folded list. Their licences: `hunspell-en-us` is under the SCOWL
licence (permissive, custom); `hunspell-es-ar` (RLA-ES) is offered under
GPL-3.0-or-later, LGPL-3.0-or-later and MPL-1.1. Neither dictionary is copied
into the repository.

The Spanish dictionary is the only Spanish one Alpine packages. The words of
medical reports and quotations are general Spanish; scope terms come from the
private term lists.

## Directory Structure

```text
services/paperless-ocr-score/
├── .env.example
├── Dockerfile
├── README.md
├── compose.yaml
├── ocr_score.py              # scorer, report, metrics, access-init
└── tests/
    └── test_score.py         # synthetic texts only
operation/paperless-ocr-score.sh
services/observability/grafana/dashboard-templates/paperless-ocr-quality.json
```

## Score

The model is specified in `sprints/SPRINT-023.md` (OS-02 to OS-05) and
versioned by `SCORE_VERSION` in `ocr_score.py`.

| Signal | Measure |
|---|---|
| D, density | non-space characters per page ÷ 200, capped at 1 |
| R, words | words of 3+ letters in the general list or the scope term list ÷ all such words, ÷ 0.85, capped at 1 |
| N, noise | characters affected by unusual symbols, split letters or letter/digit confusion ÷ all, ÷ 0.20, capped at 1 |
| E, structure (`lab`) | analyte lines with a number, a unit and a reference range on the same line ÷ analyte lines |
| T, text layer (`born_digital`) | share of the PDF text layer's character trigrams found in the Paperless content |

`lab`: `P = 100 × (0.25 D + 0.30 R + 0.20 (1 − N) + 0.25 E)`; other kinds,
`monitoring` included, share the weight of E among D, R and N. `monitoring`
holds device readings and captures, which never have a reference range on the
result line. A born-digital PDF scores `100 × T` only: its own text layer is
the document. An image scores at most 79 (reason `image`), because image OCR
can drop decimals that no text signal sees. Documents listed in
`image-only.txt` score between 60 and 79, always yellow, reason `image_only`.
Green from 80, yellow from 60, red below. The reason is the signal that took
the most points away; a document that scores 100 has no reason. Empty content
scores 0, red, reason `density`; a document whose text or original could not
be read is `unscored`.

T is a containment measure, not a symmetric similarity: a PDF whose own text
layer covers only part of the document, with the rest added by Paperless OCR,
is not penalized, while content that lost or garbled the layer's text is.

Any change of weights, scales, cut-offs, kinds or signal definitions
increases `SCORE_VERSION`. Documents whose baseline has another version count
as `not_comparable`, so a rule change never shows as an OCR improvement. Each
report row carries the version of its baseline and of its current score.

## Configuration

Create the private files; none of them is committed:

```bash
cp services/paperless-ocr-score/.env.example \
  ../HomeLab07.private/env/paperless-ocr-score.env
chmod 600 ../HomeLab07.private/env/paperless-ocr-score.env
mkdir -m 700 ../HomeLab07.private/env/paperless-ocr-score
mkdir -m 700 ../HomeLab07.private/evidence/paperless-ocr-score
```

| Variable | Purpose |
|---|---|
| `OCR_SCORE_REPORT_ROOT` | Private folder for `baselines.json` and `reports/`; inside the private root, so the platform backup covers it |
| `OCR_SCORE_METRICS_ROOT` | Same path as `HOMELAB07_OBSERVABILITY_METRICS_ROOT` |
| `OCR_SCORE_UID`, `OCR_SCORE_GID` | Owner of the report folder; can write the metrics |
| `OCR_SCORE_MEMORY_LIMIT` | Container memory limit, default `256m` |
| `OCR_SCORE_USERNAME` | `<ocr-score-account>`, used by `access-init` |
| `OCR_SCORE_SCOPE_MAP` | `<scope-map>`: owner ID → `medical`, `quotations` or `other` |
| `OCR_SCORE_KIND_MAP` | `<kind-map>`: document type ID → `lab`, `imaging`, `monitoring`, `summary` or `other` |
| `OCR_SCORE_KIND_TAG_MAP` | Optional: category tag ID → kind; wins over the document type |
| `OCR_SCORE_AI_TAG_MAP` | Optional (Sprint 024): AI tag ID → `requested`, `proposed`, `rejected`, `read` or `failed`; the AI state of a document reaches the metrics only as the `ai_state` label, and a document with a state is published even when green |
| `OCR_SCORE_POLL_SECONDS` | Time between checks for changes, default `3600` |
| `OCR_SCORE_SETTLE_SECONDS` | Time without changes before a run, default `120` |
| `OCR_SCORE_MAX_AGE_SECONDS` | Longest time between runs, default `86400`; keep it under the 26 hours of the dashboard and the alert |
| `OCR_SCORE_RETRY_SECONDS` | Next attempt after a failed run, default `600` |
| `OCR_SCORE_STARTUP_WAIT` | Time given to Paperless after a start before a run counts as failed, default `600` |
| `OCR_SCORE_MAX_ORIGINAL_BYTES` | Larger originals are not downloaded; the document is `unscored` |
| `PAPERLESS_OCR_SCORE_TOKEN` | Secret: token of `<ocr-score-account>`. It reads every document: never reuse it |

The maps use numeric IDs because the account cannot read users, document types
or tags.

`HomeLab07.private/env/paperless-ocr-score/` holds, mode `600`:

- `lexicon-medical.tsv` and `lexicon-quotations.tsv`: one term per line as
  `analyte|unit|other<TAB>term`, `#` for comments. Analyte and unit terms
  drive the structure signal; every term counts as a recognizable word of its
  scope. Both are required: a missing or empty list fails the run.
- `verified-sample.txt` (optional): one document ID per line, the documents
  whose text was checked by hand. The report marks them.
- `image-only.txt` (optional): one document ID per line, the documents that
  are mostly image (pictures, graphs) and whose text is not what they are
  about. They stay yellow with reason `image_only`.

`GRAFANA_PAPERLESS_URL` in `observability.env` holds the public Paperless
origin for the dashboard links (see `services/observability/README.md`).

## Deployment

1. Create the scoring account and its access with a temporary superuser
   token (created in `/admin/` → Auth tokens). The token is read from a hidden
   prompt:

   ```bash
   ./operation/paperless-ocr-score.sh access-init
   ./operation/paperless-ocr-score.sh access-init   # confirms nothing is left to add
   ```

   `access-init` makes the account active, not staff, not superuser, with no
   group and only `view_document`; adds view for it to every document, merged
   with the existing permissions; and creates the workflow
   `OCR score: view on every document` (document added, every source). It
   stops if that workflow differs from the contract. `model-init` and
   `readers-init` are not involved. Delete the temporary token afterwards.
2. Create the account's token in `/admin/` → Auth tokens and store it as
   `PAPERLESS_OCR_SCORE_TOKEN`.
3. Build and check:

   ```bash
   ./operation/compose.sh paperless-ocr-score build
   ./operation/paperless-ocr-score.sh check
   ./operation/paperless-ocr-score.sh
   ```

4. Start it:

   ```bash
   ./operation/compose.sh paperless-ocr-score up -d
   docker logs homelab07-paperless-ocr-score
   ```

Changed term lists apply from the next run. After a change in the private
environment, recreate the container with `up -d`.

### Schedule

The container scores at start. Every hour it asks Paperless for the number of
documents and the latest change; if they differ from the last run, it waits
until they are stable for two minutes and scores every document. This covers
every source and every change of text, AI included. Without changes it scores
once a day.

An outage during a check is only logged. A due run that fails publishes a
failed status, leaves the report, the baselines and the counts as they were,
and is retried every ten minutes. The platform backup stops the container
before Paperless and starts it afterwards. A manual
`./operation/paperless-ocr-score.sh` waits for a run in progress.

The first successful run stores the baseline of every document: the quality
of the local OCR. Confirm every document has one before the SPIKE-004 pilot
(OS-18).

To set a document's baseline again after reprocessing it with local OCR:

```bash
./operation/paperless-ocr-score.sh baseline-reset <document-id>...
```

It takes the score from the last report and records who set it and when.

After a new `SCORE_VERSION` is deployed, and before any document has been read
again by another OCR, set the baseline of every document again from the first
run of the new version, so the comparison starts on the same rule:

```bash
./operation/paperless-ocr-score.sh baseline-reset <document-id>...   # every document ID in the last report
```

## Validation

```bash
python3 -m unittest discover -s services/paperless-ocr-score/tests
./operation/compose.sh paperless-ocr-score config --quiet
./operation/paperless-ocr-score.sh check
./operation/paperless-access-check.sh ocr-score
```

The `ocr-score` access-check profile is the opposite of the others: the
account must see every document (compared with the database count, read
without a token), every other endpoint and a document write must be refused,
and no document may be without owner. The existing profiles must still pass.

After a run:

- `Scored N documents, M unscored` equals the total a superuser sees (OS-13);
- `paperless_ocr_score.prom` (batch status) and
  `paperless_ocr_score_documents.prom` (counts per colour, change, reason,
  format and 5-point score band, and the score and signals of the documents
  to act on) are in the metrics folder;
- the report and `baselines.json` are mode `600` in a mode `700` folder.

The job refuses to write metrics with any label or value outside the OS-23
contract (exit 4).

## Backup

Baselines and the last 30 reports live in `OCR_SCORE_REPORT_ROOT`, inside the
private root, and are part of the platform backup. Baselines cannot be rebuilt
once AI has replaced a document's content; keep them until SPIKE-004 closes.

## Restore

Restore `OCR_SCORE_REPORT_ROOT` from the platform backup. Without it, the next
run stores the current scores as new baselines, which no longer show the local
OCR for documents already read again by AI.

## Security

- `<ocr-score-account>` can view every document, medical ones included
  (owner decision of 2026-12-11). It holds only `view_document`, no group, no
  staff or superuser right, and the token is used only by this job.
- The container meets the Sprint 021 baseline: non-root, read-only root,
  `cap_drop: ALL`, `no-new-privileges`, `pids_limit`, memory limit, `tmpfs`
  `/tmp`. It joins only `homelab07-internal`, which has no route outside the
  NAS, and publishes no port.
- Document text and original files stay in memory or in the `/tmp` tmpfs for
  one run; originals are deleted after their text layer is read. Nothing of
  their content reaches disk, logs, metrics, baselines or reports.
- Logs hold counts only. Metrics hold the numeric document ID and generic
  labels only (OS-23). The report holds titles and is private.

## Rollback

Remove the container and its image, its entries in `operation/lib.sh`,
`operation/backup.sh` and `operation/backup-preflight.sh`,
the dashboard template and the Operations panel, delete the workflow
`OCR score: view on every document`, the account and its token in Paperless,
and remove the `ocr-score` access-check profile. Paperless documents are not
affected: the job never writes to them. Keep the baselines and reports until
SPIKE-004 closes.

## Related Sprint

- [SPRINT-023](../../sprints/SPRINT-023.md) — Paperless OCR reading score and dashboard
- [SPIKE-004](../../sprints/SPIKE-004.md) — uses the score and its baselines
