## [Unreleased]

### Security

- Apply one hardening block to the five HomeLab07 Python images (food log, AI
  reader, OCR score, medical and quote sync): pin the fixed `busybox`,
  `busybox-binsh` and `ssl_client` releases, and remove SQLite, `apk` and
  unused Python modules while keeping the package record for scans. The rebuilt
  images report no high or critical finding.
- Harden the platform host and containers (Sprint 021):
  - SSH accepts only public keys for every account, including `root`, through
    a HomeLab07 drop-in; a recovery key is stored off the host.
  - `firewalld` with a HomeLab07 LAN zone and a policy that rejects traffic
    from Docker bridges to host services. A boot unit,
    `homelab07-firewall.service`, starts it after the NAS management layer,
    which disables it on every boot, and before Docker. Homebridge external
    accessory ports are fixed to `52100-52150`.
  - `rpcbind` disabled. `/etc/docker/daemon.json` is kept, because it is the
    package default from which the NAS management layer generates the
    file the Docker daemon loads.
  - Every container drops all capabilities and sets `no-new-privileges`, with
    memory and PID limits. The landing page runs nginx as UID `101` on port
    `8080`; MariaDB, Paperless-ngx and Nextcloud start as their own users.
    Nextcloud versions its PHP session file and no longer sets `REDIS_HOST`.
    Homebridge runs as root without capabilities and with the image's avahi
    disabled. Jellyfin uses a read-only root file system. The approved
    exceptions are Caddy `NET_BIND_SERVICE`, the Nextcloud cron `SETUID` and
    `SETGID`, and writable root file systems for six services.
  - The Paperless and MariaDB data roots are mode `750`.
  - The security audit checks the container baseline and its exceptions, the
    firewall, `rpcbind`, SSH methods and container-to-host isolation.
  - New living specification `specs/platform-host.md`.
- Replace the two Nextcloud group libraries, configured in the UI as SFTP
  storages to the platform host with the host `root` credentials, with Local
  external storage on read-write container mounts (`NEXTCLOUD_LIBRARY_*`).
  `www-data` gets access through ACLs and scheduled Btrfs snapshots of the
  NAS share protect the libraries. Nextcloud no longer stores host
  credentials or connects to host SSH, which also stops about 194 `Login
  failed` log entries per day from the cron background scan and keeps the
  libraries working under Sprint 021.
- Restrict the Keycloak administration console and Admin REST API to the LAN:
  the public identity route answers `403` under `/admin`, and a new Caddy LAN
  administration site (`sites/admin-lan.caddy`) serves them on port 9443,
  bound to the private LAN address (8443 is taken by the NAS management
  interface), to private sources only, with a
  certificate from Caddy's internal CA (`default_sni` for IP access,
  `skip_install_trust`). Keycloak uses it as `KC_HOSTNAME_ADMIN`, which
  requires `KEYCLOAK_HOSTNAME` to be a full URL. The security
  audit checks the mapping, the source restriction and the public denial,
  excludes the short-lived internal certificates from the expiry check and
  adds `EXT-ADMIN-LAN`. Rehearsed on an isolated copy of the Keycloak database
  on 2026-11-09.

### Removed

- Decommission Nginx Proxy Manager (Sprint 017): remove its service
  directory, `operation/npm-access-audit.sh`, its Trivy exception and every
  backup, preflight, restore test and security audit reference. On the
  platform host, its container, images, `npm_db` database, `npm_user` account,
  data and private environment were removed; snapshots up to 2026-11-05 keep
  its final state.

### Added

- Add the food log service (Sprint 025): the owner registers meals by telling
  the assistant from the phone. A remote MCP connector, signed in through
  Keycloak, writes and reads; a read-only API with its own token serves the
  assistant's project threads. The server calculates nutrients and totals,
  shows how much is estimated, keeps deleted entries 30 days, answers retries
  without duplicates and audits every write. Data in its own MariaDB database
  with three users: schema, connector and read-only. The connector was first
  proven with a disposable service on the final route.

- Add the Paperless AI reader (Sprint 024): on the owner's request tag, it
  reads a medical document with the accepted provider, thinking off, and
  proposes the text as a Paperless note; the content changes only after the
  owner accepts that unchanged note, with an origin line, and the previous
  content is kept in private evidence for `restore`. Seven owner-owned AI
  tags are the controls; daily and pending-review limits; failures never
  retry by themselves; logs and metrics hold no text. The provider's official
  SDK is pinned by hash. `model-init` reconciles its account, the tags and the
  workflow; the medical agent views only the AI read tag. The score job
  publishes each document's AI state; **Paperless OCR Quality** shows AI
  reading counts, an AI state column and the AI reading documents; the
  Operations dashboard and the batch alerts include the reader. The host
  firewall policy `hl07-ai-egress` limits its outbound traffic to the
  provider's published ranges on 443, checked by
  `operation/ai-provider-ranges-check.sh` and the security audit; the
  `ai-reader` access-check profile proves its reach. The backup stops it
  around Paperless and treats it as optional: without its container, the
  preflight warns instead of failing.

- Score how well Paperless-ngx reads every document (Sprint 023): the
  `paperless-ocr-score` container checks Paperless for changes every hour,
  scores at least once a day and gives each document a score from 0 to
  100, a traffic-light colour and a reason, from density, recognizable words,
  noise, lab structure and the PDF's own text layer, without AI and without
  writing to Paperless. The first score of each document is kept as its
  local OCR baseline. A private report lists every document; the
  **Paperless OCR Quality** dashboard shows counts and the numbers of the
  documents to act on, with links that open them in Paperless. The job uses
  a view-only account reconciled by `access-init`, with its own
  `paperless-access-check.sh ocr-score` profile, and reports its status on
  **Operations** and through the batch failure and staleness alerts.
  Score version 2 adds the `monitoring` kind for device readings, without
  the lab structure rule; the dashboard shows each signal of the documents
  to review, documents by format and colour, and the score distribution.
  Score version 3, from the calibration on 10 hand-transcribed documents,
  scores born-digital PDFs by their own text layer, caps images at yellow and
  keeps documents the owner lists as mostly image yellow (`image_only`).
