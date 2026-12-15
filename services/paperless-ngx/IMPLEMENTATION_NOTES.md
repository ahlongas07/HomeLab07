# Paperless-ngx Implementation Notes

Record target-host evidence here during Sprint 006. Do not record real domains,
paths, credentials, document contents or personal data.

## Required Evidence

- Image digest for `ghcr.io/paperless-ngx/paperless-ngx:2.20.15`.
- MariaDB migration and Unicode/collation validation.
- Valkey connection, command compatibility and memory use.
- NAS ownership and polling behavior.
- PDF and image OCR using synthetic documents.
- HTTPS publication and absence of host port mappings.
- Container recreation and disposable export/import recovery.

## Registry Verification

The tag was verified in GHCR on 2026-07-22. Published Linux manifests:

- amd64: `sha256:835974fc3368fc6714aa38542db7a1f0f542d03244e39b981e519aefc100f355`
- arm64: `sha256:123a6ada7dd63981d229780463431e2d5976bf96b75bafd8b0e8d21ab76219c3`

Confirm the NAS architecture and record the runtime image identity before
deployment; do not substitute one platform digest for another.

## Paperless-ngx 3 Upgrade

`ghcr.io/paperless-ngx/paperless-ngx:3.3.3` was verified in GHCR on
2026-10-19. The Compose definition pins the multi-architecture index digest:

- index: `sha256:dba0242c1df1843643df4eb50ce5639f3a7900f414879088fd5bed8eaf2d456d`
- amd64: `sha256:4097c7925229c1fd6c2a5230d50ba0e056fb9dde076a08654f5c19ae88dff7db`
- arm64: `sha256:bf51fc62a57abc327dd8408ac487f2509507ab8d78841424ca62dd3f50019c54`

Upgrade decisions reviewed against the upstream v3 migration guide:

- The consumer polling setting is renamed to
  `PAPERLESS_CONSUMER_POLLING_INTERVAL`; NAS storage still requires polling.
- Archive generation stays `always` to keep the original-plus-archive contract.
- Duplicate rejection stays enabled through
  `PAPERLESS_CONSUMER_DELETE_DUPLICATES`.
- Login rate limiting trusts one `X-Forwarded-For` hop. django-allauth rejects
  a count above the hops present, so the safe baseline counts only Nginx Proxy
  Manager.
- Document encryption, consume scripts, barcode scanner selection, advanced
  database options and the removed OCR modes are not used; no action needed.

Target evidence to record: x86-64-v2 CPU check, pre-upgrade recovery point,
runtime image identity, clean startup logs, search index rebuild, OIDC and
local login, duplicate rejection and archive creation.

Target validation of the 3.3.3 upgrade, including the Valkey failure/retry
gate, was confirmed complete by the project owner on 2026-10-20. Detailed
evidence remains in the private evidence location.

## Security Update 3.3.3 → 3.3.4

Reviewed and approved on 2026-10-23 as a version update only.

| | Current | Target |
|---|---|---|
| Tag | `3.3.3` | `3.3.4` (upstream release 2026-10-22) |
| Index digest | `sha256:dba0242c1df1843643df4eb50ce5639f3a7900f414879088fd5bed8eaf2d456d` | `sha256:9bc6e8248891bcfa6f52fffe8b81e4ea8cae75790c3ec1b9906961a7ba55c969` |
| amd64 manifest | `sha256:4097c7925229c1fd6c2a5230d50ba0e056fb9dde076a08654f5c19ae88dff7db` | `sha256:b3f480cc5a8beb3ad45cb484b7c606f93240ae58fbfaf4f609be1cfa248267e8` |
| arm64 manifest | `sha256:bf51fc62a57abc327dd8408ac487f2509507ab8d78841424ca62dd3f50019c54` | `sha256:d04b5709f31ea22003a39b24ca51bbc3cec7d3410d215bf6cbe3a2863191bf4b` |

Digests were read from GHCR on 2026-10-23.

Upstream security maintenance release: certifi 2026.10.19 for the emSign CA
incident (GHSA-6q48-6c7w-9gw2), Pillow 13.0.0 (CVE-2026-112393,
CVE-2026-112403, CVE-2026-112900), aiohttp 3.14.4 and yarl 1.25.1. No
database migrations and no setting changes; `PAPERLESS_SCRATCH_DIR` is only
newly documented with its existing default.

Pillow moves to a new major version. Upstream ships and tests it; validate
image and PDF ingestion, OCR and thumbnails after the update.

