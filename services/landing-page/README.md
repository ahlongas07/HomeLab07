# Landing Page

## Purpose

Provide the first published service of HomeLab07.

This service validates the complete deployment workflow and serves as the reference implementation for future services published through the shared reverse proxy.

It also presents the current public platform status and active Nextcloud,
Paperless-ngx, Jellyfin and Homebridge business services, plus the validated
Platform Operations security milestone and the encrypted Backup & Recovery
milestone, the validated Keycloak Identity Platform, and the Observability &
Alerting baseline. The current milestone adds the Sprint 014 NAS Command Center
and its explicit four-state health model; target validation remains pending.
Homebridge is listed as a platform milestone only; the service itself remains
LAN-only.

---

## Responsibilities

- Welcome page
- Platform validation
- Nginx reference implementation
- Static content hosting
- Reverse proxy publication target
- Public status signal for platform milestones

---

## Technology

- Nginx `1.30.6-alpine`, unprivileged variant (`nginxinc/nginx-unprivileged`),
  pinned by digest; it runs as UID `101` and listens on `8080`
- Docker Compose
- HTML
- CSS

---

## Directory Structure

```
landing-page/
├── compose.yaml
├── nginx.conf
└── html/
    ├── index.html
    ├── style.css
    └── assets/
```

---

## Validation

Validate the Compose configuration through the operation layer:

```bash
./operation/compose.sh landing-page config
```

The command must complete without errors.

Confirm the deployed runtime uses the reviewed stable patch release:

```bash
docker inspect homelab07-landing-page \
  --format '{{.Config.Image}}'
docker exec homelab07-landing-page nginx -v
```

The expected references are
`nginxinc/nginx-unprivileged:1.30.6-alpine@sha256:f5116ed4…` (the full digest
is in `compose.yaml`) and `nginx/1.30.6`.

Confirm the hardening baseline (Sprint 021):

```bash
docker inspect homelab07-landing-page \
  --format 'user={{.Config.User}} ro={{.HostConfig.ReadonlyRootfs}} drop={{.HostConfig.CapDrop}} add={{.HostConfig.CapAdd}} opt={{.HostConfig.SecurityOpt}} mem={{.HostConfig.Memory}} pids={{.HostConfig.PidsLimit}}'
```

The expected values are `user=101`, `ro=true`, `drop=[ALL]`, `add=[]`,
`no-new-privileges:true`, `mem=67108864` and `pids=32`.

Validate that the rendered page reflects the current platform milestone:

```text
NAS Command Center
Four-state health model
NAS health command center
```

---

## Run

Start the platform:

```bash
./operation/start.sh
```

Verify that the container is running:

```bash
./operation/status.sh
```

---

## Network Access

The Landing Page does not publish host ports directly.

It is attached to the proxy network:

```text
homelab07-proxy
```

Caddy publishes this service from `services/caddy/sites/homelab07.caddy`
(`CADDY_LANDING_PAGE_DOMAIN` → `homelab07-landing-page:8080`).

Sprint 003 validated HTTPS publication through the former proxy; Sprint 017
moved it to Caddy.

---

## Internet Publication

Internet publication is managed by the shared Caddy reverse proxy (Sprint 017).

This service is intentionally limited to providing the internal HTTP endpoint and static content. It does not implement Internet exposure, HTTPS, DNS, or certificate management.

To keep this repository portable and secure, do not hardcode public IP addresses, domain names, or environment-specific values. Use placeholders in documentation and keep sensitive configuration outside the repository in `HomeLab07.private`.

---

## Security

This service contains no secrets.

Environment-specific configuration must never be committed to Git and belongs in `HomeLab07.private`.

The service must not expose public host ports directly.

The Landing Page has no persistent runtime state. Sprint 010 protects its
definition through the repository bundle and source snapshot.

Container baseline (Sprint 021):

- Runs as the image's unprivileged user (UID `101`) and listens on the
  unprivileged port `8080`, so it needs no capability: `cap_drop: ALL` and no
  `cap_add`.
- `no-new-privileges` and a read-only root file system. The only writable
  path is a `16m` `tmpfs` on `/tmp`, which holds the PID file and the nginx
  temporary paths. Content and configuration are mounted read-only.
- `mem_limit: 64m` and `pids_limit: 32`. Observed usage on the target host is
  about `8 MiB` and `5` processes (one master, one worker per CPU).
- At start the image's entrypoint reports that it cannot modify
  `default.conf`; that is expected, because the configuration is mounted
  read-only and already defines the listener.

---

## Sprint

Implemented during:

- Sprint 001 – Foundation
- Sprint 003 – Zero Touch SSL
- Sprint 005 – Collaboration Platform status update
- Sprint 006 – Document Management Platform status update
- Sprint 007 – Media Platform status update
- Sprint 008 – Homebridge Platform status update
- Sprint 009 – Platform Operations status update
- Sprint 010 – Backup & Recovery status update
- Sprint 011 – Identity Platform status update
- Sprint 013 – Observability & Alerting status update
- Sprint 014 – NAS Command Center status update
- Sprint 021 – Host and Container Hardening