- Render Grafana dashboards that hold a private value from templates at
  start (`grafana/dashboard-templates/`, `GRAFANA_PAPERLESS_URL`); the
  dashboard provider reads one tmpfs folder that links the static dashboards.
- Review the date of archived exams after every medical sync: an exam whose
  month or year differs from the sample date in its report is logged, counted
  and raises a Grafana alert; ids accepted by the owner are excluded
  (`SYNC_DATE_ACCEPTED`, Sprint 022).
- Reconcile the view-only access of the `cotizaciones-lectores` group with
  `quote-sync readers-init`, give documents without an uploader a default owner
  with `operation/paperless-owner-init.sh`, and extend
  `paperless-access-check.sh` with that group's profile, a failure for objects
  without owner and a private allowlist of custom field names (Sprint 022).
- Manage the match rules of medical tags and laboratories from private
  configuration (`SYNC_TAG_RULES`, `SYNC_CORRESPONDENT_RULES`), add the `Resumen`
  document type and add `retag-preview` and `retag`, which add missing
  categories, laboratories and analyte-group tags to archived exams
  (Sprint 022). `sync-medico`
  gains `view_correspondent`, without which Paperless never assigned one.
- Add Sprint 020 Paperless quote sync (`services/paperless-quote-sync`): a
  standard-library container that archives the quote PDFs the JuanchoAI API
  writes to a NAS folder into Paperless-ngx as `juanchoai`, enforcing the
  shared file-name contract, identifying each quote by the `Work Item` field
  and SHA-256, confirming uploads without `/api/tasks/`, and reporting
  rejected, conflict and failure files as unresolved until acknowledged. Adds
  its metrics, three Grafana alerts, the quote archive specification, backup
  quiescing and recovery coverage, and the `juanchoai` access check now
  verifies ownership of visible documents instead of requiring none.
- Add Sprint 019 Paperless user isolation: `model-init` shares with the
  medical read-only users only the contract tags and the exam owner's
  correspondents and exams, never changes objects of another owner (including
  same-named tags), and warns about unowned documents, tags, correspondents
  and document types. Add the one-off `reader-cleanup` command,
  `operation/paperless-access-check.sh` (ISO-02 to ISO-06), the JuanchoAI
  access record and the Paperless-ngx 3.3.4 permission findings. The sync
  image tag becomes `sprint-019`.
- Add a **Critical conditions** row to the NAS Command Center that shows each
  condition of `homelab07_nas_critical_condition` on its own, so a `Critical`
  decision shows its cause.
- Publish the JuanchoAI rates mock (`juanchoai-rates-mock:8080`), a public,
  read-only service with simulated data, through Caddy as
  `CADDY_RATES_MOCK_DOMAIN`, with the shared Cloudflare-only and origin pull
  protections; the service rate-limits by `X-Real-IP`.
- Add Sprint 018 origin trust hardening: zone-level Authenticated Origin
  Pulls verified by Caddy against a private CA (staged from
  `verify_if_given` to `require_and_verify`), security audit controls for the
  origin pull certificate, the TLS-ALPN challenge disabled behind Cloudflare,
  and the visitor address from `CF-Connecting-IP` sent as `X-Real-IP`, which
  the Nextcloud image's Apache `remoteip` uses, with Nextcloud trusting the
  current proxy network.
- Add the Sprint 017 Caddy reverse proxy (`services/caddy`): official Caddy
  2.11.7 pinned by digest, version-controlled Caddyfile and routes, a
  Cloudflare-only origin snippet with forwarded-header parity, HSTS and forced
  HTTPS on every route (including identity), non-root runtime with only
  `NET_BIND_SERVICE`, no administration listener and sanitized access logs.
  Add `operation/cloudflare-ranges-check.sh`. The lifecycle, security audit,
  backup, restore test, platform metrics and log ingestion move from Nginx
  Proxy Manager to Caddy; Nginx Proxy Manager is retired but kept stopped as
  the rollback path until its decommission. Add the reverse proxy living
  specification and correct the edge policy: every route, including media, is
  proxied by Cloudflare.
- Add Sprint 016 external application security scan targets: private
  per-application definitions under `security-scan-targets/`, Compose
  discovery on every run, the same Trivy, Gitleaks and SBOM coverage per
  target, and target isolation, so a failing external target is recorded
  without blocking HomeLab07 evidence. Manifest contract 1.4.0 stores reports
  under per-target paths. Security finding metrics gain a `target` label, with
  new per-target status and uncovered-container metrics; both dashboards gain
  a `Security target` selector and Operations gains target status and
  coverage panels. A new alert reports failed external targets, and the
  Gitleaks alert names its target. Preflight warns about containers that were
  not created from a scanned Compose definition.
- Add reviewed, expiring security scan exceptions for confirmed false
  positives: `security/trivyignore.yaml` for upstream test keys in the Nginx
  Proxy Manager image and the public Azure emulator key bundled with
  Nextcloud, and `security/gitleaksignore` for two Git history matches of the
  Valkey image reference. The scan preflight requires both files and fails on
  expired Gitleaks exceptions.
- Add an "Actionable security findings by image" table to the Operations
  dashboard, fed by the new `homelab07_security_image_fixable_findings`
  metric with the same counting rules as the totals. Batch metric labels may
  now contain `/`.

- Add the Sprint 015 medical records ingestion: a dedicated
  `paperless-medical-sync` container (Python standard library and pinned
  `qpdf`) that uploads exams from a read-only NAS folder through the
  Paperless-ngx API v10 with type, tags, date, title and decrypted PDFs, never
  modifying the originals; an idempotent `model-init` data model with the
  `sync-medico` service user and ownership workflow; batch metrics with failure
  and 48-hour stale alerts.
- Document read-only medical agent access through the public route with an
  API token: client User-Agent requirement, onboarding, token rotation and
  revocation; `model-init` empties reader groups.
- Pass `PAPERLESS_PROXY_SSL_HEADER` to Paperless-ngx so API pagination links
  use `https` behind the Cloudflare-only, Force SSL proxy route.
- Add read-only Paperless users to the medical data model
  (`SYNC_READER_USERNAMES`): `model-init` reconciles them to view-only
  rights, shares the contract objects and the exam workflow with them and
  merges view access into other tags, correspondents and existing exams.
