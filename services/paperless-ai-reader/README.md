# Paperless AI Reader

## Purpose

Improves the text of poorly read medical documents with the accepted AI
provider, one document at a time and only when the owner asks for it, with a
mandatory human check of every number before any content changes.

SPIKE-004 showed that every model tested writes wrong numbers without warning
on an unreadable scan, and that the score measures how a text reads, not
whether it is correct. The reader therefore only proposes; the owner accepts
or rejects each proposal against the PDF.

## Responsibilities

- Watch the AI tags of the exam owner's documents every few minutes.
- On a request, send the original file to the provider with thinking off and
  add the answer as a Paperless note formatted for review.
- On an acceptance of its own unchanged note, keep the previous content in
  private evidence and replace the content with the transcription and an
  origin line.
- On a rejection, keep the content, delete the note and leave a lasting
  rejected tag.
- Publish states, the time of each state change, readings, failures, tokens
  and an estimated cost as metrics.
- Never read a document by itself, retry a failure, or change anything but
  the content, its own notes and the AI tags.

It does not change the original file, the archive file, titles, dates, other
tags, custom fields or permissions.

## Technology

| Component | Choice |
|---|---|
| Runtime | Python 3.13 on Alpine, pinned by digest, with the shared hardening of HomeLab07 Python images (`docs/security/VULNERABILITY_MANAGEMENT.md`) |
| Provider client | The provider's official Python SDK, every package pinned by hash in `requirements.txt`; pip is removed from the image |
| Paperless client | Standard library, REST API version 10 |
| Model | `<ai-model>` in private configuration, thinking off (`disabled`, or `between_tools` for models that refuse `disabled`) |
| Metrics | Textfile files in the observability metrics folder |

## Directory Structure

```text
services/paperless-ai-reader/
├── .env.example          private environment template
├── Dockerfile
├── README.md
├── ai_reader.py          the service and its commands
├── compose.yaml
├── provider-ranges.env   ranges the provider publishes for its API (AR-15)
├── requirements.txt      SDK and dependencies, pinned by hash
└── tests/test_reader.py  synthetic tests with a fake Paperless and provider
```

Private files, outside the repository:

| Path | Content |
|---|---|
| `env/paperless-ai-reader.env` | Environment, including the Paperless token, mode `600` |
| `secrets/paperless-ai-reader/api-key` | The provider API key, mode `600`, owned by `AI_READER_UID` |
| `evidence/paperless-ai-reader/` | `state.json` and `evidence/<document>/`, files `600` in folders `700` |

## Controls

Seven Paperless tags, created by `model-init` and owned by the exam owner,
are the only controls. Suggested names, kept in private configuration:

| Key | Suggested name | Set by | Meaning |
|---|---|---|---|
| `request` | `IA: pedir lectura` | owner | Read this document |
| `proposed` | `IA: por revisar` | reader | A proposal note waits for review |
| `accept` | `IA: aceptar` | owner | Apply the proposal |
| `reject` | `IA: rechazar` | owner | Discard the proposal |
| `rejected` | `IA: rechazado` | reader | The last proposal was rejected |
| `read` | `IA: leído` | reader | The content is an AI text checked by the owner |
| `failed` | `IA: falló` | reader | The reading or the acceptance failed |

Flow:

1. The owner opens a document from **Documents to review** and adds the
   request tag.
2. Within one check, the reader adds a note that starts with
   `Propuesta de IA — sin revisar · <model> · <date>`, split by page, one
   result per line, and replaces the request tag with the proposed tag.
3. The owner compares every number, unit and date with the PDF:
   - all match: add the accept tag. The content becomes
     `Leído por IA (<model>, <date>), revisado por el dueño (<date>)`, a blank
     line and the transcription, without the proposal header; the note is
     deleted and the read tag added;
   - anything differs: correct the content by hand if needed, and add the
     reject tag. The note is deleted and the rejected tag stays.
4. To read again, remove the rejected or failed tag and add the request tag.

Rules:

- Only the exam owner's documents are read.
- At most `AI_READER_DAILY_LIMIT` readings per UTC day and
  `AI_READER_PENDING_LIMIT` proposals waiting for review; a request above
  either limit waits.
- The reader accepts only the note it created, by its stored number, and
  refuses the acceptance (`failed`, reason `note_changed` or
  `content_changed`) when that note or the content changed after the
  proposal.
- An API error, a refusal, an answer cut by the token limit, an empty answer,
  a file above `AI_READER_MAX_FILE_BYTES` or `AI_READER_MAX_PAGES`, or an
  unsupported format goes to `failed` without a note. The reason is in the log.
- The answer is read from text blocks only; a thinking block is ignored.
- Tags change only by add and remove, never by replacing a document's list.
- When the proposed tag is removed by hand, the note is deleted at the next
  check and kept in the evidence.

## Configuration

Copy `.env.example` to `HomeLab07.private/env/paperless-ai-reader.env`, mode
`600`, and set:

