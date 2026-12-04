# Security Validation

## Repository Audit

Run from the repository root:

```bash
./operation/security-audit.sh
```

The command is read-only, emits sanitized counts and classifications, and
returns non-zero when a required control fails. Warnings identify documented
exceptions or checks that require external evidence. It does not prove router
or provider state.

Sprint 021 adds two groups of checks:

- Container baseline: every service in every `compose.yaml` drops all
  capabilities, sets `no-new-privileges`, declares memory and PID limits and
  uses a read-only root file system. The script is the single list of
  approved exceptions: `EXC-CAP-CADDY` (`NET_BIND_SERVICE`), `EXC-CAP-NC-CRON`
  (`SETGID`, `SETUID`) and `EXC-RW` for MariaDB, Keycloak, Paperless-ngx,
  Nextcloud, the Nextcloud cron and Homebridge. Any other deviation, or an
  exception that no longer applies, fails. Compose releases that cannot read
  a definition without interpolation fall back to the service's private env
  file; no configuration value is printed.
- Host posture, on the platform host only: `firewalld` is active, `rpcbind`
  is inactive, the SSH server offers only `publickey` to a client that
  requests no method, and a disposable read-only container on
  `homelab07-proxy` cannot connect to the bridge gateway or the host LAN
  address on the SSH, file-sharing and NAS management ports. The probe uses an
  image already on the host and leaves no container behind. These checks need
  no `root`; `sshd -T` and `firewall-cmd` stay in
  [HOST_HARDENING.md](HOST_HARDENING.md).

## Reverse Proxy Configuration

Caddy's routes, origin restriction and TLS behavior are the version-controlled
Caddyfile; there is no rendered state to audit. Validate the running
configuration and the Cloudflare ranges:

```bash
docker exec homelab07-caddy caddy validate --config /etc/caddy/Caddyfile
./operation/cloudflare-ranges-check.sh
```

`./operation/security-audit.sh` runs both checks, confirms that Caddy publishes
only ports 80 and 443 as a non-root user, and reports certificates expiring
within 14 days.

## Vulnerability Scanner

Validate the private report mount, disposable cache, Docker runtime and pinned
Trivy image:

```bash
./operation/security-scan.sh preflight
```

Create a report-only current-tree, full-history, image and SBOM evidence set:

```bash
./operation/security-scan.sh scan
```

Detailed Trivy evidence and sanitized Gitleaks history metadata are written
only to the configured private report share.
Review the completed run's `checksums.sha256`, `manifest.json` and `summary.md`.
When external targets are configured, confirm each target's status in the
manifest, and for locally built images compare `local_image_id` with the
running container.
Do not copy raw secret findings or environment-specific image references into
version-controlled validation records.

## External Boundary

Perform tests from a network that is not the approved management LAN:

1. Confirm only HTTP and HTTPS reach the public gateway.
2. Confirm no proxy administration port is reachable (Caddy publishes none).
3. Confirm each proxied hostname returns an edge server header and request ID.
4. Resolve a proxied hostname directly to the origin and confirm denial.
5. Confirm media playback works through the Cloudflare-proxied route; if a
   DNS-only route is reintroduced, confirm it works through HTTPS without
   claiming edge protection.

Keep real hostnames and addresses in private operational evidence. Repository
results should record only pass/fail status and timestamp.

## Application Regression

After each edge-policy change, validate:

- browser login and logout;
- collaboration browser and native-client synchronization;
- WebDAV and representative upload/download operations;
- document upload, processing, viewing and download;
- media login, browsing, range requests, WebSockets and playback;
- Landing Page navigation;
- HomeKit discovery, representative automations and cameras from the LAN.

## Header And TLS Checks

For a placeholder proxied hostname:

```bash
curl -sI "https://HOSTNAME.example.invalid/?validation=TIMESTAMP" |
  grep -Ei 'HTTP/|server:|cf-ray|strict-transport-security|referrer-policy|x-content-type-options'
```

Expected policy values:

```text
x-content-type-options: nosniff
referrer-policy: strict-origin-when-cross-origin
strict-transport-security: max-age=<approved-staged-lifetime>
```

Each security header must appear once. HTTP must redirect to HTTPS. Certificate
hostname, chain, expiry and renewal must remain valid.

## Rate-Limit Validation

Confirm ordinary login succeeds before and after the rule is enabled. Use a
controlled request sequence without credentials to cross the configured
threshold, confirm the temporary block, then confirm recovery after the
configured block window. Do not load-test the application or include
credentials in evidence.

## Validation Record

Record only:

- date and policy revision;
- tester role, not personal identifiers;
- sanitized control name;
- pass, warning or failure;
- rollback exercised and outcome;
- follow-up owner and review trigger.
