# SPIKE-004 — AI Assistance for the Medical Archive

**Status:** Proposed — investigation only

**Classification:** Platform Capability Investigation

**Phase:** Phase 3 — Local Services And Platform Operations

**Created:** 2026-12-03 (revised 2026-12-04: medical scope only; team review
answered; built-in engine set aside)

**Depends On:** Sprint 015 (medical records), Sprint 019 (user isolation),
Sprint 021 (container baseline), [SPRINT-022](SPRINT-022.md) MQ-01 to MQ-04.

---

## Owner decisions recorded for this document

- **Brand names.** Under AGENTS.md, the owner approves naming Claude,
  Anthropic and paperless-ai in this document, because the investigation is
  about them. Approved by the owner on 2026-12-04.
- **Accepted provider.** `specs/medical-records.md` accepts that medical data
  reaches the medical agent's model provider, without naming it. For this
  Spike, Anthropic is the only provider that may receive medical content. No
  other provider receives medical text, metadata or embeddings input. If the
  Spike leads to an adopted capability, `specs/medical-records.md` is updated to
  name the accepted provider. Decided by the owner on 2026-12-04.

Both decisions were recorded on 2026-12-04.

## Placeholders

| Placeholder | Meaning |
|---|---|
| `<analyte-1>` … `<analyte-5>` | The five analytes measured in question 6 |
| `<analyte-question-1>` … `<analyte-question-3>` | The real questions used in question 7 |
| `<medical-reader-account>` | The view-only account used by the medical agent |
| `<service-account>` | The Paperless account created for paperless-ai |
| `<value-field-1>` … `<value-field-5>` | Generic custom field names for extracted values (SPRINT-022 MQ-20) |

Real values live in private evidence.

## Objective

Decide whether AI assistance should be added to the **medical archive**, under
which constraints, with Claude as the language model.

Candidate uses, in order of value:

1. **Metadata suggestions**, reviewed by the owner: descriptive titles, sample
   dates, laboratory (correspondent) and analyte tags.
2. **Analyte values in custom fields**, proposed by the AI and verified by the
   owner.
3. **Questions over the archive** with cited sources.

The Spike approves nothing. Out of scope:

- quotations;
- automatic application of AI results;
- remote OCR;
- any metadata change the owner has not accepted during the pilot.

## Alternatives

### Set aside before the pilot: the Paperless built-in AI engine

Paperless supports OpenAI and Ollama backends. Claude could only be reached
through Anthropic's OpenAI SDK compatibility layer. Anthropic's documentation
(read on 2026-12-04) describes that layer as intended mainly to test and
compare models, not as a production solution for most uses, and recommends
the native API. Through that layer:

- adaptive thinking is rejected and `reasoning_effort` is ignored, while the
  current Haiku and Sonnet models think adaptively by default, so effort and
  cost cannot be controlled;
- prompt caching is not supported;
- PDF input is not supported;
- zero data retention eligibility is not documented.

The built-in engine is therefore not piloted. The findings record this
reason. It is reconsidered only if Paperless adds a native Anthropic backend.

### Piloted: `paperless-ai`

A separate container with native Claude support, local embeddings, custom-field
extraction, manual review, local OCR and its own MCP server.

The Spike decides between **paperless-ai with constraints** and **neither**.

## Why this is a Spike

- **paperless-ai is a whole application.** It brings its own users,
  permissions, index, OCR, mail intake and MCP server. It needs a Paperless
  account with **change** rights. By default it writes metadata automatically
  and writes OCR text back into Paperless. Its author describes it as a hobby
  project, largely written with AI tools, released almost daily.
- **It builds an index of medical text.** Whether that index, or the prompts
  sent to Claude, can reveal anything to someone who cannot see it in
  Paperless must be proven, not assumed.
- **Analyte values are clinical data.** A wrong value in a structured field
  looks more trustworthy than the PDF. The verification method matters as much
  as the extraction.

## Current baseline

- Paperless-ngx 3.4.1 on a CPU-only NAS with 7.6 GB of RAM, running non-root
  with a 2 GB memory limit since Sprint 021. SPRINT-022 fixes OCR fidelity,
  dates, correspondents, analyte tags and the `Resumen` type.
- The medical agent already reads the exams through
  `<medical-reader-account>`, a view-only account.
- `juanchoai` and `cotizaciones-lectores` must never see medical objects
  (Sprint 019, SPRINT-022 MQ-16).

## Questions to answer

1. **Setup and isolation.**
   - Can `<service-account>` hold **change** rights only on medical documents,
     with no access to quotation objects?
   - Does it process nothing else? Does `EXCLUDE_TAGS=cotizacion-final` hold
     even when a webhook sends a quotation?
2. **Write safety.**
   - With `DISABLE_AUTOMATIC_PROCESSING` and manual review, is every write held
     until the owner accepts it?
   - With `OCR_WRITE_BACK` off, does the content in Paperless stay untouched?
     This is required by SPRINT-022 MQ-01 and MQ-03.
   - Is every change recorded in the Paperless history, and can it be undone?
3. **Permissions of the index and questions** (blocking).
   - Who can query it? Does it apply Paperless permissions, or its own?
   - Can access be limited to the owner through Keycloak SSO or the internal
     network only?
   - Does any prompt include names of tags, correspondents or types outside
     the medical scope?
