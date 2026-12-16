# SPIKE-004 — AI Assistance for the Medical Archive

**Status:** Completed 2026-12-16 — paperless-gpt not adopted; reviewed AI
reading moves to [SPRINT-024](SPRINT-024.md); stage 2 not run

**Classification:** Platform Capability Investigation

**Phase:** Phase 3 — Local Services And Platform Operations

**Created:** 2026-12-03 (revised 2026-12-04: medical scope only; team review
answered; built-in engine set aside. Revised 2026-12-09: candidate changed to
paperless-gpt; paperless-ai set aside. Revised 2026-12-10: LAN-only access
without the reverse proxy; OCR by Claude for poorly read documents only)

**Depends On:** Sprint 015 (medical records), Sprint 019 (user isolation),
Sprint 021 (container baseline), [SPRINT-022](SPRINT-022.md) (applied).

---

## Owner decisions recorded for this document

- **Brand names.** Under AGENTS.md, the owner approves naming Claude,
  Anthropic, paperless-ai and paperless-gpt in this document, because the
  investigation is about them. Claude, Anthropic and paperless-ai approved on
  2026-12-04; paperless-gpt approved on 2026-12-09.
- **Accepted provider.** `specs/medical-records.md` accepts that medical data
  reaches the medical agent's model provider, without naming it. For this
  Spike, Anthropic is the only provider that may receive medical content. No
  other provider receives medical text, page images or metadata. If the Spike
  leads to an adopted capability, `specs/medical-records.md` is updated to
  name the accepted provider. Decided by the owner on 2026-12-04.
- **Candidate.** The owner proposes adopting paperless-gpt. This Spike
  validates it on the target host before a Sprint adopts it. Decided by the
  owner on 2026-12-09.
- **Access.** paperless-gpt is reachable only from the LAN and talks only to
  Paperless-ngx. Caddy does not reach it. Its port is bound to the NAS LAN
  address, and it joins a dedicated network shared only with Paperless-ngx.
  Decided by the owner on 2026-12-10.
- **OCR fallback.** The main goal is better text in the medical archive, so
  that search and indexing improve. Local OCR stays the default. Claude reads
  a document only when the local OCR text falls below a measured reading
  threshold, so AI cost is limited to those documents. Decided by the owner
  on 2026-12-10.
- **Reading threshold.** A document is below the threshold when its
  [SPRINT-023](SPRINT-023.md) score is not green, except the documents with
  reason `image_only`, whose text is not what they are about. With score
  version 3, only one medical document is red and it holds no text, so the
  red cut-off alone would leave nothing to read. Decided by the owner on
  2026-12-16.
- **Two stages.** The pilot on real documents is preceded by a lab with
  synthetic documents only, so the owner sees how the tool works before any
  medical document is sent. Decided by the owner on 2026-12-12.

## Placeholders

| Placeholder | Meaning |
|---|---|
| `<analyte-1>` … `<analyte-5>` | The five analytes measured in question 9 |
| `<value-field-1>` … `<value-field-5>` | Generic custom field names for extracted values (SPRINT-022 MQ-20) |
| `<service-account>` | The Paperless account created for paperless-gpt |
| `<lab-workflow>`, `<imaging-workflow>`, `<summary-workflow>` | The paperless-gpt workflows, one per exam kind, and their trigger tags |
| `<gpt-network>` | The dedicated Docker network shared only by paperless-gpt and Paperless-ngx |
| `<gpt-port>` | The host port of the paperless-gpt UI, bound to the NAS LAN address |

Real values, prompts and the analyte-to-field mapping live in private
configuration and private evidence.

## Objective

Decide whether paperless-gpt should be adopted for the **medical archive**,
with Claude as the language model, and under which constraints.

Uses in scope, in order of value:

1. **OCR of poorly read documents.** Claude reads again only the medical
   documents whose local OCR text is below a reading threshold, and its text
   replaces the document content. The original PDF and the archive file are
   not changed.
