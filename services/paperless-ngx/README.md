# Paperless-ngx

## Purpose

Paperless-ngx provides document ingestion, OCR, classification, search and
archival as the Sprint 006 business service.

## Responsibilities

- Consume PDF and image documents.
- Preserve originals and create searchable archive versions.
- Store metadata in shared MariaDB.
- Use shared Valkey for transient task brokering.
- Persist application state and documents on Rockstor.

Paperless-ngx does not own database, broker, DNS, TLS, identity or backup
infrastructure.

## Technology

| Capability | Selection |
|---|---|
| Application | `ghcr.io/paperless-ngx/paperless-ngx:3.6.0` pinned by index digest |
| Database | Shared MariaDB 11.4 |
| Broker | Shared Valkey 8 compatibility PoC |
| OCR | OCRmyPDF and Tesseract from the official image |
| Publication | Caddy, proxied by Cloudflare |
| Persistence | Dedicated Rockstor tree |

Record the registry digest on the target architecture before publication.

## Directory Structure

```text
services/paperless-ngx/
├── .env.example
├── IMPLEMENTATION_NOTES.md
├── README.md
└── compose.yaml
```

Private persistent storage:

```text
${PAPERLESS_ROOT}/
├── data/
├── media/
│   └── trash/
├── consume/
└── export/
```

`consume` is an inbox, not an archive. Successfully consumed files are moved
to managed storage under `media`.

## Configuration

```bash
cp services/paperless-ngx/.env.example \
  ../HomeLab07.private/env/paperless-ngx.env
```

Replace every placeholder privately. `PAPERLESS_UID` and `PAPERLESS_GID` are
the user the container runs as; every file under the Paperless `data`,
`media`, `consume` and `export` paths must be owned by them, because the
container does not change ownership at start. The baseline enables 60-second consumer polling through
`PAPERLESS_CONSUMER_POLLING_INTERVAL` because NAS filesystems may not expose
reliable inotify events. Paperless-ngx 3 ignores the former
`PAPERLESS_CONSUMER_POLLING` name.

The baseline preserves the documented archive contract and duplicate policy:

| Setting | Baseline | Reason |
|---|---|---|
| `PAPERLESS_ALLOWED_HOSTS` | `homelab07-paperless-ngx` | Host names accepted besides the `PAPERLESS_URL` host and loopback. Internal clients reach Paperless by its container name; since 3.5.0 any other name is answered with `400`. |
| `PAPERLESS_ARCHIVE_FILE_GENERATION` | `always` | Every document keeps an original and a searchable archive version. |
| `PAPERLESS_OCR_OUTPUT_TYPE` | `pdf` | Archive files are PDF, not PDF/A. The PDF/A conversion writes some born-digital PDFs with separated letters (`H D L`), and the searchable content is read from that file. Originals are kept unchanged. |
| `PAPERLESS_CONSUMER_DELETE_DUPLICATES` | `true` | Duplicate documents are rejected, as in Paperless-ngx 2. |
| `PAPERLESS_ALLAUTH_TRUSTED_PROXY_COUNT` | `1` | Login rate limiting reads the address added by the reverse proxy. |

Cleaning and deskew of scans are the Paperless-ngx 3 defaults
(`PAPERLESS_OCR_CLEAN=clean`, `PAPERLESS_OCR_DESKEW=true`) and are not set.

The proxy count must never exceed the `X-Forwarded-For` entries present on
every request; a higher value fails login with a server error. Raise it to `2`
privately only when every request reaches the reverse proxy through the
Cloudflare proxy.

The default OCR languages are Spanish and English. Change this only through
private configuration. Tika, Gotenberg and email ingestion are outside Sprint
006. The later Identity Platform enhancement adds optional Keycloak OIDC
configuration while retaining local authentication and disabling automatic
account creation by default.

## Deployment

Create the required NAS directories manually, then run:

```bash
./operation/paperless-storage-check.sh
./operation/compose.sh mariadb up -d
./operation/compose.sh valkey up -d
./operation/paperless-db-create.sh
./operation/compose.sh paperless-ngx config
./operation/compose.sh paperless-ngx up -d
```

Create the initial administrator using the supported management command after
the service is healthy; do not place administrator credentials in Git:

```bash
./operation/compose.sh paperless-ngx exec paperless-ngx createsuperuser
```

## Upgrade

Paperless-ngx applies database migrations on startup and does not support
downgrades. Rollback therefore means restoring the pre-upgrade recovery point,
not changing the image back.

