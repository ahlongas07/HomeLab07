# Nextcloud PoC

## Purpose

Nextcloud provides the active Files-focused collaboration service using the
shared HomeLab07 platform.

## Responsibilities

- Browser, WebDAV, desktop and mobile file access.
- File and folder sharing, versions and deleted-file recovery.
- Administrative filesystem reconciliation through `occ files:scan`.
- Group access to two NAS libraries through Local external storage.
- Consumption of shared MariaDB, Valkey and reverse-proxy capabilities.

Nextcloud does not own DNS, TLS, database infrastructure, cache
infrastructure, backup automation or unrelated NAS shares.

## Technology

| Capability | Selection |
|---|---|
| Application and cron | `nextcloud:33.0.11-apache`, pinned by digest |
| Database | Shared MariaDB 11.4 |
| Distributed cache and locking | Shared Valkey 8 |
| Local cache | APCu from the official image |
| Publication | Caddy, proxied by Cloudflare |
| Persistence | Dedicated Rockstor share |

The image uses a stable patch tag pinned by its multi-architecture index
digest; see the implementation notes for the reviewed versions.

## Directory Structure

```text
services/nextcloud/
├── .env.example
├── IMPLEMENTATION_NOTES.md
├── README.md
├── apache/
│   └── mpm-prefork.conf
├── compose.yaml
└── php/
    └── redis-session.ini
```

The private NAS path uses this layout:

```text
${NEXTCLOUD_ROOT}/
├── html/    # installation, generated configuration, apps and themes
└── data/    # user content and Nextcloud data marker
```

Both mounts are shared by the web and cron containers, together with the two
external libraries described below. Only the web container
joins `homelab07-proxy`; neither service publishes host ports.

## Configuration

Create the private file outside this repository:

```bash
mkdir -p ../HomeLab07.private/env
cp services/nextcloud/.env.example ../HomeLab07.private/env/nextcloud.env
```

Replace every placeholder. Real paths, domains and credentials must remain in
`HomeLab07.private/`.

Nextcloud requires `trusted_proxies` to contain IP addresses or CIDR ranges;
Docker service names are not accepted. Obtain the private proxy-network CIDR
on the target host:

```bash
docker network inspect homelab07-proxy \
  --format '{{(index .IPAM.Config 0).Subnet}}'
```

Store that result only in the private environment file as
`NEXTCLOUD_TRUSTED_PROXIES`. Trusting the shared proxy network assumes that
membership of `homelab07-proxy` remains controlled by the platform. Recreate
the subnet value if the network is ever recreated.

The Nextcloud image's Apache `remoteip` takes the client address from
`X-Real-IP` for requests from private networks; Caddy sets it to the visitor
address from `CF-Connecting-IP` (Sprint 018). As a second layer, if Apache
ever passes the proxy address through, Nextcloud reads `CF-Connecting-IP`
itself, because `X-Forwarded-For` ends with a Cloudflare address:

```bash
docker exec --user www-data homelab07-nextcloud \
  php occ config:system:set forwarded_for_headers 0 --value=HTTP_CF_CONNECTING_IP
```

The setting is stored in `config.php` on the application volume and is part of
the backup. Brute-force protection and logs then see each visitor.

Valkey (Redis protocol) holds the distributed cache, file locking and PHP
sessions. The cache and locking settings live in `config.php` on the
application volume; PHP sessions use the versioned
`php/redis-session.ini`, mounted read-only. `REDIS_HOST` is deliberately not
set: with it, the image entrypoint rewrites that file at every start, which
fails because the container runs as `www-data` (Sprint 021).

New installation only: without `REDIS_HOST`, a new Nextcloud instance does not
configure Redis by itself. After the first start, set it once:

```bash
occ() { docker exec --user www-data homelab07-nextcloud php occ "$@"; }
occ config:system:set redis host --value=homelab07-valkey
occ config:system:set redis port --value=6379 --type=integer
occ config:system:set memcache.distributed --value='\OC\Memcache\Redis'
occ config:system:set memcache.locking --value='\OC\Memcache\Redis'
```

A restore does not need this step, because `config.php` comes from the
backup.

