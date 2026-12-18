# SPRINT-024 — Reviewed AI Reading for the Medical Archive

**Status:** Completed 2026-12-17

**Classification:** Platform Capability

**Phase:** Phase 3 — Local Services And Platform Operations

**Depends On:** [SPRINT-022](SPRINT-022.md) (`model-init`, access check),
[SPRINT-023](SPRINT-023.md) (OCR score, baselines, dashboard),
[SPIKE-004](SPIKE-004.md) stage 1 findings.

---

## Owner decisions recorded for this document

- **Own service instead of the SPIKE-004 candidate (owner, 2026-12-16).**
  SPIKE-004 stage 1 showed that the candidate tool loses the answer whenever
  the model thinks and writes document text into its logs, while direct
  calls to the provider's API with thinking off returned the text. The
  platform therefore reads documents with its own small service, built on
  the patterns of the OCR score job.
- **Separate from the score job.** The score job keeps its SPRINT-023
  contracts: view-only account, no route outside the NAS, no content at
  rest. Reading with AI needs outbound access, an API key and the right to
  change content, so it runs in its own container with its own account.
- **Every number is checked by a person.** On an unreadable scan, every model
  tested in SPIKE-004 wrote wrong numbers without warning and never marked
  them unreadable. The service only proposes text; content changes only
  after the owner accepts the proposal, and the owner checks every number
  against the PDF, not only the ones that look wrong.
- **Tags are the controls; Grafana only shows.** The owner asks for a
  reading, accepts or rejects it with Paperless tags, signed in with OTP.
  Grafana stays read-only and shows the state of each document by number,
  with the link that opens it in Paperless.
- **Medical documents only.** The provider accepted in SPIKE-004 is the
  only one that receives medical content. Quotations and other owners'
  documents are excluded.
- **API key and account (owner, 2026-12-16).** The service uses the key
  created for SPIKE-004 stage 1, or a new key on the same account if that
  value is no longer available. The account has a prepaid balance with
  auto-reload off and no dedicated workspace; the owner accepts the missing
  workspace for this service.
- **Outbound access by firewall (owner, 2026-12-16).** The service may
  reach only the provider's API. The NAS firewall allows traffic from
  `<ai-egress-network>` only to port 443 of the ranges the provider
  publishes for its API, and rejects everything else. No proxy and no third
  party sits between the service and the provider, so medical text reaches
  only the accepted provider. The edge provider's AI gateway and its
  filtering client were considered and set aside: the gateway would see
  medical text and does not stop other outbound traffic, and the client is
  a large component for one service.
- **Accepted risks (owner, 2026-12-16).**
  - Notes: in Paperless-ngx 3.6.1 an account that can view a document
    receives its notes with the document and in search fragments, so the
    medical agent can read a proposal before the owner's decision. Accepted
    for at most `<pending-limit>` documents until the decision, and recorded
    in `docs/security/MEDICAL_AGENT_ACCESS.md` (AR-09).
  - DNS: the container resolves names through Docker's DNS on the host, so
    the AR-15 policy does not close outbound data through DNS queries.
    Accepted as low risk for this service (AR-15).
- **Second Paperless team review (2026-12-16).** Included: the content
  after acceptance carries an origin line and no proposal header (AR-03),
  the pilot acceptance rule (AR-14), the time in state published by the
  service (AR-13), the note exposure check (AR-09), the persistent state
  folder (AR-02), and the medical agent's view of `<ai-read-tag-id>`
  (AR-09).
- **Paperless team review (2026-12-16).** The team approved the design with
  changes, all included below: the proposal note is removed after the
  decision and hidden from other readers (AR-02, AR-09), a lasting
  `rejected` tag (AR-04), acceptance only of the service's own unchanged
  note (AR-03), tag changes by add and remove only (AR-08), a limit on
  proposals waiting for review (AR-01), answers taken from text blocks only
  (AR-06), a size limit (AR-06), retention of the private evidence
  (AR-07), the pilot documents (AR-14), and no score version change during
  the pilot (AR-12).

## Placeholders and private values