- Trigger the medical sync on settled source-folder changes through
  standard-library `stat` polling, with deferral of files still being copied
  and the start-up and daily runs kept as fallback.
- Add `medical-sync preview` to check dates, categories and titles before the
  first load without contacting Paperless, and standard-library tests for the
  watcher.
- Add the medical sync status, last-success age and files-by-result table to
  the existing Operations dashboard.
- Add the medical records ingestion living specification and the Sprint 015
  closure record.
- Scan locally built images, such as the Paperless medical sync, as
  `docker save` archives instead of failing on a remote lookup; the scan
  manifest (contract 1.2.0) records each image's source and local image ID.
- Stop and restore the medical sync around the platform backup, add it to the
  image inventory, preflight runtime list and recovery documentation. The
  original exam folder stays outside Restic and is protected by the NAS data
  backup.

- Add the Sprint 014 NAS Command Center implementation with a provisioned
  dashboard and an explicit four-state health decision over existing evidence.
- Add required-evidence freshness handling and controlled validation for the
  `Critical > Unknown > Degraded > Healthy` precedence contract.
- Add SPIKE-003 to evaluate a 15-second NAS health command center, richer
  read-only storage and operation evidence, observability self-health, and
  gated exporter or functional-probe candidates.

### Fixed

- Keep the searchable text of born-digital PDFs in Paperless-ngx: archive files
  are PDF instead of PDF/A (`PAPERLESS_OCR_OUTPUT_TYPE=pdf`), because the
  conversion separated the letters of some reports (Sprint 022).
- Stop the backup from rewriting the Git index: run as `root`, its `git status`
  left `.git/index` readable only by `root`, and the operator could no longer
  pull on the platform host.
- Limit the Nextcloud Apache server to 10 workers with a versioned
  `apache/mpm-prefork.conf`. With the image default of 150, opening a folder of
  new photos exceeded the `2g` limit set in Sprint 021, filled the host swap
  and slowed the whole host on 2026-12-07.
- Paperless quote sync: a run that fails before completing (invalid token,
  missing Paperless object or an HTTP error at any step) no longer publishes
  zero pending and unresolved files, which silenced the pending and review
  alerts exactly while Paperless was failing, and no longer waits for the
  daily run: it keeps the values of the last completed run, exits with the
  retry status and runs again after `QUOTE_RETRY_SECONDS`. Add the "Quote
  archive sync failing" alert (latest run failing for 15 minutes) with its
  runbook, keep the heartbeat during confirmation polling so a long run is not
  reported as down, and cover the three cases with unit tests.
- The observability preflight checks `HOMELAB07_PROXY_LOG_ROOT` instead of
  the former `HOMELAB07_NPM_LOG_ROOT`, which made it fail since the Caddy
  cutover.
- Fix the NAS Command Center swap condition, which kept the NAS state at
  Degraded whenever swap existed: `and` returned the swap size instead of the
  comparison result.

- Read the Btrfs scrub start time from the current `btrfs scrub status` output
  (`Scrub started:`). The scrub age was always reported as 0, so the NAS
  Command Center never showed a fresh scrub and the 30-day stale scrub
  condition could not trigger. The stale threshold is now 35 days so a
  monthly scrub does not show as stale in 31-day months, and the scrub
  schedule of both pools is documented.
- Fix the "Fast collector metrics are stale" alert: its expression dropped
  the metric name and produced duplicate Platform and Rockstor series, so the
  rule never evaluated and fired permanently through its error state.
- Let Grafana install and update its default plugins with a read-only root
  filesystem by moving the bundled plugin path into the data directory, and
  provision an empty plugin directory so start-up no longer logs errors.
- Show actionable vulnerability counts on the Operations dashboard and the
  NAS Command Center security posture panel: findings
  with a published fix, deduplicated per image, CVE and package and excluding
  kernel header packages; raw totals remain in the private scan report
  (scan manifest contract 1.3.0).

- Restart the containers stopped by `backup.sh` with `docker compose start`
  instead of `up -d`, so a backup never recreates services or applies an
  image pin already present in the repository.

### Changed

- Update the Nextcloud image to the 2026-12-17 rebuild of the same
  `33.0.12-apache` tag (`sha256:f5d396a9…`, amd64 `sha256:457fcad5…`): PHP
  8.4.29, Apache 2.4.72 and a fixed `libc6`; fixable findings move from 7
  critical and 214 high to 2 high. Nextcloud, its configuration and the
  versioned worker limit are unchanged.
- Update the shared MariaDB image to the 2026-12-16 rebuild of the same
  `11.4.14` tag (`sha256:a106fece…`, amd64 `sha256:2d865606…`): a fixed
  `libc6`, two high findings fewer. MariaDB is unchanged.
- Close Sprint 024 after its pilot on five medical documents: three accepted
  with every number exact, two rejected, one as the control, for invented
  text. The reader keeps a state set in a check although Paperless applies
  bulk tag changes in the background, and finds its proposal note by reading
  the notes again.

- Close SPIKE-004: paperless-gpt is not adopted and stage 2 does not run;
  reviewed AI reading of poorly read medical documents is proposed as
  Sprint 024, an own service with a human check of every number, updated
  with the Paperless team review.
- Record the SPIKE-004 stage 1 findings from the synthetic lab:
  paperless-gpt v0.31.0 loses the OCR answer whenever a Claude model thinks
  and writes OCR text into its logs; direct Messages API calls return text,
  but every model tested writes wrong numbers without warning on an
  unreadable scan. The lab was deleted.
- Update the private Grafana pin from 13.1.10 to 13.1.12
  (`sha256:39092a10…`, amd64 `sha256:65feeb03…`): six Grafana security fixes
  in 13.1.11 and 13.1.12, and `golang.org/x/net`, one high finding with a fix
  less; no configuration change. On the target host, Grafana reports
  13.1.12 with its database healthy, the dashboards are rendered with the
  Paperless links, alerting starts with no error, and the security audit and
  platform status pass.