Create `${NEXTCLOUD_ROOT}/html` and `${NEXTCLOUD_ROOT}/data` on the dedicated
Rockstor share. Do not point either path at OwnCloud data or an existing NAS
share.

`utf8mb4` with `utf8mb4_general_ci` follows the documented Nextcloud database
creation pattern and is compatible with the shared MariaDB service. Confirm it
on the target before provisioning:

```sql
SHOW COLLATION LIKE 'utf8mb4_general_ci';
```

## Deployment

Provisioning remains explicit:

```bash
./operation/nextcloud-storage-check.sh
./operation/compose.sh mariadb up -d
./operation/nextcloud-db-create.sh
./operation/compose.sh nextcloud up -d
```

The official image performs non-interactive installation because the private
environment supplies database and initial administrator values. Do not install
the recommended application bundle through the first-run UI.

After installation, run administrative commands as `www-data`:

```bash
docker exec --user www-data homelab07-nextcloud php occ status
docker exec --user www-data homelab07-nextcloud php occ background:cron
docker exec --user www-data homelab07-nextcloud php occ app:list --enabled
```

Review the inventory before disabling optional apps. Mandatory shipped apps
must remain enabled. For each approved optional app:

```bash
docker exec --user www-data homelab07-nextcloud \
  php occ app:disable <optional-app-id>
```

No application directory may be removed manually.

## External Libraries

Two existing NAS folders are published to Nextcloud groups as Local external
storage. They hold the original data, so they are not part of the Nextcloud
data tree or of its backup.

| Library | Private path variable | Container path | Nextcloud group |
|---|---|---|---|
| Private | `NEXTCLOUD_LIBRARY_PRIVATE_PATH` | `/mnt/homelab07/library-private` | `private` |
| Family | `NEXTCLOUD_LIBRARY_FAMILY_PATH` | `/mnt/homelab07/library-family` | `familia` |

The mount points shown to users and the real paths stay in private
configuration. Users add files through the Nextcloud UI, so both libraries are
mounted read-write in the web and cron containers. The libraries were
previously reached over SFTP to the platform host with host credentials stored
in Nextcloud; that access is removed (see the implementation notes).

Host requirements, applied by the project owner as `root` before deployment:

1. The folders keep their owner and mode; `www-data` (UID 33 in the official
   image) receives access through ACLs, so file sharing and direct NAS access
   are unchanged:

   ```bash
   setfacl -R -m u:33:rwX -m d:u:33:rwX <library-path>
   ```

2. The NAS share that holds the libraries has scheduled read-only Btrfs
   snapshots in the NAS management interface, daily with at least seven
   retained. A compromised Nextcloud can change or delete library files but
   cannot reach the snapshots, which are the recovery path for the libraries.

Nextcloud configuration, stored in `config.php` and the database on the
application volume:

```bash
occ() { docker exec --user www-data homelab07-nextcloud php occ "$@"; }
occ config:system:set files_external_allow_create_new_local --value=true --type=boolean
occ files_external:create '<mount-point>' local null::null \
  -c datadir=/mnt/homelab07/library-private
occ files_external:applicable --add-group=private <mount-id>
occ files_external:option <mount-id> previews true
occ files_external:option <mount-id> enable_sharing false
occ files_external:option <mount-id> filesystem_check_changes 1
occ files:scan --path='<user>/files/<mount-point>'
```

Repeat for the family library with its container path and group. Validate
that `occ files_external:list` shows only `Local` storages, that `www-data`
can create and delete a test file in each container path, and that the
Nextcloud log records no `Login failed` from the cron after the next run.

## Reverse Proxy

Caddy publishes `CADDY_NEXTCLOUD_DOMAIN` to `homelab07-nextcloud:80` from
`services/caddy/sites/homelab07.caddy`, with forced HTTPS and HTTP/2. The real
domain remains private. Confirm generated proxy settings with:

```bash
docker exec --user www-data homelab07-nextcloud php occ config:list system
```

## Minimal Profile And Branding

The PoC covers Files only. Talk, Mail, Calendar, Contacts, Office, AI and
other optional Hub applications remain out of scope. External Storage is used
only for the two Local libraries above.

The web container mounts the existing version-controlled HomeLab07 assets
read-only at `/opt/homelab07-branding`. Apply them through supported commands:

```bash
docker exec --user www-data homelab07-nextcloud \
  php occ theming:config name "HomeLab07"
docker exec --user www-data homelab07-nextcloud \
  php occ theming:config slogan "Build • Host • Automate"
docker exec --user www-data homelab07-nextcloud \
  php occ theming:config primary_color "#1f7a8c"
docker exec --user www-data homelab07-nextcloud \
  php occ theming:config logo /opt/homelab07-branding/logo.svg
docker exec --user www-data homelab07-nextcloud \
  php occ theming:config favicon /opt/homelab07-branding/favicon.svg
docker exec --user www-data homelab07-nextcloud \
  php occ theming:config background /opt/homelab07-branding/imagen.png
```

Record every command and result in `IMPLEMENTATION_NOTES.md` during runtime
evaluation.

## Validation

Static and shell validation:

```bash
docker compose --env-file services/nextcloud/.env.example \
  -f services/nextcloud/compose.yaml config
bash -n operation/nextcloud-*.sh operation/start.sh operation/stop.sh \
  operation/status.sh
```

Runtime validation:

```bash
./operation/compose.sh nextcloud ps
./operation/compose.sh nextcloud logs
docker port homelab07-nextcloud
docker exec --user www-data homelab07-nextcloud php occ status --output=json_pretty
docker exec --user www-data homelab07-nextcloud php occ setupchecks
docker exec --user www-data homelab07-nextcloud php occ config:list system
docker exec --user www-data homelab07-nextcloud php occ encryption:status
docker exec --user www-data homelab07-nextcloud php occ background-job:list
```

Expected security properties:

- no published host ports;
- web joins only internal and proxy networks;
- cron joins only the internal network;
- server-side encryption reports disabled;
- APCu is local cache and Valkey is distributed cache and file locking;

For a controlled external addition while Nextcloud is stopped, place a
synthetic file inside one PoC user's `files/` directory, restore ownership,
start the service and run:

```bash
docker exec --user www-data homelab07-nextcloud \
  php occ files:scan --path='<user>/files/<relative-path>'
```

External writes are a recovery operation, not a normal workflow.

## Backup

A consistent PoC backup includes `${NEXTCLOUD_ROOT}/html`,
`${NEXTCLOUD_ROOT}/data`, a MariaDB dump, the pinned repository definition and
the private configuration through its approved private backup process.

1. Enable maintenance mode.
2. Stop both Nextcloud containers.
3. Dump the Nextcloud database using private credentials without printing them.
4. Snapshot or archive both NAS directories from the same recovery point.
5. Disable maintenance mode only after the application is restarted.

User files alone are not a complete Nextcloud backup.

The external libraries are outside this backup: they are protected by the
scheduled snapshots of their NAS share and by the separate backup of that
share.

## Restore

1. Keep Nextcloud stopped.
2. Restore `html`, `data` and the independent Nextcloud database from one
   consistent recovery point.
3. Deploy the same pinned image version.
4. Validate ownership, permissions and `.ocdata`.
5. Start Nextcloud and run `occ maintenance:repair` if required by the pinned
   version's official restore guidance.
6. Verify checksums, users, shares, versions, cron and branding.

Sprint 010 centralizes encrypted backup and disposable restore through
`./operation/backup.sh` and `./operation/restore-test.sh`. The component steps
above remain the application-level recovery contract.

## Upgrade

Maintenance upgrades stay on the pinned major branch and are pinned by tag
and digest. The official image runs `occ upgrade` when it starts a newer
version. Nextcloud does not support downgrades: once the database has been
upgraded, rollback means restoring the pre-upgrade recovery point. Proposed
versions, advisories and compatibility are recorded in
[IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md).

Keep evidence sanitized and in the private evidence location
(`<evidence-dir>`); never store user names, domains or `config.php` content
in Git.

**Order matters.** Create the recovery point before the new pin reaches the
NAS, so the recovery point and the running version always match. `backup.sh`
restarts the containers it stopped with `docker compose start` and never
recreates them, so it cannot apply a new pin by itself.

1. Pre-checks, on the current repository revision:

   ```bash
   ./operation/backup-preflight.sh
   ./operation/security-audit.sh
   docker exec --user www-data homelab07-nextcloud php occ status --output=json
   docker exec --user www-data homelab07-nextcloud php occ app:list --enabled --output=json \
     | jq -S '.enabled | keys' > <evidence-dir>/nextcloud-apps-before.json
   ```