| Placeholder | Kept in | Meaning |
|---|---|---|
| `<ai-reader-account>` | private configuration | Paperless account of the service |
| `<ai-provider>`, `<ai-model>` | private configuration | The accepted provider and the model ID |
| `<ai-request-tag-id>` | private configuration | Tag the owner adds to ask for a reading (suggested name `IA: pedir lectura`) |
| `<ai-proposed-tag-id>` | private configuration | Tag the service adds when a proposal waits for review (`IA: por revisar`) |
| `<ai-accept-tag-id>` | private configuration | Tag the owner adds to accept the proposal (`IA: aceptar`) |
| `<ai-reject-tag-id>` | private configuration | Tag the owner adds to reject the proposal (`IA: rechazar`) |
| `<ai-rejected-tag-id>` | private configuration | Tag the service adds after a rejection; it stays until a new request (`IA: rechazado`) |
| `<ai-read-tag-id>` | private configuration | Tag the service adds after it replaces the content (`IA: leído`) |
| `<ai-failed-tag-id>` | private configuration | Tag the service adds when a reading or an acceptance failed (`IA: falló`) |
| `<ai-egress-network>` | repository | Docker network with outbound access, used only by this service |
| `<ai-provider-ranges>` | repository | The IPv4 and IPv6 ranges the provider publishes for its API; public values |
| `<daily-limit>` | private configuration | Most documents read per day; starting value 5 |
| `<pending-limit>` | private configuration | Most proposals waiting for review at a time; starting value 3 |
| `<max-file-size>`, `<max-pages>` | repository | Largest file and page count sent to the API |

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
  `model-init`, with access-check profiles (AR-08, AR-09).
- AI state of each document in the score job and the dashboard (AR-10 to
  AR-12).
- Cost and failure metrics of the service (AR-13).
- A pilot on 5 real medical documents, started by the owner (AR-14).

### Excluded

- Automatic selection of documents: a reading starts only when the owner
  adds the request tag.
- Any change to the original PDF, the archive file and its text layer,
  titles, dates, tags other than the AI tags, custom fields or permissions.
- Buttons or any action in Grafana.
- Quotations, other owners' documents and documents without owner.
- Changes to the score formula, the score version or the score job's
  account.
- Titles and analyte values (SPIKE-004 questions 8 and 9).
- The third-party tool evaluated in SPIKE-004.

## Requirements and acceptance criteria

### Reading (AR-01 to AR-07)

- **AR-01 Request.** **Given** a medical document with `<ai-request-tag-id>`,
  **when** the service checks Paperless, **then** it reads that document
  once. It checks at a fixed interval, at most every 5 minutes, and:
  - reads at most `<daily-limit>` documents a day;
  - keeps at most `<pending-limit>` proposals waiting for review. A request
    above either limit stays `requested` until a slot frees.
- **AR-02 Proposal.** The service sends the original file to `<ai-model>`
  with thinking off and an instruction to transcribe without interpreting
  and to mark what cannot be read. **Then** it:
  - adds the answer as a Paperless note on the document, formatted for
    review: a header with the model, the date and "Propuesta de IA — sin
    revisar"; the text split by page with the page number; in result
    tables, one value per line with its unit and range, in the order of the
    PDF;
  - stores the note number and a hash of the note text and of the
    document's current content in its private state folder, files mode
    `600` in folders mode `700`, like the score job's baselines; the folder
    survives restarts and is included in the platform backup with the
    AR-07 evidence;
  - replaces `<ai-request-tag-id>` with `<ai-proposed-tag-id>`, and changes
    nothing else.
- **AR-03 Accept.** **Given** a document with `<ai-proposed-tag-id>` and
  `<ai-accept-tag-id>`, **when** the service checks, **then**:
  - it uses only the note it created, by its stored number, never another
    note;
  - if that note's text or the document content changed since the
    proposal, the acceptance is refused and the document goes to `failed`
    with that reason;
  - otherwise it keeps the current content and the note in private
    evidence, mode `600`, replaces the content with the transcribed text
    only, without the proposal header, preceded by one line "Leído por IA
    (`<ai-model>`, date), revisado por el dueño (date)", deletes the note,
    removes `<ai-proposed-tag-id>` and `<ai-accept-tag-id>`, and adds
    `<ai-read-tag-id>`.

  The change appears in the Paperless history under `<ai-reader-account>`.