2. **Descriptive titles**, suggested by paperless-gpt and reviewed by the
   owner.
3. **Analyte values in custom fields**, proposed by the AI and verified by the
   owner.

Correspondents and analyte tags are not suggested by paperless-gpt. They are
assigned by the SPRINT-022 match rules (MQ-07 to MQ-10), which are
deterministic, reviewed and free to run, so there is one source and one set
of tags.

Out of scope:

- **Questions over the archive.** paperless-gpt has no index or chat. The
  medical agent already answers questions from full documents through its
  view-only account.
- Quotations.
- Tag suggestions, even in preview. Analyte tags come only from the
  SPRINT-022 match rules (MQ-08).
- OCR by the language model on documents at or above the reading threshold.
  Local OCR, as fixed in SPRINT-022, stays the default.
- Any change to the original PDF or to the archive file.
- Created dates. SPRINT-022 made them deterministic; paperless-gpt never
  changes them.
- Automatic application of AI results, and any change the owner has not
  accepted.

The Spike approves nothing. Its deliverable is a go/no-go and, on go, the
scope of the adoption Sprint.

## Alternatives set aside

- **Paperless built-in AI engine** (2026-12-04). Claude could only be reached
  through Anthropic's OpenAI SDK compatibility layer, which Anthropic
  describes as intended mainly for testing and comparing models. Through it,
  effort cannot be controlled and prompt caching and PDF input are not
  supported.
- **paperless-ai** (2026-12-09). It builds a local index of medical text whose
  permissions must be proven, writes metadata and OCR text automatically by
  default, and its main extra feature, chat over the archive, duplicates the
  medical agent.

## Why paperless-gpt, and why this is still a Spike

In favour, from its documentation (v0.31.0, read on 2026-12-09):

- native Anthropic provider (`LLM_PROVIDER=anthropic`);
- no index and no stored copy of document text beyond its undo history;
- manual review is the default mode (`paperless-gpt` tag); automatic mode
  needs a separate tag;
- workflows with their own prompts, trigger tag, approval requirement and a
  list of custom fields to fill, so labs, imaging and summaries get separate
  prompts;
- runs as a non-root user by default; MIT licence.

To be proven, because the documentation does not settle it:

- **Its web UI and API have no authentication.** Anyone who reaches its port
  can trigger changes with a token that has change rights.
- **The prompts include the list of available tags and correspondents.** That
  list is whatever `<service-account>` can see.
- No Anthropic effort or thinking setting is documented, and its example
  model is older than the current Claude models.
- The rights the Paperless token needs are not documented.
- Defaults that write: `AUTO_GENERATE_*` are `true`,
  `PRESERVE_EXISTING_METADATA` is `false`, a custom-field mode replaces all
  existing fields, and OCR text is written back in some modes.
- Whether OCR works with Claude as the vision provider, and whether its text
  can be reviewed before it replaces the content.
- One maintainer and frequent releases.

## Stage 1: synthetic lab

A disposable Paperless-ngx with its own cache and database and a paperless-gpt
container run on the target host, with invented documents whose exact text is
known: a sharp lab report, the same kind of report as a poor scan, and a
photo of a medical device screen. The disposable Paperless-ngx runs the
same version as production.

- No real document, production token or production network is used.
  Paperless-ngx, its `compose.yaml` and its data are not changed.
- It answers question 5 and gives a first reading of questions 3, 7, 10 and
  11. Questions 1, 2, 6, 8, 9 and the final answers need stage 2.
- Both UIs are bound to the NAS LAN address. The settings and the container
  limits are those of "Constraints during the Spike". The API key belongs to
  a dedicated workspace with a spend limit, and the owner types it on the
  target host.
- The backup, service account and network change of the constraints apply to
  stage 2, the pilot on real documents. Stage 2 starts only with the owner's
  approval after the stage 1 findings.
- At the end of stage 1, its containers, networks and data are deleted.

