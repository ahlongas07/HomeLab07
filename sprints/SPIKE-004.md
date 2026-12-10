# SPIKE-004 — AI Assistance for the Medical Archive

**Status:** Proposed — investigation only

**Classification:** Platform Capability Investigation

**Phase:** Phase 3 — Local Services And Platform Operations

**Created:** 2026-12-03 (revised 2026-12-04: medical scope only; team review
answered; built-in engine set aside. Revised 2026-12-09: candidate changed to
paperless-gpt; paperless-ai set aside. Revised 2026-12-10: LAN-only access
without the reverse proxy)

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

## Placeholders

| Placeholder | Meaning |
|---|---|
| `<analyte-1>` … `<analyte-5>` | The five analytes measured in question 7 |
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

1. **Descriptive titles**, suggested by paperless-gpt and reviewed by the
   owner.
2. **Analyte values in custom fields**, proposed by the AI and verified by the
   owner.

Correspondents and analyte tags are not suggested by paperless-gpt. They are
assigned by the SPRINT-022 match rules (MQ-07 to MQ-10), which are
deterministic, reviewed and free to run, so there is one source and one set
of tags. The Spike only measures, in preview, whether paperless-gpt would
find tags the rules miss (question 6).

Out of scope:

- **Questions over the archive.** paperless-gpt has no index or chat. The
  medical agent already answers questions from full documents through its
  view-only account.
- Quotations.
- OCR by the language model, or any change to document content or to the PDF.
  SPRINT-022 fixed OCR locally.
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
- One maintainer and frequent releases.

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
   - With every workflow set to require approval and the automatic tags never
     applied, does anything reach Paperless before the owner accepts it?
   - Confirm that content, the original PDF, the archive file and the created
     date are untouched after accepting a suggestion. Compare checksums and
     content before and after.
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
6. **Quality of titles, and tags in preview.**
   - On 10 lab reports, 3 imaging reports and 2 summaries, compare the
     proposed title with the correct one. How many would the owner accept
     unchanged?
   - On the same documents, run tag suggestions with the workflow preview,
     which writes nothing, restricted to the existing analyte tags. Count the
     tags the rules missed and the wrong ones. This informs whether the rules
     should be extended; paperless-gpt never applies tags.
7. **Analyte values.**
   - With `<lab-workflow>` filling `<value-field-1>` to `<value-field-5>`, on
     the same 10 lab reports, compare the extracted `<analyte-1>` to
     `<analyte-5>` values, with units, against the PDF.
   - Count wrong values, wrong units and missing values, per model.
   - Propose a verification method, for example a field set only by the
     owner that marks the values as verified, and how value fields stay
     within SPRINT-022 MQ-20.
8. **Cost and latency.**
   - Tokens (input, and output including thinking) and time per document, per
     model, read from the dedicated workspace through the Usage and Cost
     Analytics API or the Console's per-workspace usage view. The Admin API
     key stays with the owner and never reaches the NAS.
   - Monthly cost at the current intake.
9. **Load and logs.**
   - Peak RAM and CPU during the pilot, within the memory limit below.
   - At `LOG_LEVEL=info`, confirm the logs contain no document content, field
     values or API key.
10. **Key and retention.**
    - A dedicated API key in a dedicated workspace with a spend limit, in
      private configuration only.
    - Record the data-retention terms that apply, and whether the
      organization has zero data retention (enabled per organization by
      arrangement with Anthropic, not self-serve).
11. **Operation.**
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
    `false`. The only exception is one preview-only workflow for question 6,
    with `generate_tags` on, whose trigger tag is never applied: it is used
    only through the preview, which writes nothing;
  - the custom-field mode that never removes existing fields.
- The automatic tags (`paperless-gpt-auto`, `paperless-gpt-ocr-auto`) are
  never applied. If paperless-gpt requires a vision provider setting even
  with OCR unused, it may only be `anthropic`.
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
  - the API key is revoked.

## Deliverable and timebox

Timebox: 2 working days.

Deliverable: a findings section in this document containing:

- an answer to each question, with sanitized evidence;
- a table: isolation, prompt content, write safety, UI access, metadata
  quality, analyte values, cost, NAS load and operational effort;
- one recommendation: **adopt with constraints**, or **do not adopt**.

On adopt, also state the scope of the adoption Sprint:

- the service account's rights, reconciled by `model-init`, and its
  access-check profile;
- LAN-only access as in the pilot: the port bound to the NAS LAN address and
  `<gpt-network>` shared only with Paperless-ngx, both versioned, with
  security audit checks for them;
- the workflows and the review flow;
- whether analyte value fields are included, and the verification method;
- monitoring of cost and failures;
- image pinning and update review;
- the update to `specs/medical-records.md` naming the accepted provider.

## Findings

To be completed by the team.