- **AR-04 Reject.** **Given** `<ai-reject-tag-id>`, **then** the content
  is not changed, the note is kept in private evidence and deleted,
  `<ai-proposed-tag-id>` and `<ai-reject-tag-id>` are removed, and
  `<ai-rejected-tag-id>` is added. The document is not read again until the
  owner removes `<ai-rejected-tag-id>` and adds `<ai-request-tag-id>`.
- **AR-05 Correct by hand.** To correct numbers, the owner edits the
  content in Paperless and rejects the proposal. The service never
  overwrites content without an acceptance of its own unchanged note.
- **AR-06 Failure.** **Then** no note is added, `<ai-request-tag-id>` is
  replaced with `<ai-failed-tag-id>`, and the log records the document
  number and the reason, never text, when:
  - the API returns an error or a refusal;
  - the answer has no text block, is empty, or was cut by the token limit;
    the answer is taken from text blocks only, and any thinking block is
    ignored;
  - the file exceeds `<max-file-size>` or `<max-pages>`: reason
    `too_large`, and nothing is sent.

  The service never retries a failed document by itself. To retry, the
  owner removes `<ai-failed-tag-id>` and adds `<ai-request-tag-id>`.
- **AR-07 Evidence and restore.** The previous content and every proposal
  note are kept in private evidence, mode `600`, for as long as the
  document exists, and are included in the platform backup with the same
  permissions. A documented command restores a document's content from that
  evidence and removes `<ai-read-tag-id>`.

### Account and access (AR-08 and AR-09)

- **AR-08 Rights.** `<ai-reader-account>` views and changes only the medical
  owner's documents, adds and deletes its own notes, and views and assigns
  only the AI tags. It is not a superuser and has no global right beyond
  that. `model-init` keeps these rights. Tags are changed only with add and
  remove operations, never by replacing a document's tag list, so tags the
  account cannot see are never removed.
- **AR-09 Access check.**
  - A new `paperless-access-check.sh` profile proves that the account sees
    only medical documents, no quotation and nothing without owner, and
    cannot change documents of another owner.
  - Notes and the medical agent. In the Paperless-ngx 3.6.1 code, the
    `view_note` right guards only the notes endpoint: a document returned by
    the documents API carries its notes, and search results carry note
    fragments, to any account that can view the document. Search indexes
    notes. With a synthetic document, the `medical-reader` profile records
    whether the medical agent sees a proposal through the notes endpoint,
    the document itself or search, and that the same search no longer finds
    the note text after the note is deleted. Any exposure lasts only until
    the decision, for at most `<pending-limit>` documents; the owner
    accepted it in `docs/security/MEDICAL_AGENT_ACCESS.md`.
  - The medical agent views `<ai-read-tag-id>`, so it knows that a text was
    produced by AI and checked by a person, and no other AI tag. `model-init`
    keeps that right, and the `medical-reader` profile checks it.

### State and dashboard (AR-10 to AR-12)

- **AR-10 State.** The score job derives an AI state for each document from
  the tag numbers it already reads: `none`, `requested`, `proposed`,
  `read`, `rejected` or `failed`. Accepting is an owner action, not a state.
  The state is published as the allowed label `ai_state` on the
  per-document metrics. The score job's account and endpoints do not
  change.
- **AR-11 Dashboard.** **Paperless OCR Quality** gains:
  - count panels for `requested`, `proposed`, `read`, `rejected` and
    `failed`;
  - an **AI reading** table, same style as **Documents to review**: document
    number with its Paperless link, state, colour at baseline, current
    colour, and time in the current state, from the AR-13 metric. Its
    description says that the
    score measures how the text reads, not whether it is correct, and that
    correctness is measured by the human check;
  - an `AI state` column in **Documents to review**.
- **AR-12 Score after reading.** A document with `<ai-read-tag-id>` is
  scored again in the next run. Its baseline keeps the local OCR score
  (SPRINT-023 OS-17), so the change against baseline shows the effect of
  the reading. An image stays capped at yellow 79, so its change can be
  `same` even when the reading improved. `SCORE_VERSION` does not change
  during this Sprint: the version 3 baselines are the before and after
  comparison.

### Outbound access (AR-15)