- Update Keycloak from 26.8.2 to 26.8.3 pinned by digest
  (`sha256:d4b6ba7b…`): OTP enrollment, HOTP reuse, required action, `acr`
  and SCIM authorization fixes, and the MariaDB JDBC driver; high findings
  move from 3 to 1. The realms migrate to model 26.8.3; rehearsed on a copy
  of the Keycloak database.
- Update Paperless-ngx from 3.6.0 to 3.6.1 pinned by digest
  (`sha256:8e9c6b70…`): Django 5.2.20 removes one critical and one high
  finding; no database migration and no setting change.
- Update Paperless-ngx from 3.4.1 to 3.6.0 pinned by digest
  (`sha256:1b19c277…`): fixable findings move from 13 critical and 391 high to
  4 critical and 191 high (MariaDB and PostgreSQL clients, `nltk`, Kerberos).
  Set `PAPERLESS_ALLOWED_HOSTS` to the container name, because since 3.5.0
  Paperless rejects internal clients that use it. Rehearsed on a copy of the
  data: four database migrations, both syncs, the Sprint 022 tools and the
  three access-check profiles pass.
- Update the private Alloy pin from v1.21.3 to v1.22.1
  (`sha256:74a1164f…`, amd64 `sha256:4572ce4d…`): `x/crypto`, `x/net`,
  `klauspost/compress` and Ubuntu `apt` and glibc fixes, 8 high findings with
  a fix to 2 (OpenTelemetry `configgrpc` and `confighttp`). The 1.22 breaking
  changes affect `loki.enrich`, `prometheus.enrich` and `otelcol` connectors,
  which the configuration does not use; it passes `alloy validate` on the new
  image. On the target host, after the update, every Prometheus target is up,
  both blackbox probes succeed and proxy logs reach Loki.
- Update platform images after the review of 2026-12-11, each pinned by
  digest and compared with the pinned scanner against the same vulnerability
  database (fixable critical and high findings):
  - Landing page Nginx 1.30.7 to 1.30.9-alpine (`sha256:f4d899d8…`):
    `libxml2` and OpenSSL fixed, 14 high to 3; the configuration passes
    `nginx -t` on the new image.
  - Valkey 8.1.11 on Alpine 3.24 to 8.1.13 on Alpine 3.25
    (`sha256:bed06242…`): 9 high to 0.
  - Keycloak 26.8.2 to its 2026-12-07 rebuild (`26.8.2-4`,
    `sha256:b12c63c2…`): `sqlite-libs` fixed, 7 high to 4; no model migration.
  - Nextcloud 33.0.11 to 33.0.12-apache (`sha256:f4a0fdd9…`): OpenSSL and
    `libzstd1` fixed, 4 critical and 27 high to 4 critical and 20 high; PHP,
    Apache and Debian are unchanged and the image runs `occ upgrade`.
  - Paperless medical and quote sync base `python:3.13-alpine3.24` to
    `python:3.13-alpine3.25` (`sha256:87f4d9a3…`) with `qpdf` 12.4.2-r0:
    10 high to 0; unit tests and the `qpdf` calls pass on the new image.
  - Private pins: Prometheus v3.13.5 to v3.13.7 (3 high to 0; `promtool`
    accepts the configuration and rules) and Homebridge `2026-11-30` to
    `2026-12-11` (Node.js 26.15.0; 15 high to 0).
- Update the shared MariaDB from 11.4.13 to 11.4.14 pinned by digest
  (`sha256:221c31c8…`, amd64 `sha256:27531ed8…`): an LTS maintenance release
  with 13 upstream CVE fixes (three rated 7.4–7.5). Its behavior changes
  (PROXY protocol header validation, X509 issuer and subject matching,
  `caching_sha2_password` length limit, binlog virtual columns, Galera
  protocol) do not apply: binary logging, PROXY protocol, Galera and
  certificate-bound accounts are not used, every account uses
  `mysql_native_password` and every table is InnoDB.
- Update the Homebridge image, pinned privately by digest, from the stable
  `2026-11-02` to the `2026-11-30` release: Node.js 26.13.1, Homebridge core
  2.5.1 and UI 5.30.2. Fixable findings drop from 39 critical and 672 high to
  0 critical and 1 high. The camera plugin, which declares Node.js up to 24,
  loaded and published every camera in an isolated rehearsal.
- Update the Nextcloud 33.0.11 pin to the 2026-11-24 rebuild of the same tag
  (`sha256:73d52a6c…`, amd64 `sha256:dac919ea…`) on Debian 13.8: OpenSSL
  3.5.9, glibc, Kerberos, nghttp2, FreeType, rsync and patch updates; the
  Nextcloud version, PHP and Apache are unchanged and no `occ upgrade` runs.
  High findings with a fix drop from 77 to 1.
- Update the landing page Nginx from 1.30.6-alpine to 1.30.7-alpine pinned by
  digest (`sha256:caf4e1e0…`) for the Nginx fixes published on 2026-11-18,
  four of them critical (CVE-2026-113425, CVE-2026-121810, CVE-2026-123007,
  CVE-2026-123633). Critical findings with a fix drop from 4 to 0 and high
  findings with a fix from 6 to 1 (`libxml2`, not yet rebuilt upstream). The
  configuration is unchanged and passes `nginx -t` on the new image.
- Update the Nextcloud 33.0.11 pin to the 2026-11-19 rebuild of the same tag
  (`sha256:293744ab…`, amd64 `sha256:22b57650…`): Apache 2.4.71, PHP 8.4.28
  and Debian `libopenexr` and `linux-libc-dev` updates; the Nextcloud version
  is unchanged and no `occ upgrade` runs. Critical findings with a fix drop
  from 5 to 0 and high findings with a fix from 109 to 76.
- Remove `pip` from the Paperless medical and quote sync images. Both run
  only standard-library code, and the five high findings in each image came
  from packages vendored inside `pip` (`msgpack`, `urllib3`, `setuptools`).
- Update the Keycloak 26.8.2 pin to the 2026-11-19 rebuild of the same tag
  (`sha256:7e66a96e…`, amd64 `sha256:75b5c435…`), which ships Red Hat OpenJDK
  21.0.13.1 with the fix for CVE-2026-114938 (Java4Shell). The Keycloak
  version is unchanged and no model migration runs.
