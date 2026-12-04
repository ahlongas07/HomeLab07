# SPRINT-021 — Host and Container Hardening

**Status:** Completed 2026-12-04

**Classification:** Platform Enhancement

**Phase:** Phase 2 — Shared Platform Capabilities

**Depends On:** Sprint 017 Caddy reverse proxy, Sprint 012 security audit,
Sprint 018 origin trust

## Objective

Close the path from a compromised container to the platform host.

Internet reaches the platform only through Cloudflare, over 80 and 443, into
Caddy and the containers it publishes. A review of the host on 2026-11-12
showed that those containers can open the host's SSH, file-sharing and NAS
management ports through the Docker bridge gateway, that SSH accepts
passwords, including for `root`, and that the host runs no firewall. A
vulnerability in any published service therefore ends one step away from the
host administration.

This Sprint makes the host configuration part of the reproducible platform:
key-only SSH, a host firewall that isolates the container bridges from host
services, a consistent container hardening baseline across every service, and
security audit checks that keep all of it verifiable.

## Scope

### Included

- `docs/security/HOST_HARDENING.md`: the expected host configuration (SSH,
  firewall zones, disabled services, Docker daemon configuration source, data
  directory permissions) with the procedure, pre-checks and rollback of each
  step. Written without addresses or host names.
- SSH: public-key authentication only, for every user including `root`.
- Host firewall: `firewalld` with the LAN interface in a zone that allows
  only the services the LAN uses today, and the Docker bridge interfaces in a
  zone that offers no host service. Published container ports, outbound
  traffic from containers and traffic between containers are unchanged.
  Homebridge child bridge ports are fixed to a documented range so the LAN
  zone can allow them.
- Disable `rpcbind`, which listens on every interface without an NFS server,
  and document how the Docker daemon configuration is produced, so log and
  storage settings are changed in one place only.
- Container hardening baseline in `compose.yaml` for the services that lack
  it: `landing-page`, `mariadb`, `keycloak`, `paperless-ngx`, `nextcloud`,
  `nextcloud-cron`, `jellyfin` and `homebridge`: `cap_drop: ALL` with the minimum
  `cap_add`, `no-new-privileges`, `read_only` with `tmpfs` where the service
  supports it, and memory and PID limits for every platform service that has
  none.
- `landing-page` runs as a non-root user: the official nginx image as its
  `nginx` user (UID `101`) on an unprivileged port.
- Data root permissions: the Paperless and MariaDB data roots stop being
  world-readable.
- `operation/security-audit.sh`: new checks for the hardening baseline, the
  firewall state, the SSH authentication methods, `rpcbind`, and a runtime
  probe that confirms a container on the proxy network cannot reach host
  services.
- A new living specification `specs/platform-host.md` and updates to the
  README `Security` section of each hardened service, `CHANGELOG.md` and
  `ROADMAP.md`.

### Excluded

- NAS management interface, file sharing and mDNS exposure on the LAN: they
  stay reachable from the LAN as today; the firewall only removes them from
  the container bridges.
- `fail2ban`: SSH is LAN-only at the Internet router and becomes key-only in
  this Sprint.
- Keycloak `master` realm front-end URL and `/realms/master` public denial:
  a separate decision.
- The shared operator UID between the JuanchoAI API and the sync containers
  (accepted in Sprint 020).
- Image updates, new dashboards and observability changes.
- Services that already carry the baseline (`caddy`, `valkey`,
  `cloudflare-ddns`, `observability`, `paperless-medical-sync`,
  `paperless-quote-sync`) beyond adding missing resource limits.
- Isolation of `homebridge` from host services: it uses host networking, so
  the firewall cannot separate it from the host. It receives the container
  baseline only; host-level isolation of a host-network service is the
  residual risk accepted by this Sprint.

## Requirements

### HH-R1 — SSH

- Password and keyboard-interactive authentication are disabled for every
  user. `root` keeps SSH access with a key only
  (`PermitRootLogin prohibit-password`); a `root` password is never accepted
  over SSH. `su -` from the operator session keeps working.
- The settings live in a HomeLab07 drop-in under `/etc/ssh/sshd_config.d/`,
  not in an edited `sshd_config`. sshd keeps the first value it reads, so the
  drop-in sorts before the distribution files (for example
  `10-homelab07.conf`), and the procedure confirms that `sshd_config`
  includes the directory before any other setting. `sshd -T` shows the
  effective values before the reload.
- Pre-check before the change: every administration device opens a session
  with its key without a password prompt, as the operator and as `root`; a second key is stored outside the
  host as recovery; the physical console remains the last resort and is named
  in the procedure.
- The change is applied with an open session and verified with a new one
  before the open session closes.

### HH-R2 — Host firewall

- `firewalld` runs on every boot, started before Docker. The NAS management
  layer stops and disables `firewalld` in its own boot script, so a HomeLab07
  systemd unit starts it after that script and before Docker. Decided by the
  project owner on 2026-12-04.
- LAN zone: the host services the LAN uses today, which are SSH, the NAS
  management interface, file sharing, mDNS and Homebridge. Nothing else. Any
  other host listener on every interface, such as an internal port of the NAS
  management layer that its web server reaches over loopback, stops being
  reachable from the LAN; HH-04 confirms the management interface still
  works completely.