## Questions to answer

1. **Isolation of `<service-account>`.**
   - Can it hold view and change only on the exam owner's medical documents,
     and view only on medical tags, correspondents, document types and the
     allowed custom fields?
   - Run `paperless-access-check.sh` with a new profile for it: it must see
     only medical objects, no quotation object and nothing without owner.
   - `model-init` replaces the rights of the medical tags, correspondents and
     document types, so it would remove those of `<service-account>`. It is
     not run during the pilot. Record which objects need a right for the
     service account, so the adoption Sprint can add it to `model-init`.
   - Record the exact rights it needs. If it needs anything global beyond
     that, it is a finding.
2. **What the prompts contain.**
   - Capture one sanitized request per prompt type (title, tags,
     correspondent, custom fields). Confirm the tag and correspondent lists
     hold only medical names. Record whether `CORRESPONDENT_PROMPT_LIMIT`
     is needed.
   - Confirm which document text is sent and how it is cut by `TOKEN_LIMIT`.
3. **Write safety.**
   - With every workflow set to require approval and `paperless-gpt-auto`
     never applied, does any title or field reach Paperless before the owner
     accepts it?
   - Confirm that content, the original PDF, the archive file and the created
     date are untouched after accepting a title or field suggestion (OCR is
     question 7). Compare checksums and content before and after.
   - Confirm that the custom-field mode used never removes fields.
   - Is every accepted change recorded in the Paperless history under
     `<service-account>`? What can the paperless-gpt undo history revert?
4. **Access to its UI and API.**
   - Confirm that `<gpt-port>` answers from a LAN device and from no other
     host address, and that it cannot be reached from the Internet (the
     router forwards only 80 and 443).
   - Confirm that `<gpt-network>` holds only paperless-gpt and Paperless-ngx,
     and that no other container reaches paperless-gpt: not by name, not on
     the Docker networks it shares with them, and not through the published
     port, which the host firewall policy against container-to-host traffic
     must block.
   - Confirm that paperless-gpt reaches Paperless-ngx and the Anthropic API,
     and nothing else on the platform.
5. **Claude models.** This is the first step of the pilot: one test call
   with each model on a single document, before any other question.
   - Does it work with `claude-haiku-5-5` and `claude-sonnet-5-5`? Both
     reject non-default `temperature`, `top_p` and `top_k`, and think by
     default. Record any request the API rejects, and whether paperless-gpt
     sends sampling parameters it cannot turn off. If it does, the pilot
     stops there and that is a finding.
   - Thinking tokens count against `max_tokens`. Confirm the limit leaves
     room for thinking and the answer; record any response cut by
     `max_tokens`.
   - Can effort be set? If not, cost is measured at the default effort
     (`medium` for Haiku 5.5, `high` for Sonnet 5.5), and that is a finding.
   - Confirm it calls the native Messages API.
6. **Which documents read poorly.**
   - The reading measure is the [SPRINT-023](SPRINT-023.md) OCR score of the
     `medical` scope, and the threshold is the one recorded in the owner
     decisions: not green, except reason `image_only`. Record the score
     version in use.
   - List the `medical` documents below the threshold from the private
     report. The owner confirms
     that the list matches the documents that read badly, and that
     born-digital PDFs are not on it.
   - A new exam is scored within the hour after consumption and appears on
     the dashboard's documents to review when it is yellow or red.