Candidate scan with the pinned scanner and policy: critical findings with an
available fix drop from 4 to 0. Detailed results stay in the private review.

Rollback restores the pre-upgrade recovery point; see the README Upgrade
section.

Target result (2026-10-23, upgrade at 03:06 UTC, about one minute of
downtime). Detailed evidence remains in the private evidence location.

- [x] Pre-upgrade recovery point: platform backup run by the project owner
      immediately before the upgrade. The restore test was skipped by owner
      decision.
- [x] Paperless-ngx runs `3.3.4@sha256:9bc6e824…` healthy without restarts;
      the log reports v3.3.4 with no errors or deprecated settings.
- [x] Pillow 13.0.0, certifi 2026.10.19 and aiohttp 3.14.4 in the runtime;
      no pending migrations; `manage.py check` reports no issues.
- [x] Celery worker and beat connected to Valkey.
- [x] Through the proxy network: the UI redirects to login, the login page
      and Keycloak login entry return `200`, the API returns `401` without a
      session.
- [x] Pillow decoded and re-encoded stored thumbnails; OCRmyPDF and Tesseract
      respond.
- [x] Medical sync healthy without restarts.
- [ ] Owner functional checks: local and Keycloak login, ingestion of a
      synthetic image and PDF with OCR and thumbnail.

## Security Update 3.3.4 → 3.4.1

Reviewed and approved on 2026-11-03 as a version update only.

| | Current | Target |
|---|---|---|
| Tag | `3.3.4` | `3.4.1` (upstream release 2026-10-31) |
| Index digest | `sha256:9bc6e8248891bcfa6f52fffe8b81e4ea8cae75790c3ec1b9906961a7ba55c969` | `sha256:1a08d8dfc2b51a08de09652dd86ad4d0c611c362382f944533ad38b73125fbc4` |
| amd64 manifest | `sha256:b3f480cc5a8beb3ad45cb484b7c606f93240ae58fbfaf4f609be1cfa248267e8` | `sha256:fd6d363d8fd783781775663f4acf9195bc000dfb9f569fddd9cbdd8d656e5605` |
| arm64 manifest | `sha256:d04b5709f31ea22003a39b24ca51bbc3cec7d3410d215bf6cbe3a2863191bf4b` | `sha256:23d2154b13009c02196dffda7fa9d84b331935e9c5f9ca8ae8ac3d019b0f83b5` |

Digests were read from GHCR on 2026-11-03.

3.4.0 bumps brotli, djangorestframework, filelock, msgpack, setuptools,
django-allauth 65.20, oauthlib 4.0 and frontend dependencies for security
fixes, and drops ImageMagick from the image (thumbnails now use poppler
utils). 3.4.1 contains only UI fixes and lazy imports. No database
migrations: the latest migration of `documents`, `paperless` and
`paperless_mail` is unchanged. No setting is required or removed.

3.4.0 refactors how object permissions are granted and queried. The Sprint
019 isolation of the medical read-only users and the
[permission findings](../../docs/security/PAPERLESS_PERMISSIONS.md) were
recorded on 3.3.4; validate them on 3.4.1. The new option to skip local 2FA
for trusted OIDC AMR is not enabled.

Rollback restores the pre-upgrade recovery point; see the README Upgrade
section.

Target result (2026-11-03, upgrade at 15:17 UTC). Detailed evidence remains
in the private evidence location.

- [x] Pre-upgrade recovery point: platform backup run by the project owner
      immediately before the upgrade.
- [x] Paperless-ngx runs `3.4.1@sha256:1a08d8df…` healthy without restarts;
      the log reports v3.4.1 with no errors or deprecated settings.
- [x] djangorestframework 3.18.3, django-allauth 65.20.1, oauthlib 4.0.0 and
      Pillow 13.0.0 in the runtime; ImageMagick absent, `pdftoppm` present.
- [x] No pending migrations; `manage.py check` reports no issues.
- [x] Celery worker and beat connected to Valkey; the worker answers ping
      and beat dispatches scheduled tasks.
- [x] Through the proxy network: the UI redirects to login, the login page
      and Keycloak login entry return `200`, the API returns `401` without a
      session.
- [x] OCRmyPDF 17.12.1 and Tesseract 5.5.0 respond.
- [x] Thumbnails are generated for a synthetic image and PDF.
- [x] Medical sync healthy without restarts; its full run after the upgrade
      passed the API version check and finished with no failures.