4. **Data stored and sent.**
   - What leaves the NAS per request? Record a sanitized example.
   - Does paperless-ai call the native Messages API? Confirm it does not use
     the OpenAI compatibility layer.
   - What medical text stays in its index, where, and how is it protected? Its
     data volume is outside the platform backup during the pilot and is
     deleted at the end.
5. **Quality of metadata.** On 10 lab reports, 3 imaging reports and 2
   summaries, after SPRINT-022's OCR fix, compare the proposed title, date,
   correspondent and tags with the correct ones. How many would the owner
   accept unchanged?
6. **Analyte values.**
   - On the same 10 lab reports, compare the extracted `<analyte-1>` to
     `<analyte-5>` values, with units, against the PDF.
   - Count wrong values, wrong units and missing values.
   - Propose a verification method, for example a `Valores verificados` field
     set only by the owner.
   - If paperless-ai needs custom fields to hold the values, they use the
     generic names `<value-field-1>` to `<value-field-5>`, mapped to the
     analytes in private evidence, so they respect SPRINT-022 MQ-20. They are
     added to the MQ-21 allowlist for the pilot only.
7. **Questions over the archive.** Only if question 3 passes. For
   `<analyte-question-1>` to `<analyte-question-3>`, check that each answer
   cites the right documents and contains no invented values.
8. **Embeddings and NAS load.**
   - Which embedding model does paperless-ai use, and does it run fully on
     the NAS? Any configuration that sends text to an external embeddings
     service (OpenAI, Voyage AI or another) is not allowed. Anthropic offers
     no embedding model.
   - Peak RAM and CPU while indexing the medical archive and during OCR,
     within the fixed memory limit below.
   - Free host memory before and during the pilot, with Paperless and the
     other services running.
9. **Cost and latency.**
   - Models: `claude-haiku-5-5` and `claude-sonnet-5-5`. Both think by
     default and thinking tokens are billed. Measure each at its default
     effort (`medium` for Haiku 5.5, `high` for Sonnet 5.5) and at `low`.
     Record whether paperless-ai lets the effort be set; if it does not, only
     the default is measured and that is a finding.
   - Read usage from the dedicated workspace through the Usage and Cost
     Analytics API, or the Console's per-workspace usage view, not the legacy
     usage report. The Admin API key used for this stays with the owner and
     never reaches the NAS.
   - Tokens (input, output including thinking) and time per document, and
     monthly cost at the current intake.
10. **Key, account and retention.**
    - A dedicated API key in a dedicated workspace with a spend limit, in
      private configuration only.
    - Record the data-retention terms that apply to the workspace.
    - Zero data retention: Anthropic enables it per organization by
      arrangement with its sales team; it is not self-serve. The Messages API
      is eligible, Batches and Files are not. Record whether the organization
      has it. Covered Models that require 30-day retention are not used.
11. **Operation.**
    - Image size, update cadence, how to pin a version, backup and restore.
    - Whether it can meet the Sprint 021 baseline (see Constraints). A
      requirement it cannot meet is a finding against adoption.

## Constraints during the Spike

- Medical documents only. Quotations stay excluded by both rights and
  configuration.
- No automatic writes. Every proposed change is reviewed by the owner and
  recorded.
- paperless-ai runs with:
  - a pinned image version, by digest;
  - the Sprint 021 baseline: `cap_drop: ALL`, `no-new-privileges`, a
    non-root user where the image allows it, a read-only root file system
    with `tmpfs` where it allows it, `pids_limit`, and `mem_limit` fixed at
    **1.5 GB** before it starts, `tmpfs` included;
  - no published port and no public route, reachable only on the internal
    network;
  - access for the owner only;
  - `OCR_WRITE_BACK` off;
  - mail intake, WebDAV, the built-in archive and its MCP server disabled.
- The pilot's Compose definition is disposable and stays in private
  configuration, not in the repository, so the security audit is unaffected.
  Its `docker inspect` output is recorded in the private evidence to show the
  baseline. Only a follow-up Sprint adds a `compose.yaml` to the repository.
- Questions over the archive stay disabled until question 3 is answered.
- Before the pilot, run a platform backup and confirm it completed.
- The API key never appears in Git, logs or chat.
- At the end, paperless-ai is stopped, its data volume is deleted, the
  `<service-account>` and its token are deleted, the `<value-field-1>` to
  `<value-field-5>` custom fields are deleted and removed from the MQ-21
  allowlist, and the API key is revoked, unless the owner decides otherwise
  in the findings review.

## Deliverable and timebox

Timebox: 2 working days, after SPRINT-022 MQ-01 to MQ-04 are complete.

Deliverable: a findings section in this document containing:

- an answer to each question, with sanitized evidence;
- the reason the built-in engine was set aside;
- a table: isolation, write safety, metadata quality, analyte values, cost,
  NAS load and operational effort;
- one recommendation: **paperless-ai with constraints** or **neither**.

If paperless-ai is adopted, also state the scope of the follow-up Sprint:

- rights and isolation;
- the review flow;
- whether analyte value fields and questions over the archive are included;
- the verification method for values;
- monitoring of cost and failures;
- the update to `specs/medical-records.md` naming the accepted provider.

## Findings

To be completed by the team.
