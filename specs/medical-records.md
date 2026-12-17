# Medical Records Ingestion Capability

**Status:** Implemented and validated on the target host; Sprint 015 closed
on 2026-11-12; Sprint 019 user isolation validated on 2026-11-05; Sprint 022
archive quality closed on 2026-12-11; Sprint 023 OCR reading score validated
on 2026-12-16; Sprint 024 reviewed AI reading validated on the target host
on 2026-12-17, pilot pending

## Required behavior

- Archive the owner's medical exams in Paperless-ngx from an authoritative,
  read-only NAS folder that is never modified, moved or deleted.
- Upload through the Paperless-ngx REST API (version 10) from a dedicated
  container that uses only the Python standard library and a pinned `qpdf`.
- Sync at start-up, after a settled change in the source folder and daily as a
  fallback; defer files still being copied.
- Identify each exam by its NFC-normalized relative path (`Ruta origen`) and
  original hash; report modified files, duplicates, unsupported formats and
  encrypted PDFs without a working password instead of re-uploading.
- Derive date, title and category tag from the path, removing personal data
  configured privately from titles and masking it in logs.
- Keep the searchable text of born-digital exams: Paperless-ngx stores archive
  files as PDF, not PDF/A, whose conversion separated the letters of some
  reports.
- Reconcile, with `model-init`, the match rules of category tags,
  analyte-group tags and providers (correspondents) from private
  configuration; Paperless applies them to new exams. A regular expression
  must contain a word boundary, and Paperless accepts at most 256 characters
  per rule. `retag` adds missing
  categories, analyte tags and providers to archived exams and never removes
  or replaces anything. The provider is the entity that provides the exam,
  not the clinic that performed it.
- Keep summaries apart with the `Resumen` document type; they get no category
  or analyte tag.
- Review the created date of every exam after each run: an exam whose month
  or year differs from the sample or service date in its report raises an
  alert, unless the owner accepted its id.
- Assign every exam to the owner's personal user through a workflow; the
  `sync-medico` service user can create and view exams but never change them.
- Publish batch metrics used by the platform batch alerts and the Operations
  dashboard.
- Score, without AI and without writing to Paperless, how well the stored
  text of every document reads (Sprint 023, score version 3): born-digital
  PDFs by their own text layer, scans and images by density, recognizable
  words, noise and, for lab reports, structure; images are never green, and
  documents the owner lists as mostly image stay yellow. New documents are
  scored within the hour. The first score of each document is kept as its
  local OCR baseline, so a later change of text, by AI or otherwise, is
  measured against it.
- Read a poorly read medical document with the accepted AI provider only when
  the owner adds the AI request tag, with thinking off, and propose its text
  as a Paperless note; replace the content only after the owner accepts that
  unchanged note, with an origin line, keeping the previous content in
  private evidence for restore (Sprint 024). At most a configured number of
  readings per day and of proposals waiting for review. The owner checks
  every number against the PDF: on an unreadable scan, the models tested
  wrote wrong numbers without warning, and the score shows how a text reads,
  not whether it is correct. The score job publishes each document's AI
  state, and the medical agent sees the tag of an AI text checked by the
  owner.

## Boundaries

No public route, host port or listener; the container reaches Paperless only
on `homelab07-internal`. No change to the NAS operating system. Tokens, PDF
passwords, the source path, personal-data patterns and the category map stay
in private configuration. The sync holds no persistent state; the original
folder is outside Restic scope and protected by the NAS data backup, and the
platform backup only stops and restores the sync around Paperless.
Read-only consumers, such as the medical agent, are reconciled by `model-init`
to view-only rights and use an API token through the public route; their
data reaches the agent's model provider, an accepted risk. Their view rights
cover only the contract tags and the exam owner's correspondents and exams;
`model-init` never shares or reassigns objects of another owner, such as
JuanchoAI's, and warns about objects without owner (Sprint 019). No custom
field name carries health information, and `paperless-access-check.sh` fails
on a visible field outside the private allowlist or on any object without
owner (Sprint 022). The OCR score account is a medical reader with view on
every document, including other owners' documents, an owner-accepted risk:
it holds only `view_document`, is not staff, has no route outside the NAS,
and its token is readable only by the scoring job. Document text never
reaches its report, baselines, metrics or logs; Grafana shows only document
numbers (Sprint 023). The AI reader account views and changes only the exam
owner's exams, adds and deletes its own notes and views only the AI tags; it
reaches only the provider's API through the host firewall policy
`hl07-ai-egress`, has no port or route, and keeps document text only in its
proposal note until the owner's decision and in private evidence. Medical
content reaches only the accepted provider. While a proposal waits, the
medical agent can read it, because Paperless returns notes with the document
and in search: an owner-accepted risk (Sprint 024). Re-upload or versioning
of changed exams, health-application exports, any write by an agent and any
AI change of content without the owner's acceptance are not accepted
behavior.

## Operational references

- [Paperless Medical Sync service procedure](../services/paperless-medical-sync/README.md)
- [Recovery matrix](../docs/backup/RECOVERY_MATRIX.md) and
  [disaster recovery](../docs/backup/DISASTER_RECOVERY.md)
- [Alert runbook](../docs/observability/ALERTS.md#batch-operation-failed-or-stale)
  and [date review](../docs/observability/ALERTS.md#medical-exam-date-needs-review)
- [Medical agent access](../docs/security/MEDICAL_AGENT_ACCESS.md)
- [JuanchoAI access](../docs/security/JUANCHOAI_ACCESS.md) and
  [Paperless permission findings](../docs/security/PAPERLESS_PERMISSIONS.md)
- [Sprint 015 contract and closure evidence](../sprints/SPRINT-015.md)
- [Sprint 019 user isolation](../sprints/SPRINT-019.md)
- [Sprint 022 archive quality and closure evidence](../sprints/SPRINT-022.md)
- [Paperless OCR Score service procedure](../services/paperless-ocr-score/README.md)
- [Sprint 023 OCR reading score and calibration](../sprints/SPRINT-023.md)
- [Paperless AI Reader service procedure](../services/paperless-ai-reader/README.md)
  and [AI reader egress](../docs/security/HOST_HARDENING.md#ai-reader-egress-hh-r6)
- [Sprint 024 reviewed AI reading](../sprints/SPRINT-024.md) and
  [SPIKE-004 findings](../sprints/SPIKE-004.md#findings)