- Ports published by Docker (Caddy 80 and 443, the LAN administration site,
  Grafana) are translated by Docker before the host input rules, so the LAN
  zone neither opens nor restricts them. Their exposure stays governed by the
  address each one binds to; the firewall is not a control for them.
- Homebridge uses host networking, so its traffic reaches the host through
  the LAN zone: the UI port, the main bridge port and the child bridge ports.
  Child bridges pick random ports by default; the Homebridge configuration
  fixes them to a range, recorded in the Homebridge README, and the LAN zone
  opens that range only.
- Docker bridge zone (`docker0` and every `br-*`): no host service is
  reachable from a container; Docker's own forwarding and masquerading keep
  working, so published ports, outbound traffic and inter-container traffic
  behave exactly as before. The zone configuration is reproducible from the
  procedure and survives Docker network creation.
- The `docker` zone that firewalld ships has target `ACCEPT`, and Docker adds
  its bridges to it when `firewalld` is active, so enabling the service alone
  leaves every host service reachable from containers. The zone target also
  governs traffic forwarded from the bridges, so changing it would break
  container outbound traffic and published ports. The zone therefore stays as
  shipped, and a firewalld policy with ingress zone `docker`, egress zone
  `HOST` and target `REJECT` blocks only traffic from the bridges to the host.
  The procedure verifies that the policy survives a restart of Docker, which
  registers its bridges again on start.
- Docker writes its rules with the legacy `iptables` backend while
  `firewalld` uses `nftables`; every packet crosses both rule sets. The
  rehearsal therefore checks published ports and container outbound traffic
  (HH-04 and HH-05) right after the first runtime rule, not only at the end.
- Rehearsal: the configuration is staged with `firewall-offline-cmd` while
  `firewalld` is stopped, then the service is started but not enabled, with
  an open session; the probe of HH-R6 and the platform status script pass
  before the service is enabled. `firewall-cmd --reload` is not a rollback
  here: it reloads the staged configuration. Stopping the service removes
  every `firewalld` rule.

### HH-R3 — Host services and Docker daemon

- `rpcbind` socket and service are disabled.
- `/etc/docker/daemon.json` is kept. The procedure names the file the Docker
  daemon loads, the file the NAS management layer generates it from, and where
  a setting is changed.

### HH-R4 — Container baseline

- Every platform service declares `cap_drop: ALL`, `no-new-privileges`,
  `mem_limit` and `pids_limit`. Services whose entrypoint must start as root
  to drop privileges (`mariadb`, `paperless-ngx`, `nextcloud`,
  `nextcloud-cron`, `homebridge`) add only the capabilities that rehearsal
  proves necessary, documented per service with the reason.
- `read_only: true` with `tmpfs` for the paths the service writes, for every
  service whose image supports it; where it does not, the README records the
  reason. `keycloak` is an expected exception: it starts with `start` without
  `--optimized`, so it rebuilds its runtime under `/opt/keycloak/lib` on every
  start.
- `landing-page` runs the official nginx image, pinned by digest, as the
  image's `nginx` user (UID `101`) and serves on port `8080` behind Caddy.
- Limits come from observed usage on the target host plus headroom, recorded
  in each README; a limit never changes functional behavior in rehearsal.
- `homebridge` keeps host networking (`EXC-HB-HOST`); the baseline applies to
  it except where the HomeKit stack requires otherwise, documented as an
  exception.

### HH-R5 — Data root permissions

- The Paperless and MariaDB data roots are mode `750`, owned by the users the
  containers run as; the containers keep working without other changes.

### HH-R6 — Security audit

- Repository policy: every `compose.yaml` service declares the baseline of
  HH-R4; a documented exception list in the script names the services and
  the capabilities they add, and any other deviation fails.
- Runtime posture: `firewalld` active; `rpcbind` inactive; SSH offers only
  `publickey`; a disposable container on `homelab07-proxy`, from an image
  already present on the host, cannot connect to the bridge gateway or to the
  host LAN address on the SSH, file-sharing and management ports. The probe
  writes nothing and leaves no container behind.
- The audit still passes without `root` and still reports `0` failures on the
  completed configuration. The checks use only non-root sources:
  `systemctl is-active` for `firewalld` and `rpcbind`, the methods the SSH
  server offers to a client that requests none
  (`PreferredAuthentications=none`), and the Docker probe; `sshd -T` and
  `firewall-cmd` stay in the root procedure.

## Acceptance criteria

