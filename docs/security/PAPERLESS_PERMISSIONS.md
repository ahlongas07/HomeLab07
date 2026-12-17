# Paperless Permission Findings

Permission behaviors of Paperless-ngx 3.3.4 that affect how users are
isolated from each other. Observed by the project owner on 2026-10-30 while
preparing [JuanchoAI access](JUANCHOAI_ACCESS.md) (Sprint 019). Re-check them
when Paperless-ngx is upgraded.

## Task visibility per user

In Paperless-ngx 3.3.4, a user that is not a superuser and holds
`view_paperlesstask` saw the tasks of **every** user in `/api/tasks/`,
including the original file names of their uploads.

Re-checked on 3.4.1 (2026-11-05, Sprint 019 closure): a user that is not
staff sees only its own tasks and unowned tasks. API uploads are owned by the
uploader; unowned tasks are system tasks (mail fetch, classifier training,
workflow checks, trash and sanity checks) without upload file names.

Consequences:

- `juanchoai` does not hold `view_paperlesstask`; its token receives `403` on
  `/api/tasks/` (ISO-04).
- No new integration may depend on `/api/tasks/`. Confirm an upload by
  reading the documents the user owns instead.
- `sync-medico` holds `view_paperlesstask` because it confirms each upload
  through the task API (Sprint 015). Since 3.4.1 it no longer sees
  JuanchoAI's tasks. Its token is used only inside `homelab07-internal` by the
  sync container, has no public route and is stored only in the private
  environment file.
- Read-only users (`SYNC_READER_USERNAMES`) do not hold it.

## Custom fields have no owner

Custom fields are global objects without owner. Every user with
`view_customfield` sees the **names** of all custom fields, for example
`Ruta origen`, `Hash origen` and `Work Item`. The **values** belong to each
document and are visible only to users who can view that document.

Consequences:

- Never put personal, health or customer data in a custom field name (Sprint
  022, MQ-20).
- `paperless-access-check.sh` fails when a visible name is not in the private
  allowlist `HomeLab07.private/env/paperless-custom-fields.allow` (one name per
  line). Creating a field therefore requires a deliberate change there.
- Custom fields are not listed by the `model-init` unowned-object warning:
  having no owner is their normal state.

## Unowned objects are visible to everyone

A document, tag, correspondent or document type without owner is visible to
every user that holds the global view permission for that model, including
`juanchoai`. `model-init` lists such objects at the end of each run (see
[Paperless Medical Sync](../../services/paperless-medical-sync/README.md#read-only-users));
assign them an owner in Paperless. `paperless-access-check.sh` fails if its
user sees one.

Documents from the consume folder or a mail rule have no uploader. The
workflow `Propietario por defecto` gives them to one user. Create or verify it,
and list objects without owner, with a temporary superuser token:

```bash
./operation/paperless-owner-init.sh <paperless-username>
```

Documents uploaded through the API or the web keep their uploader.

## An account that views every document

`ocr-score` (Sprint 023) is the only account besides superusers that can view
every document, medical ones and other owners' included. The owner accepted
that risk on 2026-12-11, limited by these contracts:

- It holds only `view_document`, belongs to no group, and is neither staff
  nor superuser. Every other endpoint and any document write answer `403`.
- `access-init` adds its view to every existing document, merged with the
  existing permissions, and creates the workflow
  `OCR score: view on every document` for new ones. A document added before
  the workflow existed, or whose permissions were reset, is not scored until
  `access-init` runs again; the `ocr-score` profile of
  `paperless-access-check.sh` compares its count with the database count.
- Its token lives only in the private environment of the scoring container,
  which has no port and no route outside the NAS. It is never reused.

## Notes travel with the document

Checked in the Paperless-ngx 3.6.1 code (Sprint 024): the `view_note` right
guards only the notes endpoint (`/api/documents/<id>/notes/`). A document
returned by the documents API carries its notes, and search results carry note
fragments, to every account that can view the document; search indexes notes.
Creating a note needs `add_note` and `change_document`, deleting one
`delete_note` and `change_document`. The AI reader therefore deletes its
proposal note after the owner's decision, and the owner accepted that the
medical agent can read a proposal until then
([Medical Agent Access](MEDICAL_AGENT_ACCESS.md)).

## An account that changes medical content

`<ai-reader-account>` (Sprint 024) views and changes the exam owner's exams,
adds and deletes notes and views only the AI tags; no group, staff or
superuser rights, reconciled by `model-init`. It changes a document's content
only after the owner accepts its unchanged proposal note, and changes tags
only by add and remove, so tags it cannot see are never removed. The
`ai-reader` profile of `paperless-access-check.sh` proves its reach. See
[Paperless AI Reader](../../services/paperless-ai-reader/README.md).

## Related

- [JuanchoAI Access](JUANCHOAI_ACCESS.md)
- [Medical Agent Access](MEDICAL_AGENT_ACCESS.md)
- [Sprint 019](../../sprints/SPRINT-019.md)
- [Sprint 022](../../sprints/SPRINT-022.md)
- [Sprint 023](../../sprints/SPRINT-023.md)
- [Sprint 024](../../sprints/SPRINT-024.md)
