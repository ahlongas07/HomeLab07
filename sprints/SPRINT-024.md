# SPRINT-024 — Reviewed AI Reading for the Medical Archive

**Status:** Proposed

**Classification:** Platform Capability

**Phase:** Phase 3 — Local Services And Platform Operations

**Depends On:** [SPRINT-022](SPRINT-022.md) (`model-init`, access check),
[SPRINT-023](SPRINT-023.md) (OCR score, baselines, dashboard),
[SPIKE-004](SPIKE-004.md) stage 1 findings.

---

## Owner decisions recorded for this document

- **Own service instead of the SPIKE-004 candidate (owner, 2026-12-16).**
  SPIKE-004 stage 1 showed that the candidate tool loses the answer whenever the
  model thinks and writes document text into its logs, while direct calls to
  the provider's API with thinking off returned the text. The platform
  therefore reads documents with its own small service, built on the
  patterns of the OCR score job.
- **Separate from the score job.** The score job keeps its SPRINT-023
  contracts: view-only account, no route outside the NAS, no content at
  rest. Reading with AI needs outbound access, an API key and the right to
  change content, so it runs in its own container with its own account.
- **Every number is checked by a person.** On an unreadable scan, every model
  tested in SPIKE-004 wrote wrong numbers without warning. The service only
  proposes text; content changes only after the owner accepts the proposal.
- **Tags are the controls; Grafana only shows.** The owner asks for a
  reading, accepts or rejects it with Paperless tags, signed in with OTP.
  Grafana stays read-only and shows the state of each document by number,
  with the link that opens it in Paperless.
- **Medical documents only.** The provider accepted in SPIKE-004 is the
  only one that receives medical content. Quotations and other owners'
  documents are excluded.

## Placeholders and private values

| Placeholder | Kept in | Meaning |
|---|---|---|
| `<ai-reader-account>` | private configuration | Paperless account of the service |
| `<ai-provider>`, `<ai-model>` | private configuration | The accepted provider and the model ID |
| `<ai-request-tag-id>` | private configuration | Tag the owner adds to ask for a reading |
| `<ai-proposed-tag-id>` | private configuration | Tag the service adds when a proposal waits for review |
| `<ai-accept-tag-id>` | private configuration | Tag the owner adds to accept the proposal |
| `<ai-reject-tag-id>` | private configuration | Tag the owner adds to reject the proposal |
| `<ai-read-tag-id>` | private configuration | Tag the service adds after it replaces the content |
| `<ai-failed-tag-id>` | private configuration | Tag the service adds when the reading failed |
| `<ai-egress-network>` | repository | Docker network with outbound access, used only by this service |
| `<daily-limit>` | private configuration | Most documents read per day |

The API key is typed by the owner on the target host into a private file,
mode `600`, readable only by the service. It never appears in Git, logs or
chat.

## Objective

Let the owner improve the text of poorly read medical documents with AI,
one document at a time, with a mandatory human check before any content
changes, and see the state of every reading on the dashboard without
searching in Paperless.

## Scope

### Included

- The `paperless-ai-reader` service: request, proposal, acceptance and
  rejection through tags (AR-01 to AR-07).
- The `<ai-reader-account>` account and its rights, reconciled by
  `model-init`, with an access-check profile (AR-08, AR-09).
- AI state of each document in the score job and the dashboard (AR-10 to
  AR-12).
- Cost and failure metrics of the service (AR-13).
- A pilot on up to 5 real medical documents, started by the owner (AR-14).

### Excluded

- Automatic selection of documents: a reading starts only when the owner
  adds the request tag.
- Any change to the original PDF, the archive file and its text layer,
  titles, dates, tags other than the AI tags, custom fields or permissions.
- Buttons or any action in Grafana.
- Quotations, other owners' documents and documents without owner.
- Changes to the score formula or to the score job's account.
- The third-party tool evaluated in SPIKE-004.

## Requirements and acceptance criteria

### Reading (AR-01 to AR-07)

- **AR-01 Request.** **Given** a medical document with `<ai-request-tag-id>`,
  **when** the service checks Paperless, **then** it reads that document
  once. It checks at a fixed interval, at most every 5 minutes, and reads
  at most `<daily-limit>` documents a day; requests above the limit wait for
  the next day.
- **AR-02 Proposal.** The service sends the original file to `<ai-model>`
  with thinking off and an instruction to transcribe without interpreting
  and to mark what cannot be read. **Then** it adds the answer as a Paperless
  note on the document, marked as an AI proposal with the model and date,
  replaces `<ai-request-tag-id>` with `<ai-proposed-tag-id>`, and changes
  nothing else.