| Variable | Meaning |
|---|---|
| `AI_READER_STATE_ROOT`, `AI_READER_METRICS_ROOT`, `AI_READER_UID`, `AI_READER_GID`, `AI_READER_MEMORY_LIMIT` | Compose: private state folder, metrics folder, runtime user, memory |
| `AI_READER_OWNER_ID` | Paperless user ID of the exam owner |
| `AI_READER_TAGS` | Tag IDs from the `AI tag ids` line of `model-init` |
| `AI_READER_MODEL`, `AI_READER_THINKING` | Model ID and how its thinking is turned off |
| `AI_READER_API_HOST` | The provider's API host, for the ranges check only |
| `AI_READER_DAILY_LIMIT`, `AI_READER_PENDING_LIMIT` | 5 and 3 by default |
| `AI_READER_POLL_SECONDS` | Seconds between checks, 300 by default, at least 60 |
| `AI_READER_MAX_FILE_BYTES`, `AI_READER_MAX_PAGES`, `AI_READER_MAX_TOKENS` | Limits of one reading |
| `AI_READER_PRICE_INPUT_PER_MTOK`, `AI_READER_PRICE_OUTPUT_PER_MTOK` | Prices for the estimated cost |
| `PAPERLESS_AI_READER_TOKEN` | Token of `<ai-reader-account>` |

The owner types the API key on the host:

```bash
install -d -m 700 ../HomeLab07.private/secrets/paperless-ai-reader
( umask 077; read -rs -p "API key: " key; echo; printf '%s' "$key" > ../HomeLab07.private/secrets/paperless-ai-reader/api-key; unset key )
```

## Deployment

1. Account and tags. Set `SYNC_AI_READER_USERNAME` and `SYNC_AI_TAGS` in the
   medical sync environment, then run `model-init` with a temporary
   administrator token (see the
   [medical sync README](../paperless-medical-sync/README.md#ai-reader)). It
   creates or reconciles the account, the seven tags, view and change on the
   exams, and prints the tag IDs. If the workflow `Exámenes médicos` predates
   the AI reader, `model-init` stops: delete the workflow in Paperless and run
   it again.
2. Create the account's token in `/admin/` → Auth tokens and store it as
   `PAPERLESS_AI_READER_TOKEN`; set `AI_READER_TAGS` from the printed IDs, and
   `OCR_SCORE_AI_TAG_MAP` in the score job environment.
3. The owner applies the firewall policy `hl07-ai-egress` as root
   ([Host Hardening](../../docs/security/HOST_HARDENING.md#ai-reader-egress-hh-r6)).
4. Build, check and start:

   ```bash
   ./operation/compose.sh paperless-ai-reader build
   ./operation/paperless-ai-reader.sh check
   ./operation/compose.sh paperless-ai-reader up -d
   ./operation/ai-provider-ranges-check.sh
   ./operation/paperless-access-check.sh ai-reader
   ./operation/paperless-access-check.sh medical-reader
   ```

5. Recreate the score job so it publishes the AI state:
   `./operation/compose.sh paperless-ocr-score up -d --build`.

## Validation

```bash
python3 -m unittest discover -s services/paperless-ai-reader/tests
./operation/paperless-ai-reader.sh check
./operation/ai-provider-ranges-check.sh
```

On the target host, with a synthetic medical document: request, proposal,
reject, request, proposal and accept; after each step, other tags, custom
fields, title and dates unchanged; original and archive checksums unchanged;
the history entry present; the dashboard states correct; the medical agent's
view of the note by the notes endpoint, the document and search, before and
after deletion; restore returns the previous content.

## Backup

`evidence/paperless-ai-reader/` and the API key file live under the private
root, which the platform backup copies. The backup stops the reader before
Paperless and starts it afterwards, so the state is captured at rest. The
reader is an optional service: when its container does not exist, the backup
preflight warns instead of failing and the backup records no image for it.

## Restore

The previous content of every accepted document is kept for as long as the
document exists. To put it back:

```bash
./operation/paperless-ai-reader.sh restore <document-id>
```

The command keeps the current content in the evidence first and removes the
read tag. After a platform restore, see
[Disaster Recovery](../../docs/backup/DISASTER_RECOVERY.md#paperless-ai-reader).

## Security

- `<ai-reader-account>` views and changes only the exam owner's exams, adds
  and deletes notes and views only the AI tags; no group, staff or superuser
  rights (`model-init`).
- No published port and no proxy route. Outbound traffic is limited by the
  host policy `hl07-ai-egress` to TCP 443 of the provider's published ranges;
  name resolution goes through Docker's DNS on the host (accepted risk).
- Container baseline: non-root user, read-only root file system,
  `cap_drop: ALL`, `no-new-privileges`, memory and PID limits.
- Original files are held in memory only. Document text is kept only as the
  proposal note until the decision and in the private evidence.
- Logs and metrics hold document numbers, states, token counts and reasons,
  never text, titles or the key. Provider errors are logged by class and
  status only.
- In Paperless-ngx 3.6.1, notes arrive with the document and in search
  fragments for every account that views the document; the medical agent can
  read a proposal until the decision (accepted risk, see
  [Medical Agent Access](../../docs/security/MEDICAL_AGENT_ACCESS.md)).
- Spend is capped by the provider account's prepaid balance and by the
  daily limit.

## Rollback

Stop and remove the container. Restore the content of documents with the read
tag from the evidence, or keep it as the owner decides. Delete remaining
proposal notes, remove the firewall policy and the `homelab07-ai-egress`
network, the AI tags, the account and its access-check profile.

## Related Sprint

[Sprint 024 — Reviewed AI Reading for the Medical Archive](../../sprints/SPRINT-024.md).