| ID | Scenario | Expected |
|---|---|---|
| HH-01 | SSH with the key from each administration device, as the operator and as `root` | Session opens without a password prompt |
| HH-02 | SSH with password only (`PreferredAuthentications=password`) as the operator and as `root` | Refused; the server offers `publickey` only |
| HH-03 | Probe from a disposable container on `homelab07-proxy` and on `homelab07-internal` to the bridge gateway and to the host LAN address, ports 22, 139, 445, 8443 and the NAS management internal port | All connections refused |
| HH-04 | Public routes through Cloudflare, the LAN administration site, Grafana, the NAS management interface (dashboard and live data), the Homebridge UI and a HomeKit accessory from the LAN after the firewall is permanent | All answer as before; `operation/status.sh` passes |
| HH-05 | Container outbound traffic (Cloudflare DDNS update, Paperless OCR language download or an equivalent documented request) | Works |
| HH-06 | Restart of the Docker service, then host reboot | Firewall rules, zones and bridge assignment persist after each; HH-03 still passes; every service returns healthy |
| HH-07 | `rpcbind` | Inactive and disabled; port 111 closed on every interface |
| HH-08 | Each hardened service after `up -d` | Healthy; its functional check from the README passes (landing page served through Caddy, MariaDB consumers connect, Keycloak login, Paperless upload and OCR, Nextcloud login and cron run, Homebridge UI and HomeKit accessory response) |
| HH-09 | `docker inspect` of every platform container | `CapDrop=[ALL]`, `no-new-privileges`, memory and PID limits set; only the documented `CapAdd` |
| HH-10 | `landing-page` | Runs as a non-root UID; read-only root file system |
| HH-11 | Data roots | Mode `750`; Paperless and MariaDB keep reading and writing |
| HH-12 | `operation/security-audit.sh` on the completed configuration | New checks pass; `0` failures; the exception list matches the compose files |
| HH-13 | `operation/backup-preflight.sh` and a backup run | Unaffected by the firewall and the permission changes |
| HH-14 | Rollback of the firewall step during rehearsal (`systemctl stop firewalld`) | Previous behavior returns within one command, with the session still open |

## Architecture and security contracts

- No new service, network, route, host port or public exposure; the Internet
  exposure stays 80 and 443 through Cloudflare only.
- The firewall never replaces the Cloudflare source restriction in Caddy;
  both apply.
- The host configuration is documented in the repository and applied by the
  project owner as `root`; the agent prepares, rehearses and verifies but
  does not hold `root`.
- Secrets, addresses and host names stay in private configuration; the
  procedure uses placeholders and interface roles.
- The security audit remains the single place that states which services are
  exceptions and why.

## Assumptions

- Confirmed by the project owner on 2026-11-12: the Internet router forwards
  only 80 and 443 to the platform host; SSH, file sharing and the management
  interface are not reachable from the Internet.
- Observed 2026-11-12: `firewalld` is installed and inactive; the Docker
  daemon is started by the NAS management layer with its own configuration
  file; AppArmor's `docker-default` profile is active; no container mounts
  the Docker socket; private environment files are already mode `600`.
- Docker 28 registers its bridges with `firewalld` when the service is
  active; the rehearsal confirms how the management layer's Docker start
  interacts with it and the procedure records the outcome.
- Observed 2026-11-17: the firewalld `docker` zone shipped on the host has
  target `ACCEPT`; Homebridge listens on its UI port, its main bridge port and
  several random high ports used by child bridges; `/etc/ssh/sshd_config.d/`
  exists and holds a distribution drop-in.
- Observed 2026-11-19: `iptables` uses the legacy backend and `firewalld`
  2.0 is installed with its default `nftables` backend; `rpcbind` is active
  with the NFS server disabled and no exports; the orphan
  `/etc/docker/daemon.json` holds only keys that the management layer's
  configuration file also sets; the host has no global IPv6 address; no
  repository service reaches host services from a container.
- Observed 2026-12-03:
  - Docker starts after `firewalld`.
  - The network manager lists `docker0` and every `br-*` bridge as its own
    devices.
  - `homelab07-internal` and `homelab07-observability` are internal Docker
    networks, without an outside route.
  - The Homebridge camera child bridge has a fixed port. Its external camera
    accessories listen on random ports, which the Homebridge `ports` range
    fixes.
  - A container on `homelab07-proxy` opens SSH, file sharing and both
    management ports on the bridge gateway and on the host LAN address.
  - A container on `homelab07-internal` opens them on its bridge gateway.
- Decided by the project owner on 2026-12-02: `root` keeps SSH access for
  host administration, with a key only.
- Changed 2026-12-02: the Nextcloud external storages that reached the host
  over SFTP as `root`, configured outside the repository, were replaced by
  Local bind mounts. No container uses a host service, and the host `root`
  password is changed because it was stored in Nextcloud.

## Order of work

1. SSH (HH-R1), with the pre-checks, before anything that could interrupt a
   session.
2. Firewall (HH-R2) rehearsed at runtime, then made permanent; reboot test.
3. `rpcbind` and the Docker daemon configuration (HH-R3).
4. Container baseline (HH-R4), one service per commit, each rehearsed with
   the service's functional check.
5. Data root permissions (HH-R5).
6. Audit checks (HH-R6) and documentation, then the closure record.

## Validation

- `docker compose config` for every changed service; shell syntax check of
  the audit script; Markdown review of the new documents.
- Target-host acceptance criteria HH-01 to HH-14, with sanitized evidence in
  the closure record.

## Rollback

- SSH: remove the HomeLab07 drop-in and reload the service from the open
  session; `sshd_config` is never edited.
- Firewall: `systemctl stop firewalld` during the rehearsal; once installed,
  disable and remove the HomeLab07 boot unit and stop `firewalld`. Either returns the host to
  the current state; the staged zone and policy files can then be removed.