- **AR-15 Firewall.** **Given** the service container on
  `<ai-egress-network>`, **then**:
  - a HomeLab07 `firewalld` policy, versioned in the repository and applied
    by the owner as root, allows from that network's bridge only TCP 443 to
    `<ai-provider-ranges>` and the name resolution the container needs, and
    rejects every other destination;
  - the existing policy that rejects container traffic to host services
    still applies;
  - the bridge has a fixed name, so the policy does not depend on a
    generated one;
  - a read-only check, following the pattern of
    `operation/cloudflare-ranges-check.sh`, confirms that the API name
    resolves inside `<ai-provider-ranges>`, and the security audit runs it
    and checks that the policy is active.

  Name resolution goes through Docker's DNS on the host, which the policy
  does not restrict; the owner accepted that outbound path as low risk.
  The provider states that these addresses do not change without notice.
  When the check fails, the owner updates the ranges and the policy.

### Cost (AR-13)

- **AR-13 Metrics.** The service publishes readings, failures, input and
  output tokens and an estimated cost, per day and per month, through the
  textfile pattern of the score job. For each document whose AI state is
  not `none`, it also publishes the time of the last state change it made
  or saw, labelled only with `document_id` and `ai_state`. The **Operations** dashboard shows its
  status and last success. No text or title reaches metrics.

### Pilot (AR-14)

- **AR-14 Pilot.** Before the pilot, the data-retention terms that apply
  to the provider's API, and whether the organization has zero data
  retention, are recorded in the closure record (SPIKE-004 question 12).
  The owner runs the platform backup as root and confirms it. Then the
  owner asks for readings of these documents, one at a time:

  | Document | Why |
  |---|---|
  | 236 | Local OCR read nothing; the case where stage 1 showed invented numbers. Transcribed in the SPRINT-023 calibration. |
  | 237 | Image with 29 % local error. Transcribed in the calibration. |
  | 235 | An image of a report, yellow by the image rule. Local OCR: 69.6 % character error, 0 of 76 numbers exact. Transcribed by the medical team. |
  | 272 | A photographed measurement sheet, yellow by the image rule. Local OCR: 66.8 % character error, 39 of 53 numbers exact, and reference ranges read wrong. Transcribed by the medical team. |
  | 284 | Control: a correct born-digital PDF, transcribed. Shows whether the AI adds errors to a document that was already right. |

  The medical team found that 256 and 258, first chosen as monitoring
  captures, are graphs, and replaced them with 235 and 272 as this requirement
  foresaw (2026-12-17).

  For each document, private evidence records the character error rate and
  the exact numbers of the local OCR and of the proposal against the
  transcription. In the pilot, a proposal is accepted only when every
  number, unit and date matches the PDF; otherwise it is rejected, and the
  owner corrects the content by hand when needed (AR-05). The proposal for
  284 is measured and rejected, because its text is already correct. The
  closure record states, per document, accepted or rejected and why.

## Architecture and security contracts

- One container, `homelab07-paperless-ai-reader`, with the platform
  baseline: image pinned by digest, non-root user, read-only root file
  system, `cap_drop: ALL`, `no-new-privileges`, memory and PID limits.
- Networks: `homelab07-internal` to reach Paperless, and
  `<ai-egress-network>`, a dedicated non-internal network used only by this
  service, to reach the provider's API, limited by the firewall policy of
  AR-15. No published port, no reverse proxy route.
- The original file is downloaded into memory, sent, and discarded; it never
  reaches a disk. Document text is held in memory only, except the proposal note in Paperless until
  the decision, and the AR-07 evidence.
- Logs hold document numbers, states, token counts and errors, never text,
  titles or the API key.
- Spend is capped outside the service by the provider account's prepaid
  balance with auto-reload off, and inside it by `<daily-limit>`.
- `specs/medical-records.md` names `<ai-reader-account>` as a medical
  reader and writer, and records the accepted provider as the owner decides.

## Validation

- Unit tests with synthetic documents and a fake Paperless and API:
  - request, proposal, accept, reject, failure, restore;
  - the note is created by the service and its number stored; on accept or
    reject it is deleted and kept in evidence;
  - an acceptance is refused when the note was edited or the content
    changed;
  - a rejection leaves `<ai-rejected-tag-id>`;
  - an answer with a thinking block first uses the text block;
  - a cut or empty answer goes to `failed` without a note;
  - with `<pending-limit>` proposals waiting, the next request waits;
  - a file above the limits goes to `failed`, `too_large`, without an API
    call;
  - after an acceptance, the content has no proposal header and starts with
    the origin line;
  - the time of the last state change is published per document;
  - after a restart with a proposal waiting, accept and reject still work;
  - no text in logs or metrics.