- [x] `operation/paperless-access-check.sh` passes ISO-02 to ISO-06 (confirmed by the project owner).
- [x] Owner functional checks confirmed by the project owner: local and Keycloak login.

## Security Update 3.4.1 → 3.6.0 (2026-12-11)

Reviewed on 2026-12-11 after the image review of that day.

| | Current | Target |
|---|---|---|
| Tag | `3.4.1` | `3.6.0` (upstream release 2026-12-11) |
| Index digest | `sha256:1a08d8dfc2b51a08de09652dd86ad4d0c611c362382f944533ad38b73125fbc4` | `sha256:1b19c2776eac9188d3ce2dde9795ef97260c190ba8ad5abf77a3f8a74e2125d0` |
| amd64 manifest | `sha256:fd6d363d8fd783781775663f4acf9195bc000dfb9f569fddd9cbdd8d656e5605` | `sha256:a83fac5ba504bcb8500279acc8de635fbc18cdbad9b8401084abb7cfe55bfacf` |
| Debian | 13.7 | 13.8 |

With the pinned scanner and the vulnerability database of 2026-12-11,
fixable findings move from 13 critical and 391 high to 4 critical and 191
high: the MariaDB and PostgreSQL clients, `nltk` and Kerberos are fixed; the
remaining critical findings are in the bundled FFmpeg libraries. 3.4.2 and
3.5.1 do not remove them.

Changes that affect the platform:

- **Allowed hosts (3.5.0).** With `PAPERLESS_URL` set, Paperless accepts only
  that host and loopback names; 3.4.1 accepted any host. The syncs and the
  JuanchoAI API use `homelab07-paperless-ngx` and received `400` until
  `PAPERLESS_ALLOWED_HOSTS` listed it.
- **Asynchronous bulk operations (3.5.0).** `bulk_edit` and
  `bulk_edit_objects` return a task and apply in about a second. The Sprint
  022 tools still converge: a second run changes nothing.
- **Database migrations.** Four `documents` migrations, among them the tag
  tree fields and OCR templates. The migrations cannot be undone in place:
  rollback restores the pre-upgrade recovery point and the previous commit.
  The host setting is reverted with the image, because 3.4.1 does not add
  loopback names to an explicit host list and its health check would fail.
- The `reprocess` method of `bulk_edit` is deprecated on API version 10 in
  favor of `/api/documents/reprocess/`; it still works.

Rehearsed on 2026-12-11 on the target host, in a network without Internet
access, with a dump of the Paperless database in a disposable MariaDB of the
production image, a copy of the data and media folders and a disposable
Valkey. Paperless ran with the production URL, time zone and OCR settings and
answered as `homelab07-paperless-ngx`. Everything was deleted afterwards.

- [x] The four migrations applied without errors in about 45 seconds; no
      migration is pending.
- [x] Medical sync: 89 exams recognized, none uploaded, no failure. Quote
      sync: every quote skipped, no failure.
- [x] `model-init`, `readers-init` and `paperless-owner-init.sh` only verify;
      `retag-preview` has nothing to add. After a tag was removed through
      the API, `retag` added it again and a second preview had nothing to
      add.
- [x] `paperless-access-check.sh` passes for `juanchoai` (11/11),
      `medical-reader` (9/9) and `cotizaciones-lectores` (9/9).
- [x] Reprocessing a born-digital report keeps all of its words
      (`PAPERLESS_OCR_OUTPUT_TYPE=pdf`).
- [x] A file in the consume folder gets the default owner and the category
      and analyte tags from the content rules.
- [x] Peak memory 878 MiB of 2 GiB.

Deployed on the target host on 2026-12-11 with
`./operation/compose.sh paperless-ngx up -d`, after the platform backup of
that day and a database dump taken just before the deployment; no document
changed between the backup and the deployment.

- [x] The container is healthy on the pinned 3.6.0 digest; no migration is
      pending.
- [x] `homelab07-paperless-ngx` answers `200` from the sync network; an
      unlisted host gets `400`.
- [x] After a restart of both syncs: medical sync 89 skipped, quote sync 4
      skipped, no failure.
- [x] Through the public route, the login page and the frontend answer `200`
      and the API redirects to login without a session.
- [x] `paperless-access-check.sh` passes for `juanchoai` (11/11),
      `medical-reader` (9/9) and `cotizaciones-lectores` (9/9).
- [x] `status.sh` passes; `security-audit.sh` reports no failure.
- The Sprint 022 tools (`model-init`, `readers-init`, `retag-preview`) were
  exercised in the rehearsal only.

