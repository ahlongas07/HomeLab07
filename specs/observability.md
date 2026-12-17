# Observability Capability

**Status:** Baseline deployed and target validation accepted; NAS Command
Center accepted with Sprint 014 closed on 2026-11-12

## Required behavior

- Collect bounded host, approved endpoint, operation-layer and storage health
  evidence through Alloy, Prometheus and Loki, and present it in Grafana.
- Treat missing or stale required evidence as `Unknown`; never report unknown
  evidence as healthy.
- Apply the NAS Command Center precedence `Critical > Unknown > Degraded >
  Healthy` to the versioned evidence and state rules.
- Keep telemetry short-lived and operational. It is not a business record or
  backup source.
- Provide actionable alerts and runbooks without automatic remediation.
- Show the Paperless OCR reading score on **Paperless OCR Quality**: counts
  per colour, change against the local OCR baseline, reasons, format, score
  distribution, and the documents to act on by Paperless number only, with
  links that still require signing in to Paperless. Panels show
  `No evidence` when the last successful run is older than 26 hours.
- Show the reviewed AI reading on the same dashboard (Sprint 024): counts per
  AI state, an AI state column in the documents to review, and a table of the
  documents with an AI state, their baseline and current scores, the time in
  their state and the Paperless link. Its panels show `No evidence` when the
  AI reader's last success is older than one hour. Grafana only shows: the
  owner acts with Paperless tags. The AI reader's status, age, failures and
  staleness reach the Operations dashboard and the batch alerts.
- Render dashboards that need a private value, such as the public Paperless
  address, from repository templates when Grafana starts; the value stays in
  private configuration.

## Boundaries

Grafana is LAN-only. Prometheus, Loki and Alloy publish no host ports. The
collector has no Docker socket, privileged mode, or write access to storage.
Private targets and environment-specific identifiers remain outside Git and
telemetry.

## Operational references

- [Operator guide](../docs/observability/README.md)
- [Alert runbooks](../docs/observability/ALERTS.md)
- [Collection and validation](../docs/observability/VALIDATION.md)
- [Sprint 013 baseline](../sprints/SPRINT-013.md)
- [Sprint 014 state contract](../sprints/SPRINT-014.md)
- [Sprint 023 OCR quality dashboard](../sprints/SPRINT-023.md)
- [Sprint 024 reviewed AI reading](../sprints/SPRINT-024.md)