- Host services: re-enable `rpcbind`. The Docker daemon files are not
  changed.
- Containers: `git revert` of the service commit and `up -d`; no data is
  touched by the baseline.
- Permissions: restore the previous mode on the data roots.

## Closure record

Record outcome, sanitized validation summary and deviations here.
Detailed private evidence remains in its approved private location.
Update the affected living specification under `/specs` before marking this
Sprint complete.

### SSH (HH-R1) — applied 2026-12-03

- Pre-checks passed: the operator and `root` open sessions with keys from
  each administration device; `root` uses a dedicated key per device; a
  recovery key is stored outside the host and was restored and tested from
  its storage; `sshd_config` includes the drop-in directory before any
  setting, has no `Match` block, its `AllowUsers` admits `root` and the
  operator, and no distribution drop-in sets an authentication setting.
- The host has no screen or keyboard attached; the last resort is a
  temporarily connected screen and keyboard, or the management interface's
  web shell, which uses the local login and stays disabled outside an
  emergency.
- The drop-in `10-homelab07.conf` was installed by the project owner as
  `root`; `sshd -T` showed the expected values and the service was reloaded
  with a `root` session open.
- HH-01: sessions as `root` and as the operator open with keys without a
  password prompt.
- HH-02: password and keyboard-interactive attempts as `root` and as the
  operator are refused with `Permission denied (publickey)`; the server
  offers only `publickey` from the LAN and from loopback.

### Host firewall (HH-R2) — applied 2026-12-04

- 2026-12-03: the Homebridge configuration fixes external accessory ports to
  `52100-52150`. After the restart, Homebridge listens only on the UI, main
  bridge and child bridge ports and on one port per camera inside the range.
  The project owner confirmed that accessories and cameras work from the Home
  app.
- Baseline probe on 2026-12-03, before the firewall: a container on
  `homelab07-proxy` opens ports `22`, `139`, `445`, `8443` and `8001` on the
  bridge gateway and on the host LAN address. A container on
  `homelab07-internal` opens them on its bridge gateway. Outbound traffic from
  `homelab07-proxy` works.
- 2026-12-03: the zone `homelab07-lan` and the policy `hl07-docker-host` were
  staged with `firewalld` stopped. The first policy name was refused because
  firewalld limits policy names to 18 characters. `--check-config` passes, the
  default zone is `homelab07-lan`, and the zone and policy show the expected
  entries.
- Rehearsal 2026-12-03, `firewalld` started but not enabled:
  - Docker had started without `firewalld` running, so only `docker0` was
    in the `docker` zone. The `br-*` bridges were in no zone and fell under
    the default zone. Containers lost outbound traffic and still reached
    host services.
  - After `systemctl restart docker`, Docker added every bridge to `docker`
    and created `docker-forwarding`.
  - After the restart, `homelab07-prometheus` (`unless-stopped`) and the two
    JuanchoAI containers (`restart: no`) stayed stopped. They were started
    again unchanged.
  - HH-03: every probed port is refused from both networks, on the bridge
    gateway and on the host LAN address.
  - HH-05: outbound from `homelab07-proxy` works.
  - HH-04: the LAN administration site and Grafana answer. From the LAN,
    SSH, file sharing, the management interface and the Homebridge ports are
    open, and `8001` and `111` are closed. `operation/status.sh` passes.
  - HH-04 owner checks, confirmed 2026-12-03: the management dashboard shows
    live data, file sharing connects from a LAN device, Home app accessories
    and cameras (snapshot and live view) work, and a public route answers
    from a mobile network.
  - HH-14: `systemctl stop firewalld` followed by `systemctl start
    firewalld`. The stopped state was not probed separately; it is the
    baseline state probed before the first start. On the new start, Docker,
    now registered with `firewalld`, added every bridge to `docker` and
    recreated `docker-forwarding` without a Docker restart. HH-03 and HH-05
    pass again, all 19 containers keep running, and `operation/status.sh`
    passes.
- 2026-12-03, host reboot: `firewalld` had not been enabled before the reboot,
  so the host came back without the firewall and in the baseline state. All
  platform services returned and `homelab07-prometheus` restarted on its own.
  The JuanchoAI containers stayed stopped and were started again unchanged.
  Pending: `systemctl enable firewalld`, then reboot and verify HH-06.
- 2026-12-04, reboot with `firewalld` enabled: `firewalld` started at boot.
  The NAS management layer then stopped and disabled it: its boot script
  (`initrock`, run by `rockstor-pre.service`) runs `systemctl stop firewalld`
  and `systemctl disable firewalld` on every start. Docker started afterwards
  without the firewall, and the host is back in the baseline state. All
  platform services returned and `operation/status.sh` passes. HH-06 is
  blocked until the project owner decides how the firewall starts after the
  management layer.
- 2026-12-04: the project owner chose a HomeLab07 boot unit,
  `homelab07-firewall.service`, that starts `firewalld` after the management
  layer's boot script and before Docker. Patching the management layer and
  replacing `firewalld` with custom `nftables` rules were rejected.