Paperless-ngx 3 requires 2.20.15 as the starting version. It rebuilds the
search index on first startup, drops task history and maps its own settings
from Paperless-ngx 2. Review the upstream v3 migration guide before any later
major upgrade.

1. Confirm the host CPU supports x86-64-v2; no output means the document
   classifier will crash:

   ```bash
   grep -o -m1 sse4_2 /proc/cpuinfo
   ```

2. In the private environment file, rename `PAPERLESS_CONSUMER_POLLING` to
   `PAPERLESS_CONSUMER_POLLING_INTERVAL` and add the settings from
   `.env.example` that are not present yet.
3. Create and verify a recovery point:

   ```bash
   ./operation/backup.sh
   ./operation/restore-test.sh latest <empty-destination>
   ```

4. Pull and recreate the service:

   ```bash
   ./operation/compose.sh paperless-ngx config --quiet
   ./operation/compose.sh paperless-ngx pull
   ./operation/compose.sh paperless-ngx up -d
   ./operation/compose.sh paperless-ngx logs --tail=200
   ```

5. Run the validation below and confirm the logs report no deprecated or
   removed settings.

Rollback: stop Paperless-ngx, restore its MariaDB database and persistent roots
from the recovery point, check out the previous repository version and start
the service again.

If Keycloak login fails at the callback with `invalid_client`, add
`"token_auth_method":"client_secret_basic"` to the provider `settings` in the
private `PAPERLESS_SOCIALACCOUNT_PROVIDERS` value.

## Keycloak OIDC

Paperless-ngx consumes Keycloak through its supported django-allauth OpenID
Connect provider. Create a dedicated confidential Keycloak client named
`paperless`; never reuse the Nextcloud client or its secret.

Configure the client with:

- client authentication enabled;
- standard authorization-code flow enabled;
- direct access grants disabled;
- exact redirect URI
  `https://<paperless-domain>/accounts/oidc/keycloak/login/callback/`;
- exact web origin `https://<paperless-domain>`;
- scopes `openid`, `profile` and `email`.

Copy the single-line `PAPERLESS_SOCIALACCOUNT_PROVIDERS` example to the private
environment file and replace its public placeholders and dedicated secret.
Do not record the resulting JSON in this repository or command output.

The version-controlled baseline sets social auto-signup and social signup to
false. After controlled validation, the target private policy may set both to
true so a Keycloak identity creates a non-administrator Paperless account on
first login. Keep the local administrator separate and available for recovery.
Existing local accounts must be linked deliberately from **My Profile**; do not
rely on matching names or email addresses to merge privileged accounts.

Because Paperless uses the realm's normal browser flow, a user subject to OTP
in Keycloak receives the same second-factor challenge. Paperless does not own
or separately configure that OTP credential.

SPIKE-002 may enable default SSO redirection and test Keycloak-owned profile
attributes. Regular login remains enabled, group synchronization remains off
and no OIDC claim may grant staff or superuser status during the PoC. See
`services/keycloak/IDENTITY_AUTHORITY_POC.md` for the recovery gate and test
matrix.

## Reverse Proxy

Caddy publishes `CADDY_PAPERLESS_DOMAIN` to `homelab07-paperless-ngx:8000`
from `services/caddy/sites/homelab07.caddy`. The private `PAPERLESS_URL` must
match the public domain. Do not publish a Docker host port. Request bodies are
limited to 2000 MB by the shared route snippet.

### HTTPS scheme behind the proxy

Paperless only sees plain HTTP from the reverse proxy, so without help it
builds absolute links, such as API pagination (`next`, `previous`), with
`http://`. Set in the private environment file:

```dotenv
PAPERLESS_PROXY_SSL_HEADER='["HTTP_X_FORWARDED_PROTO", "https"]'
```

and recreate the service:

```bash
./operation/compose.sh paperless-ngx up -d
```

Paperless trusts this header blindly, so it is safe only when a client cannot
make an insecure request look secure. Verified on 2026-10-22 with the former
proxy and re-verified for Caddy in the Sprint 017 rehearsal:

- Caddy trusts only the Cloudflare ranges as proxies, so it keeps
  Cloudflare's `X-Forwarded-Proto`, which reflects the visitor's real scheme.
- The route only accepts Cloudflare addresses (`cloudflare_proxied` snippet;
  direct origin requests return `403`).
- Caddy redirects plain HTTP to HTTPS, so every request that reaches Paperless
  has crossed TLS at Caddy; a forged `https` value cannot claim more than is
  already true.
- Paperless publishes no host port and is reachable only through the proxy
  network.

Keep all four conditions. If the Cloudflare-only restriction, the HTTPS
redirect or the absence of a host port changes, remove the setting first.