- Harden the landing page: remove the public service, version and milestone
  inventory and the static "Online" indicator; translate it to Spanish; add a
  dark theme; replace the 1.4 MB PNG with an 840 px WebP of 19 KB; send a
  strict Content Security Policy, `nosniff` and `no-referrer` on every
  response and hide the Nginx version.
- Refresh the landing page Nginx `1.30.6-alpine` digest to the upstream
  rebuild of 2026-11-13: the updated `brotli-libs` removes the only critical
  finding (CVE-2026-111497) and 5 of 8 high findings with a published fix.
- Update the observability images, pinned privately by digest: Grafana 13.1.9
  to 13.1.10 (7 upstream Grafana CVE fixes) and Loki 3.7.9 to 3.7.10
  (dependency updates). High findings with a published fix drop from 4 to 3
  and from 1 to 0.
- Update Keycloak from 26.7.5 to 26.8.2 pinned by digest. The 26.7 line ends
  at 26.7.5; 26.8.1 and 26.8.2 fix, among others, a 2FA setup bypass, OTP
  skip-header trust, a stored XSS on the login page and session takeover
  through `id_token_hint`. The database schema migrates to 26.8.0. Trivy
  fixable findings drop from 1 critical and 9 high to 0 critical and 1 high.
- Update the private Alloy pin from v1.21.2 to v1.21.3 (`sha256:8ab87120…`)
  for the go-jose fix; the configuration is unchanged. Trivy fixable findings
  drop from 0 critical and 4 high to 0 critical and 3 high.
- Update the private Homebridge pin from the stable `2026-07-20` image to
  `2026-11-02` (amd64 `sha256:4bf8e332…`): Node.js 24.18.0 to 24.22.2, which
  includes the July and October 2026 Node.js security releases, Homebridge UI
  5.27.0 to 5.30.0, and the Ubuntu OpenSSL and brotli fixes. The image
  entrypoint also moved Homebridge core in the persistent root from 2.2.1 to
  2.5.0; the camera plugin is unchanged.
- Update Jellyfin from 12.3 to 12.4 pinned by digest for .NET 10.0.14 and
  the Debian brotli fix; no database migration. Trivy fixable findings drop
  from 1 critical and 5 high to 0 critical and 4 high.
- Update Caddy from 2.11.7 to 2.11.9 pinned by digest for the upstream
  security fixes (GHSA-25cw-38mq-q7m6, GHSA-jf74-f69g-hcj9, go-jose
  GHSA-mgcc-cww5-fp2q and the FastCGI and `{host}` path advisories) and the
  Alpine brotli and curl fixes; the routes use only `reverse_proxy`, so the
  behavior changes in those fixes do not apply. Trivy fixable findings drop
  from 1 critical and 9 high to 0 critical and 1 high (`golang.org/x/net`,
  not yet released upstream).
- Update Valkey from 8.1.10 to 8.1.11 on Alpine 3.24, now pinned by digest,
  for the musl and zlib fixes (0 critical and 0 high findings). The running
  container still used the earlier `8-alpine` tag (8.1.8) and is recreated
  from the repository pin.
- Restrict plain HTTP on Caddy to Cloudflare sources: automatic redirects are
  disabled and a catch-all `http://` block redirects Cloudflare connections to
  HTTPS with `308` and returns `403` to any other source. ACME HTTP-01
  challenges are unaffected.
- Close Sprint 015: the owner confirmed the image checks, the daily run and
  the manual review of flagged documents.
- Change the NAS Command Center swap condition from swap occupancy (more than
  50% used) to sustained swap-in above 256 pages per second over 15 minutes.
  The kernel keeps idle pages in swap while memory is available, so occupancy
  held the NAS state at Degraded without memory pressure; the highest
  15-minute swap-in rate in the previous six days, backups included, was 97
  pages per second.
- Close Sprint 020: QS-01 to QS-17 passed on the target host, including the
  end-to-end quote archive test with JuanchoAI (QS-12) and the NAS data
  backup copy of a new year subfolder (QS-15).
- Close Sprint 014: the owner confirmed the NAS Command Center target-host
  validation and the clean recreation of the observability stack.
- Close Sprint 012: the owner confirmed the full-history Gitleaks target-host
  run and the review of the private baseline and remediation priorities.
- Close Sprint 019: ISO-08 and ISO-09 passed on Paperless-ngx 3.4.1, and the
  task permission finding was re-checked: since 3.4.1 a user that is not
  staff sees only its own and unowned system tasks, so `sync-medico` no longer
  sees JuanchoAI's tasks.
- Update the pinned security scanner from Trivy 0.76.2 to 0.77.0
  (`sha256:6c905f47…`), which detects AWS access keys followed by punctuation,
  keeps Alpine dependencies with fuzzy version requirements and fails on an
  unreadable ignore file. The image signature and the release tarball's
  Sigstore bundle were verified against the `aquasecurity/trivy` release
  workflow, and the image binary matches the tarball's. On eight platform
  images and the repository, with the same database and ignore file, 0.76.2
  and 0.77.0 reported identical findings.
- Update the pinned security scanner from Trivy 0.72.0 to 0.76.2
  (`sha256:8f6bb947…`), which rebuilds its image on Alpine 3.24.3 (musl and
  libcurl fixes) and updates `golang.org/x/net` and `go-jose`. The image is
  not signed upstream; the release tarball's Sigstore bundle was verified
  against the `aquasecurity/trivy` release workflow for tag `v0.76.2`, and the
  image binary matches the tarball's. On five platform images with the
  repository ignore file, 0.72.0 and 0.76.2 reported identical findings.
- Update the shared MariaDB 11.4.13 pin to the 2026-11-11 rebuild of the same
  tag (`sha256:5e73baf8…`, amd64 `sha256:f6eca938…`) for the Ubuntu 24.04
  apt, PCRE2, Perl, SQLite and ca-certificates updates; the MariaDB version is
  unchanged and no data upgrade runs. High findings with an available fix in
  operating system packages drop from 2 to 0. The remaining findings are the
  Go standard library of the bundled `gosu` (1.24.6), which runs only at
  container start and is unchanged by the rebuild.