## Security Update 3.6.0 → 3.6.1 (2026-12-15)

Reviewed on 2026-12-15 after the image review of that day.

| | Current | Target |
|---|---|---|
| Tag | `3.6.0` | `3.6.1` (upstream release 2026-12-15) |
| Index digest | `sha256:1b19c2776eac9188d3ce2dde9795ef97260c190ba8ad5abf77a3f8a74e2125d0` | `sha256:8e9c6b70613bedf4c5c9cfaf651a75707261c8d6e83f43efbe7e21bd207e6056` |
| amd64 manifest | `sha256:a83fac5ba504bcb8500279acc8de635fbc18cdbad9b8401084abb7cfe55bfacf` | `sha256:7ac54577c0c9bf5df83fc15b3a51ba94d2d3fa85ae8e9fbe16aad16acf069978` |

With the pinned scanner and the vulnerability database of 2026-12-15, the
update removes one critical and one high finding in Django
(`CVE-2026-132092`, `CVE-2026-124827`; Django 5.2.19 → 5.2.20). Every other
finding is unchanged; the remaining critical findings are still in the
bundled FFmpeg libraries.

The release is a patch release: Django and `filelock` security updates and
bug fixes, two of them on permissions (document permissions are checked
again when a download bundle is rebuilt, and a bulk selection with invalid
filters is rejected instead of selecting every document). It has no database
migration and no new or changed setting, so it was not rehearsed on a copy
of the data. Rollback is the previous commit and image; the database dump
taken just before the deployment is the recovery point.

Deployed on the target host on 2026-12-15 with
`./operation/compose.sh paperless-ngx up -d`, after a database dump taken
just before the deployment.

- [x] The container is healthy on the pinned 3.6.1 digest, with Django
      5.2.20; no migration is pending.
- [x] `homelab07-paperless-ngx` answers `200` from the internal network; an
      unlisted host gets `400`.
- [x] After a restart of both syncs: medical sync 89 skipped, quote sync 4
      skipped, no failure.
- [x] Through the public route, the login page answers `200`, the frontend
      redirects to login and the API answers `401` without a session.
- [x] `status.sh` passes; `security-audit.sh` reports no required-control
      failure.
- [x] The OCR score scores the 93 documents with no unscored document and
      the same colours as before the update.
- [x] `paperless-access-check.sh` passes for `juanchoai` (11/11),
      `medical-reader` (9/9), `cotizaciones-lectores` (9/9) and `ocr-score`
      (14/14), run by the project owner after a new exam arrived through
      the medical sync.

## Decision Gates

- Stop if Valkey produces protocol errors or silently loses documents.
- Stop if MariaDB migrations or required queries are incompatible.
- Do not add Redis, PostgreSQL, Tika or Gotenberg without a separate decision.

## Target-Host Acceptance

Acceptance validation completed on 2026-07-23 using synthetic documents and
private environment configuration. No private paths, domains, credentials or
document contents are recorded here.

- MariaDB migrations, metadata operations and application startup succeeded.
- Valkey carried scheduled and document-processing tasks without observed
  protocol errors or document loss.
- NAS ownership and 60-second polling-based consumption were validated.
- Synthetic PDF and image ingestion, Spanish and English OCR, classification
  and full-text search succeeded.
- HTTPS publication through Nginx Proxy Manager succeeded without a direct
  Paperless host-port mapping.
- Documents and metadata survived Paperless container recreation and a Valkey
  restart.
- A native MariaDB dump, Paperless export and disposable import/restore were
  validated.
- `document_sanity_checker` reported no issues after validation.

The Valkey compatibility PoC passed for the Sprint 006 workload. This evidence
does not claim general compatibility beyond the pinned Paperless release and
the tested HomeLab07 deployment model.

## Keycloak OIDC Platform Enhancement

Repository configuration supports Paperless-ngx as a Keycloak OIDC consumer.
This extends beyond the original Sprint 011 Nextcloud-only PoC.

Target acceptance completed on 2026-08-06:

- dedicated confidential client with exact redirect URI and web origin;
- local Paperless administrator login before and after the change;
- existing PoC account linked from **My Profile**;
- successful Keycloak login and OTP challenge;
- logout without a redirect loop;
- just-in-time creation of a non-administrator user was accepted;
- local administrator access remained available;
- the post-change backup and disposable recovery validation succeeded.

Automatic social signup is an explicit private-environment policy for this
consumer. Forced SSO, group synchronization and administrator-role mapping
remain disabled.