Validation: `GET /api/tags/?page_size=1` through the public route returns
`next` with `https://<paperless-domain>/...`; local login and Keycloak login
still work. Rollback: remove the setting and recreate the service.

## Validation

```bash
./operation/compose.sh paperless-ngx ps
./operation/compose.sh paperless-ngx logs --tail=150
docker port homelab07-paperless-ngx
docker exec homelab07-paperless-ngx document_sanity_checker
docker exec homelab07-valkey valkey-cli -n 1 DBSIZE
```

Validate with synthetic data:

1. Upload a PDF and confirm full-text search.
2. Place an image in `consume` and confirm OCR completes.
3. Confirm the inbox file disappears only after durable ingestion.
4. Recreate the Paperless container and confirm documents and metadata remain.
5. Restart Valkey and verify failure/retry behavior without document loss.
6. Place the same file in `consume` twice and confirm the duplicate is
   rejected.
7. Log in from outside the LAN and confirm the login succeeds without a
   server error.

OIDC validation after linking the PoC account:

1. Confirm local administrator login still succeeds.
2. Authenticate through Keycloak and complete the configured OTP challenge.
3. Confirm the returning identity resolves to the linked Paperless account.
4. Confirm logout completes without a redirect loop.
5. Confirm an unlinked Keycloak user follows the approved private signup
   policy and never receives administrator privileges automatically.
6. Clear `PAPERLESS_SOCIALACCOUNT_PROVIDERS`, recreate the container and
   confirm local-only authentication as the rollback path.

Valkey compatibility is a release gate. If protocol errors occur, stop and
record evidence; do not add Redis silently.

## Backup

A complete recovery point requires the MariaDB database, `data`, `media`, the
pinned repository definition and protected private configuration. Validate a
portable export with:

```bash
./operation/compose.sh paperless-ngx exec -T paperless-ngx \
  document_exporter ../export
```

The exporter and importer should use the same Paperless version. API tokens are
not included and must be recreated.

Sprint 010 captures the database and persistent roots through
`./operation/backup.sh`. Portable export remains an additional compatibility
artifact, not a replacement for the consistent platform recovery point.

## Restore

1. Restore private configuration and the same repository version.
2. Restore the MariaDB database plus `data` and `media`, or prepare a clean
   instance for importer validation.
3. Start MariaDB and Valkey, then Paperless-ngx.
4. For a portable export, run `document_importer ../export` on the matching
   Paperless version.
5. Run `document_sanity_checker` and verify search, originals and archives.

## Security

- Documents are stored unencrypted by Paperless-ngx.
- Protect Rockstor, host access and backups accordingly.
- Use separate administrator and daily-use accounts.
- Use a dedicated OIDC client and secret for Paperless-ngx.
- Enable automatic social signup only as an explicit private policy after
  validation; keep forced SSO disabled until separately approved.
- Keep secrets and real endpoint values in `HomeLab07.private`.
- No host ports, Docker socket, public uploads or anonymous links are enabled.
- Medical exams are uploaded by the token-only `sync-medico` user from the
  separate [Paperless Medical Sync](../paperless-medical-sync/README.md)
  service. Every exam must have an owner.

Container baseline (Sprint 021):

- Starts directly as `PAPERLESS_UID:PAPERLESS_GID` instead of starting its
  init as root, so it needs no capability: `cap_drop: ALL` and no `cap_add`,
  with `no-new-privileges`. In this mode the image skips user remapping,
  ownership changes and bytecode compilation, and cannot install extra OCR
  languages at start; the default Spanish and English languages are part of
  the image.
- `mem_limit: 2g` and `pids_limit: 256`. Observed usage on the target host is
  about `810 MiB` and `29` processes. In rehearsal, the OCR of an 80-page
  scanned document peaked at about `1 GiB` of process memory.
- Exception: the root file system stays writable (`read_only` is not set).
  OCR works in `/tmp`, which reached about `830 MiB` for that document and
  grows with page count and resolution. A `tmpfs` `/tmp` would count against
  the memory limit and fail large documents once full.

## Related Sprint

- Sprint 006 — Paperless-ngx
- Sprint 011 — Identity Platform foundation
- Platform Enhancement — Paperless-ngx OIDC consumer
- Platform Enhancement — Paperless-ngx 3 upgrade
- Sprint 015 — Medical Records Ingestion (`PAPERLESS_IGNORE_DATES`)
- SPIKE-002 — Identity Source of Truth and SSO Experience
- Sprint 021 — Host and Container Hardening
