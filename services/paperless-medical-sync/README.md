# Paperless Medical Sync

## Purpose

Uploads the owner's medical exams from an authoritative NAS folder into
Paperless-ngx within minutes of being added, with document type, tags, date,
title and OCR text. A daily run is kept as a fallback. The folder is never
modified. Sprint 015 delivers this service.

## Responsibilities

- Walk the read-only source folder and upload new PDF, PNG and JPG exams
  through the Paperless-ngx API (version 10).
- Detect changes in the source folder by polling and start a sync once they
  settle.
- Decrypt password-protected PDFs in memory-backed temporary storage before
  upload.
- Derive dates, titles and category tags from paths, removing personal data
  from titles.
- Report modified files, duplicates, unsupported formats and failures without
  re-uploading.
- Publish batch metrics for the existing Grafana alerts.
- Create the Paperless data model once through `model-init`.

The service does not modify originals, does not version changed exams and
opens no network listener. It is independent from the Paperless-ngx stack: a
failure, rebuild or removal never restarts or changes Paperless.

## Technology

| Capability | Selection |
|---|---|
| Image | Built locally from `python:3.13-alpine3.25` pinned by digest, with the shared hardening of HomeLab07 Python images (`docs/security/VULNERABILITY_MANAGEMENT.md`) |
| PDF decryption | `qpdf` 12.4.2-r0 |
| Code | Python standard library only; `pip` is removed from the image |
| Scheduling | Container entrypoint loop: run at start, on settled source changes and daily; no host cron or systemd |
| Change detection | Standard-library `stat` polling of the source folder; no inotify, works on any mount |
| Paperless access | REST API version 10 on `homelab07-internal` |

## Directory Structure

```text
services/paperless-medical-sync/
├── .env.example
├── Dockerfile
├── README.md
├── compose.yaml
├── entrypoint.sh
├── medical_sync.py
└── tests/
    └── test_watcher.py
```

The tests are not copied into the image.

Runtime mounts:

| Container path | Source | Access |
|---|---|---|
| `/source` | `SYNC_SOURCE_ROOT` (original exams, polled for changes) | read-only |
| `/metrics` | `SYNC_METRICS_ROOT` (observability textfile directory) | read-write |
| `/run/sync` | size-limited `tmpfs` (decrypted copies, lock, heartbeat, source snapshot) | read-write |

The root filesystem is read-only, all capabilities are dropped and the process
runs as `SYNC_UID:SYNC_GID`.

## Configuration

```bash
cp services/paperless-medical-sync/.env.example \
  ../HomeLab07.private/env/paperless-medical-sync.env
chmod 600 ../HomeLab07.private/env/paperless-medical-sync.env
```

| Variable | Purpose |
|---|---|
| `SYNC_SOURCE_ROOT` | Host folder with the original exams |
| `SYNC_METRICS_ROOT` | Same host path as `HOMELAB07_OBSERVABILITY_METRICS_ROOT` |
| `SYNC_UID`, `SYNC_GID` | Identity that can read the source and write metrics |
| `SYNC_MEMORY_LIMIT`, `SYNC_TMPFS_SIZE` | Memory limit and decrypted-copy space; the `tmpfs` counts against the limit |
| `TZ` | Same value as `PAPERLESS_TIME_ZONE` |
| `SYNC_HOUR` | Local hour of the daily fallback run |
| `SYNC_WATCH_INTERVAL` | Seconds between source-folder polls (default 30; `0` disables the watcher) |
| `SYNC_SETTLE_SECONDS` | Seconds a change must stay stable before a sync, and minimum age of a file before upload (default 30) |
| `SYNC_RETRY_SECONDS` | Retry delay when Paperless is unreachable |
| `SYNC_OWNER_USERNAME` | Paperless user that owns every exam |
| `SYNC_READER_USERNAMES` | JSON list of existing Paperless users with read-only access to exams (`model-init` only; default `[]`) |
| `SYNC_AI_READER_USERNAME` | Paperless user of the AI reader (Sprint 024; `model-init` creates it if missing; default none) |
| `SYNC_AI_TAGS` | JSON: AI control key → tag name, for `request`, `proposed`, `accept`, `reject`, `rejected`, `read` and `failed` (`model-init` only; required with `SYNC_AI_READER_USERNAME`) |
| `SYNC_CATEGORY_MAP` | JSON: folder name → category tag |
| `SYNC_TAG_RULES` | JSON: tag → match rule on exam content (`model-init` and `retag` only; default none) |
| `SYNC_CORRESPONDENT_RULES` | JSON: laboratory → match rule on exam content (`model-init` and `retag` only; default none) |
| `SYNC_DATE_ACCEPTED` | JSON list of exam ids whose date was accepted although its month or year differs from the report (default `[]`) |
| `SYNC_PERSONAL_PATTERNS` | JSON list of case-insensitive regular expressions removed from titles and masked in logs |
| `PAPERLESS_SYNC_TOKEN` | Secret: `sync-medico` API token |
| `PDF_PASSWORDS` | Secret: JSON list of PDF passwords tried in order |