2. Recovery point, still on the current revision:

   ```bash
   ./operation/backup.sh
   ./operation/restore-test.sh latest <empty-restore-dir>
   ```

   Confirm that the disposable restore contains Nextcloud state, using counts
   only, then delete it because it holds private configuration:

   ```bash
   find <empty-restore-dir> -path '*/html/config/config.php' | wc -l
   find <empty-restore-dir> -path '*/data/.ocdata' | wc -l
   grep -c '^CREATE DATABASE.*`<nextcloud-database-name>`' \
     "$(find <empty-restore-dir> -name mariadb-all.sql)"
   rm -rf -- <empty-restore-dir>
   ```

   Each count must be at least `1`, and the database count exactly `1`.

3. Deploy the reviewed revision that changes the pin for both `nextcloud` and
   `nextcloud-cron`:

   ```bash
   git pull
   ./operation/compose.sh nextcloud config --quiet
   ```

4. Upgrade:

   ```bash
   ./operation/compose.sh nextcloud pull
   ./operation/compose.sh nextcloud up -d
   ./operation/compose.sh nextcloud logs --tail=200 nextcloud
   ```

   Wait until the health check reports `healthy`; the first start copies the
   new code and runs the database migration.

5. Validation:

   ```bash
   occ() { docker exec --user www-data homelab07-nextcloud php occ "$@"; }
   occ status --output=json          # new version, maintenance false, needsDbUpgrade false
   occ db:add-missing-indices
   occ db:add-missing-columns
   occ db:add-missing-primary-keys
   occ integrity:check-core          # must report no modified or missing file
   occ app:list --enabled --output=json | jq -S '.enabled | keys' \
     | diff <evidence-dir>/nextcloud-apps-before.json -
   occ setupchecks
   ./operation/security-audit.sh
   ```

   The application diff must be empty and `setupchecks` must show no new error.
   Then validate in the browser and clients: local administrator login with
   2FA, Keycloak login, upload, download, a share link, desktop or mobile sync
   and an image preview. Confirm that cron ran after the upgrade
   (`occ config:app:get core lastcron` shows a recent Unix time) and that
   `status.php` through the published route reports the new version.

