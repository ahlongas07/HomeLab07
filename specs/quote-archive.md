# Quote Archive Capability

**Status:** Implemented and validated on the target host; Sprint 020 closed
on 2026-11-17; Sprint 022 quotation readers closed on 2026-12-11

## Required behavior

- Archive the final PDF of each JuanchoAI quote in Paperless-ngx as the
  `juanchoai` user from an authoritative NAS folder that the JuanchoAI API
  writes and that is never modified, moved or deleted by the platform.
- Upload through the Paperless-ngx REST API (version 10) from a dedicated
  container that uses only the Python standard library and a pinned `qpdf`.
- Sync at start-up, after a settled change in the folder, after
  `QUOTE_RETRY_SECONDS` while an upload is unconfirmed or a run failed, and
  daily as a fallback; defer files still being written.
- Enforce the contract: `<YYYY>/<uuid>__<external_id>__<YYYY-MM-DD>.pdf` with
  a canonical lowercase UUID, `external_id` in `[A-Za-z0-9-]{1,64}`, a valid
  date whose year equals the folder, and an unencrypted PDF of 20 MB or less;
  anything else is rejected and never uploaded.
- Identify each quote by the `Work Item` custom field: an existing document
  with the same SHA-256 is skipped, a different content or more than one
  document is a conflict, and an upload is confirmed by the `Work Item` search
  and `original_checksum`, never by `/api/tasks/`.
- Report a file that Paperless does not confirm after the configured attempts
  as a failure and stop retrying it; keep rejected, conflict and failure files
  unresolved until the operator acknowledges their path and SHA-256.
- Give the `cotizaciones-lectores` group view-only access to every quote, the
  `juanchoai` and `cotizacion-final` tags and the `Cotización` type, and to
  nothing else. `readers-init` reconciles the group's rights, existing quotes
  and the workflow that shares each new quote; it stops when the workflow
  drifts. The `cotizaciones-lectores` profile of
  `paperless-access-check.sh` verifies it.
- Publish metrics for the pending, unresolved, failing and heartbeat alerts;
  a failed run keeps the pending and unresolved values of the last completed
  run, and the heartbeat is kept during confirmation polling.

## Boundaries

No public route, host port or listener; the container reaches Paperless only
on `homelab07-internal` with the `juanchoai` token, which the JuanchoAI API
shares. The sync creates no Paperless object; only `readers-init`, run by the
operator with a temporary token, creates the readers workflow. The sync knows
nothing about the
JuanchoAI API; the DONE rule belongs to JuanchoAI. The folder, the token and
the acknowledgement list stay in private configuration; the folder is outside
Restic scope and protected by the NAS data backup, and the platform backup
only stops and restores the sync around Paperless. The API and the sync run
with the platform operator UID, an accepted risk while JuanchoAI is a proof of
concept. Nothing medical is reused: the medical users, workflow and fields
never apply to quotes, and `juanchoai` never sees exams.

## Operational references

- [Paperless Quote Sync service procedure](../services/paperless-quote-sync/README.md)
- [JuanchoAI access](../docs/security/JUANCHOAI_ACCESS.md) and
  [Paperless permission findings](../docs/security/PAPERLESS_PERMISSIONS.md)
- [Recovery matrix](../docs/backup/RECOVERY_MATRIX.md) and
  [disaster recovery](../docs/backup/DISASTER_RECOVERY.md)
- [Alert runbook](../docs/observability/ALERTS.md#quote-archive-sync)
- [Quotation readers procedure](../services/paperless-quote-sync/README.md#quotation-readers)
- [Sprint 020 contract and closure evidence](../sprints/SPRINT-020.md)
- [Sprint 022 quotation readers and closure evidence](../sprints/SPRINT-022.md)