- 2026-12-04, reboot with `homelab07-firewall.service` enabled (HH-06):
  - Boot order: the management layer's boot script, then
    `homelab07-firewall.service` and `firewalld`, both active at the same
    second, then Docker about 40 seconds later.
  - Every platform container returned and `operation/status.sh` passes.
  - HH-03: all 20 probed connections are refused. HH-05: outbound works.
  - From the LAN, SSH, file sharing, the management interface and the
    Homebridge ports are open, and `8001` and `111` are closed. The LAN
    administration site and Grafana answer.
  - The JuanchoAI containers (`restart: no`) were started again unchanged.
  - Owner check as root: `homelab07-firewall.service` and `firewalld` are
    active. Active zones: `homelab07-lan` (default) holds the LAN interface,
    and `docker` holds `docker0` and every Docker bridge. Policies:
    `docker-forwarding` and `hl07-docker-host` are present.
  - The project owner confirmed that Home app accessories and cameras and the
    NAS dashboard with live data work after the reboot.

### Host services and Docker daemon (HH-R3) — applied 2026-12-04

- Deviation approved by the project owner on 2026-12-04:
  `/etc/docker/daemon.json` is kept. It belongs to the Docker package and is
  unmodified, so a package update would recreate it. The NAS management layer
  also reads it as the template for the file the Docker daemon loads
  (`/opt/rockstor/conf/docker-daemon.json`) whenever Docker is configured from
  its interface. Removing it would drop `selinux-enabled` and the warning log
  level from the next generated file.
- 2026-12-04: no unit enabled at boot depends on `rpcbind`; the NFS server
  and `ypbind` are disabled, and the NFS server starts `rpcbind` on its own if
  it is enabled later.
- 2026-12-04: the project owner disabled `rpcbind.socket` and
  `rpcbind.service` as `root`. `systemctl` warned that the socket was still
  active while the service was disabled; both were inactive right after.
- HH-07: both units are `disabled` and `inactive`; nothing listens on port
  `111`, and a connection from the LAN to port `111` is refused. `dockerd`
  still loads the management layer's file, and `operation/status.sh` passes.

### Container baseline (HH-R4) — completed 2026-12-04

- `landing-page`, deviation approved by the project owner on 2026-12-04: the
  unprivileged nginx image variant has no release of the current stable
  patch (`1.30.7`, a security update already deployed from `main`), so the
  service keeps the official image and runs it as the image's `nginx` user
  (`user: "101:101"`). Two `tmpfs` mounts owned by that user hold the nginx
  temporary paths (`/var/cache/nginx`) and the PID file (`/run`).
- `landing-page`, rehearsed 2026-12-04 in a disposable container on
  `homelab07-proxy` with the merged configuration (`nginx.conf` with the
  security headers, listening on `8080`): nginx `1.30.7` runs as UID `101`
  with a read-only root file system, `cap_drop: ALL` and no `cap_add`,
  `no-new-privileges`, `mem_limit: 64m` and `pids_limit: 32`. From the Caddy
  container the page and an asset return `200` with the
  `Content-Security-Policy`, `nosniff` and `no-referrer` headers and a
  versionless `Server` header; assets keep their cache headers and a missing
  path returns `404`. Usage: about `6 MiB` and `5` processes. A first
  attempt without `tmpfs` ownership failed at start (`mkdir()` permission
  denied on the nginx cache), which the owned `tmpfs` mounts fix. The
  rehearsal container was removed. The Caddy route now targets port `8080`.
- `landing-page`, deployed 2026-12-04 from `main` with `compose.sh up -d`,
  then a Caddy reload. The public route returned `502` for about 20 seconds
  between the two steps, as planned; no error after the reload.
  - HH-08: the page returns `200` at the origin and through the public
    route, with the security headers; assets keep their cache headers;
    `operation/status.sh` passes.
  - HH-09: `CapDrop=[ALL]`, no `CapAdd`, `no-new-privileges`, memory
    `64m` and PID limit `32`.
  - HH-10: runs as UID `101`; read-only root file system; nginx `1.30.7`.
- `mariadb`, rehearsed 2026-12-04 in disposable containers with disposable
  volumes; production data was not used. Every file under the production
  data root is already owned by UID `999`, so the server runs as that user
  from the start (`user: "999:999"`) with `cap_drop: ALL`, no `cap_add`,
  `no-new-privileges`, `mem_limit: 1g` and `pids_limit: 256`. The process has
  no effective, permitted or bounding capability. Initialization, a restart
  on existing data, `healthcheck.sh`, the backup's `mariadb-dump` command and
  socket access through `docker exec` work. Usage: about `156 MiB` and `13`
  threads.
- `mariadb`, read-only root file system rejected with the project owner's
  approval on 2026-12-04: with `/tmp` on a `256m` `tmpfs`, a query that
  needs a large on-disk temporary table fails with `Index is corrupted`; the
  same query passes with `/tmp` on disk and on a `1g` `tmpfs`. Production
  creates on-disk temporary tables routinely, their size cannot be bounded,
  and `tmpfs` usage counts against the memory limit. The README records the
  exception.
