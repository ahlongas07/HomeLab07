# Platform Host Capability

**Status:** Implemented in Sprint 021 (Host and Container Hardening); in
production since 2026-12-04.

## Required behavior

- SSH accepts only public keys for every account, including `root`, which
  keeps key-only access. Password and keyboard-interactive authentication are
  refused. A HomeLab07 drop-in sets this; the distribution `sshd_config` is not
  edited. A recovery key is stored off the host.
- The host firewall is active from boot, before Docker starts. The LAN
  interface sits in a HomeLab07 zone that allows only SSH, file sharing,
  mDNS, the NAS management interface and the Homebridge ports, including the
  fixed range for external accessories. Docker bridges sit in the `docker`
  zone. A policy rejects traffic from containers to host services. Published
  container ports, outbound traffic from containers and traffic between
  containers are unchanged.
- The firewall survives the NAS management layer, which stops and disables
  `firewalld` on every boot: a HomeLab07 boot unit starts it again after the
  management layer's boot script and before Docker.
- `rpcbind` is disabled. The NAS file server for NFS stays disabled and starts
  `rpcbind` on its own if it is ever enabled.
- The NAS management layer generates the configuration file the Docker
  daemon loads from the Docker package's default file; neither file is
  edited by hand.
- Every platform container drops all capabilities, sets `no-new-privileges`
  and has memory and PID limits. Only three exceptions exist: Caddy adds
  `NET_BIND_SERVICE` to bind 80 and 443; the Nextcloud cron adds `SETUID` and
  `SETGID` so `crond` can switch to `www-data`; and a writable root file
  system is kept for MariaDB, Keycloak, Paperless-ngx, Nextcloud, its cron
  and Homebridge.
- Containers run as non-root users, except three that run as root: Alloy,
  which reads host metrics from read-only mounts; the Nextcloud cron; and
  Homebridge. All three keep only the capabilities listed above. Homebridge
  runs as root without any capability. Its image's own mDNS daemon is
  disabled because the host already provides mDNS and HomeKit advertising
  runs inside Homebridge.
- The Paperless and MariaDB data roots are mode `750`, owned by their
  container users.
- `operation/security-audit.sh` reports `0` failures on the platform host
  without `root`. It checks the container baseline and its exception list,
  that the firewall is active, that `rpcbind` is inactive, that SSH offers
  only `publickey`, and that a container on the proxy network cannot reach
  host services.

## Boundaries

The host configuration lives in the repository as a procedure that the
project owner applies as `root`. The agent prepares, rehearses and verifies
without holding `root`. The NAS management interface, file sharing and mDNS
stay reachable from the LAN; only the container bridges lose access to host
services. The Internet exposure stays 80 and 443 through Cloudflare, and the
firewall does not replace the Cloudflare source restriction in Caddy.
Addresses, host names, keys and real paths stay in private configuration.
Intrusion prevention, kernel hardening and container user namespaces are not
part of this capability.

## Operational references

- [Host hardening procedure](../docs/security/HOST_HARDENING.md)
- [Security validation](../docs/security/VALIDATION.md)
- Container baseline per service: the `Security` section of each
  [service README](../services/)
- [Sprint 021 scope, decisions and evidence](../sprints/SPRINT-021.md)