The file is both the Compose interpolation file and the container `env_file`.
Secrets are never interpolated into `environment:`. The script reads them at
start-up and removes them from its environment; `qpdf` receives each password
through stdin with an environment that contains only `PATH`.

Personal-data patterns must include their labels (for example `CC`) and allow
`_`, `-` or spaces between words, because they are applied to raw paths in
logs and to normalized names in titles.

Set `SYNC_PERSONAL_PATTERNS` and `SYNC_CATEGORY_MAP` to real values before the
first load of real exams; the example values match nothing. Check them with
the preview (Deployment step 7).

Category tag names are compared in Unicode NFC, so a tag typed with a
decomposed accent (NFD, common from macOS) matches the same name in
`SYNC_CATEGORY_MAP`. Every category tag must be visible to `sync-medico`:
create it with `model-init` (add the category to `SYNC_CATEGORY_MAP` and run it
again), or, if it was created in the Paperless interface, grant `sync-medico`
view permission on it. Otherwise every run stops with
`Missing Paperless object`.

<a id="match-rules"></a>
Files outside a category folder can still receive a category, an analyte tag
or a laboratory from their content. Each rule in `SYNC_TAG_RULES` and
`SYNC_CORRESPONDENT_RULES` is
`{"algorithm": "any|all|literal|regex", "match": "..."}`; matching ignores
case. `model-init` creates the tag or correspondent, or reconciles its rule,
owner and viewers, and Paperless applies the rules to every new exam. It
refuses a regular expression saved as a word list, which matches nothing, and
one without `\b`, which finds short names inside other words. The contract
tags `medico`, `revisar-fecha` and `revisar-titulo` cannot have a rule.

Paperless applies rules with the rights of the uploading user, so
`sync-medico` holds `view_correspondent` and view on each managed laboratory.
A tag without a rule keeps the matching configured in Paperless.

<a id="date-review"></a>
After every run the sync compares the date of each archived exam with the
sample or service date labelled in its report (`toma`, `muestra`, `servicio`,
`examen`, `ingreso`…); print, validation, reception and birth dates are
ignored. A date is accepted when month and year match, because results of one
sample can arrive on different days. Exams with another month or year are
logged by id and counted in the `date_review` metric, which raises the Grafana
alert `Medical exam date needs review`. The review only reads: correct the date
in Paperless, or add the id to `SYNC_DATE_ACCEPTED` and recreate the
container. Exams without a labelled date and documents of type `Resumen` are
not reviewed.

## Deployment

Follow this order. Steps 1–3 run once.

