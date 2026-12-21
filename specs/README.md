# Living Capability Specifications

These documents describe the accepted behavior and boundaries of HomeLab07 as
it operates today. They are the system-level reference; Sprint files capture
proposed changes, decisions, and closure evidence.

When a Sprint changes an accepted capability, update the affected specification
in the same change. Keep detailed deployment and recovery procedures in their
service or `docs/` README, and link them here instead of copying them. Keep
target-host evidence sanitized; private reports, paths, endpoints and findings
remain outside Git.

## Capability index

| Capability | Living specification | Operational references |
|---|---|---|
| Backup and recovery | [backup.md](backup.md) | [Backup procedures](../docs/backup/README.md), [recovery manifest](../architecture/RECOVERY_MANIFEST.md), [matrix](../docs/backup/RECOVERY_MATRIX.md) |
| Observability | [observability.md](observability.md) | [Operator guide](../docs/observability/README.md), [alerts](../docs/observability/ALERTS.md), [Sprint 014 state contract](../sprints/SPRINT-014.md) |
| Vulnerability management | [vulnerability-management.md](vulnerability-management.md) | [Security operations](../docs/security/VULNERABILITY_MANAGEMENT.md), [Sprint 012](../sprints/SPRINT-012.md) |
| Medical records ingestion | [medical-records.md](medical-records.md) | [Paperless Medical Sync service](../services/paperless-medical-sync/README.md), [Sprint 015](../sprints/SPRINT-015.md), [Sprint 019](../sprints/SPRINT-019.md) |
| Quote archive | [quote-archive.md](quote-archive.md) | [Paperless Quote Sync service](../services/paperless-quote-sync/README.md), [JuanchoAI access](../docs/security/JUANCHOAI_ACCESS.md), [Sprint 020](../sprints/SPRINT-020.md) |
| Food log | [food-log.md](food-log.md) | [Food Log service](../services/food-log/README.md), [Sprint 025](../sprints/SPRINT-025.md) |
| Reverse proxy | [reverse-proxy.md](reverse-proxy.md) | [Caddy service](../services/caddy/README.md), [edge policy](../docs/security/EDGE_POLICY.md), [Sprint 017](../sprints/SPRINT-017.md) |
| Identity | [identity.md](identity.md) | [Keycloak service](../services/keycloak/README.md), [Sprint 011](../sprints/SPRINT-011.md), [SPIKE-002](../sprints/SPIKE-002.md) |
| Platform host | [platform-host.md](platform-host.md) | [Host hardening](../docs/security/HOST_HARDENING.md), [security validation](../docs/security/VALIDATION.md), [Sprint 021](../sprints/SPRINT-021.md) |

Add a capability here when its accepted behavior needs a durable cross-sprint
specification. Do not create a second copy of an existing runbook solely to
populate this directory.