- Update Nextcloud from 33.0.10 to 33.0.11 pinned by digest (same branch,
  PHP and Debian base) for the Debian libopenexr, libpq and zlib fixes and
  the bundled `symfony/http-foundation` v6.4.49; high findings with an
  available fix drop from 57 to 6 and critical from 6 to 4.
- Update the Nextcloud 33.0.10 pin to the 2026-11-05 rebuild of the same tag
  for the Debian ImageMagick (`deb13u14`) and apt security fixes; the
  Nextcloud version and image environment are unchanged.
- Update the Nextcloud 33.0.10 pin to the 2026-10-28 rebuild of the same tag
  for the Debian libbrotli (CVE-2026-111497) and libheif (DSA 6583) security
  fixes; the Nextcloud and PHP versions are unchanged.
- Update the medical sync base image from Python 3.13.16 to 3.13.18 on Alpine
  3.24, pinned by digest, for the eMudhra CA distrust (CVE-2026-115557) and
  Expat 2.9.0 (CVE-2026-77214, CVE-2026-102633); the image tag stays
  `sprint-019` because the code is unchanged.
- Update Paperless-ngx from 3.3.4 to 3.4.1 pinned by digest for the upstream
  dependency security fixes (djangorestframework, django-allauth, oauthlib and
  others) and the removal of ImageMagick; no migrations or setting changes.
- Update the observability images, pinned privately by digest: Grafana 13.1.0
  to 13.1.9, Loki 3.7.6 to 3.7.9 and Prometheus v3.13.2 to v3.13.5 within
  their series, and Alloy v1.18.1 to v1.21.2 (no patch release exists for
  1.18; no breaking change in 1.19 to 1.21 affects the components in use).
  Actionable findings drop from 1 critical and 133 high to 5 high. The
  Prometheus, Loki and Alloy configurations validate with the new images.
- Update the shared MariaDB from 11.4.12 to 11.4.13, now pinned by digest: an
  LTS maintenance release with 22 upstream CVE fixes (privilege checks, JSON,
  GIS and PROXY protocol hardening, InnoDB fixes). No backslash definers or
  non-InnoDB tables were found before the update.
- Update the landing page Nginx from 1.30.4-alpine to 1.30.6-alpine, now pinned
  by digest; the Alpine 3.24.3 base removes 15 of 18 high findings with a
  published fix. The configuration test passes with the new image.
- Update Jellyfin from 12.2 to 12.3 pinned by digest for the ASP.NET Core
  and .NET 10.0.13 runtime fixes; VA-API encode verified with the new image.
- Update Paperless-ngx from 3.3.3 to 3.3.4 pinned by digest, an upstream
  security maintenance release with certifi for the emSign CA incident and
  fixed Pillow and aiohttp dependencies; no migrations or setting changes.
- Update Keycloak from 26.7.0 to 26.7.5 pinned by digest for the upstream
  advisories fixed within the 26.7 line, with a realm export taken before
  the update.
- Upgrade Jellyfin from 10.11.11 to 12.2 pinned by digest: the 10.11 branch
  is no longer maintained and the 2026-09-22 upstream advisories are fixed only
  in 12.0 and later; VA-API on the Sandy Bridge GPU was verified with the new
  image before the upgrade.
- Upgrade Nextcloud from 33.0.6 to 33.0.10 pinned by digest (same major
  branch) for upstream advisory GHSA-7hwf-8pcj-33h4 and current Debian
  packages, and document the maintenance upgrade and rollback procedure.
- Upgrade Nginx Proxy Manager from 2.15.1 to 2.16.0 pinned by digest for
  CVE-2026-40519, with a backup-first upgrade, rendered-configuration and
  certificate baseline, validation, scan comparison and rollback procedure;
  record still-open upstream issues and their mitigations.
- Add `operation/npm-access-audit.sh`, a read-only check that every Nginx
  Proxy Manager host renders its access list rules, basic authentication and
  SSL as recorded in the database, with a block-then-correct procedure for
  failing hosts.
- Compare medical category tag names in Unicode NFC and document tag sharing
  with `sync-medico`, real personal-data patterns and the category map before
  the first load.
- Upgrade Paperless-ngx from 2.20.15 to 3.3.3 pinned by digest, rename the
  consumer polling setting, keep archive generation and duplicate rejection
  explicit, set a safe login proxy count and document the backup-first upgrade
  and rollback procedure.
- Update the Landing Page for the Sprint 014 NAS Command Center milestone and
  its four-state health model without claiming target validation is complete.
- Correct NAS state aggregation so same-label conditions cannot mask a stale
  backup or another higher-severity signal.
- Suppress unavailable Btrfs values instead of presenting synthetic zeroes,
  require positive scrub age for freshness, correct security execution colors
  and replace the legacy Btrfs inode panel with allocation evidence.
- Parse both compact and whitespace-separated Btrfs raw-usage fields and
  tolerate variable scrub timestamp spacing observed on the target host.
- Update the Landing Page for the completed Observability & Alerting milestone.

## [v0.14.0-observability-alerting] - 2026-08-15

### Added

- Add the Sprint 013 Observability and Alerting baseline with LAN-only Grafana,
  internal Prometheus and Loki, Alloy collection, declarative dashboards and
  Grafana-managed alert rules.
- Add atomic operation textfile metrics, stale-metric contracts and a read-only
  Rockstor/Btrfs adapter without Docker socket or host-root access.
- Add observability preflight, lifecycle integration, systemd timer templates,
  alert runbooks and target validation procedures.
- Add immutable Gitleaks 8.30.1 execution across all Git refs and full history,
  with fully redacted findings retained only in the private security run.
- Add explicit defense-in-depth ignore protection for accidental nested copies
  of `HomeLab07.private/`.
- Record completion and integrity of the first private Sprint 012 baseline
  without publishing image-level findings, counts or remediation priorities.
- Add the Sprint 012 Vulnerability Management capability with an ephemeral,
  version-pinned Trivy runtime, repository and remote-image scanning,
  CycloneDX SBOMs and atomic reports on a restricted private share.
- Add scanner preflight, Compose image inventory, existing security-audit
  integration, report manifests, checksums and report-only baseline policy.