- `mariadb`, deployed 2026-12-04 from `main` with `compose.sh up -d`: healthy
  8 seconds after the recreate. Keycloak logged one database socket error
  during the restart and none afterwards.
  - HH-08: Nextcloud, Keycloak and Paperless are healthy and read from the
    database; the JuanchoAI API logs no error after the restart; the
    backup's `mariadb-dump` command produces a full dump; `operation/status.sh`
    passes.
  - HH-09: runs as UID `999` with no effective, permitted or bounding
    capability; `CapDrop=[ALL]`, no `CapAdd`, `no-new-privileges`, memory
    `1g` and PID limit `256`. Usage after start: about `274 MiB` and `21`
    threads.
- `keycloak`, rehearsed 2026-12-04 in a disposable container without a
  network, with a temporary file database instead of MariaDB: the image
  already runs as UID `1000`; with `cap_drop: ALL`, no `cap_add`,
  `no-new-privileges`, `mem_limit: 1536m` and `pids_limit: 512` it is ready
  in 36 seconds, issues an administrator token through the password grant,
  serves the account page with the HomeLab07 theme mounted, and has no
  effective, permitted or bounding capability. Peak usage at start: about
  `760 MiB` and `55` processes. The JVM's maximum heap follows the limit
  (70%); production uses about `125 MiB` of heap. The rehearsal container was
  removed.
- `keycloak`, deployed 2026-12-04 from `main` with `compose.sh up -d`:
  healthy 33 seconds after the recreate, with no error in the log.
  - HH-08: realm discovery answers `200` and `/admin/` answers `403` on the
    public route; the administration console answers `200` on the LAN
    administration site; `operation/status.sh` passes.
  - HH-09: runs as UID `1000` with no effective, permitted or bounding
    capability; `CapDrop=[ALL]`, no `CapAdd`, `no-new-privileges`, memory
    `1536m` and PID limit `512`. Maximum heap `1076 MiB`. Usage after start:
    about `562 MiB` and `52` processes.
- `paperless-ngx`, rehearsed 2026-12-04 in disposable containers on an
  internal disposable network with a disposable Valkey, SQLite and empty
  volumes; production data was not used. Every file under the production
  `data`, `media`, `consume` and `export` paths is already owned by
  `PAPERLESS_UID:PAPERLESS_GID`, so the container starts as that user and
  the image's non-root mode skips user remapping and ownership changes. With
  `cap_drop: ALL`, no `cap_add` and `no-new-privileges`, the process has no
  effective, permitted or bounding capability; migrations, upload through the
  API, Spanish and English OCR, the archive PDF and the thumbnail work. The
  `tesseract` "Error during processing" log line appears with and without the
  baseline and already appears in production logs from 2026-10-21; it does
  not stop the document.
- `paperless-ngx`, read-only root file system rejected with the project
  owner's approval on 2026-12-04: it works with `S6_READ_ONLY_ROOT=1` and
  `tmpfs` mounts on `/run` (which must allow execution) and `/tmp`, but the
  OCR of an 80-page scanned document used about `830 MiB` of `/tmp` and
  `1.8 GiB` of memory including that `tmpfs`; the largest production document
  has 73 pages and more than twice that file size. `/tmp` stays on disk and
  the limit is `mem_limit: 2g`, `pids_limit: 256`.
- `paperless-ngx`, deployed 2026-12-04 from `main` with `compose.sh up -d`:
  healthy 43 seconds after the recreate. The init log confirms non-root mode
  without user remapping and reports no directory permission issue; s6
  notes that `/run` belongs to UID `0` and continues in single-UID mode.
  - HH-08 (agent part): the 87 documents are readable from the database, the
    public login page answers `200`, the medical and quote sync services are
    healthy, and `operation/status.sh` passes.
  - HH-09: every process runs as UID `1000` with no effective, permitted or
    bounding capability; `CapDrop=[ALL]`, no `CapAdd`, `no-new-privileges`,
    memory `2g` and PID limit `256`. Usage after start: about `732 MiB` and
    `23` processes.
- `nextcloud` and `nextcloud-cron`, rehearsed 2026-12-04 in disposable
  containers on an internal disposable network with SQLite, a disposable
  Valkey and empty volumes; production data was not used.
  - The web container starts directly as UID `33` with `cap_drop: ALL`, no
    `cap_add`, `no-new-privileges` and the namespaced sysctl
    `net.ipv4.ip_unprivileged_port_start=0`: installation, a restart on the
    existing volume, WebDAV upload and the login page work, and every
    process runs as UID `33` with no capability.
  - A Local external storage on a folder owned by another user, with the
    same ACLs as the production libraries, is readable, writable and
    deletable through WebDAV; new files inherit the ACL. Without the ACLs the
    folder is denied.
  - With `REDIS_HOST` set, the non-root start fails (`exit 2`): the image
    entrypoint cannot write `/usr/local/etc/php/conf.d/redis-session.ini`.
    Approved by the project owner on 2026-12-04: `REDIS_HOST` and
    `REDIS_HOST_PORT` are removed, the same session file is versioned and
    mounted read-only, and cache and locking stay in `config.php`, which
    already holds the Valkey host and port. Rehearsed: the entrypoint uses
    its default branch, PHP reports the Redis session handler, and the
    README commands for a new installation configure the Redis cache and
    locking.
  - `busybox crond` as UID `33` fails with `can't set groups` and never runs
    `cron.php`. As root with `cap_drop: ALL` plus `SETUID` and `SETGID` and
    `no-new-privileges`, it runs `cron.php` as `www-data` and `lastcron`
    advances.