- **AR-03 Accept.** **Given** a document with `<ai-proposed-tag-id>` and
  `<ai-accept-tag-id>`, **when** the service checks, **then** it:
  - keeps the current content in private evidence, mode `600`;
  - replaces the content with the text of the latest AI proposal note;
  - removes `<ai-proposed-tag-id>` and `<ai-accept-tag-id>`, and adds
    `<ai-read-tag-id>`.

  The change appears in the Paperless history under `<ai-reader-account>`.
- **AR-04 Reject.** **Given** `<ai-reject-tag-id>`, **then** the content
  is not changed, the proposal tags are removed, and the document is not
  read again unless the owner asks again.
- **AR-05 Correct by hand.** The owner may edit the content in Paperless
  instead of accepting. The service never overwrites content it did not
  receive an acceptance for.
- **AR-06 Failure.** **Given** an API error, a refusal, a cut answer or an
  empty answer, **then** no note is added, `<ai-request-tag-id>` is replaced
  with `<ai-failed-tag-id>`, and the log records the document number and the
  reason, never text.
- **AR-07 Restore.** A documented command restores a document's content
  from the private evidence of AR-03 and removes `<ai-read-tag-id>`.

### Account (AR-08 and AR-09)

- **AR-08 Rights.** `<ai-reader-account>` views and changes only the medical
  owner's documents, adds notes, and views and assigns only the AI tags. It
  is not a superuser and has no global right beyond that. `model-init` keeps
  these rights.
- **AR-09 Access check.** A new `paperless-access-check.sh` profile proves
  that the account sees only medical documents, no quotation and nothing
  without owner, and cannot change documents of another owner.

### State and dashboard (AR-10 to AR-12)

- **AR-10 State.** The score job derives an AI state for each document from
  the tag numbers it already reads: `none`, `requested`, `proposed`,
  `read`, `rejected` or `failed`. It is published as the allowed label
  `ai_state` on the per-document metrics. The score job's account and
  endpoints do not change.
- **AR-11 Dashboard.** **Paperless OCR Quality** gains:
  - count panels for `requested`, `proposed`, `read`, `rejected` and
    `failed`;
  - an **AI reading** table, same style as **Documents to review**: document
    number with its Paperless link, state, colour at baseline, current
    colour, and time in the current state;
  - an `AI state` column in **Documents to review**.
- **AR-12 Score after reading.** A document with `<ai-read-tag-id>` is
  scored again in the next run. Its baseline keeps the local OCR score
  (SPRINT-023 OS-17), so the change against baseline shows the effect of
  the reading. The score shows how the text reads, not whether it is
  correct (SPIKE-004).

### Cost (AR-13)

- **AR-13 Metrics.** The service publishes readings, failures, input and
  output tokens and an estimated cost, per day and per month, through the
  textfile pattern of the score job. The **Operations** dashboard shows its
  status and last success. No text or title reaches metrics.

### Pilot (AR-14)

- **AR-14 Pilot.** Before closure, the owner runs the platform backup as
  root and confirms it. Then the owner asks for readings of up to 5 medical
  documents from **Documents to review**, one at a time, and checks each
  proposal against the PDF: values, units and dates, with the errors counted
  in private evidence.

## Architecture and security contracts

- One container, `homelab07-paperless-ai-reader`, with the platform
  baseline: image pinned by digest, non-root user, read-only root file
  system, `cap_drop: ALL`, `no-new-privileges`, memory and PID limits.
- Networks: `homelab07-internal` to reach Paperless, and
  `<ai-egress-network>`, a dedicated non-internal network used only by this
  service, to reach the provider's API. No published port, no reverse
  proxy route.
- The original file is downloaded to `tmpfs`, sent, and deleted. Document
  text is held in memory only, except the proposal note in Paperless and
  the AR-03 evidence.
- Logs hold document numbers, states, token counts and errors, never text,
  titles or the API key.
- Spend is capped outside the service by the provider account's prepaid
  balance with auto-reload off, and inside it by `<daily-limit>`.
- `specs/medical-records.md` names `<ai-reader-account>` as a medical
  reader and writer, and records the accepted provider as the owner decides.

## Validation

- Unit tests with synthetic documents and a fake Paperless and API: request,
  proposal, accept, reject, failure, daily limit, restore, and no text in
  logs or metrics.
- `docker compose config`, the security audit with the new container, and
  the access check of AR-09.
- On the target host, with a synthetic medical document: the full cycle of
  request, proposal, reject, request, proposal and accept; the original and
  archive file checksums unchanged; the history entry present; the dashboard
  states correct at each step; restore returns the previous content.
- The pilot of AR-14.

## Rollback

Stop and remove the service. Restore the content of each document with
`<ai-read-tag-id>` from the AR-03 evidence, or keep it as the owner decides.
Remove the AI tags, the account and the access-check profile, and deploy the
previous dashboard template and score job. The original files were never
changed.

## Closure record

Record outcome, sanitized validation summary, deviations and residual work here.
Detailed private evidence remains in its approved private location.
Update the affected living specification under `/specs` before marking this
Sprint complete.