- Add SPIKE-002 to evaluate bounded Keycloak identity authority, supported
  attribute and avatar reconciliation, a version-controlled login theme and
  default SSO redirection with tested emergency access.
- Prepare the approved SPIKE-002 PoC with a single-mount read-only Keycloak
  login theme, guarded identity operation, Paperless-ngx identity switches and
  a recovery-first runtime runbook.
- Add a recovery-safe Paperless-ngx Keycloak OIDC consumer configuration with
  local login retained and automatic social account creation disabled.
- Document the dedicated client, OTP, account-linking, validation and rollback
  procedure for the Paperless-ngx identity enhancement.
- Add the Sprint 011 Keycloak identity-platform capability using OpenID
  Connect and the existing shared MariaDB 11.4 platform.
- Add dedicated Keycloak database provisioning, lifecycle integration,
  recovery coverage and a controlled Nextcloud OIDC PoC runbook.
- Add a pinned Keycloak 26.7.0 service without host ports, privileged mode or
  Docker socket access.

- Add the Sprint 010 Backup & Recovery architecture and private configuration
  contract based on encrypted Restic repositories and safe disposable restores.
- Add a versioned JSON recovery-manifest contract, coordinated data/manifest
  snapshots, artifact checksums and manifest-driven disposable restore.
- Add shared platform control principles, a service recovery matrix and a
  documented future path for off-site, append-only and scheduled backups.
- Add a sanitized target-host validation record for backup, controlled failure,
  disposable restore, recovery objectives and Sprint acceptance.

### Changed

- Define image immutability strictly as an explicit SHA-256 digest in the
  security audit, while classifying tag-only references as mutable.
- Extend defense-in-depth ignores to nested private configuration and private
  security, restore-test and backup-artifact directories.
- Bind Nginx Proxy Manager administration to a required private LAN address
  and fail the security audit when runtime port 81 uses a wildcard host bind.
- Generalize public edge policy by keeping provider plan, authentication-path,
  rate-limit and management-network parameters in private operational evidence.
- Document public service versions and immutable digests as a reproducibility
  contract while retaining detailed vulnerability intelligence privately.
- Keep the first baseline's reviewed finding classifications private while
  retaining secret-detection rules without broad suppressions.
- Replace Trivy's 1 GiB in-memory `/tmp` limit with a per-run temporary
  directory on the disposable local cache, allowing Java DB extraction while
  preserving automatic cleanup after success or failure.
- Use Trivy 0.72's supported global `--quiet` flag so ephemeral repository and
  image scans do not fail on the command-specific `--no-progress` option.
- Stream the prerequisite platform security audit during vulnerability scans
  and explain audit-gate failures before removing incomplete staging evidence.
- Pin Keycloak 26.7.0 and Trivy 0.72.0 to reviewed immutable OCI index digests
  while retaining readable version tags, and reject mutable Trivy references
  during security-scan preflight.
- Accept a report directory below a dedicated mounted filesystem while still
  rejecting accidental evidence writes to the operating-system root volume.
- Complete Sprint 011 after healthy Keycloak deployment, OIDC consumer
  validation, local emergency access, no-host-port verification and a
  successful encrypted backup and disposable restore.
- Accept Paperless-ngx just-in-time OIDC provisioning while retaining its local
  administrator, and retain Jellyfin local authentication instead of adopting
  an unsupported third-party SSO plugin.
- Update the Landing Page for the completed Identity Platform milestone.
- Select Keycloak over Authentik to avoid introducing a second relational
  database platform while retaining official MariaDB support.
- Update the Landing Page for the active Identity Platform PoC.

- Complete Sprint 010 with encrypted snapshot integrity, manifest-driven
  disposable restore, Git bundle verification, isolated MariaDB import,
  reviewed retention and explicitly accepted residual recovery risks.
- Update the Landing Page with the completed Backup & Recovery milestone.

- Make backup runtime restoration fail visibly for every quiesced service and
  align service recovery documentation with the operation layer.
- Resolve Nginx Proxy Manager state from its owning private configuration and
  validate the exact proxy state root during backup preflight.
- Fail backup preflight before service quiescing when any protected source tree
  cannot be traversed or read by the operator.
- Include staging recovery artifacts in the platform-state snapshot and verify
  their presence before writing the coordinated Recovery Manifest.
- Reject disposable restore destinations that overlap any part of a local
  Restic repository.
- Group Restic retention by host and recovery tag so unique staging paths do
  not prevent expiration of older recovery points.

- Add the Sprint 009 Platform Operations implementation plan covering exposure
  inventory, management isolation, WAF, rate limiting, security headers,
  runtime hardening, security audit and Zero Trust evaluation.
- Add the sanitized edge-security policy, validation and incident-response
  procedures for the manually managed Cloudflare and gateway controls.
- Add a read-only security audit for Compose exposure, runtime privilege,
  network exceptions, private-file permissions and external validation gates.
- Complete Sprint 009 target validation with zero required-control failures,
  owner-only private-file permissions, successful Dynamic DNS recreation and
  successful rendering of all service Compose definitions.
- Update the Landing Page to present the completed Sprint 009 Platform
  Operations and validated edge-security milestone.
- Update the Landing Page to present Homebridge and the completed Sprint 008
  milestone while preserving its LAN-only service boundary.

---

## [v0.10.0-homebridge-platform] - 2026-07-27

### Added

- Sprint 008 Homebridge service definition using an official immutable image
  reference, host networking and one NAS-backed recovery boundary.
- Homebridge storage, image-reference and mount-conflict validation through
  the operation layer.
- Homebridge deployment, LAN security, plugin ownership, backup, restore and
  controlled-cutover documentation.
- Sprint 007 Media Platform implementation plan using Jellyfin.
- Jellyfin service definition using the official pinned image, non-root
  execution, read-only media mounts and scoped Intel VA-API access.
- Jellyfin storage and render-device validation through the operation layer.
- Jellyfin deployment, playback, publication, backup, restore and security
  documentation.
- Dedicated read-only music and family-photo libraries, preserving Rockstor as
  the authoritative owner and backup boundary.

### Changed

