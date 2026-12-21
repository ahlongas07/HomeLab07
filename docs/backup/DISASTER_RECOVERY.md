# Disaster Recovery Procedure

## Activation

Use this procedure after hardware loss, storage corruption or a deliberately
isolated restore exercise. Do not restore over a functioning production tree.
Resolve the versioned manifest first and follow
[`RECOVERY_MATRIX.md`](RECOVERY_MATRIX.md) for dependency order.

## Recovery Order

1. Recover the repository revision from Git or the protected Git bundle.
2. Recover private configuration and the Restic password through the approved
   offline channel.
3. Provision Docker, required networks and empty persistent roots.
4. Restore the selected snapshot into a disposable directory.
5. Verify the manifest contract, referenced snapshot, checksums, repository
   revision and image identities.
6. Restore MariaDB and validate application databases.
7. Restore Caddy certificates and state, and its private route files.
8. Restore Nextcloud state and database while maintenance mode remains active.
9. Restore Paperless state and database.
10. Restore the medical exam originals from the NAS data backup, then start
    the medical sync.
11. Restore the quote originals from the NAS data backup, then start the quote
    sync.
12. Restore Jellyfin configuration and reattach read-only source media.
13. Restore Homebridge only while production remains stopped and isolated.
14. Start services through the Operation Layer and execute application tests.

## MariaDB

The snapshot contains a logical all-database dump. Import it only into a clean,
disposable MariaDB instance running the compatible pinned major version. Check
database presence, grants and representative application queries before any
production cutover.

Do not import an all-database dump into the active production server as a test.

## Caddy

Restore `caddy/data` (certificates and ACME account) and `caddy/config` with
the Caddy UID/GID as owner; routes come from the repository and their domains
from the private `caddy.env`. Validate the configuration, certificate expiry,
the `403` for a direct non-Cloudflare request and one route before enabling all
public traffic. Missing certificates are issued again automatically.

Nginx Proxy Manager was decommissioned on 2026-11-09. Snapshots taken before
that date still contain its data and `npm_db`; they are historical and are not
restored.

## Nextcloud

Restore `html`, `data` and its database from the same snapshot. Verify ownership,
`.ocdata`, users, shares, versions, cron and representative file checksums.
Disable maintenance mode only after validation.

## Paperless-ngx

Restore data, media and database from the same snapshot. Run the application
sanity checker and validate representative originals, archives, search and
download. The consume directory is an inbox, not authoritative backup evidence.

## Medical exam originals and sync

The exam folder (`SYNC_SOURCE_ROOT`) is the source of truth for medical exams.
It is outside Restic scope and protected by the NAS data backup. Restore it
from that backup before starting the sync, keeping the same relative paths:
the sync identifies each exam by its relative path (`Ruta origen`) and hash,
so renamed or moved files would be reported as duplicates. Grant the sync UID
read access.

The sync container holds no persistent state (only `tmpfs`). Recover it from
the repository and its private environment file, create a new `sync-medico`
token (API tokens are not part of the Paperless restore), then:

```bash
./operation/compose.sh paperless-medical-sync up -d --build
```

The first run must report the existing exams as `skipped` and upload nothing.

## Quote originals and sync

The JuanchoAI quote folder (`QUOTES_SOURCE_ROOT`) is the source of truth for
archived quotes. It is outside Restic scope and protected by the NAS data
backup. Restore it from that backup before starting the sync, keeping the same
relative paths, owned by the platform operator user and group with mode `750`.

The sync container holds no persistent state (only `tmpfs`). Recover it from
the repository, its private environment file and the acknowledgement list,
recreate the `juanchoai` token and set it in both consumers (API tokens are
not part of the Paperless restore), then:

```bash
./operation/compose.sh paperless-quote-sync up -d --build
```

The first run must report the existing quotes as `skipped` and upload nothing.

## Paperless OCR score

Its baselines and reports are restored with the private root. Recreate the
`<ocr-score-account>` token and set it in the private environment, then start
it after Paperless:

```bash
./operation/compose.sh paperless-ocr-score up -d --build
```

The first run must report `0 new baselines`.

## Paperless AI reader

Its state, pending proposals and evidence (the content before each accepted AI
text) are restored with the private root, and so is its API key file. Recreate
the `<ai-reader-account>` token and set it in the private environment. Before
it starts, the owner applies the `hl07-ai-egress` firewall policy
([Host Hardening](../security/HOST_HARDENING.md#ai-reader-egress-hh-r6)). Then
start it after Paperless:

```bash
./operation/compose.sh paperless-ai-reader up -d --build
./operation/ai-provider-ranges-check.sh
```

The first check must report no new reading: requests are read only when the
AI request tag is on a document.

## Food log

Its data is in the shared MariaDB and returns with the database dump; the
service keeps no other state. With the private environment restored, recreate
the users and rights, then start it after Keycloak and Caddy:

```bash
./operation/compose.sh food-log build
./operation/food-log.sh db-init
./operation/compose.sh food-log up -d
```

`db-init` must report `nothing to apply`. Keycloak restores the connector
client with its realm; the owner checks one read from the phone.

## Jellyfin

Restore configuration with the approved UID/GID and attach existing source
media read-only. Validate users, libraries, watched state, direct play and one
hardware-assisted transcode. Cache does not require restoration.

## Homebridge

Never run production and restored Homebridge identities simultaneously on the
same HomeKit network. Restore the complete state root, image digest and private
configuration in an isolated test boundary. Recovery succeeds only when the
same bridge identity, accessories, automations and cameras work without
re-pairing.

## Acceptance Record

Record sanitized results only:

- snapshot age and policy tag;
- restore start and completion timestamps;
- component pass/fail results;
- achieved RPO and RTO;
- repository integrity result;
- confirmation that production paths were untouched;
- confirmation that duplicate Homebridge identity was never advertised;
- remediation owner for every failure.

## Production Cutover

Production cutover requires explicit owner approval, a final backup of any
recoverable current state, stopped application writers and a documented rollback
point. Restore one component at a time in dependency order. Do not delete the
disposable restore or prior recovery points until the restored platform passes
all Sprint acceptance checks.
