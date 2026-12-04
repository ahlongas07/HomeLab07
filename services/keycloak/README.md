# Keycloak Identity Platform

## Purpose

Keycloak provides HomeLab07's reusable OpenID Connect identity capability.
Sprint 011 validates Nextcloud as the first consumer while preserving local
emergency access. Paperless-ngx is an accepted additional consumer. Jellyfin
retains local authentication because it has no supported native OIDC path.

## Responsibilities

- Central user, realm, role and session management.
- OpenID Connect provider functionality.
- Reusable identity boundary for platform applications.

Keycloak does not own TLS, DNS or database infrastructure. OTP was validated
for selected identities; realm-wide MFA and mandatory SSO remain outside
Sprint 011.

## Technology

| Capability | Selection |
|---|---|
| Identity server | `quay.io/keycloak/keycloak:26.8.2@sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3` |
| Database | Shared MariaDB 11.4, dedicated database and role |
| Protocol | OpenID Connect |
| Publication | Caddy and Cloudflare |

The container joins internal and proxy networks but publishes no host ports.
No Docker socket or privileged mode is used.

## Directory structure

```text
services/keycloak/
├── .env.example
├── IDENTITY_AUTHORITY_POC.md
├── IMPLEMENTATION_NOTES.md
├── README.md
├── compose.yaml
└── themes/
    └── homelab07/
```

Identity state lives in MariaDB. The repository owns the runtime definition;
private credentials, domains and exported realm recovery artifacts remain in
`HomeLab07.private/` and its encrypted backup.

## Configuration

```bash
cp services/keycloak/.env.example ../HomeLab07.private/env/keycloak.env
chmod 600 ../HomeLab07.private/env/keycloak.env
```

Generate separate database and bootstrap passwords. After first login, create
a named emergency administrator and rotate the bootstrap account credential;
Keycloak ignores bootstrap creation when an administrator already exists.

## Deployment

```bash
./operation/compose.sh mariadb up -d
./operation/keycloak-db-create.sh
./operation/compose.sh keycloak up -d
```

The Compose definition mounts the version-controlled `homelab07` login theme
read-only. Theme selection is realm state and is performed only during the
controlled SPIKE-002 procedure.

Caddy publishes the private identity hostname (`CADDY_KEYCLOAK_DOMAIN`) to
`homelab07-keycloak:8080` over HTTP, with forced HTTPS and HSTS like every
route (Sprint 017). Keep TLS mode Full (strict) at the edge.

The administration console and Admin REST API are reachable only from the LAN,
at `KEYCLOAK_ADMIN_HOSTNAME` (`https://<CADDY_ADMIN_LAN_ADDRESS>:9443`, the
Caddy LAN administration site). The public route answers `403` under `/admin`;
realm endpoints, login pages and the account console stay public. The console
requires HTTPS: over plain HTTP from another host the browser does not expose
the Web Crypto API it needs for PKCE. Trust the Caddy internal root on each
administration device as described in the Caddy README.

## Validation

```bash
./operation/compose.sh keycloak ps
docker port homelab07-keycloak
docker inspect homelab07-keycloak --format '{{.Config.Image}} {{.Image}}'
```

The port command must return no mappings. Validate the admin console from the
LAN administration URL, `403` for `/admin/` on the public route, realm
discovery endpoint, Nextcloud OIDC flow, logout, denied-user behavior, local
break-glass access and rollback.

Break-glass access without the LAN site: `kcadm.sh` inside the container
against `http://localhost:8080`.

## Backup and restore

The MariaDB logical dump contains the Keycloak database. The platform backup
also records the image identity and private configuration. Before a planned
upgrade, export the realm into the approved private backup boundary as an
additional recovery artifact. Restore MariaDB before starting Keycloak.

## Security

- Dedicated least-privilege MariaDB user.
- No direct host ports, privileged mode or Docker socket.
- Administration console and Admin REST API only through the LAN
  administration site; denied on the public route.
- Secrets and public hostname remain private.
- Local service administrators remain available during the PoC.
- Realm-wide MFA and mandatory SSO are deferred to a later Sprint.

Container baseline (Sprint 021):

- Runs as the image's non-root user (UID `1000`) with `cap_drop: ALL`, no
  `cap_add`, and `no-new-privileges`.
- `mem_limit: 1536m` and `pids_limit: 512`. The JVM sizes its maximum heap
  at 70% of the container memory, about `1 GiB` with this limit. Observed
  usage on the target host is about `600 MiB` resident, `125 MiB` of heap,
  `137 MiB` of Metaspace and `39` threads; a fresh start peaks at about
  `760 MiB` while it rebuilds its runtime.
- Exception: the root file system stays writable (`read_only` is not set).
  The service runs `start` without `--optimized`, so it rebuilds its runtime
  under `/opt/keycloak/lib` and `/opt/keycloak/data` on every start.

## Related Sprint

- Sprint 011 — Identity Platform
- SPIKE-002 — Identity Source of Truth and SSO Experience
- Sprint 021 — Host and Container Hardening