6. Security scan and comparison with the previous run, as described in
   [Comparing an image between scan runs](../../docs/security/VULNERABILITY_MANAGEMENT.md#comparing-an-image-between-scan-runs)
   with the image prefix `nextcloud:`:

   ```bash
   ./operation/security-scan.sh scan
   ```

Update non-shipped applications such as `user_oidc` separately, after the
server upgrade has been validated.

Rollback, decided during validation because files uploaded after the upgrade
are lost:

1. Stop Nextcloud and its cron container:

   ```bash
   ./operation/compose.sh nextcloud stop
   ```

2. Restore `html`, `data` and the Nextcloud database from the pre-upgrade
   recovery point following
   [`docs/backup/DISASTER_RECOVERY.md`](../../docs/backup/DISASTER_RECOVERY.md).
3. Revert the pin to the previous tag and digest from the implementation
   notes, deploy that revision and start the service:

   ```bash
   ./operation/compose.sh nextcloud up -d
   ```

4. Repeat the validation in step 5 against the previous version.

## Historical Recovery

The retired OwnCloud repository implementation is preserved by the
`v0.6.0-collaboration-platform` tag. Restoring that version is a reviewed
redeployment operation; it must not reuse or modify Nextcloud state. OwnCloud
database, NAS and private configuration retirement are separate operations and
are not performed by this repository change.

## Security

- Credentials and environment-specific values remain outside Git.
- Server-side encryption remains disabled to preserve direct NAS recovery.
- Nextcloud is the normal writer to its data tree.
- External libraries use Local storage through container mounts; Nextcloud
  stores no host credentials and makes no SSH connection to the host.
- The service has no direct public port.
- `no-new-privileges` is applied to both containers.

Container baseline (Sprint 021):

- `nextcloud` starts directly as `www-data` (`user: "33:33"`) with
  `cap_drop: ALL` and no `cap_add`. `REDIS_HOST` is not set and the PHP
  session file is versioned (see Configuration), because the entrypoint
  cannot write the PHP configuration directory as `www-data`. Apache binds port `80` through the
  network-namespaced sysctl `net.ipv4.ip_unprivileged_port_start: 0`, which
  applies only inside the container. The image entrypoint supports a non-root
  start, including installation and upgrades, because the application and
  data trees are owned by UID `33`.
- `nextcloud-cron` keeps `busybox crond` as root, because `crond` must switch
  to `www-data` to run `cron.php`; as a non-root user it fails with
  `can't set groups` and never runs the job. It drops every capability except
  `SETUID` and `SETGID`, and `no-new-privileges` stays on. Without
  `DAC_OVERRIDE`, root in this container cannot bypass file permissions.
- Migration from a root start, done once on 2026-12-04: the entrypoint's
  `/var/www/html/nextcloud-init-sync.lock`, left owned by root by earlier
  starts, blocks a non-root start (`cannot create ... Permission denied`, the
  container restarts in a loop). Remove it as `www-data` before the first
  non-root start; the entrypoint recreates it owned by UID `33`:

  ```bash
  docker exec -u www-data homelab07-nextcloud rm /var/www/html/nextcloud-init-sync.lock
  ```

  Every other file in the application and data trees must stay owned by UID
  `33`.
- The external libraries keep working unchanged: every process that reads
  or writes them already runs as UID `33`, which the host ACLs grant.
- Limits: `mem_limit: 2g` and `pids_limit: 256` for `nextcloud`, `mem_limit:
  1g` and `pids_limit: 64` for `nextcloud-cron`. Observed usage on the target
  host is about `190 MiB` and `10` processes for the web container and
  `72 MiB` for the cron container; PHP requests are limited to
  `PHP_MEMORY_LIMIT`.
- Apache runs at most `10` workers (`apache/mpm-prefork.conf`, mounted
  read-only; the image default is `150`). Opening a folder of new photos
  requests every thumbnail at once, and each worker that generates one holds
  about `100 MiB`. On 2026-12-07 this filled the `2g` limit and the host swap
  and slowed the whole host until the container was restarted. Rehearsed with
  160 simultaneous previews of new 12-megapixel photos, `2g` without swap and
  three CPUs:

  | Workers | Previews served | Process memory peak | Out-of-memory kills | Time |
  |---|---|---|---|---|
  | `10` | 160 | `1042 MiB` | 0 | 149 s |
  | `15` | 160 | `1591 MiB` | 0 | 115 s |
  | `25` | 137 | not measured | 23 | 111 s |
  | `40` | 110 | not measured | 49 | 326 s |

  While a folder of new photos is processed, other Nextcloud requests wait for
  a free worker. Generated previews are stored and not computed again. Repeat
  the rehearsal before raising the workers or lowering `mem_limit`.
- Exception: the root file systems stay writable (`read_only` is not set).
  The image entrypoint and PHP write to paths in the image, and the
  application tree is updated in place on upgrades.

## Keycloak OIDC PoC

Sprint 011 adds Keycloak as an optional external identity provider through the
supported Nextcloud `user_oidc` application. Password login and the local
administrator remain enabled during the PoC. Automatic user provisioning,
group synchronization, mandatory redirects and MFA are not enabled until
claims, rollback and emergency access have been validated.

The sanitized operator sequence and acceptance tests are maintained in
`services/keycloak/IMPLEMENTATION_NOTES.md`; issuer, client identifier and
client secret remain private.

SPIKE-002 evaluates Keycloak as the bounded source of truth for supported
profile claims, Nextcloud auto-provisioning and default OIDC redirection. The
reproducible operation and runtime matrix are documented in
`services/keycloak/IDENTITY_AUTHORITY_POC.md`. Local emergency login remains a
required control and group-to-administrator mapping is not approved.

## Related Sprint

- Sprint 005 — Collaboration Platform
- Sprint 011 — Identity Platform
- SPIKE-002 — Identity Source of Truth and SSO Experience
- SPIKE-001 — Collaboration Architecture Evaluation
- POC-001 — Nextcloud Files Platform Validation
- Sprint 021 — Host and Container Hardening