- `nextcloud` and `nextcloud-cron`, first deployment 2026-12-04 at 16:34:
  failed. The web container restarted in a loop with `cannot create
  /var/www/html/nextcloud-init-sync.lock: Permission denied`: earlier root
  starts had left the entrypoint's lock file owned by root, which the
  disposable rehearsal volumes did not have. The previous compose revision
  was started from Git (`git show HEAD~1`) into a temporary file without
  changing the checkout; Nextcloud was healthy again at 16:35:47, about
  70 seconds of outage. The lock file was the only file in the application
  tree not owned by UID `33`; the data tree had none.
- `nextcloud` and `nextcloud-cron`, deployed again 2026-12-04 at 16:39 with
  the project owner's approval, after removing the lock file as `www-data`:
  healthy 6 seconds after the recreate; the entrypoint recreated the lock
  file owned by UID `33`. The README records this one-time migration step.
  - HH-08 (agent part): `status.php` and the login page answer `200` on the
    public route; PHP sessions use Valkey and `config.php` keeps Valkey for
    cache and locking; both external storages are `Local`, pass
    `files_external:verify`, and UID `33` creates and deletes a test file in
    each library through the host ACLs; `cron.php` ran at 16:40 as
    `www-data`; `operation/status.sh` passes.
  - HH-09: the web container runs as UID `33` with no capability,
    `CapDrop=[ALL]`, no `CapAdd`, memory `2g` and PID limit `256`; the cron
    container runs as root with only `SETUID` and `SETGID` effective, memory
    `1g` and PID limit `64`; both have `no-new-privileges`. Usage after
    start: about `113 MiB` and `7` processes for the web container.
- HH-08, owner checks on 2026-12-04 after the Keycloak, Paperless and
  Nextcloud deployments: Nextcloud login through Keycloak SSO, logout and a
  new login work; in both external libraries the owner uploaded, downloaded
  and deleted files; Paperless processed an uploaded document with OCR and
  the owner could sign in and open the documents.
- `jellyfin`, rehearsed 2026-12-04 in a disposable container on an internal
  disposable network with empty `config` and `cache` volumes, the host
  render device and render group; production data was not used. With
  `read_only: true`, a `64m` `tmpfs` on `/tmp`, `cap_drop: ALL`, no
  `cap_add`, `no-new-privileges`, `mem_limit: 2g` and `pids_limit: 512`, the
  server is healthy in 17 seconds, serves the web client, and `ffmpeg`
  transcodes a 1080p H.264 source to 720p H.264 through VA-API on the render
  device into `/cache/transcodes`; the process has no effective or bounding
  capability. The only error is the plugin manifest download, expected
  without Internet access in the rehearsal network.
- `jellyfin`, deployed 2026-12-04 from `main` with `compose.sh up -d`:
  healthy 12 seconds after the recreate. The start warnings (ephemeral data
  protection keys, missing `/wwwroot`) also appear in the logs of the two
  previous days.
  - HH-08 (agent part): `/health` and the web client answer `200` on the
    public route; UID `1000` reads the movies, music and photos libraries
    and writes `/config` and `/cache`; the render device is present with the
    render group; `operation/status.sh` passes.
  - HH-09: runs as UID `1000` with the render group, read-only root file
    system, no effective or bounding capability, `CapDrop=[ALL]`, no
    `CapAdd`, `no-new-privileges`, memory `2g` and PID limit `512`. Usage
    after start: about `269 MiB` and `25` processes.
- `homebridge`, rehearsed 2026-12-04 in disposable containers on the default
  bridge network with an empty state volume, so HomeKit pairing state was
  not copied and nothing was advertised on the LAN. Production runs every
  process as root with Docker's default capabilities; HomeKit uses the
  `bonjour-hap` advertiser, and the image also starts `avahi-daemon` and
  `dbus-daemon` while the host runs its own mDNS responder.
  - Avahi disabled, `cap_drop: ALL`, no `cap_add`, `no-new-privileges`: the UI
    answers in 39 seconds and `hb-service` and Homebridge run with no
    effective capability; the setup script's `chown` of the unused avahi and
    dbus runtime directories fails without effect.
  - Avahi disabled with `CHOWN`: same result, so `CHOWN` is not needed.
  - Avahi enabled with `CHOWN`, `SETUID` and `SETGID`: `dbus-daemon` cannot
    bind its socket and restarts in a loop.
  - Approved by the project owner on 2026-12-04: `ENABLE_AVAHI: "0"`,
    `cap_drop: ALL`, no `cap_add`, `no-new-privileges`, `mem_limit: 1536m`
    and `pids_limit: 512`; the container stays root because the image and
    its state are built for it. HomeKit can only be checked on the target
    with the Home app.