7. **OCR by Claude on those documents only.**
   - On up to 5 documents from that list, run paperless-gpt OCR with the
     vision provider `anthropic`, one document at a time, started by the
     owner.
   - Compare the local OCR text and Claude's text against the PDF: analyte
     names, values, units and dates. Count the errors of each, and any text
     Claude adds that is not in the document.
   - Compare each document's baseline and current score, and its change on
     the dashboard, beside those hand-checked errors: a higher score is not
     proof of a more correct text. An image never scores above yellow 79,
     whoever read it, so for images the improvement is measured by the
     hand-checked errors only.
   - Can the text be reviewed before it replaces the content? If not, that is
     a finding, and the content before each run is kept in private evidence.
   - Confirm that only the content changes: the original PDF, the archive
     file, the created date, tags and custom fields are untouched. Compare
     checksums and metadata before and after.
   - Confirm that Paperless search finds terms the local OCR missed, and
     record the medical sync date review result before and after.
   - Record how the local content is restored. Reprocessing runs local OCR
     again and overwrites Claude's text; record how that affects the
     SPRINT-022 reprocessing procedure.
8. **Quality of titles.**
   - On 10 lab reports, 3 imaging reports and 2 summaries, compare the
     proposed title with the correct one. How many would the owner accept
     unchanged?
9. **Analyte values.**
   - With `<lab-workflow>` filling `<value-field-1>` to `<value-field-5>`, on
     the same 10 lab reports, compare the extracted `<analyte-1>` to
     `<analyte-5>` values, with units, against the PDF.
   - Count wrong values, wrong units and missing values, per model.
   - Propose a verification method, for example a field set only by the
     owner that marks the values as verified, and how value fields stay
     within SPRINT-022 MQ-20.
10. **Cost and latency.**
   - Tokens (input, and output including thinking) and time per document, per
     model, read from the dedicated workspace through the Usage and Cost
     Analytics API or the Console's per-workspace usage view. The Admin API
     key stays with the owner and never reaches the NAS.
   - OCR tokens and cost per page, per model.
   - Monthly cost at the current intake, with OCR counted only for the share
     of new exams below the threshold.
11. **Load and logs.**
   - Peak RAM and CPU during the pilot, within the memory limit below.
   - At `LOG_LEVEL=info`, confirm the logs contain no document content, field
     values or API key.
12. **Key and retention.**
    - A dedicated API key in a dedicated workspace with a spend limit, in
      private configuration only.
    - Record the data-retention terms that apply, and whether the
      organization has zero data retention (enabled per organization by
      arrangement with Anthropic, not self-serve).
13. **Operation.**
    - Confirm that version tags exist for the image and pin it by digest.
      Record the release cadence and how updates would be reviewed.
    - What its volumes hold (`prompts`, `config`, `db`), which of it is
      medical data, and how it is protected and backed up.
    - Whether it meets the Sprint 021 baseline (see Constraints).

## Constraints during the Spike

- Medical documents only. Quotations stay excluded by the rights of
  `<service-account>`.
- `model-init` is not run during the pilot.
- Settings fixed before the pilot:
  - `LLM_PROVIDER=anthropic`, with the model under test;
  - `AUTO_GENERATE_CREATED_DATE=false`, `PRESERVE_EXISTING_METADATA=true`,
    `CREATE_NEW_TAGS=false`;
  - `PDF_UPLOAD=false`, `PDF_REPLACE=false`;
  - `LOG_LEVEL=info`, and `TOKEN_LIMIT` set;
  - every workflow with `require_approval` on and OCR off, and with
    `generate_tags`, `generate_correspondents`, `generate_document_types`
    and `generate_created_date` off; `AUTO_GENERATE_TAGS`,
    `AUTO_GENERATE_CORRESPONDENTS` and `AUTO_GENERATE_DOCUMENT_TYPE` set to
    `false`;
  - the custom-field mode that never removes existing fields.
- `paperless-gpt-auto` is never applied. OCR runs only on documents from the
  question 6 list, at most 5, one at a time, started by the owner: from the
  UI, or by applying `paperless-gpt-ocr-auto` to that document only. The
  vision provider may only be `anthropic`.
- The container meets the Sprint 021 baseline: a pinned image by digest,
  `cap_drop: ALL`, `no-new-privileges`, its default non-root user, a
  read-only root file system with writable volumes or `tmpfs` where it
  allows it, `pids_limit`, and `mem_limit` fixed at **512 MB** before it
  starts. If that is not enough, the Spike records the measured need; it
  does not raise the limit silently.