- `docker compose config`, the security audit with the new container and
  the AR-15 policy, the ranges check, and the access checks of AR-09.
- On the target host, from the service container: the provider's API
  answers; a connection to another Internet address on port 443, to
  another port of the API, and to a host service is rejected.
- On the target host, with a synthetic medical document: the full cycle of
  request, proposal, reject, request, proposal and accept; after each step,
  tags other than the AI tags, custom fields, title and dates unchanged;
  the original and archive file checksums unchanged; the history entry
  present; the dashboard states correct at each step; the medical agent's
  view of the note, by the notes endpoint, the document and search, before
  and after its deletion (AR-09); the medical agent sees `<ai-read-tag-id>`
  and no other AI tag; restore returns the previous content.
- The pilot of AR-14.

## Rollback

Stop and remove the service. Restore the content of each document with
`<ai-read-tag-id>` from the AR-07 evidence, or keep it as the owner decides.
Delete any remaining proposal notes, remove the AR-15 firewall policy, the
`<ai-egress-network>` network, the AI tags, the account and its
access-check profile, and deploy the previous dashboard template and
score job. The original files were never changed.

## Closure record

Outcome: completed on 2026-12-17. The reviewed AI reading runs on the target
host: the owner asks with a tag, the reader proposes a note, and content
changes only after the owner accepts it. The pilot accepted three documents
with every number exact and rejected two, one as the control, for invented
text. AR-01 to AR-15 are met, with the deviations below.
`specs/medical-records.md` and `specs/observability.md`
describe the accepted behavior; private evidence (proposals, previous
contents, transcriptions) stays in `evidence/paperless-ai-reader/`.

### Target host validation, 2026-12-17

Deployment:

- The owner applied the `hl07-ai-egress` policy as root; `firewall-cmd`
  showed priority `-100`, target `CONTINUE`, ingress `docker`, egress `ANY`
  and the three rules. `model-init` created `<ai-reader-account>`, the seven
  AI tags and the workflow with the reader as viewer and changer, and
  granted view and change on 90 exams. The private configuration, the
  reader's token and the API key file were set; the key file is mode `600`.
- Image: 86 MB, SDK 2.22.0 pinned by hash, pip removed. Trivy: no finding in
  the Python packages; one HIGH in `sqlite-libs` of the Alpine base shared
  with the score job, unused by both.

Checks:

| Requirement | Result |
|---|---|
| AR-15 egress | From the reader network: the API answers on 443; the API on 80, another Internet address on 443, direct DNS on 53, the bridge gateway and the host LAN address are refused. Name resolution works through Docker's DNS (accepted risk). `ai-provider-ranges-check.sh` passes |
| AR-08, AR-09 `ai-reader` profile | 16/16: 90 documents of one owner, exactly the 7 AI tags, every other endpoint `403`, a write to another owner's document refused |
| AR-09 `medical-reader` profile | 12/12: the agent views the AI read tag and no other AI tag; the notes endpoint answers `403` |
| AR-09 note exposure | With a proposal waiting, the note arrived with the document to the medical agent (1 of 91). A plain search for a word only in the note did not find it; a `notes:` search, or a word also in the content, returned note fragments. The search after the note's deletion was not repeated before the test document was deleted |
| Security audit, status | 42 pass, 0 failure; the reader is healthy |
| Score and dashboards | The score job published `ai_state`; the reader published its counts and state times; the rendered dashboard holds the AI panels with the Paperless address; the stale alert loaded |

Cycle on a synthetic medical image (an invented lab report), entered through
the medical sync, which also proved that the new workflow gives the reader
view and change and the agent view without manual steps:

- request → one proposal note; every value, unit and range matched the
  image; content, original and archive checksums, title, date and custom
  fields unchanged;