- Approve Homebridge as Sprint 008, formalize its LAN-only, host-networking,
  runtime-ownership and recovery boundaries, and reconcile subsequent Sprint
  numbers without removing planned platform capabilities.
- Extend start, stop and status operations with Homebridge and optional
  single-service selection while preserving the existing all-service mode.
- Validate Homebridge state permissions with the image's effective runtime
  user instead of incorrectly requiring write access from the shell operator.
- Allow a stopped legacy Homebridge container to retain the state mount for
  rollback while continuing to reject concurrent running containers.
- Complete Sprint 008 after controlled cutover, HomeKit and camera validation,
  LAN isolation tests, container recreation, restore and rollback acceptance.
- Extend start, stop and status operations with Jellyfin.
- Complete Sprint 007 after deployment, playback, HTTPS, scoped VA-API,
  container recreation and configuration-restore validation.
- Revalidate and pin Jellyfin `10.11.11` at implementation entry.
- Reinforce Sprint 007 storage ownership, identity deferral, future integration,
  engineering principles and disaster-recovery boundaries after architecture
  review.
- Update the Landing Page to present Paperless-ngx and the completed document
  management milestone.
- Record the Sprint 007 Intel Sandy Bridge VA-API capability decision and
  restrict acceleration to the validated render device and codec profiles.
- Update the Landing Page to present Jellyfin and the completed media-platform
  milestone.
- Reconcile Identity Platform planning with its deferred Sprint 011 roadmap
  position without changing its technical scope.

---

## [v0.8.0-document-management-platform] - 2026-07-23

### Added

- Sprint 006 Paperless-ngx service definition using shared MariaDB and Valkey.
- Dedicated Paperless-ngx database provisioning, reset and storage validation
  commands.
- NAS-backed document, application, consumption and export storage boundaries.
- Paperless-ngx deployment, validation and recovery documentation.
- POC-001 Nextcloud Files service definition with a dedicated cron container.
- Independent Nextcloud database provisioning and destructive reset commands.
- Non-destructive Nextcloud storage validation.
- Deployment, validation, backup, restore and rollback documentation.

### Changed

- Mark Sprint 006 as completed after target-host acceptance validation.
- Extend start, stop and status operations with Paperless-ngx.
- The operation-layer lifecycle selects Nextcloud as the active collaboration
  service.
- Removed pre-installation `NEXTCLOUD_INIT_HTACCESS` execution after runtime
  validation showed it caused a restart loop before initial setup completed.
- Require an IP or CIDR for Nextcloud trusted proxies after runtime checks
  rejected the Nginx Proxy Manager container hostname.
- Promote Nextcloud from PoC candidate to the active collaboration service.
- Update current platform documentation and landing-page status for Nextcloud.

### Removed

- OwnCloud service definition and service-specific operation scripts from the
  active repository. The implementation remains reproducible from the
  `v0.6.0-collaboration-platform` tag.

### Notes

- Paperless-ngx runtime acceptance covered synthetic PDF and image ingestion,
  OCR, search, NAS persistence, HTTPS publication, export and disposable
  recovery.
- Paperless-ngx publishes no host port and consumes the shared MariaDB and
  Valkey platform capabilities.
- This change does not delete the OwnCloud database, NAS data, private
  configuration or historical Git tag.

---

## [v0.6.0-collaboration-platform] - 2026-07-17

### Added

- OwnCloud Server 10.16.3 as the first business-facing platform service.
- Shared MariaDB integration for OwnCloud metadata.
- Shared Valkey integration for OwnCloud cache and transactional file locking.
- OwnCloud service documentation and implementation notes.
- OwnCloud database provisioning and reset scripts in the operation layer.
- OwnCloud storage validation helper.
- Landing Page status update for the collaboration platform milestone.

### Changed

- Sprint 005 marked as completed.
- Project README and Roadmap updated to reflect the completed collaboration platform milestone.
- OwnCloud storage model documented with explicit internal volume paths:
  - `OWNCLOUD_VOLUME_ROOT=/mnt/data`
  - `OWNCLOUD_VOLUME_FILES=/mnt/data/files`

### Notes

- OwnCloud publishes no host ports and is reachable only through Cloudflare and Nginx Proxy Manager.
- Server-side encryption remains disabled to preserve direct NAS recoverability.
- Existing NAS shares are deferred to a future External Storage evaluation.

---

## [v0.4.0-zero-touch-ssl] - 2026-07-15

### Added

- Nginx Proxy Manager shared platform service.
- Automatic HTTPS publication through Let's Encrypt.
- Standard Docker proxy network:
  - homelab07-proxy
- Landing Page publication through Nginx Proxy Manager.
- Persistent Nginx Proxy Manager storage for configuration and certificates.
- Nginx Proxy Manager integration with platform operation commands:
  - start
  - stop
  - status
- Nginx Proxy Manager service documentation.

### Changed

- Landing Page no longer publishes a public host port directly.
- Public service exposure now goes through Nginx Proxy Manager.
- Sprint 003 marked as completed.

---

## [v0.3.0-data-foundation] - 2026-07-15

### Added

- MariaDB shared infrastructure service.
- MariaDB 11.4.12 deployment.
- Persistent database storage model using the `homelab07-data` share.
- Private service environment loading from `HomeLab07.private/env`.
- MariaDB integration with platform operation commands:
  - start
  - stop
  - status
- Initial MariaDB backup and restore documentation.

### Changed

- MariaDB initializes only the root account.
- Application-specific databases, users, passwords, and privileges are now owned by each application deployment.
- MariaDB is documented as a shared infrastructure service.
- Sprint 002 marked as completed.

---

## [0.2.0-foundation] - 2026-07-15

### Added

- First operational platform service.
- Landing page service.
- Platform operation layer.
- Shared operation library.
- Standard lifecycle commands:
  - start
  - stop
  - status

### Changed

- Sprint 001 marked as completed.

---

## [0.1.0-alpha] - 2026-07-11

### Added

- Initial engineering documentation.
- Project Charter.
- Engineering Principles.
- Project Roadmap.
- Sprint 001 definition.
- Development environment.
- Repository structure.

### Notes

Official project kickoff completed.