- Network:
  - the UI port is published only on the NAS LAN address, as `<gpt-port>`,
    never on every interface; it serves plain HTTP inside the LAN;
  - the container joins only `<gpt-network>`, a dedicated network shared
    with Paperless-ngx and no other container. It is not internal, because
    paperless-gpt must reach the Anthropic API;
  - Paperless-ngx joins `<gpt-network>` through a change to its
    `compose.yaml`, versioned in the repository for the pilot and reverted
    when it ends;
  - no reverse proxy site and no public route; Caddy does not reach it.
- **Accepted risk (owner, 2026-12-09):** during the pilot the UI is open to
  every device on the LAN, without authentication, and can accept changes
  to medical metadata with the rights of `<service-account>`. The owner
  considers LAN-only access sufficient for now. Authentication in front of
  the UI is out of scope for this Spike and for the adoption Sprint, unless
  the owner decides otherwise later.
- The pilot's Compose definition, prompts, workflows and configuration are
  disposable and stay in private configuration, not in the repository, except
  the Paperless-ngx network change above. The security audit therefore does
  not check the pilot container; the `docker inspect` output, showing the
  LAN-only port binding and the baseline, is recorded in private evidence.
- Before the pilot, the owner runs the platform backup as root and confirms
  to the team that it completed. The pilot does not start without that
  confirmation.
- The API key never appears in Git, logs or chat.
- At the end, unless the owner decides otherwise in the findings review:
  - the container is stopped and its volumes are deleted;
  - the Paperless-ngx network change is reverted, Paperless-ngx is recreated
    and `<gpt-network>` is deleted;
  - `<service-account>` and its token are deleted;
  - the workflow trigger tags are removed from documents and deleted;
  - `<value-field-1>` to `<value-field-5>` are deleted and removed from the
    MQ-21 allowlist;
  - the API key is revoked;
  - the content of documents read by Claude is kept or restored, as the
    owner decides in the findings review.

## Deliverable and timebox

Timebox: 2 working days.

Deliverable: a findings section in this document containing:

- an answer to each question, with sanitized evidence;
- a table: isolation, prompt content, write safety, UI access, reading
  measure, OCR quality, metadata quality, analyte values, cost, NAS load and operational effort;
- one recommendation: **adopt with constraints**, or **do not adopt**.

On adopt, also state the scope of the adoption Sprint:

- the service account's rights, reconciled by `model-init`, and its
  access-check profile;
- LAN-only access as in the pilot: the port bound to the NAS LAN address and
  `<gpt-network>` shared only with Paperless-ngx, both versioned, with
  security audit checks for them;
- the reading measure, how documents below the threshold are marked, and
  the OCR review flow;
- the workflows and the review flow;
- whether analyte value fields are included, and the verification method;
- monitoring of cost and failures;
- image pinning and update review;
- the update to `specs/medical-records.md` naming the accepted provider.

## Findings

### Stage 1: synthetic lab, 2026-12-16

The lab ran on the target host with paperless-gpt v0.31.0 pinned by digest
and a disposable Paperless-ngx 3.6.1, holding three invented documents: a
sharp lab report, the same report as a poor scan, and a photo of a medical
device screen. The API key was a dedicated key on an account with a prepaid
balance of 5 USD and auto-reload off, so spend could not exceed the balance;
the Console offered no separate workspace, which is a deviation from the
dedicated workspace of the constraints. No real document, production token
or production network was used. The lab's containers, networks, volumes,
data and images, including the copy of the key on the target host, were
deleted at the end of the day. The owner keeps the key active for now; it
is held only in the Console.

Local OCR baseline: the sharp report gave every value, 10 of 10; the poor
scan and the screen photo gave no text.