- reject → note kept in evidence and deleted, content unchanged, rejected tag;
- request again → one proposal; accept → content is the origin line and the
  transcription without the proposal header, read tag set, note deleted,
  previous content in evidence, content and tag changes under
  `<ai-reader-account>` in the Paperless history (the note deletion is logged
  without a user by Paperless);
- `restore` → the local OCR content back, same hash, read tag removed.

The test document, its source file and its evidence were deleted afterwards.

Deviations and findings:

- Defect found and fixed: Paperless answers a note creation with the notes as
  they were before it, so the first proposal was not found, the check ended
  without saving, and the next check read the document again and kept the
  older of two identical notes. The reader now reads the notes again and
  takes only the new note with its exact text, records the reading before
  adding the note, and fails the document (`note_not_found`) instead of
  reading again; the test fake now answers like Paperless.
- The original file is held in memory instead of the `tmpfs`; it never
  reaches a disk.
- The backup treats the reader as optional: without its container, the
  preflight warns instead of failing.
- The API key mount refuses a missing file, after Docker created a folder in
  its place once.
- A document read and accepted before the score job's first run of it gets
  its baseline from the AI text, not from the local OCR. The pilot documents
  already have baselines.
- AR-14 pilot not run yet.

### Before the pilot (AR-14), 2026-12-17

- Data retention (SPIKE-004 question 12), from the provider console's data
  controls: retention is on, the organization default. Inputs, outputs and
  other data are kept for 30 days and may be accessed by the provider for
  safety and security purposes. Zero data retention is not enabled; it needs
  an arrangement with the provider. Inference runs with global routing, no
  region restriction; the workspace stores data in the United States.
- Backup: the owner's platform backup of the morning of 2026-12-17. Since
  then no document content changed: `model-init` added the account, tags and
  permissions, and the test document was deleted.
- Transcriptions of the five pilot documents are in private evidence, next
  to the comparison script. The medical team compares each proposal itself
  with the same script.

### Pilot (AR-14), 2026-12-17 and 2026-12-18

The medical team checked every proposal against the document and its
transcription; the owner set every tag. Results, without document text:

| Document | Local OCR: character error, exact numbers | AI proposal: character error, exact numbers | Decision |
|---|---|---|---|
| 236 | 100 % (no text), 0 of 9 | 19.0 % and 15.6 % in two readings, 9 of 9 | Rejected twice: each reading invented different source text and omitted the same result line; the second also inverted a usage notice. It marked two cut tables as unreadable |
| 237 | 29.2 %, 68 of 87 | 0.5 %, 87 of 87 | Accepted |
| 235 | 69.6 %, 0 of 76 | 0.0 %, 76 of 76 | Accepted under the AR-14 rule, which covers numbers, units, ranges and dates; one wrong letter in a word was corrected by hand after the acceptance (AR-05) |
| 272 | 66.8 %, 39 of 53 | 3.2 %, 53 of 53 | Accepted; the difference is spacing only |
| 284 | 0.0 %, 35 of 35 in the fragment | 0.0 %, 35 of 35 in the fragment | Rejected as the control; outside the fragment it also changed two numbers in blurred address text |

Findings:

- In the accepted documents every number was exact. Every invention was in
  low-resolution text around the data (sources, notices, addresses), never
  marked unreadable, and different from one reading to the next. The human
  check of the whole text is what caught it.
- Proposals copy the patient identification block, as local OCR does; the
  owner kept it during the pilot.
- 9 readings in two days, test document included; one of them was not
  counted because of the duplicate-note defect. The largest was a multi-page
  PDF; every reading cost less than one cent. The daily limit held a mistaken request on the
  wrong document until the next day.
- Paperless applies bulk tag changes in the background: a document's state
  could be missed until the next check, and within one check the pending
  limit could count fewer proposals than waited. Fixed: a state set by the
  check is kept, and pending proposals are also counted from the reader's
  own state.
- AR-09 search: with a proposal waiting, a `notes:` search returned it to the
  medical agent; after the note was deleted, the same search no longer found
  the document (measured on a new proposal for 237; the note was deleted as
  a withdrawn proposal, because its tag was removed by hand, and the
  accepted content was unchanged).
- Tags set on the wrong document three times during the pilot: a request on
  a rejected document, held by the daily limit, and two rejections on
  accepted documents. A rejection without a pending proposal never changes
  content; the owner removed the extra tags.