- `homebridge`, deployed 2026-12-04 from `main` with `compose.sh up -d`:
  healthy 6 seconds after the recreate; the camera child bridge reported a
  successful start. The Node.js version warning of the camera plugin already
  appeared before the change.
  - HH-08: the UI, main bridge, child bridge and the five camera ports
    listen; the project owner confirmed that accessories respond and a
    camera shows live video in the Home app; `operation/status.sh` passes.
  - HH-09: runs as root with no effective or bounding capability,
    `CapDrop=[ALL]`, no `CapAdd`, `no-new-privileges`, memory `1536m` and PID
    limit `512`; `avahi-daemon` and `dbus-daemon` do not run. Usage: about
    `225-260 MiB` and `46` processes and threads, without an out-of-memory
    kill or restart.
- HH-R4, 2026-12-04: the eight services listed in scope are deployed with the
  baseline. `alloy`, `caddy`, `cloudflare-ddns`, `grafana`, `loki`,
  `prometheus` and `valkey` already drop every capability with
  `no-new-privileges` and a read-only root file system but have no memory or
  PID limit; they remain in HH-R4.
- Limits for `alloy`, `caddy`, `cloudflare-ddns`, `grafana`, `loki`,
  `prometheus` and `valkey`, prepared 2026-12-04 from the highest resident
  memory Prometheus recorded in the previous 14 days (Prometheus, Loki,
  Alloy) and from current usage (the others), each with at least twice the
  observed value. Valkey's limit stays above its own `--maxmemory 128mb`.
- Limits for the remaining services, deployed 2026-12-04 from `main` in the
  order observability, Cloudflare DDNS, Valkey, Caddy: every container was
  ready again within seconds. The Paperless worker lost the broker during the
  Valkey recreate and reconnected two seconds later.
  - HH-08: the public routes and the LAN administration site answer, Caddy
    logs no error, Nextcloud and the Paperless services are healthy, every
    Prometheus target is up, and `operation/status.sh` passes.
  - HH-09: all 17 platform containers drop every capability with
    `no-new-privileges` and have memory and PID limits; the only added
    capabilities are `NET_BIND_SERVICE` for Caddy and `SETUID` and `SETGID`
    for the Nextcloud cron. HH-R4 is complete.

### Data root permissions (HH-R5) — applied 2026-12-04

- Pre-checks by the project owner as `root`: the Paperless data root and its
  `consume`, `data`, `export` and `media` folders are owned by the Paperless
  container user, the MariaDB data folder by UID `999`, all mode `755`; the
  only file share path is unrelated to them.
- The project owner applied `chmod 750` to those six folders as `root`;
  owners are unchanged.
- HH-11: the operator can no longer list the MariaDB folder and another UID
  cannot list the Paperless root. After a recreate, MariaDB is healthy in
  8 seconds and Paperless in about 40 seconds without a permission warning;
  Paperless writes to `data` and `media` and reads its 87 documents; the
  Nextcloud, Keycloak and Paperless sync services stay healthy;
  `operation/status.sh` passes.
- HH-13 (preflight part): `operation/backup-preflight.sh` as the operator
  reads the document state. Its only failure is the HomeKit state, which
  already holds a root-only file from 2025 and is unrelated to this step.

### Security audit (HH-R6) — implemented 2026-12-04

- Repository policy: a container baseline check reads every Compose
  definition and fails on any service without `cap_drop: ALL`,
  `no-new-privileges`, `mem_limit`, `pids_limit` or a read-only root file
  system, unless it is listed in the script's exception list
  (`EXC-CAP-CADDY`, `EXC-CAP-NC-CRON`, `EXC-RW`); a listed exception that no
  longer applies also fails. Compose 2.22 on the target cannot decode some
  definitions without interpolation, so the check falls back to the private
  env file, as `operation/compose.sh` does, and prints no value.
- Host posture: `firewalld` active, `rpcbind` inactive, SSH offering only
  `publickey` (read with `PreferredAuthentications=none`), and the
  container-to-host probe from `homelab07-proxy`; on a workstation without
  systemd the section is a warning.
- Negative test on a scratch copy of the repository: removing a PID limit,
  adding an unapproved capability and removing a read-only root file system
  produce three failures and a non-zero exit.
- HH-12: on the target host, from a temporary copy of the checkout that was
  removed afterwards, the audit reports `0` failures as the operator; the
  four host posture checks pass and the probe leaves no container behind.
  The warnings are the existing mutable-image and external-boundary
  warnings.

### Backup and closure documentation

- HH-13: the project owner ran `operation/backup.sh` as `root` on 2026-12-04
  with the firewall, the container baseline and the data root permissions in
  place. It finished successfully in 130 seconds (backup metrics: last status
  success at 17:39), and every service it stopped returned healthy.
- The living specification `specs/platform-host.md` describes the accepted
  host behavior and is listed in the specification index; `CHANGELOG.md`
  records the Sprint under Security.
- HH-08 (Jellyfin, owner part): the project owner confirmed on 2026-12-04
  that playback with a lower quality transcodes correctly; Jellyfin has no
  restart or out-of-memory kill.
- HH-12, final run on the target host from the deployed checkout: the
  security audit reports `0` failures as the operator.
- Every acceptance criterion from HH-01 to HH-14 is met. The Sprint is
  complete.