| Question | Finding |
|---|---|
| 5. Claude models | The API accepted every request from both models; paperless-gpt sends no sampling parameter the API rejects. But paperless-gpt v0.31.0 **loses the answer whenever the model thinks**: the job completes with empty text while the output tokens are billed. Claude Haiku 5.5 thinks on every page, so every page came back empty. Claude Sonnet 5.5 returned the sharp report (10 of 10) and the screen (2 of 2) without thinking, and an empty page on the poor scan, where it thought. paperless-gpt has no setting for thinking or effort. Upstream, a pull request that reads the text block instead of the thinking block (#1220) and an issue on empty OCR answers stored as complete text (#1251) are open; no release fixes it. |
| 7. OCR and write safety | OCR started through the paperless-gpt API kept its text in paperless-gpt: the Paperless content was unchanged, by checksum, after the job. Pages are rendered at 600 DPI before they are sent. |
| 7. Direct API calls | To separate the model from the tool, a disposable script outside the repository sent the same three files straight to the Messages API, the PDF as a document block, with thinking off for Haiku 5.5 (`disabled`) and Sonnet 5.5 (`between_tools`), and with Claude Fable 5.2, which always thinks. Every call returned text. Sharp report and screen: every value correct with the three models. Poor scan: Haiku 5.5 and Sonnet 5.5 6 of 10 values, Fable 5.2 7 of 10. **Every missed value was a wrong digit written as a plausible number**, never marked unreadable, although the prompt asked for it; the three models shared most of the same wrong values, and Haiku 5.5 also changed one reference range. Neither a larger model nor thinking prevented confident wrong numbers on an unreadable scan. |
| 7. Score | A wrong number in a clean table reads well. The SPRINT-023 score measures how text reads, not whether it is correct, so it cannot show whether AI text is right; only the hand check of question 7 can. |
| 10. Cost and latency | Through paperless-gpt: about 4,800 to 5,300 input tokens per page and 7 to 15 s per page. Direct calls: about 1,700 input and 400 output tokens per page, 1 to 3 s for Haiku 5.5 and Sonnet 5.5 and up to 15 s for Fable 5.2 on the poor scan. All stage 1 calls together cost cents; the exact figure is in the Console. |
| 11. Load and logs | Memory of paperless-gpt reached 499 MiB of the 512 MiB limit on a single page. At `LOG_LEVEL=info`, the logs hold the full text of each OCR answer and the thinking signature; the API key does not appear. With real documents, the logs would hold medical text. |
| 13. Operation | Version tags exist and the image is pinned by digest. The container met the baseline: non-root user, read-only root file system, `cap_drop: ALL`, `no-new-privileges`, 512 MB and a PID limit, and its UI port bound to the NAS LAN address only. |

Stage 1 verdict: **paperless-gpt v0.31.0 cannot be used for OCR with the
current Claude models**, because it loses the answer whenever the model
thinks and writes document text into its logs. Claude reads sharp documents
and screens correctly; on an unreadable scan every model tested writes wrong
numbers without warning, so AI text on medical values needs a human check of
each number before it replaces content.

Questions 1, 2, 6, 8, 9 and 12 were not answered by stage 1, and questions 3
and 4 only in the parts recorded above.

### Verdict, 2026-12-16

The owner closed the Spike after stage 1:

- **Do not adopt paperless-gpt.** Stage 2 does not run, and the pilot
  constraints of this document (service account, network change of
  Paperless-ngx, workflows, value fields) are not applied.
- **Adopt with constraints, through an own service.** OCR of poorly read
  medical documents is built as a small platform service with a mandatory
  human check of every number, in [SPRINT-024](SPRINT-024.md). Questions 1,
  3, 4, 6, 7, 10, 11 and 13 are answered there for that service, and
  question 12, data retention, is recorded there before its pilot.
- **Out of scope.** Titles (question 8), analyte values (question 9) and
  prompt content for metadata (question 2) are not pursued.
- **API key.** The key created for stage 1 is not revoked: the owner keeps
  it for SPRINT-024, which records that decision.