1. Set `PAPERLESS_IGNORE_DATES` (for example the holder's birth date) in the
   private Paperless environment and recreate Paperless:

   ```bash
   ./operation/compose.sh paperless-ngx up -d
   ```

2. Create a temporary administrator token in the Paperless administration
   (`/admin/` → Auth tokens) and run the data model with it. The token is read
   from the terminal and never stored:

   ```bash
   ./operation/compose.sh paperless-medical-sync build
   ./operation/compose.sh paperless-medical-sync run --rm \
     paperless-medical-sync medical-sync model-init
   ```

   The temporary token must belong to a **superuser**: Paperless lets other
   users bulk-edit permissions only on objects they own or that have no owner.
   Delete the temporary token in `/admin/` immediately afterwards. The command
   is idempotent: it creates missing objects, resets the `sync-medico`
   permissions and staff flags to the contract, and verifies an existing
   workflow. It does not rewrite an existing workflow; on drift it stops and
   asks for the workflow to be deleted and the command run again.

   On every run it also replaces the owner and the view and change
   permissions of the `Examen médico` and `Resumen` document types, of the
   laboratories in `SYNC_CORRESPONDENT_RULES` and of every contract tag
   (`medico`, `revisar-fecha`, `revisar-titulo`, the categories in
   `SYNC_CATEGORY_MAP` and the tags in `SYNC_TAG_RULES`). The exam owner becomes the owner; `sync-medico` and
   the read-only users get view; nobody else gets either: permissions granted
   by hand to other users or groups on those objects are removed and must be
   granted again afterwards. Paperless names are unique per owner, so another
   owner may hold a tag with the same name: `model-init` only reconciles the
   object of the exam owner (or else one without owner) and never changes an
   object of another owner; if only such an object exists, it creates its own.

   <a id="read-only-users"></a>
   Read-only users (`SYNC_READER_USERNAMES`), for example an agent account,
   must already exist in Paperless; `model-init` never creates them, and if
   one is missing it stops before changing anything. The list must not
   include the exam owner or `sync-medico`. On every run `model-init`:

   - resets each read-only user to `is_staff=false`, `is_superuser=false`, no
     groups (a group with add or change rights would override the contract)
     and exactly `view_document`, `view_tag`, `view_correspondent`,
     `view_documenttype` and `view_customfield` (no add, change or delete);
   - adds them to the view permission of the contract tags, of the
     correspondents owned by the exam owner and of the exam owner's documents
     tagged `medico`, without removing existing permissions or changing owners
     (`merge`). Tags, correspondents and documents of any other owner, or
     without owner, are never shared (Sprint 019). A medical category tag
     created by hand in Paperless is therefore invisible to them until it is
     added to `SYNC_CATEGORY_MAP` (a key without a matching folder is
     harmless) and owned by the exam owner;
   - creates the workflow with `sync-medico` and the read-only users as
     viewers, so new exams are visible to them without manual steps.

   An existing workflow that lacks a read-only user counts as drift: delete
   it in Paperless and run `model-init` again. With an empty list the command
   behaves as before.

   <a id="ai-reader"></a>
   With `SYNC_AI_READER_USERNAME` and `SYNC_AI_TAGS` set (Sprint 024), every
   `model-init` run also:

   - creates the AI reader account if it is missing (random password, token
     only) and resets it to `is_staff=false`, `is_superuser=false`, no groups
     and exactly `view_document`, `change_document`, `view_note`, `add_note`,
     `delete_note` and `view_tag`;
   - creates or reconciles the seven AI tags, owned by the exam owner, viewed
     by the AI reader; read-only users view only the `read` tag, so the
     medical agent knows a text was read by AI and checked by the owner. The
     names must differ from each other and from the tags the sync manages;
   - adds view and change for the AI reader on the exam owner's documents
     tagged `medico` (`merge`), and requires it in the workflow as viewer and
     as `assign_change_users`; a workflow without it is drift;
   - prints `AI tag ids: request <id>, proposed <id>, ...` for the AI reader
     and the score job configuration.

   The AI reader never views the contract tags, correspondents or document
   types. See [Paperless AI Reader](../paperless-ai-reader/README.md).

   At the end, `model-init` lists by id the documents, tags, correspondents
   and document types without owner and finishes with `Data model ready with
   warnings`: an unowned object is visible to every user with the model
   permission. Assign an owner in Paperless; custom fields have no owner and
   are not listed (see
   [Paperless Permission Findings](../../docs/security/PAPERLESS_PERMISSIONS.md)).

   <a id="reader-cleanup"></a>
   Runs before Sprint 019 shared every tag and correspondent with the
   read-only users. `reader-cleanup` removes them, once, from every tag and
   correspondent outside the scope above, keeping every other user, group and
   the owner, and logs how many objects it changed. It uses the same
   temporary superuser token and is safe to repeat (a second run changes
   `0`):

   ```bash
   ./operation/compose.sh paperless-medical-sync run --rm \
     paperless-medical-sync medical-sync reader-cleanup
   ```

   <a id="retag"></a>
   New rules do not reach archived exams by themselves. After `model-init`,
   review what would be added, then add it. Both commands use the same
   temporary superuser token and list document ids:

   ```bash
   ./operation/compose.sh paperless-medical-sync run --rm \
     paperless-medical-sync medical-sync retag-preview
   ./operation/compose.sh paperless-medical-sync run --rm \
     paperless-medical-sync medical-sync retag
   ```

   `retag` only adds. It takes the category from the source folder, uses a
   content rule for a category only when the exam has none, adds the other rule
   tags wherever they match, and sets the laboratory only when the exam has
   none and exactly one rule matches. Documents of type `Resumen`, which the
   owner assigns by hand, are skipped because they mention every specialty. A
   second run adds nothing.

   Removing a user from the list does **not** revoke its access, because the
   merge only adds permissions. Adding, rotating and revoking read-only
   access, including the medical agent, follow
   [Medical Agent Access](../../docs/security/MEDICAL_AGENT_ACCESS.md).

3. Create the `sync-medico` token in `/admin/` → Auth tokens and store it as
   `PAPERLESS_SYNC_TOKEN` in the private environment file.

4. Grant `SYNC_UID` write access to the metrics directory and read access to
   the source folder. Point `SYNC_SOURCE_ROOT` at a folder of synthetic
   documents first.

5. Start the service:

   ```bash
   ./operation/compose.sh paperless-medical-sync config --quiet
   ./operation/compose.sh paperless-medical-sync up -d --build
   ./operation/compose.sh paperless-medical-sync logs --tail=100
   ```

6. After the first sync has published `paperless-medical-sync.prom`, recreate
   the observability stack so Grafana loads the sync alert conditions. Loading
   them earlier fires the alerts, because an absent status counts as a
   failure.

7. After synthetic validation passes, point `SYNC_SOURCE_ROOT` at the real
   folder and set the real `SYNC_PERSONAL_PATTERNS` and `SYNC_CATEGORY_MAP`.
   Preview the result before anything is uploaded. The preview reads only the
   source folder and the environment file: it does not contact Paperless and
   uploads nothing.

   ```bash
   ./operation/compose.sh paperless-medical-sync stop
   ./operation/compose.sh paperless-medical-sync build
   ./operation/compose.sh paperless-medical-sync run --rm \
     paperless-medical-sync medical-sync preview
   ```

   Each line shows the masked path, date, category, title and review tags.
   Check that no title contains personal data, that every folder has a
   category, and that `-` dates and `revisar-titulo` are the expected cases.
   Adjust the patterns or the map and repeat until the output is correct.
   The terminal shows the derived titles: do not store or share it.

8. Recreate the service for the initial load and review documents tagged
   `revisar-fecha` and `revisar-titulo`:

   ```bash
   ./operation/compose.sh paperless-medical-sync up -d
   ```

On start-up the container waits up to `SYNC_STARTUP_WAIT` seconds (default
600) for Paperless to answer before the first run, so a NAS reboot does not
produce a failed attempt.

### Change-triggered runs

After each run the container polls the source folder every
`SYNC_WATCH_INTERVAL` seconds with a `stat`-only walk (path, size and mtime;
no file is read). When the result differs from the snapshot taken at the start
of the last run and then stays unchanged for `SYNC_SETTLE_SECONDS`, it starts
`medical-sync sync`. Copying several files at once therefore starts one run,
usually within two minutes of the copy finishing.

The watcher only starts the existing sync; upload, deduplication and title
rules are unchanged. A full run still happens at start-up and daily at
`SYNC_HOUR` as a fallback. While Paperless is unreachable the watcher pauses
and the next attempt follows `SYNC_RETRY_SECONDS`.

Every run, whatever started it, defers files changed less than
`SYNC_SETTLE_SECONDS` ago, so a file still being copied is never uploaded half
written. Deferred files are counted as `deferred` and start another run once
they settle. The age comes from the inode change time (ctime), which every
write updates; the modification time is ignored because the copying client
sets it and may set it in the future.

The snapshot is taken before the walk, so a file copied while a run is in
progress starts another run. A run that finds the lock held exits without
touching the snapshot, so the change is picked up again instead of being
treated as handled.

Disk standby: each poll only reads directory entries and file metadata, which
the NAS usually serves from its cache. If that cache is evicted, the poll can
wake the disks every `SYNC_WATCH_INTERVAL` seconds and keep them from entering
standby. If the disks do not enter standby, raise `SYNC_WATCH_INTERVAL` (for
example to `120`, so new exams arrive within about four minutes) or set it to
`0` to keep only the daily run. The two-minute target needs an interval of about 45
seconds or less.

### Moved or renamed files

An exam is identified by `Ruta origen`, its relative path. Moving or renaming
an already uploaded file or folder makes it a new path whose content already
exists in Paperless, so every run reports it as a duplicate (counted as
`duplicate`, run status unaffected) and never uploads it. Nothing is reported
for the old path. The warning stops only when one of these is done, as the
exam owner, in Paperless:

- set `Ruta origen` on the existing document to the new relative path; this
  keeps manual edits such as correspondent and corrected title; or
- delete the document and also empty it from the Paperless trash, because a
  document in the trash still counts as a duplicate; the next run uploads it
  again with the new path, and manual edits are lost. If
  `PAPERLESS_EMPTY_TRASH_DIR` is set, the emptied original lands in that
  folder; remove it from there.

Prefer leaving uploaded files where they are.

### Manual run

Run a sync manually; a run in progress holds a lock and the second exits
without uploading:

```bash
./operation/compose.sh paperless-medical-sync exec paperless-medical-sync medical-sync sync
```

Never store or share the full output of `docker compose config`: it contains
the rendered secrets. Use `--quiet`.

## Validation

Before building, run the tests (standard library only, about 25 seconds, no
Paperless needed):

```bash
python3 -m unittest discover -s services/paperless-medical-sync/tests
```

They cover a deferred file retried without further folder changes, a file
with a future modification time that is not deferred, a file copied during a
run, a run that finds the lock held, a batch copy that settles once and NFD
tag lookup. The `model-init` tests use an in-memory Paperless and cover
read-only users: unchanged behavior without them, view-only rights and merged
permissions, idempotent reruns, a missing user stopping without writes, the
owner or `sync-medico` rejected as readers and workflow drift. Sprint 019 adds
objects of another owner never shared or reassigned (ISO-01), an unowned
contract tag adopted, `reader-cleanup` removing only the read-only users and
changing nothing on a second run, and the unowned-object warning. Sprint 022
adds managed match rules, invalid rules stopping without writes, a wrong
algorithm reconciled, `retag` adding only what is missing, and the date review
recognizing sample dates, flagging only another month or year and writing
nothing.

```bash
./operation/compose.sh paperless-medical-sync ps
./operation/compose.sh paperless-medical-sync logs --tail=100
cat "${SYNC_METRICS_ROOT}/paperless-medical-sync.prom"
```

Validate with synthetic documents before loading real exams. The Sprint 015
acceptance criteria are the checklist. Confirm at least:

1. A second run without changes uploads nothing.
2. A modified file is reported and not re-uploaded.
3. Encrypted PDFs with a known password upload with OCR text; an unknown
   password is reported.
4. Every uploaded exam has an owner, and a test user without permissions sees
   none.
5. With Paperless stopped, the container keeps running and retries after
   `SYNC_RETRY_SECONDS`.
6. Logs contain no tokens, passwords, document content or unmasked personal
   data.
7. A file copied over SMB appears in Paperless in less than 2 minutes, a batch
   copy produces a single `SUMMARY` line, and a large file being copied is
   logged as `DEFERRED` instead of uploaded.
8. With `SYNC_WATCH_INTERVAL=0`, a file added during the day is uploaded by
   the daily run.
9. A category tag whose name uses a decomposed accent (NFD) is found.

Task polling follows the API v10 task format (lowercase `status`,
`related_document_ids` and `result_data` with `document_id` and
`duplicate_of`). After each upload the sync confirms that the workflow
reassigned the owner: `sync-medico` must no longer be able to change the
document (`user_can_change` is false). Every later run repeats the check for
already uploaded exams from the same list response and reports a failure while
`sync-medico` can still change one.

Validate against a disposable Paperless-ngx 3.3.3 instance with synthetic
documents before deploying on the NAS. The following Paperless API behaviors
are assumed and must be confirmed there:

- `post_document` stores custom field values sent as a JSON object of field
  ID → value;
- `/api/documents/?checksum__iexact=` filters by checksum; when it does not,
  duplicates are still detected by Paperless at consumption and reported as a
  recurring warning;
- the workflow and user payloads created by `model-init` are accepted as sent.

## Observability

The sync writes `paperless-medical-sync.prom` with
`homelab07_paperless_medical_sync_last_status`,
`..._last_run_timestamp_seconds`, `..._last_success_timestamp_seconds`,
`..._last_duration_seconds` and `..._files{result=…}`.

The "HomeLab07 — Operations" dashboard shows the latest status (OK or Failed),
the age of the last success in "Operation age" and a table of files per result
in the latest run. Grafana reloads the provisioned dashboard within a minute of
a change; no restart is needed.

Metrics and the healthcheck describe the latest completed run, whether it was
started by a change or by the daily schedule; the daily run guarantees at least
one per day.

Alerts: "Platform batch operation failed" covers a failed or absent status and
"Medical records sync is stale" fires after 48 hours without an attempt. The
runbook is [Batch operation failed or stale](../../docs/observability/ALERTS.md#batch-operation-failed-or-stale).
Logs are read with `docker logs`; they are not shipped to Loki.

Load the alert changes only after the sync has published its first metrics
(Deployment step 6): the batch rule treats an absent status as a failure.

Failure handling: a connection error aborts the run and retries after
`SYNC_RETRY_SECONDS`. Any HTTP error, including 5xx, fails only the file being
processed; the run continues with the next file. Error excerpts from Paperless
are masked with the personal-data patterns before logging.

## Backup

The service holds no persistent state (only `tmpfs`). Uploaded exams are
protected with Paperless (MariaDB and `PAPERLESS_ROOT`). The source folder
(`SYNC_SOURCE_ROOT`) is the source of truth; it is outside Restic scope and
protected by the NAS data backup. During a platform backup the container is stopped before Paperless and
started again afterwards if it was running, so no failed attempt or false
alert is recorded; the restart runs a full pass. API tokens are not part of
Paperless exports and must be recreated after a restore.

## Restore

1. Restore Paperless-ngx.
2. Restore the source folder from the NAS data backup, keeping the same
   relative paths so they match `Ruta origen`, and grant `SYNC_UID` read
   access.
3. Recover the repository and the private environment file, recreate the
   `sync-medico` token and update `PAPERLESS_SYNC_TOKEN`.
4. Start the service with
   `./operation/compose.sh paperless-medical-sync up -d --build`; existing
   exams are skipped by `Ruta origen` and hash.

The full order is in the
[recovery matrix](../../docs/backup/RECOVERY_MATRIX.md).

## Rollback

1. `./operation/compose.sh paperless-medical-sync down`; Paperless keeps
   running.
2. Remove the sync conditions from the Grafana alert rules and delete
   `paperless-medical-sync.prom`.
3. Delete the documents tagged `medico` and empty them from the Paperless
   trash.
4. With a temporary administrator token, delete the workflow, `sync-medico`,
   custom fields, tags and document type; then delete the token.
5. Remove `PAPERLESS_IGNORE_DATES` and recreate Paperless.

If `PAPERLESS_EMPTY_TRASH_DIR` is set in the private Paperless configuration,
emptying the trash moves the originals into that folder instead of deleting
them; remove them from there too so no copy of the exams remains.

Restic snapshots taken before the rollback keep the exams until the retention
policy removes them.

## Security

- No published ports, no proxy network and no public route.
- `sync-medico` is a token-only local user, not staff and not superuser, that
  sees only exams.
- Read-only users (`SYNC_READER_USERNAMES`), such as the medical agent, have
  view-only rights reconciled by `model-init`, limited to the contract tags and
  the exam owner's correspondents and exams, and use API tokens through the
  public route; see
  [Medical Agent Access](../../docs/security/MEDICAL_AGENT_ACCESS.md).
- Other Paperless users, such as `juanchoai`, own their own objects and never
  see exams; see [JuanchoAI Access](../../docs/security/JUANCHOAI_ACCESS.md).
- `sync-medico` holds `view_paperlesstask`, which in Paperless 3.3.4 shows
  the tasks of every user, including file names; see
  [Paperless Permission Findings](../../docs/security/PAPERLESS_PERMISSIONS.md).
- Every exam is owned by the owner's personal user through the workflow; an
  unowned exam would be visible to every user with global view permission.
- Secrets live only in the private environment file (mode `600`). Accepted
  risk: they are visible through `docker inspect`, like other platform
  passwords.
- Accepted risk: the container UID can write to the shared metrics directory.
- The image is included in the Sprint 012 vulnerability scan scope as a
  locally built image: `./operation/security-scan.sh scan` exports it with
  `docker save` and scans the archive, so build it before scanning.

## Related Sprint

- Sprint 015 — Medical Records Ingestion
- Sprint 019 — Paperless User Isolation
- Sprint 022 — Medical Archive Quality and Paperless Read-Access Hardening
